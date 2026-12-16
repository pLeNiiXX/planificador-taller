# -*- coding: utf-8 -*-
"""Lectura de tablas y validación de los datos del ERP y de la configuración."""
import datetime
import unittest

from planificador.config import carga_config, valida_config
from planificador.datos.repositorio import RepositorioCSV
from planificador.datos.tablas import a_fecha, a_numero, filas_de_bytes
from planificador.errores import ErrorConfig, ErrorDatos

from .base import ConProyecto, xlsx


class Celdas(unittest.TestCase):
    def test_numeros_con_formato_espanol(self):
        self.assertEqual(a_numero("1.234,5"), 1234.5)
        self.assertEqual(a_numero("12,5"), 12.5)
        self.assertEqual(a_numero("0.7"), 0.7)
        self.assertEqual(a_numero(" 200 "), 200)
        self.assertIsNone(a_numero("abc"))
        self.assertIsNone(a_numero(""))

    def test_fechas_en_varios_formatos(self):
        d = datetime.date(2026, 3, 20)
        for texto in ("20/03/2026", "20-03-2026", "2026-03-20", "20/3/26"):
            self.assertEqual(a_fecha(texto), d, texto)
        self.assertEqual(a_fecha("46101"), d)             # número de serie de Excel
        self.assertIsNone(a_fecha("31/02/2026"))
        self.assertIsNone(a_fecha("mañana"))

    def test_csv_con_punto_y_coma_coma_o_tabulador(self):
        for sep in (";", ",", "\t"):
            filas = filas_de_bytes(f"articulo{sep}cantidad\r\nMO-20{sep}200\r\n".encode(), "h.csv")
            self.assertEqual(filas, [["articulo", "cantidad"], ["MO-20", "200"]], repr(sep))

    def test_csv_en_cp1252(self):
        filas = filas_de_bytes("articulo;cliente\nMO-20;Peña\n".encode("cp1252"), "h.csv")
        self.assertEqual(filas[1], ["MO-20", "Peña"])

    def test_xlsx(self):
        filas = filas_de_bytes(xlsx([["articulo", "cantidad"], ["MO-20", 200], ["", ""], ["RI-01", 50]]), "h.xlsx")
        self.assertEqual(filas[0], ["articulo", "cantidad"])
        self.assertEqual(filas[1], ["MO-20", "200"])

    def test_archivos_que_no_se_leen(self):
        with self.assertRaises(ErrorDatos):
            filas_de_bytes(b"no es un zip", "h.xlsx")
        with self.assertRaises(ErrorDatos):
            filas_de_bytes(b"...", "h.xls")


class DatosDelERP(ConProyecto):
    def repo(self):
        return RepositorioCSV(self.raiz / "datos", carga_config(self.raiz / "config" / "taller.json"))

    def test_los_datos_de_ejemplo_son_validos(self):
        e = self.repo().lee_entrada()
        self.assertEqual(len(e.ordenes), 22)
        self.assertFalse(any(o.nueva for o in e.ordenes))

    def test_un_error_dice_archivo_fila_y_campo(self):
        self.cambia_csv("ordenes.csv", "P002;OT-1002;SE-PANEL20;Paneles cortados 20 L;400", "P002;OT-1002;SE-PANEL20;Paneles cortados 20 L;cuatrocientas")
        with self.assertRaises(ErrorDatos) as cm:
            self.repo().lee_entrada()
        p = cm.exception.problemas[0]
        self.assertEqual((p.origen, p.fila, p.campo), ("ordenes.csv", 3, "cantidad"))
        self.assertIn("cuatrocientas", p.mensaje)

    def test_falta_un_archivo(self):
        (self.raiz / "datos" / "rutas.csv").unlink()
        with self.assertRaises(ErrorDatos) as cm:
            self.repo().lee_entrada()
        self.assertIn("rutas.csv", cm.exception.texto())

    def test_falta_una_columna(self):
        self.cambia_csv("ordenes.csv", "pedido;ot;articulo", "pedido;orden;articulo")
        with self.assertRaises(ErrorDatos) as cm:
            self.repo().lee_entrada()
        self.assertIn("ot", cm.exception.texto())


class Configuracion(ConProyecto):
    def test_la_del_proyecto_es_valida(self):
        cfg = valida_config(self.config_cruda)
        self.assertEqual(cfg.hoy, datetime.date(2026, 3, 2))
        self.assertEqual(cfg.tema, "neutro")

    def test_junta_todos_los_problemas(self):
        mala = dict(self.config_cruda, horas_dia_plan=30, tema="rosa")
        mala["personas"] = mala["personas"] + [mala["personas"][0]]
        with self.assertRaises(ErrorConfig) as cm:
            valida_config(mala)
        campos = {p.campo for p in cm.exception.problemas}
        self.assertIn("horas_dia_plan", campos)
        self.assertIn("tema", campos)
        self.assertTrue(any(c.startswith("personas[") for c in campos), campos)

    def test_json_roto(self):
        (self.raiz / "config" / "taller.json").write_text("{ no es json", encoding="utf-8")
        with self.assertRaises(ErrorConfig):
            carga_config(self.raiz / "config" / "taller.json")


if __name__ == "__main__":
    unittest.main()
