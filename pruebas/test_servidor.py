# -*- coding: utf-8 -*-
"""La API local: protecciones (solo localhost, cabecera propia) y respuestas de cada ruta."""
import http.client
import json
import threading
import unittest

from planificador.servicio import Planificador
from planificador.servidor import crea_servidor

from .base import ConProyecto, xlsx


class API(ConProyecto):
    intentos = 500

    def setUp(self):
        super().setUp()
        logging_off()
        self.http = crea_servidor(Planificador(self.raiz), 0)       # puerto libre cualquiera
        self.puerto = self.http.server_address[1]
        self.hilo = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.hilo.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        super().tearDown()

    def pide(self, metodo, ruta, cuerpo=None, cabeceras=None, propia=True):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=60)
        h = dict(cabeceras or {})
        if propia:
            h["X-Planificador"] = "1"
        if isinstance(cuerpo, dict):
            cuerpo = json.dumps(cuerpo).encode()
            h["Content-Type"] = "application/json"
        c.request(metodo, ruta, body=cuerpo, headers=h)
        r = c.getresponse()
        datos = r.read()
        c.close()
        tipo = r.getheader("Content-Type") or ""
        return r.status, (json.loads(datos) if "json" in tipo else datos), r

    def test_estado_y_catalogo(self):
        st, d, _ = self.pide("GET", "/api/estado")
        self.assertEqual((st, d["hay_plan"], d["ordenes_nuevas"]), (200, False, 0))
        st, d, _ = self.pide("GET", "/api/catalogo")
        self.assertEqual(st, 200)
        self.assertIn("MO-20", [a["codigo"] for a in d["articulos"]])

    def test_escribir_exige_la_cabecera_propia(self):
        st, d, _ = self.pide("POST", "/api/ordenes-nuevas", {"articulo": "MO-20", "cantidad": 5}, propia=False)
        self.assertEqual(st, 403)
        st, _, _ = self.pide("DELETE", "/api/ordenes-nuevas/N001", propia=False)
        self.assertEqual(st, 403)

    def test_solo_localhost(self):
        st, d, _ = self.pide("GET", "/api/estado", cabeceras={"Host": "atacante.example"})
        self.assertEqual(st, 403)

    def test_alta_con_errores_por_campo(self):
        st, d, _ = self.pide("POST", "/api/ordenes-nuevas", {"articulo": "XX", "cantidad": "-3"})
        self.assertEqual(st, 422)
        self.assertEqual({p["campo"] for p in d["problemas"]}, {"articulo", "cantidad"})

    def test_cuerpo_que_no_es_json(self):
        st, d, _ = self.pide("POST", "/api/ordenes-nuevas", b"{roto", {"Content-Type": "application/json"})
        self.assertEqual(st, 400)

    def test_ciclo_completo(self):
        st, d, _ = self.pide("POST", "/api/ordenes-nuevas", {"articulo": "MO-20", "cantidad": 200, "cliente": "Deportes Ejemplo", "entrega": "2026-03-20"})
        self.assertEqual((st, d["orden"]["pedido"]), (201, "N001"))
        st, d, _ = self.pide("POST", "/api/ordenes-nuevas/importar",
                             xlsx([["articulo", "cantidad"], ["RI-01", 50]]), {"X-Nombre-Archivo": "hoja%20de%20pedidos.xlsx"})
        self.assertEqual((st, [o["pedido"] for o in d["ordenes"]]), (201, ["N002"]))
        self.assertTrue(self.pide("GET", "/api/estado")[1]["pendiente"])
        st, d, _ = self.pide("POST", "/api/replanificar")
        self.assertEqual((st, d["ok"], d["nuevas"], d["errores"]), (200, True, 2, []))
        self.assertFalse(self.pide("GET", "/api/estado")[1]["pendiente"])
        st, html, r = self.pide("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))
        self.assertIn(b"Planning", html)
        st, d, _ = self.pide("DELETE", "/api/ordenes-nuevas/N002")
        self.assertEqual((st, d["orden"]["pedido"]), (200, "N002"))
        self.assertEqual(self.pide("DELETE", "/api/ordenes-nuevas/P001")[0], 404)

    def test_plantilla(self):
        st, cuerpo, r = self.pide("GET", "/api/ordenes-nuevas/plantilla.csv")
        self.assertEqual(st, 200)
        self.assertIn("attachment", r.getheader("Content-Disposition"))
        self.assertTrue(cuerpo.decode("utf-8-sig").startswith("articulo;cantidad"))

    def test_rutas_desconocidas(self):
        self.assertEqual(self.pide("GET", "/../config/taller.json")[0], 404)
        self.assertEqual(self.pide("GET", "/api/nada")[0], 404)
        self.assertEqual(self.pide("PUT", "/api/ordenes-nuevas")[0], 405)


def logging_off():
    import logging
    logging.getLogger("planificador").setLevel(logging.CRITICAL)


if __name__ == "__main__":
    unittest.main()
