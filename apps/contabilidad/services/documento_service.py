from django.db import transaction
import json
import logging
from apps.common_db.db import execute_procedure

logger = logging.getLogger(__name__)
from decimal import Decimal
from django.db.models import Sum, Count
import datetime
from apps.contabilidad.models.documento import Documentos, Mov, PagoDocumento, FactElectronicaDocumento, DocumentosBita, Estado
from apps.contabilidad.models.pago import FormaPago
from apps.contabilidad.models.tipodocumento import TiposDocumentos
from apps.utils.querySQL import querySQL
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion
import pdb
from apps.utils.render import Render
from apps.parametros.services.empresa_service import EmpresaService
from apps.contabilidad.models.cuenta import Mayor
from apps.contabilidad.models.concepto import Concepto
from apps.contabilidad.models.parametros import CentroCostos
from apps.personas.models.persona import Persona
from apps.contabilidad.services.documento_cierre_service import DocumentoCierreService
from typing import Dict, Any

class DocumentoService:

    @staticmethod
    def _serializar_pagos(pagos, total_documento, formas_pago_ids, es_egreso=False):
        """Convierte los formatos vigentes de la interfaz al contrato del SP.

        La interfaz de ingresos permite pagos mixtos y la de egresos conserva un
        formulario legado con un único valor en ``efectivo`` para cheque o
        transferencia. Este adaptador mantiene ambos contratos mientras se
        migra la interfaz a una lista única de pagos.
        """
        if not isinstance(pagos, dict) or not pagos:
            return []

        def valor(item):
            if not isinstance(item, dict):
                return 0
            return float(item.get('valor', 0) or 0)

        def con_id(pago, item):
            if isinstance(item, dict) and item.get('id'):
                pago['id'] = item['id']
            return pago

        pagos_list = []
        tipo_pago = pagos.get('tipo_pago')
        efectivo = pagos.get('efectivo', {})
        valor_efectivo = valor(efectivo)

        transferencia = pagos.get('transferencia', {})
        transferencia = transferencia if isinstance(transferencia, dict) else {}
        valor_transferencia = valor(transferencia)
        # Compatibilidad con EgresosForm: el valor se captura en efectivo.
        if es_egreso and not valor_transferencia and tipo_pago in (3, 5):
            valor_transferencia = valor_efectivo
        if valor_transferencia > 0:
            pagos_list.append(con_id({
                'tipo': 'transferencia',
                'forma_pago_id': formas_pago_ids.get('TRANSFERENCIA'),
                'cuenta_origen_id': transferencia.get('cuenta_origen'),
                'banco_destino_id': transferencia.get('banco') or transferencia.get('banco_destino'),
                'cuenta_destino': transferencia.get('cuenta_destino', ''),
                'referencia': transferencia.get('referencia') or transferencia.get('numero_cheque') or '',
                'valor': valor_transferencia,
            }, transferencia))

        cheques = pagos.get('cheques', [])
        cheque_individual = pagos.get('cheque', {})
        # Egresos edita un cheque único; ingresos conserva la lista de cheques.
        usar_cheque_individual = (
            es_egreso
            and tipo_pago in (2, 4)
            and isinstance(cheque_individual, dict)
            and bool(cheque_individual)
        )
        if isinstance(cheques, list) and cheques and not usar_cheque_individual:
            for cheque in cheques:
                valor_cheque = valor(cheque)
                if valor_cheque > 0:
                    pagos_list.append(con_id({
                        'tipo': 'cheque',
                        'forma_pago_id': formas_pago_ids.get('CHEQUE'),
                        'medio_pago_id': cheque.get('medio_pago'),
                        'banco_id': cheque.get('banco'),
                        'numero': cheque.get('numero', ''),
                        'fecha': cheque.get('fecha'),
                        'valor': valor_cheque,
                    }, cheque))
        else:
            cheque = cheque_individual
            cheque = cheque if isinstance(cheque, dict) else {}
            valor_cheque = valor(cheque)
            # Compatibilidad con EgresosForm: el valor se captura en efectivo.
            if es_egreso and not valor_cheque and tipo_pago in (2, 4):
                valor_cheque = valor_efectivo
            if valor_cheque > 0:
                pagos_list.append(con_id({
                    'tipo': 'cheque',
                    'forma_pago_id': formas_pago_ids.get('CHEQUE'),
                    'medio_pago_id': cheque.get('medio_pago'),
                    'banco_id': cheque.get('banco'),
                    'numero': cheque.get('numero', ''),
                    'fecha': cheque.get('fecha'),
                    'valor': valor_cheque,
                }, cheque))

        consignacion = pagos.get('consig', {})
        consignacion = consignacion if isinstance(consignacion, dict) else {}
        valor_consignacion = valor(consignacion)
        if valor_consignacion > 0:
            pagos_list.append(con_id({
                'tipo': 'consignacion',
                'forma_pago_id': formas_pago_ids.get('CONSIGNACION'),
                'medio_pago_id': consignacion.get('medio_pago'),
                'banco_id': consignacion.get('banco'),
                'cuenta_bancaria_id': consignacion.get('cuenta_bancaria'),
                'numero': consignacion.get('numero', ''),
                'fecha': consignacion.get('fecha'),
                'valor': valor_consignacion,
            }, consignacion))

        tarjeta = pagos.get('tarjeta', {})
        tarjeta = tarjeta if isinstance(tarjeta, dict) else {}
        valor_tarjeta = valor(tarjeta)
        if valor_tarjeta > 0:
            pagos_list.append(con_id({
                'tipo': 'tarjeta',
                'forma_pago_id': formas_pago_ids.get('TARJETA'),
                'medio_pago_id': tarjeta.get('medio_pago'),
                'banco_id': tarjeta.get('banco'),
                'cuenta_bancaria_id': tarjeta.get('cuenta_bancaria'),
                'numero_tarjeta': tarjeta.get('numero_tarjeta', ''),
                'valor': valor_tarjeta,
            }, tarjeta))

        # En ingresos se permiten pagos mixtos: efectivo se conserva junto a
        # tarjeta, consignación y cheques. Egresos mantiene una sola forma.
        permitir_efectivo = not es_egreso or tipo_pago not in (2, 3, 4, 5)
        if permitir_efectivo:
            if not valor_efectivo and not pagos_list:
                valor_efectivo = float(total_documento or 0)
            if valor_efectivo > 0:
                pagos_list.append(con_id({
                    'tipo': 'efectivo',
                    'forma_pago_id': formas_pago_ids.get('EFECTIVO'),
                    'medio_pago_id': efectivo.get('medio_pago') if isinstance(efectivo, dict) else None,
                    'valor': valor_efectivo,
                }, efectivo))

        return pagos_list

    @staticmethod
    @transaction.atomic
    def crear(data, user_id):

        encabezado   = data
        movimientos  = data.get('movimientos', [])
        pagos        = data.get('pagos', [])

        encabezado['usuario'] = user_id

        resultado = DocumentoService.crear_documento(
            encabezado,
            movimientos,
            pagos
        )

        return resultado

    @staticmethod
    def crear_documento(encabezado, movimientos, pagos):

        sql = ""
        params = None

        fuente = TiposDocumentos.objects.filter(
            pk=encabezado['tipo_documento']
        ).values_list('fuentes_id', flat=True).first()

        try:
            enca = encabezado

            # Contabilización
            cont = movimientos
            # CAMPOS_CLAVE = ("mayor_id", "persona_id", "concepto_id")
            # if len(cont) == 1 and all(cont[0].get(c) is None for c in CAMPOS_CLAVE):
            #     cont = []
            mov_json = json.dumps([
                {
                    'mov_id':        m.get('id', 0) or 0,
                    'mayor_id':      m.get('mayor'),
                    'persona_id':    m.get('persona'),
                    'concepto_id':   m.get('concepto'),
                    'detalle':       m.get('detalle', ''),
                    'valor_db':      float(m.get('valor_db', 0)),
                    'valor_cr':      float(m.get('valor_cr', 0)),
                    'cc_id':         m.get('centro_costos'),
                    'base':          float(m.get('base', 0)),
                    'docref':        m.get('docref', ''),
                }
                for m in movimientos
            ])
            contabilizacion = mov_json

            if fuente != 4:
                
                # ─── Lookup ids de formas de pago por código semántico ───
                fp_ids = {fp.codigo: fp.id for fp in FormaPago.objects.all()}

                total_doc = encabezado.get('total', 0) or encabezado.get('gtotal', 0)
                pagos_list = DocumentoService._serializar_pagos(
                    pagos,
                    total_doc,
                    fp_ids,
                    es_egreso=fuente == 2,
                )

                pagos_json = json.dumps(pagos_list)

                
                sql = "select * from addingresos (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                params = (
                    encabezado.get('id') or 0,
                    encabezado.get('tipo_documento'),
                    encabezado.get('fecha'),
                    encabezado.get('concepto'),
                    encabezado.get('detalle', ''),
                    encabezado.get('referencia', ''),
                    encabezado.get('personas'),
                    float(encabezado.get('total', 0)),
                    encabezado.get('usuario'),
                    contabilizacion,
                    pagos_json,
                )

            else:
                factura_grid = json.dumps([
                    {
                        'concepto': item.get('concepto'),
                        'cantidad': str(item.get('cantidad', 1)),
                        'detalle':  item.get('detalle', ''),
                        'piva':     float(item.get('iva', 0)),
                        'valor':    float(item.get('valor', 0)),
                        'orden':    i + 1,
                        'prtefuente': 0,
                        'prteica':    0,
                        'prteiva':    0,
                    }
                    for i, item in enumerate(encabezado.get('items', []))
                ])

                sql = """
                    SELECT out_id, out_documento
                    FROM addfacturas(
                        %s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s,
                        %s,%s
                    )
                """

                total_retenciones = (
                    float(encabezado.get('rtefte', 0)) +
                    float(encabezado.get('rteiva', 0)) +
                    float(encabezado.get('rteica', 0))
                )

                params = (
                    encabezado.get('id') or 0,
                    encabezado.get('tipo_documento'),
                    encabezado.get('fecha'),
                    encabezado.get('fecha_vencimiento'),
                    encabezado.get('personas'),
                    encabezado.get('referencia', ''),
                    float(encabezado.get('subtotal',   0)),
                    float(encabezado.get('pdescuento', 0)),
                    float(encabezado.get('descuento',  0)),
                    float(encabezado.get('subtotal',   0)),  # in_total (sin iva)
                    float(encabezado.get('iva',        0)),
                    float(encabezado.get('subtotal',     0)),
                    float(encabezado.get('prtefte', 0)),
                    float(encabezado.get('prteiva', 0)),
                    float(encabezado.get('prteica', 0)),
                    float(encabezado.get('rtefte',  0)),
                    float(encabezado.get('rteiva',  0)),
                    float(encabezado.get('rteica',  0)),
                    total_retenciones,
                    encabezado.get('detalle', ''),
                    encabezado.get('usuario', 1),
                    encabezado.get('fpago',1),
                    encabezado.get('medio_pago',1),
                    mov_json,
                    factura_grid,
                    bool(encabezado.get('nota_parcial', False)),
                )
            resultado = execute_procedure(sql, params)
            if fuente == 4 and resultado and resultado[0][0]:
                doc_id = resultado[0][0]
                pagos_data = encabezado.get('pagos', [])
                if isinstance(pagos_data, list):
                    for p in pagos_data:
                        if isinstance(p, dict):
                            pago_existente = PagoDocumento.objects.filter(documento_id=doc_id).first()
                            pago = pago_existente or PagoDocumento(documento_id=doc_id)
                            pago.forma_pago_id = encabezado.get('fpago', 3)
                            pago.forma_pago_electro_id = p.get('forma_pago_electro', None)
                            pago.medio_pago_id = p.get('medio_pago', None)
                            pago.save()

        except Exception as e:
            logger.error(f"Error en crear_documento: {str(e)}", exc_info=True)
            return {"status": 404, "data": None, "error": str(e)}

        # doc = Documentos.objects.get(pk=resultado[0][0])
        # DocumentoService._post_procesar_documento(doc, resultado[0][0], enca, data)
        # pdb.set_trace()

        return {"status": 200, "data": resultado}


    def _post_procesar_documento(self, doc, doc_id, enca, data):
        for campo in ('nota_parcial', 'nofactura_proveedor'):
            valor = enca.get(campo)
            if valor is not None:
                setattr(doc, campo, valor)
                doc.save()

        if enca.get('automatico') is True:
            doc.automatico = True
            doc.save()

        if data.get('copiado') is True:
            DocumentosBita.objects.create(
                documentos_id=doc_id,
                estado_id=2,
                evento="DOCUMENTO COPIADO",
                usuario_id=enca['usuario'],
                fecha=datetime.datetime.now(),
            )

    @staticmethod
    def validar_resolucion(afiliados_id:list):
        # Extraer solo los tipos de factura de los conceptos causacion de los afiliados enviados
        afiliados_conceptos = AfiliadoConceptoCausacion.objects.filter(afiliado_id__in=set(afiliados_id)).values('concepto__tipo_factura').annotate(count=Count('concepto__tipo_factura')).values('concepto__tipo_factura', 'count')

        result = []

        for conc in afiliados_conceptos:
            tipo_fact_id = conc['concepto__tipo_factura']
            count = conc['count']
            validate = querySQL.validar_rango_resolucion(tipo_fact_id, count)

            result.append(validate)

        return result
    
    @staticmethod
    def exportar_excel(data, user):
        data["tipoconsulta"] = 1
        # pdb.set_trace()
        result = querySQL.consulta_de_documentos(data)

        data = []
        for item in result :
            model = {}
            for key, value in item.items() :
                if key != "mov" and key != "enca" :
                    model[key] = value

            data.append(model)

        data.append({
            'tipo': "Total de registros: {}".format(len(data))
        })
        # pdb.set_trace()
        data.append({
            'tipo': "Exportado por: {} {}".format(user.first_name, user.last_name)
        })

        return Render.export_excel(data, 'Documentos contables')
        
        return excel_file
    
    @staticmethod
    def imprimir_documento(filtros:dict):
        result = querySQL.consulta_de_documentos(filtros)
        empresa = EmpresaService.obtener_datos_empresa()

        nombre = "documento"
        params = {
            'data': result,
            'empresa': empresa,
        }
        options = {
            'page-size': 'A4',
            'encoding': 'UTF-8',
            'print-media-type': '',
            'margin-top': '10mm',  
            'margin-bottom': '10mm' 
        }
        return Render.render_pdfkit('pdf/contabilidad/documento.html', params, nombre, options)
    
    @staticmethod
    def exportar_movimiento(request_data):
        data = []
        for item in request_data :
            codigo = ""
            nit = ""
            concepto = ""
            centro_costo = ""

            if item["mayor"] != None :
                cta = Mayor.objects.get(pk=item["mayor"])
                codigo = "{} - {}".format(cta.codigo, cta.nombre)
            
            if item["persona"] != None :
                pers = Persona.objects.get(pk=item["persona"])
                nit = "{} - {}".format(pers.documento, pers.n_completo)
            
            if item["concepto"] != None :
                conc = Concepto.objects.get(pk=item["concepto"])
                concepto = "{} - {}".format(conc.codigo, conc.nombre)
            
            if item["centro_costos"] != None :
                cc = CentroCostos.objects.get(pk=item["centro_costos"])
                centro_costo = "{} - {}".format(cc.codigo, cc.nombre)

            data.append({
                "codigo": codigo,
                "nit": nit,
                "concepto": concepto,
                "detalle": item["detalle"] if item["detalle"] != None else "",
                "debito": item["valor_db"],
                "credito": item["valor_cr"],
                "docref": item["docref"],
                "base": item["base"],
                "centro_costo": centro_costo,
            })
        
        return Render.export_excel(data, "exportar_movimiento", False, True)

    @staticmethod
    def crear_y_cerrar_documento(payload: Dict[str, Any], user_id: int) -> Any:
        """
        Crear y cerrar documento contable.
        
        Args:
            payload: Diccionario de payload de documento.
            user_id: ID de usuario.
            
        Returns:
            Documento creado.
        """
        result = DocumentoService.crear(payload, user_id)

        if result['status'] != 200:
            raise Exception(f"Error creando documento")

        try:
            DocumentoCierreService.cerrar(result['data'][0][1], user_id)
        except Exception as e:
            raise Exception(f"Error cerrando documento: {result['data'][0][2]} - {str(e)}")
    
        return result
