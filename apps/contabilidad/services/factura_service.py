from apps.common_db.db import execute_procedure
from apps.contabilidad.models.documento import Documentos
from apps.parametros.models.parametrizacion import Anio, Mes

from django.db.models import F
from apps.utils.render import Render

class FacturaService:

    @staticmethod
    def exportar_facturas(data):
        tipo = data.get('tiposfacturas')
        if tipo:
            # El reporte histórico incluye también las pendientes de transmisión.
            facturas = Documentos.objects.filter(
                tipo_documento_id=tipo,
                facturacion_electronica__estado_id__in=[1, 3, 6],
            ).order_by('fecha', 'numero').values(
                'numero', 'fecha', 'detalle', 'subtotal', 'iva', 'gtotal',
                nombre_persona=F('personas__n_completo'),
                email=F('personas__email'),
                estado_fact=F('facturacion_electronica__estado__nombre'),
                documento_generado=F('facturacion_electronica__numero_generado'),
                observacion_electronica=F('facturacion_electronica__observacion'),
                reteiva=F('rteiva'), reteica=F('rteica'), retefuente=F('rtefte'),
            )
            nombre = 'facturas_inconsistentes_rechazadas'
        else:
            facturas = data.get('facturas', [])
            nombre = 'facturacion_electronica'

        filas = [{
            'Documento': f.get('numero'),
            'Fecha': f.get('fechaf') or f.get('fecha'),
            'Nombre': f.get('nombre_persona') if tipo else f.get('nombre'),
            'Detalle': f.get('detalle'),
            'Subtotal': f.get('subtotal'),
            'IVA': f.get('iva'),
            'Total': f.get('gtotal'),
            'Estado': f.get('estado_fact'),
            'Email': f.get('email'),
            'Dian': f.get('documento_generado'),
            'Observacion': f.get('observacion_electronica'),
            'Reteiva': f.get('reteiva'),
            'Reteica': f.get('reteica'),
            'Retefuente': f.get('retefuente'),
        } for f in facturas]
        return Render.export_excel(filas, nombre) if filas else None

    @staticmethod
    def consulta_fact_electronica(data):
        """
        Consulta facturas electrónicas según filtros.
        
        Args:
            data: Diccionario con los parámetros de filtrado:
                - tiposfacturas: ID del tipo de documento
                - estadosfact: ID del estado de factura
                - persona_id: ID de la persona (opcional)
                - cont_anio: ID del año
                - cont_mes: ID del mes
        
        Returns:
            dict: Datos con facturas y documentos filtrados
        """
        tipo_documento = data['tiposfacturas']
        estadofact = data.get('estadosfact')
        persona_id = data.get('persona_id', 0)

        anio = Anio.objects.only('nombre').get(id=data['cont_anio'])
        mes = Mes.objects.only('numero').get(id=data['cont_mes'])

        sql = "SELECT * FROM getfacturacion_electro(%s, %s, %s, %s, %s);"
        params = [
            anio.nombre,
            mes.numero,
            tipo_documento,
            estadofact or 0,
            persona_id or 0
        ]

        try:
            resultado = execute_procedure(sql=sql, params=params)
            facturas = resultado[0][0] if resultado and resultado[0] else None
        except Exception as e:
            raise Exception(str(e))

        docs = Documentos.objects.filter(
            tipo_documento_id=tipo_documento
        ).values('id', 'estado', 'facturacion_electronica__estado_id', 'fecha')

        return {
            'facturas': facturas or [],
            'abiertos': [d for d in docs if d['estado'] == 4 and d['facturacion_electronica__estado_id'] != 4],
            'rechazadas': [d for d in docs if d['facturacion_electronica__estado_id'] == 3],
            'inconsistentes': [d for d in docs if d['facturacion_electronica__estado_id'] == 6],
            'sin_transmitir': [d for d in docs if d['facturacion_electronica__estado_id'] == 1],
            'errores_validar': [d for d in docs if d['facturacion_electronica__estado_id'] == 5],
        }
