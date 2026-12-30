"""Validación de migración de afiliados. No modifica registros ni archivos de entrada."""
import json
import hashlib
import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.utils import timezone

from apps.afiliados.models.afiliado import Afiliado
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion, ConceptoCausacion
from apps.parametros.models.parametrizacion import Aplicativo, TipoContrato
from apps.parametros.models.ubicacion import Ciudad
from apps.personas.models.clasificacion import TipoPersona
from apps.personas.models.contacto import Direccion
from apps.personas.models.persona import Persona


def normalizar(valor):
    texto = unicodedata.normalize('NFKD', str(valor or ''))
    texto = ''.join(c for c in texto if not unicodedata.combining(c)).upper()
    return re.sub(r'[^A-Z0-9]+', ' ', texto).strip()


def identificador(valor):
    if valor is None:
        return ''
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def separar_correos(valor):
    return [correo for correo in re.split(r'[,;\s]+', str(valor or '').strip()) if correo]


def fecha_excel(valor):
    if valor in (None, ''):
        return timezone.localdate(), True
    if isinstance(valor, datetime):
        return valor.date(), False
    if isinstance(valor, date):
        return valor, False
    texto = str(valor).strip()
    for formato in ('%Y/%m/%d', '%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(texto, formato).date(), False
        except ValueError:
            continue
    raise ValueError('Fecha de creación inválida')


def importe(valor):
    if valor is None or isinstance(valor, bool):
        raise ValueError('Importe vacío o inválido')
    try:
        numero = Decimal(str(valor).strip())
    except InvalidOperation as exc:
        raise ValueError('Importe inválido') from exc
    if not numero.is_finite() or numero < 0:
        raise ValueError('Importe negativo o inválido')
    return numero


def contiene_ciudad(nombre, ciudad):
    nombre, ciudad = normalizar(nombre), normalizar(ciudad)
    return bool(ciudad and re.search(r'(?<![A-Z0-9])' + re.escape(ciudad) + r'(?![A-Z0-9])', nombre))


class Command(BaseCommand):
    help = 'Valida un Excel de afiliados contra la base de datos, sin guardar cambios.'

    def add_arguments(self, parser):
        parser.add_argument('archivo', help='Ruta del archivo XLSX')
        parser.add_argument('--hoja', help='Nombre de la hoja (por defecto, hoja activa)')
        parser.add_argument('--salida', help='Ruta opcional del informe JSON; contiene datos personales')

    def handle(self, *args, **options):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise CommandError('Se requiere openpyxl. Instale las dependencias del backend.') from exc

        try:
            libro = load_workbook(options['archivo'], read_only=True, data_only=True)
            hoja = libro[options['hoja']] if options['hoja'] else libro.active
        except (OSError, KeyError, ValueError) as exc:
            raise CommandError(f'No fue posible abrir el archivo o la hoja: {exc}') from exc

        try:
            informe = self.validar(hoja)
        finally:
            libro.close()

        if options['salida']:
            try:
                # No sobrescribir informes ni el archivo de entrada.
                with open(options['salida'], 'x', encoding='utf-8') as archivo:
                    json.dump(informe, archivo, ensure_ascii=False, indent=2)
            except OSError as exc:
                raise CommandError(f'No fue posible crear el informe: {exc}') from exc
            self.stdout.write(f"Informe creado: {options['salida']}")

        self.stdout.write(json.dumps(informe['resumen'], ensure_ascii=False, indent=2))
        for advertencia in informe['advertencias_generales']:
            self.stdout.write(self.style.WARNING(advertencia))
        if not options['salida']:
            self.stdout.write('Para revisar los resultados por fila, use --salida informe.json.')

    def validar(self, hoja):
        encabezados = next(hoja.iter_rows(min_row=1, max_row=1, values_only=True), ())
        indices = {normalizar(nombre): i for i, nombre in enumerate(encabezados) if nombre}
        requeridos = ('DOCUMENTO AFILIADO', 'NOMBRE AFILIADO', 'DIRECCION', 'EMAILS', 'CODDANE',
                      'CIUDAD AFILIADO', 'TIPO DE CONTRATO', 'SUBTOTAL', 'IVA', 'FECHA CREACION')
        faltantes = [campo for campo in requeridos if campo not in indices]
        if faltantes:
            raise CommandError('Faltan columnas en la primera fila: ' + ', '.join(faltantes))

        def valor(fila, nombre):
            indice = indices[nombre]
            return fila[indice] if indice < len(fila) else None

        # Los catálogos se leen una sola vez y nunca se modifican.
        conceptos = list(ConceptoCausacion.objects.filter(activo=True, es_retencion=False).order_by('id').values('id', 'nombre', 'iva', 'cta_iva_id'))
        contratos = list(TipoContrato.objects.all().values('id', 'nombre', 'activo'))
        aplicativos = list(Aplicativo.objects.filter(activo=True).values('id', 'nombre'))
        tipos_persona = list(TipoPersona.objects.filter(delete__isnull=True).values('id', 'nombre'))
        orbis = [a for a in aplicativos if normalizar(a['nombre']) == 'ORBIS']
        afiliado_tipo = [t for t in tipos_persona if normalizar(t['nombre']) in ('AFILIADO', 'AFILIADOS')]
        generales = []
        bloqueos = []
        if len(orbis) != 1:
            bloqueos.append(f'Se esperaba un aplicativo activo ORBIS; encontrados: {len(orbis)}.')
        if len(afiliado_tipo) != 1:
            bloqueos.append(f'Se esperaba un tipo de persona AFILIADO; encontrados: {len(afiliado_tipo)}.')
        filas_con_contenido = [(n, fila) for n, fila in enumerate(hoja.iter_rows(min_row=2, values_only=True), 2)
                              if any(c is not None and str(c).strip() for c in fila)]
        filas = [(n, fila) for n, fila in filas_con_contenido if identificador(valor(fila, 'DOCUMENTO AFILIADO'))]
        omitidas_sin_documento = len(filas_con_contenido) - len(filas)
        documentos = Counter(identificador(valor(f, 'DOCUMENTO AFILIADO')) for _, f in filas)
        resultados = []
        for numero_fila, fila in filas:
            doc = identificador(valor(fila, 'DOCUMENTO AFILIADO'))
            errores, alertas = [], []
            resultado = {'fila': numero_fila, 'documento': doc, 'errores': errores, 'advertencias': alertas}
            nombre = str(valor(fila, 'NOMBRE AFILIADO') or '').strip()
            if not nombre or len(nombre) > 100:
                errores.append('El nombre del afiliado es obligatorio y no debe superar 100 caracteres.')
            if not doc:
                errores.append('Falta documento; no se puede identificar la persona.')
            elif documentos[doc] > 1:
                errores.append('Documento repetido en el Excel.')
            if doc:
                personas = list(Persona.objects.filter(documento=doc).values('id', 'email')[:2])
                if len(personas) != 1:
                    errores.append(f'Se esperaba una persona por documento; encontradas: {len(personas)}.')
                else:
                    resultado['persona_id'] = personas[0]['id']
                    existentes = list(Afiliado.objects.filter(persona_id=personas[0]['id']).values_list('id', flat=True)[:2])
                    resultado['afiliados_existentes'] = existentes
                    estado = {
                        'persona': personas[0],
                        'direcciones': list(Direccion.objects.filter(persona_id=personas[0]['id']).order_by('id').values(
                            'id', 'descripcion', 'ciudad_id', 'codigo_postal', 'tipo_id', 'eliminado', 'incluir_a_factura')),
                        'afiliados': list(Afiliado.objects.filter(persona_id=personas[0]['id']).order_by('id').values(
                            'id', 'nombre', 'tipo_contrato_id', 'aplicativo_id', 'fecha_inicio', 'fecha_fin',
                            'fecha_reajuste', 'tipo_reajuste', 'modalidad_reajuste', 'porc_reajuste',
                            'puntos_ipc', 'valor_reajuste', 'activo')),
                        'conceptos': list(AfiliadoConceptoCausacion.objects.filter(afiliado_id__in=existentes).order_by('id').values(
                            'id', 'afiliado_id', 'concepto_id', 'valor', 'valor_ant', 'detalle', 'porcentaje', 'facturar', 'iva')),
                    }
                    resultado['huella_estado_actual'] = hashlib.sha256(json.dumps(
                        estado, default=str, sort_keys=True, ensure_ascii=False
                    ).encode('utf-8')).hexdigest()
                    if len(existentes) > 1:
                        errores.append('Hay varios afiliados para la persona; requiere revisión manual.')
                    resultado['accion'] = 'actualizar' if existentes else 'crear'

            contrato = normalizar(valor(fila, 'TIPO DE CONTRATO'))
            resultado['activo'] = contrato != 'INACTIVO'
            contrato = 'ALQUILER' if contrato == 'INACTIVO' else contrato
            coincidencias = [c for c in contratos if normalizar(c['nombre']) == contrato]
            if not contrato:
                errores.append('Falta tipo de contrato.')
            elif len(coincidencias) > 1:
                errores.append('Tipo de contrato ambiguo en el catálogo.')
            elif coincidencias and not coincidencias[0]['activo']:
                errores.append('El tipo de contrato encontrado está inactivo.')
            elif coincidencias:
                resultado['tipo_contrato_id'] = coincidencias[0]['id']
            else:
                alertas.append('El tipo de contrato no existe y deberá crearse: ' + contrato)
            resultado['tipo_contrato'] = contrato

            try:
                fecha, usada_actual = fecha_excel(valor(fila, 'FECHA CREACION'))
                resultado['fecha'] = fecha.isoformat()
                if usada_actual:
                    alertas.append('Se propone la fecha actual por falta de fecha de creación.')
            except ValueError as exc:
                errores.append(str(exc))

            try:
                subtotal = importe(valor(fila, 'SUBTOTAL'))
                iva = importe(valor(fila, 'IVA'))
                resultado['subtotal'] = str(subtotal)
                resultado['iva'] = str(iva)
            except ValueError as exc:
                errores.append(str(exc) + ' en subtotal o IVA.')
                iva = None

            dane = identificador(valor(fila, 'CODDANE'))
            if not dane.isdigit() or len(dane) > 5:
                errores.append('Código DANE inválido.')
                ciudades = []
            else:
                dane = dane.zfill(5)
                ciudades = list(Ciudad.objects.filter(coddane=dane).values('id', 'nombre', 'departamento')[:3])
            resultado['coddane'] = dane
            if len(ciudades) != 1:
                errores.append(f'Se esperaba una ciudad por código DANE; encontradas: {len(ciudades)}.')
            else:
                ciudad = ciudades[0]
                resultado['ciudad'] = ciudad
                ciudad_excel = normalizar(str(valor(fila, 'CIUDAD AFILIADO') or '').split('(')[0].split(',')[0])
                if ciudad_excel != normalizar(ciudad['nombre']):
                    alertas.append('El nombre de ciudad del Excel difiere del catálogo DANE; el concepto se buscará con la ciudad del Excel.')
                if iva is not None:
                    matches = [c for c in conceptos if contiene_ciudad(c['nombre'], ciudad_excel)]
                    resultado['conceptos_candidatos'] = matches
                    if len(matches) != 1:
                        errores.append(f'Se esperaba un concepto por ciudad; encontrados: {len(matches)}.')
                    elif iva > 0 and not matches[0]['cta_iva_id']:
                        errores.append('El concepto no tiene cuenta de IVA; debe parametrizarse antes de aplicar IVA al afiliado.')
                    elif len(resultado.get('afiliados_existentes', [])) == 1:
                        asignados = list(AfiliadoConceptoCausacion.objects.filter(
                            afiliado_id=resultado['afiliados_existentes'][0],
                            concepto__es_retencion=False,
                        ).order_by('id').values_list('concepto_id', flat=True))
                        resultado['conceptos_existentes'] = asignados
                        if asignados.count(matches[0]['id']) > 1:
                            errores.append('El afiliado tiene el concepto duplicado; requiere revisión manual.')
                        elif asignados and matches[0]['id'] not in asignados:
                            errores.append('El afiliado tiene otros conceptos, pero no el concepto identificado; requiere revisión manual para evitar cobros duplicados.')

            direccion = str(valor(fila, 'DIRECCION') or '').strip()
            if not direccion:
                errores.append('Falta dirección; no se deben sustituir las direcciones existentes.')
            elif len(direccion) > 255:
                errores.append('La dirección supera 255 caracteres.')
            correos = separar_correos(valor(fila, 'EMAILS'))
            if not correos:
                errores.append('Falta correo principal.')
            for correo in correos[:1]:
                try:
                    validate_email(correo)
                except ValidationError:
                    errores.append('Hay un correo inválido: ' + correo)
            if len(correos) > 1:
                alertas.append('Se actualizará solo el primer correo; los demás no se importarán.')
            resultado['cantidad_correos'] = len(correos)
            resultados.append(resultado)

        errores = sum(bool(r['errores']) for r in resultados)
        crear = sum(not r['errores'] and r.get('accion') == 'crear' for r in resultados)
        actualizar = sum(not r['errores'] and r.get('accion') == 'actualizar' for r in resultados)
        return {
            'resumen': {'hoja': hoja.title, 'filas': len(resultados), 'omitidas_sin_documento': omitidas_sin_documento, 'con_errores': errores,
                        'sin_errores_de_fila': len(resultados) - errores,
                        'por_crear': crear, 'por_actualizar': actualizar,
                        'bloqueos_generales': len(bloqueos), 'modo': 'solo lectura'},
            'advertencias_generales': bloqueos + generales,
            'bloqueos_generales': bloqueos,
            'filas': resultados,
        }
