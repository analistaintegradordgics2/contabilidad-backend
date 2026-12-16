from io import BytesIO

import numpy as np
from PIL import Image
from scipy import ndimage


def quitar_fondo_solido(img, tol_bajo=12, tol_alto=50, max_hueco=0.002):
    """
    Quita un fondo de color uniforme. Devuelve None si el fondo no es uniforme.
    - max_hueco: los huecos internos del color del fondo (centro de letras como
      o, a, e) se quitan si su area es menor a esta fraccion de la imagen.
      0     -> solo quita el fondo conectado al borde (no toca ningun hueco)
      0.002 -> quita huecos pequeños, conserva zonas grandes (ej. triangulo de la A)
      None  -> quita todos los huecos
    """
    rgb = np.asarray(img.convert("RGB")).astype(np.float32)

    borde = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(borde, axis=0)

    if (np.abs(borde - bg).max(axis=1) <= 20).mean() < 0.95:
        return None

    dist = np.abs(rgb - bg).max(axis=2)
    candidato = dist <= tol_alto

    if max_hueco is None:
        region_bg = candidato
    else:
        etiquetas, n = ndimage.label(candidato)
        areas = np.bincount(etiquetas.ravel(), minlength=n + 1)
        ids_borde = np.unique(np.concatenate([
            etiquetas[0], etiquetas[-1], etiquetas[:, 0], etiquetas[:, -1]
        ]))

        quitar = areas <= max_hueco * etiquetas.size  # huecos pequeños
        quitar[ids_borde] = True                      # fondo conectado al borde
        quitar[0] = False                             # 0 = no es candidato
        region_bg = quitar[etiquetas]

    alpha = np.ones(dist.shape, dtype=np.float32)
    rampa = np.clip((dist - tol_bajo) / (tol_alto - tol_bajo), 0, 1)
    alpha[region_bg] = rampa[region_bg]

    a = alpha[..., None]
    limpio = np.where(a > 0, (rgb - bg * (1 - a)) / np.maximum(a, 1e-3), rgb)
    limpio = np.clip(limpio, 0, 255)

    salida = np.dstack([limpio, alpha * 255]).astype(np.uint8)
    return Image.fromarray(salida, "RGBA")


class FondoLogoNoRemovido(ValueError):
    pass


def procesar_logo(archivo, recortar=True):
    archivo.seek(0)
    with Image.open(archivo) as img:
        return _quitar_fondo_logo(img, recortar)


def _quitar_fondo_logo(img, recortar):

    # 1) Si ya trae transparencia real, no tocar nada
    if img.mode in ("RGBA", "LA") or "transparency" in img.info:
        rgba = img.convert("RGBA")
        if rgba.getchannel("A").getextrema()[0] < 250:
            resultado = rgba
            return _a_png(resultado, recortar)

    # 2) Fondo de color uniforme: metodo clasico (lo normal en logos)
    resultado = quitar_fondo_solido(img, tol_bajo=15, tol_alto=150, max_hueco=None)
    if resultado is None:
        resultado = _quitar_fondo_sin_borde(img, recortar)
        if resultado is None:
            raise FondoLogoNoRemovido

    resultado = quitar_lineas_finas(resultado)
    alpha_min, alpha_max = resultado.getchannel("A").getextrema()
    if alpha_min == 255 or alpha_max == 0:
        raise FondoLogoNoRemovido
    return _a_png(resultado, recortar)


def _quitar_fondo_sin_borde(img, recortar):
    ancho, alto = img.size
    # Una fila o columna exterior puede ocultar un fondo uniforme.
    cajas = [
        (0, 1, ancho, alto),
        (0, 0, ancho, alto - 1),
        (1, 0, ancho, alto),
        (0, 0, ancho - 1, alto),
    ]
    for izquierda, arriba, derecha, abajo in cajas:
        if izquierda >= derecha or arriba >= abajo:
            continue
        interior = img.crop((izquierda, arriba, derecha, abajo))
        resultado = quitar_fondo_solido(interior, tol_bajo=15, tol_alto=100, max_hueco=None)
        if resultado is not None:
            if recortar:
                return resultado
            lienzo = Image.new("RGBA", img.size)
            lienzo.paste(resultado, (izquierda, arriba))
            return lienzo
    return None


def _a_png(img, recortar):
    if recortar:
        bbox = img.getchannel("A").getbbox()
        if bbox:
            img = img.crop(bbox)
    buffer = BytesIO()
    img.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def quitar_lineas_finas(img, grosor_max=2):
    """Elimina lineas muy finas y largas (bordes/artefactos de la imagen)."""
    arr = np.array(img.convert("RGBA"))
    etiquetas, _ = ndimage.label(arr[..., 3] > 0)
    h, w = etiquetas.shape
    for i, sl in enumerate(ndimage.find_objects(etiquetas), start=1):
        alto = sl[0].stop - sl[0].start
        ancho = sl[1].stop - sl[1].start
        if min(alto, ancho) <= grosor_max and max(alto, ancho) >= 0.5 * min(h, w):
            arr[..., 3][etiquetas == i] = 0
    return Image.fromarray(arr, "RGBA")
