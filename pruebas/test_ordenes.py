# -*- coding: utf-8 -*-
"""Órdenes nuevas: validación, numeración, expansión desde el catálogo e importación de hojas."""
import datetime
import unittest

from planificador.config import carga_config
from planificador.datos.repositorio import RepositorioCSV
from planificador.errores import ErrorOrden, NoEncontrado
from planificador.ordenes import nuevas
from planificador.servicio import Planificador

from .base import ConProyecto, xlsx


class Validacion(ConProyecto):
    def setUp(self):
        super().setUp()
        self.cfg = carga_config(self.raiz / "config" / "taller.json")
        self.cat = RepositorioCSV(self.raiz / "datos", self.cfg).catalogo()

    def valida(self, **datos):
        return nuevas.valida(datos, self.cfg, self.cat)

    def problemas(self, **datos):
        with self.assertRaises(ErrorOrden) as cm:
            self.valida(**datos)
        return {p.campo: p.mensaje for p in cm.exception.problemas}

    def test_para_un_cliente(self):
        s = self.valida(articulo="mo-20", cantidad="200", cliente="Deportes Ejemplo", entrega="20/03/2026")
        self.assertEqual((s.articulo, s.cantidad, s.cliente, s.entrega), ("MO-20", 200, "Deportes Ejemplo", datetime.date(2026, 3, 20)))

    def test_para_stock_sin_fecha(self):
        s = self.valida(articulo="RI-01", cantidad="150")
        self.assertEqual(s.cliente, "Almacén")
        self.assertEqual(s.entrega, self.cfg.hoy + datetime.timedelta(days=self.cfg.dias_entrega_stock))

    def test_articulo_parecido(self):
        p = self.problemas(articulo="MO-2O", cantidad="10")
        self.assertIn("¿MO-20", p["articulo"])

    def test_cantidad(self):
        for mala in ("abc", "0", "-3", "2,5", "100001"):
            self.assertIn("cantidad", self.problemas(articulo="MO-20", cantidad=mala), mala)

    def test_entrega(self):
        self.assertIn("anterior a hoy", self.problemas(articulo="MO-20", cantidad="5", cliente="X", entrega="01/01/2020")["entrega"])
        self.assertIn("dos años", self.problemas(articulo="MO-20", cantidad="5", cliente="X", entrega="01/01/2030")["entrega"])
        self.assertIn("entrega", self.problemas(articulo="MO-20", cantidad="5", cliente="Cliente sin fecha"))

    def test_junta_los_problemas_de_todos_los_campos(self):
        self.assertEqual(set(self.problemas(articulo="", cantidad="")), {"articulo", "cantidad"})

    def test_numeracion(self):
        self.assertEqual(nuevas.siguiente_pedido([]), "N001")
        self.assertEqual(nuevas.siguiente_pedido(["P001", "N001", "N009"]), "N010")

    def test_expande_desde_el_catalogo(self):
        s = self.valida(articulo="MO-20", cantidad="200", cliente="Deportes Ejemplo", entrega="20/03/2026")
        o = nuevas.registra([s], {"P001"}, "formulario")[0]
        orden, pedido = nuevas.expande(o, self.cat, self.cfg)
        art = self.cat.busca("MO-20")
        self.assertTrue(orden.nueva)
        self.assertEqual([p.recurso for p in orden.ruta], [p.recurso for p in art.ruta])
        self.assertAlmostEqual(sum(p.horas for p in orden.ruta), art.horas(200), places=1)
        self.assertEqual(pedido.cliente, "Deportes Ejemplo")
        self.assertEqual(pedido.articulo, "MO-20")
        _, sin_pedido = nuevas.expande(nuevas.registra([self.valida(articulo="RI-01", cantidad="10")], set(), "formulario")[0], self.cat, self.cfg)
        self.assertIsNone(sin_pedido)


class Servicio(ConProyecto):
    def setUp(self):
        super().setUp()
        self.srv = Planificador(self.raiz)

    def test_alta_lista_y_baja(self):
        a = self.srv.alta({"articulo": "MO-20", "cantidad": "200", "cliente": "Deportes Ejemplo", "entrega": "2026-03-20"})
        b = self.srv.alta({"articulo": "RI-01", "cantidad": 50})
        self.assertEqual((a["pedido"], b["pedido"]), ("N001", "N002"))
        self.assertEqual([o["pedido"] for o in self.srv.ordenes_nuevas()], ["N001", "N002"])
        self.srv.baja("N001")
        self.assertEqual([o["pedido"] for o in self.srv.ordenes_nuevas()], ["N002"])
        self.assertEqual(self.srv.alta({"articulo": "NE-01", "cantidad": 5})["pedido"], "N003")   # no reutiliza números

    def test_las_nuevas_entran_en_la_entrada(self):
        self.srv.alta({"articulo": "MO-20", "cantidad": "200", "cliente": "Deportes Ejemplo", "entrega": "2026-03-20"})
        e = RepositorioCSV(self.raiz / "datos", self.srv.config()).lee_entrada()
        self.assertEqual([o.pedido for o in e.ordenes if o.nueva], ["N001"])
        self.assertTrue(any(p.pedido == "V-N001" and p.cliente == "Deportes Ejemplo" and p.pendiente == 200 for p in e.pedidos["MO-20"]))

    def test_no_se_quita_una_orden_del_erp(self):
        with self.assertRaises(NoEncontrado) as cm:
            self.srv.baja("P001")
        self.assertIn("ERP", str(cm.exception))
        with self.assertRaises(NoEncontrado):
            self.srv.baja("N999")

    def test_importa_csv_con_alias_de_columnas(self):
        hoja = "Código;Uds;Cliente;Fecha entrega\r\nMO-20;200;Deportes Ejemplo;20/03/2026\r\n\r\nRI-01;50;;\r\n".encode("utf-8-sig")
        r = self.srv.importa(hoja, "pedidos.csv")
        self.assertEqual([(o["pedido"], o["articulo"], o["origen"]) for o in r], [("N001", "MO-20", "hoja"), ("N002", "RI-01", "hoja")])

    def test_importa_xlsx(self):
        r = self.srv.importa(xlsx([["articulo", "cantidad", "cliente", "entrega"], ["NE-01", 300, "Hotel Prueba", 46106]]), "hoja.xlsx")
        self.assertEqual((r[0]["articulo"], r[0]["cantidad"], r[0]["entrega"]), ("NE-01", 300, "2026-03-25"))

    def test_importacion_todo_o_nada_con_la_fila_de_la_hoja(self):
        hoja = "articulo;cantidad\r\nMO-20;200\r\nXX-99;10\r\nRI-01;-1\r\n".encode()
        with self.assertRaises(ErrorOrden) as cm:
            self.srv.importa(hoja, "h.csv")
        self.assertEqual(sorted((p.fila, p.campo) for p in cm.exception.problemas), [(3, "articulo"), (4, "cantidad")])
        self.assertEqual(self.srv.ordenes_nuevas(), [])

    def test_hoja_sin_columnas_obligatorias(self):
        with self.assertRaises(Exception) as cm:
            self.srv.importa(b"producto;notas\nMO-20;x\n", "h.csv")
        self.assertIn("cantidad", str(cm.exception))

    def test_la_plantilla_se_puede_importar(self):
        self.assertEqual(len(self.srv.importa(self.srv.plantilla(), "plantilla.csv")), 2)


if __name__ == "__main__":
    unittest.main()
