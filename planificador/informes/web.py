# -*- coding: utf-8 -*-
"""La web del planning: una sola página HTML con los datos, el estilo (base + tema) y el código incrustados.

Funciona igual abierta como archivo (sin conexión) que servida por el servidor local. Servida, la página
«Órdenes nuevas» habla con la API; como archivo, esa página explica cómo arrancar el servidor.
"""
from __future__ import annotations

import io
import json
import pathlib

from ..datos.tablas import escribe_csv, escribe_texto
from .entregables import Entregables

# letras que carga cada tema (el neutro usa las del sistema y no necesita conexión)
LETRAS_TEMA = {
    "sibol": '<link rel="preconnect" href="https://fonts.googleapis.com">'
             '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
             '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600;700;800'
             '&family=JetBrains+Mono:wght@400;500;600&display=swap">',
}


def _lee(ruta: pathlib.Path) -> str:
    return ruta.read_text(encoding="utf-8") if ruta.exists() else ""


def pagina(ent: Entregables, carpeta_web: pathlib.Path) -> str:
    D = ent.datos
    tema = D.get("tema") or "neutro"
    css = _lee(carpeta_web / "app.css") + "\n" + _lee(carpeta_web / "temas" / f"{tema}.css")
    js = _lee(carpeta_web / "app.js")
    datos_js = json.dumps(D, ensure_ascii=False).replace("<", "\\u003c")     # sin «<» literal dentro de <script>
    dias = D["escenarios"]["prudente"]["dias"]
    titulo = f"Planning del taller · {dias[0]['f'][:5]} → {dias[-1]['f']}" if dias else "Planning del taller"
    nombre = (D.get("taller") or "Planning del taller").replace("<", "&lt;")
    return f"""<!doctype html>
<html lang="es" data-tema="{tema}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>{titulo}</title>
{LETRAS_TEMA.get(tema, "")}
<style>
{css}
</style>
</head>
<body>
<a class="saltar" href="#pagina">Ir al contenido</a>
<header class="cabecera" id="cabecera"><a class="logo" href="#/planning" aria-label="Ir al planning"><span class="logo-marca" aria-hidden="true"></span><span class="logo-texto">{nombre}</span></a><div class="cab-dyn" id="cab-dyn"></div></header>
<nav class="nav" id="nav" aria-label="Páginas"></nav>
<main id="pagina" tabindex="-1"></main>
<aside class="cajon" id="cajon" aria-hidden="true" aria-labelledby="cajon-titulo" tabindex="-1"></aside>
<div class="tip" id="tip" role="tooltip"></div>
<script>
const DATOS = {datos_js};
{js}
</script>
</body>
</html>
"""


def escribe(ent: Entregables, carpeta_salida: pathlib.Path, carpeta_web: pathlib.Path) -> list:
    """Escribe planning.html y los CSV (con BOM y CRLF, para que Excel los abra bien). Devuelve las rutas."""
    rutas = []
    html = pagina(ent, carpeta_web)
    escribe_texto(carpeta_salida / "planning.html", html)
    rutas.append(carpeta_salida / "planning.html")
    for nombre, filas in ent.tablas.items():
        escribe_csv(carpeta_salida / nombre, filas[0], filas[1:], bom=True, crlf=True)
        rutas.append(carpeta_salida / nombre)
    return rutas
