# -*- coding: utf-8 -*-
"""Lectura y escritura de tablas: CSV (con «;», «,» o tabulador) y Excel .xlsx, sin librerías externas.

- Las cabeceras se normalizan (minúsculas, sin tildes, espacios a «_») y admiten alias, para que una hoja hecha a
  mano con «Artículo» o «Fecha de entrega» se entienda igual que el CSV del ERP.
- Cada fila lleva su número (la 1 es la primera de datos) para poder decir dónde está cada problema.
- Las escrituras son atómicas: se escribe en un archivo temporal y se renombra, así un corte a mitad nunca deja
  un CSV a medias.
"""
from __future__ import annotations

import csv
import datetime
import io
import os
import pathlib
import re
import tempfile
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from typing import Iterable, Optional

from ..errores import ErrorDatos, Problema


def normaliza(texto: str) -> str:
    t = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")


class Fila(dict):
    """Una fila con su número y su origen, para localizar los problemas."""
    numero: int = 0
    origen: str = ""


# ---------------------------------------------------------------- lectura
def _filas_csv(texto: str) -> list:
    muestra = texto[:4096]
    try:
        dialecto = csv.Sniffer().sniff(muestra, delimiters=";,\t")
        sep = dialecto.delimiter
    except csv.Error:
        sep = ";"
    return list(csv.reader(io.StringIO(texto), delimiter=sep))


_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _filas_xlsx(contenido: bytes) -> list:
    """Primera hoja de un .xlsx como lista de filas de texto. Las fechas de Excel llegan como número de serie."""
    try:
        z = zipfile.ZipFile(io.BytesIO(contenido))
    except zipfile.BadZipFile:
        raise ErrorDatos([Problema("no es un archivo Excel .xlsx válido", "hoja")])
    comunes = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            comunes.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    hojas = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    if not hojas:
        raise ErrorDatos([Problema("el Excel no tiene hojas", "hoja")])
    raiz = ET.fromstring(z.read(hojas[0]))
    filas = []
    for row in raiz.iter(f"{{{_NS['m']}}}row"):
        r = row.get("r")
        if r and r.isdigit():                      # filas vacías que Excel no guarda: se rellenan para numerar bien
            filas.extend([] for _ in range(int(r) - 1 - len(filas)))
        valores = {}
        for c in row.findall("m:c", _NS):
            tipo, v = c.get("t"), c.find("m:v", _NS)
            if tipo == "s" and v is not None:
                val = comunes[int(v.text)]
            elif tipo == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(f"{{{_NS['m']}}}t"))
            else:
                val = v.text if v is not None else ""
            valores[_col(c.get("r"))] = val
        filas.append([valores.get(i, "") for i in range(max(valores) + 1)] if valores else [])
    return filas


def filas_de_bytes(contenido: bytes, nombre: str) -> list:
    if nombre.lower().endswith((".xlsx", ".xlsm")):
        return _filas_xlsx(contenido)
    if nombre.lower().endswith(".xls"):
        raise ErrorDatos([Problema("el formato .xls antiguo no se lee: guárdalo como .xlsx o .csv", nombre)])
    for cod in ("utf-8-sig", "cp1252"):
        try:
            return _filas_csv(contenido.decode(cod))
        except UnicodeDecodeError:
            continue
    raise ErrorDatos([Problema("no se puede leer el texto del archivo", nombre)])


def como_dicts(filas: list, origen: str, columnas: dict, obligatorias: Iterable[str]) -> list:
    """Convierte filas en Fila con claves canónicas.
       columnas: nombre canónico -> alias aceptados (normalizados). Las columnas desconocidas se ignoran."""
    # número de fila tal como se ve en la hoja de cálculo (la cabecera suele ser la 1); las vacías no cuentan como datos
    filas = [(n, f) for n, f in enumerate(filas, start=1) if any(str(x).strip() for x in f)]
    if not filas:
        raise ErrorDatos([Problema("el archivo está vacío", origen)])
    n_cab, cabecera = filas[0]
    cab = [normaliza(x) for x in cabecera]
    indice = {}
    for canon, alias in columnas.items():
        for i, c in enumerate(cab):
            if c == canon or c in alias:
                indice[canon] = i
                break
    faltan = [c for c in obligatorias if c not in indice]
    if faltan:
        raise ErrorDatos([Problema(f"faltan las columnas: {', '.join(faltan)} (cabecera leída: {', '.join(cabecera)})",
                                   origen, fila=n_cab)])
    out = []
    for n, f in filas[1:]:
        d = Fila({k: (str(f[i]).strip() if i < len(f) else "") for k, i in indice.items()})
        d.numero, d.origen = n, origen
        out.append(d)
    return out


def lee_tabla(ruta: pathlib.Path, columnas: dict, obligatorias: Iterable[str] = None, opcional: bool = False) -> list:
    if not ruta.exists():
        if opcional:
            return []
        raise ErrorDatos([Problema("no existe el archivo", ruta.name)])
    return como_dicts(filas_de_bytes(ruta.read_bytes(), ruta.name), ruta.name, columnas,
                      columnas.keys() if obligatorias is None else obligatorias)


# ---------------------------------------------------------------- valores
class Celdas:
    """Convierte los textos de una fila en valores, acumulando problemas con su sitio."""

    def __init__(self):
        self.problemas: list = []

    def mal(self, fila: Fila, campo: str, mensaje: str):
        self.problemas.append(Problema(mensaje, fila.origen, fila.numero, campo))

    def texto(self, fila: Fila, campo: str, obligatorio=True, maximo=120) -> str:
        v = fila.get(campo, "").strip()
        if obligatorio and not v:
            self.mal(fila, campo, "está vacío")
        elif len(v) > maximo:
            self.mal(fila, campo, f"tiene más de {maximo} caracteres")
        return v

    def numero(self, fila: Fila, campo: str, minimo=None, mayor_que=None, entero=False, defecto=None) -> float:
        bruto = fila.get(campo, "").strip()
        if not bruto:
            if defecto is not None:
                return defecto
            self.mal(fila, campo, "está vacío")
            return 0.0
        v = a_numero(bruto)
        if v is None:
            self.mal(fila, campo, f"«{bruto}» no es un número")
            return 0.0
        if entero and v != int(v):
            self.mal(fila, campo, f"«{bruto}» tiene que ser un número entero")
        if minimo is not None and v < minimo:
            self.mal(fila, campo, f"no puede ser menor que {minimo:g}")
        if mayor_que is not None and v <= mayor_que:
            self.mal(fila, campo, f"tiene que ser mayor que {mayor_que:g}")
        return v

    def fecha(self, fila: Fila, campo: str, obligatorio=True) -> Optional[datetime.date]:
        bruto = fila.get(campo, "").strip()
        if not bruto:
            if obligatorio:
                self.mal(fila, campo, "está vacío")
            return None
        f = a_fecha(bruto)
        if f is None:
            self.mal(fila, campo, f"«{bruto}» no es una fecha (dd/mm/aaaa o aaaa-mm-dd)")
        return f


def a_numero(texto) -> Optional[float]:
    t = str(texto).strip().replace(" ", "")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")      # 1.234,5
    else:
        t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v == v and v not in (float("inf"), float("-inf")) else None


def a_fecha(texto) -> Optional[datetime.date]:
    t = str(texto).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    v = a_numero(t)                                      # número de serie de Excel
    if v is not None and 30000 < v < 80000:
        return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(v))
    return None


# ---------------------------------------------------------------- escritura
def escribe_csv(ruta: pathlib.Path, cabecera: list, filas: Iterable[list], bom: bool = False, crlf: bool = False):
    """Escribe un CSV con «;» de forma atómica."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.name}.", suffix=".tmp")
    try:
        with io.open(fd, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";", lineterminator="\r\n" if crlf else "\n")
            w.writerow(cabecera)
            w.writerows(filas)
        os.replace(tmp, ruta)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def escribe_texto(ruta: pathlib.Path, texto: str):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.name}.", suffix=".tmp")
    try:
        with io.open(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        os.replace(tmp, ruta)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
