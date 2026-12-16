# -*- coding: utf-8 -*-
"""Utilidades del banco de pruebas: un proyecto de usar y tirar en una carpeta temporal."""
import io
import json
import pathlib
import shutil
import tempfile
import unittest
import zipfile

from planificador.datos.ejemplo import escribe_ejemplo
from planificador.rutas import RAIZ_POR_DEFECTO

ORO = pathlib.Path(__file__).resolve().parent / "oro"


class ConProyecto(unittest.TestCase):
    """Cada prueba trabaja en una copia: config del proyecto, datos de ejemplo recién escritos y sin órdenes nuevas."""
    intentos = 3000

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="planificador-")
        self.raiz = pathlib.Path(self._tmp.name)
        (self.raiz / "config").mkdir()
        cfg = json.loads((RAIZ_POR_DEFECTO / "config" / "taller.json").read_text(encoding="utf-8"))
        cfg.update(intentos=self.intentos, tema="neutro")
        self.config_cruda = cfg
        self.escribe_config(cfg)
        escribe_ejemplo(self.raiz / "datos")

    def tearDown(self):
        self._tmp.cleanup()

    def escribe_config(self, cfg: dict):
        (self.raiz / "config" / "taller.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

    def cambia_csv(self, nombre: str, viejo: str, nuevo: str):
        ruta = self.raiz / "datos" / nombre
        texto = ruta.read_text(encoding="utf-8-sig")
        assert viejo in texto, f"{viejo!r} no está en {nombre}"
        ruta.write_text(texto.replace(viejo, nuevo, 1), encoding="utf-8")


def xlsx(filas: list) -> bytes:
    """Un .xlsx mínimo (texto en línea y números), como lo guardaría una hoja de cálculo."""
    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s
    celdas = []
    for r, fila in enumerate(filas, 1):
        cs = []
        for c, v in enumerate(fila):
            ref = f"{col(c)}{r}"
            if isinstance(v, (int, float)):
                cs.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cs.append(f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>')
        celdas.append(f'<row r="{r}">{"".join(cs)}</row>')
    hoja = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(celdas)}</sheetData></worksheet>')
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Hoja1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", hoja)
    return b.getvalue()


def quita_nueva(plan: dict) -> dict:
    p = json.loads(json.dumps(plan, ensure_ascii=False))
    for o in p["ordenes"]:
        o.pop("nueva", None)
    return p
