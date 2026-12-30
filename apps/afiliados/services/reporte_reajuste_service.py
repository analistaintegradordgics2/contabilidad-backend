from apps.parametros.services.empresa_service import EmpresaService
from apps.utils.render import Render


class ReporteReajusteService:
    @staticmethod
    def preparar(fecha_desde, fecha_hasta, afiliados, reajustados=False):
        estado = 'reajustados' if reajustados else 'pendientes'
        return {
            'titulo': 'Afiliados reajustados' if reajustados else 'Afiliados pendientes de reajuste',
            'periodo': 'Fecha de reajuste' if reajustados else 'Fecha de vencimiento',
            'fecha_desde': fecha_desde,
            'fecha_hasta': fecha_hasta,
            'nombre': f'afiliados_{estado}_{fecha_desde}_{fecha_hasta}',
            'reajustados': reajustados,
            'filas': afiliados,
        }

    @classmethod
    def imprimir(cls, totales, **datos):
        reporte = cls.preparar(**datos)
        params = {
            'empresa': EmpresaService.obtener_datos_empresa(),
            'model': reporte,
            'data': reporte['filas'],
            'totales': totales,
        }
        opciones = {
            'orientation': 'Landscape', 'page-size': 'A4', 'encoding': 'UTF-8',
            'disable-javascript': None, 'footer-right': '[page] / [topage]',
        }
        return Render.render_pdfkit('pdf/afiliados/reajustes.html', params, reporte['nombre'], opciones)

    @classmethod
    def exportar(cls, **datos):
        reporte = cls.preparar(**datos)
        model = []
        for fila in reporte['filas']:
            porcentaje = fila['porcentaje']
            registro = {
                'Documento': fila['documento'],
                'Afiliado': fila['afiliado'],
                'Fecha de vencimiento': fila['fecha_fin'],
                'Último reajuste': fila.get('ultimo_reajuste'),
                'Valor': fila['valor'],
                'Porcentaje': f'{porcentaje:.2f} %' if porcentaje is not None else 'Valor fijo',
                'Nuevo valor': fila['nuevo_valor'],
            }
            if reporte['reajustados']:
                registro['Fecha de reajuste'] = fila['fecha_reajuste']
            # Evitar que Excel interprete texto recibido como una fórmula.
            for campo in ('Documento', 'Afiliado'):
                if (registro[campo] or '').startswith(('=', '{=')):
                    registro[campo] = "'" + registro[campo]
            model.append(registro)

        nombre = f"{reporte['titulo']} del {reporte['fecha_desde']} al {reporte['fecha_hasta']}"
        return Render.export_excel(model, nombre)
