
CRUD = [
    {"codigo": "ver", "nombre": "Ver"},
    {"codigo": "crear", "nombre": "Crear"},
    {"codigo": "editar", "nombre": "Editar"},
    {"codigo": "eliminar", "nombre": "Eliminar"},
]

GRUPO = "Gestion de Archivo"

MENUS = [
    {
        "codigo": "directorio_personas",
        "titulo": "Gestion de Archivo",
        "grupo": "Gestion de Archivo",
        "icono": "gestionarchivos.png",
        "permiso": "view_menu_directorio_personas",
        "ruta": "PersonaListar",
        "orden": "2",

        "children": [

            {
                "codigo": "directoriopersonas",
                "titulo": "Directorio de Personas",
                "permiso": "view_menu_directorio_personas",
                "ruta": "PersonaListar",
                "orden": "1"

            },


        ]
    },
    

]
