# apps/afiliados/services/facturacion_service.py

from apps.afiliados.models import Afiliado, AfiliadoConceptoCausacion
from apps.afiliados.models.causacion import FacturacionAfiliados
from apps.contabilidad.services.documento_cierre_service import DocumentoCierreService
from apps.common_db.db import execute_procedure
from apps.utils.render import Render


class AfiliadoFacturacionService:

    @staticmethod
    def validar_resoluciones(afiliados_ids):
        """
        Verifica que todos los tipos de factura involucrados
        tengan resolución activa y con numeración disponible.

        """
        tipos_factura_ids = list(
            AfiliadoConceptoCausacion.objects
            .filter(
                afiliado_id__in=afiliados_ids,
                concepto__activo=True,
            )
            .values_list('concepto__tipo_factura_id', flat=True)
            .distinct()
        )

        errores = []
        for tipo_id in tipos_factura_ids:
            ok, mensaje = DocumentoService.validar_resolucion(tipo_id)
            if not ok:
                errores.append({
                    'tipo_factura_id': tipo_id,
                    'msg':             mensaje,
                })

        return errores

    @staticmethod
    def facturar_afiliado(afiliado_id, mes, anio, usuario_id):
   
        sql    = "SELECT * FROM facturar_afiliados(%s, %s, %s, %s)"
        params = [afiliado_id, mes, anio, usuario_id]
        resultado = execute_procedure(sql=sql, params=params)

        # Cerrar la factura generada ───
   
        errores_cierre = []
        for fila in resultado:
            doc_id = fila[0]  # out_documento_id
            if doc_id:
                try:
                    DocumentoCierreService.cerrar(doc_id, usuario_id)
                except Exception as e:
                    errores_cierre.append({
                        'documento_id': doc_id,
                        'error': str(e)
                    })

        return {
            'facturas':        resultado,
            'errores_cierre':  errores_cierre,
        }

    @staticmethod
    def _obtener_ciudad_y_telefono(persona):
        if not persona:
            return '', ''
        telefono_obj = persona.telefonos_personas.exclude(eliminado=True).first()
        direccion_obj = persona.direcciones_personas.exclude(eliminado=True).first()
        telefono = telefono_obj.valor if telefono_obj else ''
        ciudad = direccion_obj.ciudad.nombre if direccion_obj and direccion_obj.ciudad else ''
        return ciudad, telefono

    @classmethod
    def exportar(cls, request_data=None):
        params = request_data or {}
        mes = params.get('mes')
        anio = params.get('año') or params.get('anio')
        sin_facturar = params.get('sin_facturar', False)
        if isinstance(sin_facturar, str):
            sin_facturar = sin_facturar.lower() == 'true'

        model = []

        if sin_facturar:
            queryset = (
                Afiliado.objects.filter(activo=True)
                .exclude(afiliado_facturacion__mes=mes, afiliado_facturacion__anio=anio)
                .select_related('persona', 'tipo_contrato')
                .prefetch_related(
                    'persona__telefonos_personas',
                    'persona__direcciones_personas__ciudad',
                    'afiliado_concepto_causacion__concepto',
                )
            )
            for afiliado in queryset:
                persona = afiliado.persona
                ciudad, telefono = cls._obtener_ciudad_y_telefono(persona)
                conceptos = afiliado.afiliado_concepto_causacion.filter(facturar=True)
                conceptos_list = []
                total = 0.0
                for conc in conceptos:
                    valor = float(conc.valor) if conc.valor is not None else 0.0
                    if conc.concepto and conc.concepto.es_retencion:
                        valor = -abs(valor)
                    total += valor
                    # conceptos_list.append({
                    #     'concepto': conc.concepto.nombre if conc.concepto else '',
                    #     'detalle': conc.detalle or '',
                    #     'valor': valor,
                    # })

                row = {
                    'documento': persona.documento if persona and persona.documento else '',
                    'afiliado': persona.n_completo if persona and persona.n_completo else '',
                    'tipo_contrato': afiliado.tipo_contrato.nombre if afiliado.tipo_contrato else '',
                    'ciudad': ciudad,
                    'telefono': telefono,
                    'total': total,
                }
                if conceptos_list:
                    row['conceptos'] = conceptos_list
                model.append(row)

            if not model:
                model.append({
                    'documento': '',
                    'afiliado': '',
                    'tipo_contrato': '',
                    'ciudad': '',
                    'telefono': '',
                    'total': 0.0,
                })
            nombre = f'Afiliados sin facturar {mes}-{anio}'
        else:
            queryset = (
                FacturacionAfiliados.objects.filter(
                    mes=mes, anio=anio, afiliado__activo=True
                )
                .select_related('documento', 'afiliado__persona', 'afiliado__tipo_contrato')
                .prefetch_related(
                    'afiliado__persona__telefonos_personas',
                    'afiliado__persona__direcciones_personas__ciudad',
                    'afiliado_facturacion__concepto_causacion_afiliado__concepto',
                )
            )
            for fact in queryset:
                afiliado = fact.afiliado
                persona = afiliado.persona if afiliado else None
                ciudad, telefono = cls._obtener_ciudad_y_telefono(persona)
                detalles = fact.afiliado_facturacion.all()
                conceptos_list = []
                total = 0.0
                for det in detalles:
                    conc_af = det.concepto_causacion_afiliado
                    valor = float(det.valor) if det.valor is not None else 0.0
                    total += valor
                    # conceptos_list.append({
                    #     'concepto': conc_af.concepto.nombre if conc_af and conc_af.concepto else '',
                    #     'detalle': conc_af.detalle if conc_af and conc_af.detalle else '',
                    #     'valor': valor,
                    # })

                row = {
                    'numero_factura': fact.documento.numero if fact.documento else '',
                    'documento': persona.documento if persona and persona.documento else '',
                    'afiliado': persona.n_completo if persona and persona.n_completo else '',
                    'tipo_contrato': afiliado.tipo_contrato.nombre if afiliado and afiliado.tipo_contrato else '',
                    'ciudad': ciudad,
                    'telefono': telefono,
                    'total': total,
                }
                if conceptos_list:
                    row['conceptos'] = conceptos_list
                model.append(row)

            if not model:
                model.append({
                    'numero_factura': '',
                    'documento': '',
                    'afiliado': '',
                    'tipo_contrato': '',
                    'ciudad': '',
                    'telefono': '',
                    'total': 0.0,
                })
            nombre = f'Facturas de afiliados {mes}-{anio}'

        return Render.export_excel(model, nombre)

