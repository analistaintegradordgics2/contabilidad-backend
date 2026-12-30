"""Carga controlada de filas previamente validadas; conserva relaciones históricas."""
import hashlib
import json
from decimal import Decimal

from django.core import signing
from django.db import transaction

from apps.afiliados.management.commands.validar_migracion_afiliados import Command, normalizar, separar_correos
from apps.afiliados.models.afiliado import Afiliado
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion
from apps.parametros.models.parametrizacion import Aplicativo, TipoContrato
from apps.personas.models.clasificacion import TipoPersona
from apps.personas.models.contacto import Direccion
from apps.personas.models.persona import Persona, PersonaTipoPersona

SALT = 'afiliados.migracion.validacion.v1'


def huella_archivo(archivo):
    archivo.seek(0)
    digest = hashlib.sha256()
    for bloque in archivo.chunks():
        digest.update(bloque)
    archivo.seek(0)
    return digest.hexdigest()


def huella_informe(informe):
    contenido = json.dumps(informe, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(contenido.encode('utf-8')).hexdigest()


def crear_comprobante(archivo, informe, usuario):
    return signing.dumps({
        'archivo': huella_archivo(archivo),
        'informe': huella_informe(informe),
        'usuario': usuario.pk,
    }, salt=SALT)


def verificar_comprobante(token, archivo, usuario):
    try:
        datos = signing.loads(token, salt=SALT, max_age=1800)
    except signing.BadSignature as exc:
        raise ValueError('La validación venció o no es válida. Valide de nuevo el archivo.') from exc
    if datos.get('usuario') != usuario.pk or datos.get('archivo') != huella_archivo(archivo):
        raise ValueError('El archivo o el usuario no coinciden con la validación. Valide de nuevo.')
    return datos


@transaction.atomic
def cargar_filas_validadas(hoja, archivo, token, usuario):
    comprobante = verificar_comprobante(token, archivo, usuario)
    # Se serializan las cargas que usan este proceso y se bloquean las personas
    # antes de la última validación. No se modifica ningún dato hasta validarla.
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [1739460251])
    previo = Command().validar(hoja)
    ids = sorted(r['persona_id'] for r in previo['filas'] if not r['errores'] and r.get('persona_id'))
    list(Persona.objects.select_for_update().filter(pk__in=ids).order_by('pk').values_list('id', flat=True))
    afiliados = Afiliado.objects.select_for_update().filter(persona_id__in=ids).order_by('id')
    afiliado_ids = list(afiliados.values_list('id', flat=True))
    list(Direccion.objects.select_for_update().filter(persona_id__in=ids).order_by('id').values_list('id', flat=True))
    list(AfiliadoConceptoCausacion.objects.select_for_update().filter(
        afiliado_id__in=afiliado_ids).order_by('id').values_list('id', flat=True))
    informe = Command().validar(hoja)
    if huella_informe(informe) != comprobante.get('informe'):
        raise ValueError('La información cambió desde la validación. Valide el archivo nuevamente.')
    if informe['resumen']['bloqueos_generales']:
        raise ValueError('Resuelva los bloqueos generales antes de cargar.')
    filas_validas = [r for r in informe['filas'] if not r['errores']]
    if not filas_validas:
        raise ValueError('No hay filas sin errores para cargar.')

    orbis = next(a for a in Aplicativo.objects.filter(activo=True) if normalizar(a.nombre) == 'ORBIS')
    tipo_persona = next(t for t in TipoPersona.objects.filter(delete__isnull=True)
                        if normalizar(t.nombre) in ('AFILIADO', 'AFILIADOS'))
    encabezados = next(hoja.iter_rows(min_row=1, max_row=1, values_only=True), ())
    indices = {normalizar(c): i for i, c in enumerate(encabezados) if c}
    origen = {numero: fila for numero, fila in enumerate(hoja.iter_rows(min_row=2, values_only=True), 2)}
    resultado = {'creados': 0, 'actualizados': 0,
                 'omitidos': len(informe['filas']) - len(filas_validas) + informe['resumen']['omitidas_sin_documento'], 'filas': []}

    for fila in filas_validas:
        datos = origen[fila['fila']]
        leer = lambda nombre: datos[indices[nombre]] if indices[nombre] < len(datos) else None
        persona = Persona.objects.get(pk=fila['persona_id'])
        correos = separar_correos(leer('EMAILS'))
        persona.email = correos[0]
        persona.um = usuario
        persona._history_user = usuario
        persona.save(update_fields=['email', 'um'])

        PersonaTipoPersona.objects.get_or_create(persona=persona, tipo_persona=tipo_persona, defaults={'uc': usuario})

        direcciones = list(Direccion.objects.filter(persona=persona).exclude(eliminado=True).order_by('id'))
        descripcion = str(leer('DIRECCION')).strip()
        coincidentes = [d for d in direcciones if d.descripcion == descripcion and d.ciudad_id == fila['ciudad']['id']
                        and d.codigo_postal == fila['coddane']]
        conservar = coincidentes[0] if coincidentes else None
        for direccion in direcciones:
            if conservar and direccion.pk == conservar.pk:
                continue
            direccion.eliminado = True
            direccion.um = usuario
            direccion._history_user = usuario
            direccion.save(update_fields=['eliminado', 'um'])
        if not conservar:
            anterior = next((d for d in direcciones if d.incluir_a_factura), None)
            if anterior is None and direcciones:
                anterior = direcciones[0]
            direccion = Direccion(
                persona=persona, ciudad_id=fila['ciudad']['id'], descripcion=descripcion,
                codigo_postal=fila['coddane'], eliminado=False, uc=usuario,
                tipo_id=anterior.tipo_id if anterior else None,
                incluir_a_factura=anterior.incluir_a_factura if anterior else False,
            )
            direccion._history_user = usuario
            direccion.save()

        tipo_contrato = TipoContrato.objects.filter(pk=fila.get('tipo_contrato_id')).first()
        if not tipo_contrato:
            tipo_contrato = TipoContrato.objects.create(nombre=fila['tipo_contrato'], activo=True)
            # El mismo contrato puede aparecer varias veces en el archivo.
            for otra in filas_validas:
                if otra['tipo_contrato'] == fila['tipo_contrato']:
                    otra['tipo_contrato_id'] = tipo_contrato.id

        existente = fila['afiliados_existentes']
        afiliado = Afiliado.objects.get(pk=existente[0]) if existente else Afiliado(persona=persona, uc=usuario)
        es_nuevo = not existente
        afiliado.nombre = str(leer('NOMBRE AFILIADO')).strip()
        afiliado.tipo_contrato = tipo_contrato
        afiliado.aplicativo = orbis
        afiliado.fecha_inicio = fila['fecha']
        afiliado.fecha_fin = fila['fecha']
        if es_nuevo:
            afiliado.fecha_reajuste = fila['fecha']
            afiliado.tipo_reajuste = 'IPC'
            afiliado.modalidad_reajuste = None
            afiliado.porc_reajuste = Decimal('5.2')
            afiliado.puntos_ipc = Decimal('0')
        afiliado.activo = fila['activo']
        afiliado.um = usuario
        afiliado._history_user = usuario
        afiliado.save()

        concepto = fila['conceptos_candidatos'][0]
        detalle = AfiliadoConceptoCausacion.objects.filter(afiliado=afiliado, concepto_id=concepto['id']).first()
        if not detalle:
            detalle = AfiliadoConceptoCausacion(afiliado=afiliado, concepto_id=concepto['id'], uc=usuario)
        detalle.valor = Decimal(fila['subtotal'])
        detalle.detalle = concepto['nombre']
        detalle.facturar = True
        detalle.iva = Decimal(fila['iva']) > 0
        detalle.um = usuario
        detalle._history_user = usuario
        detalle.save()

        resultado['creados' if es_nuevo else 'actualizados'] += 1
        resultado['filas'].append({'fila': fila['fila'], 'afiliado_id': afiliado.pk,
                                    'accion': 'creado' if es_nuevo else 'actualizado'})
    return resultado
