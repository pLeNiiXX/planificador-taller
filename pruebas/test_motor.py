# -*- coding: utf-8 -*-
"""El motor: mismo plan que la versión anterior (plan de referencia), planes válidos con órdenes nuevas y web."""
import json
import random
import unittest

from planificador.config import carga_config
from planificador.datos.repositorio import RepositorioCSV
from planificador.motor import Opciones, planifica
from planificador.servicio import Planificador
from planificador.validacion import texto, valida

from .base import ORO, ConProyecto, quita_nueva


class PlanDeReferencia(ConProyecto):
    """El plan de 3000 intentos se guardó con el motor original (un solo script). El refactor tiene que dar
       exactamente el mismo, sea cual sea el número de procesos."""

    def entrada(self):
        cfg = carga_config(self.raiz / "config" / "taller.json")
        return RepositorioCSV(self.raiz / "datos", cfg).lee_entrada(), cfg

    def test_mismo_plan_que_el_motor_original(self):
        e, cfg = self.entrada()
        oro = json.loads((ORO / "plan_3000.json").read_text(encoding="utf-8"))
        for procesos in (1, 3):
            with self.subTest(procesos=procesos):
                r = planifica(e, cfg, Opciones(intentos=3000, procesos=procesos))
                self.assertEqual(quita_nueva(r.plan), oro)

    def test_la_revision_coincide_con_la_original(self):
        oro = json.loads((ORO / "plan_20000.json").read_text(encoding="utf-8"))     # el plan por defecto, revisado entonces
        self.assertEqual(texto(valida(oro, "plan.json")).strip(), (ORO / "valida.txt").read_text(encoding="utf-8").strip())


class ConOrdenesNuevas(ConProyecto):
    intentos = 800

    def test_escenarios_al_azar_pasan_la_revision(self):
        srv = Planificador(self.raiz)
        codigos = [a["codigo"] for a in srv.catalogo()]
        azar = random.Random(2026)
        for escenario in range(3):
            with self.subTest(escenario=escenario):
                for o in srv.ordenes_nuevas():
                    srv.baja(o["pedido"])
                for _ in range(azar.randint(1, 4)):
                    cliente = azar.choice(["", "Cliente Azar", "Deportes Ejemplo"])
                    srv.alta({"articulo": azar.choice(codigos), "cantidad": azar.randint(10, 300), "cliente": cliente,
                              "entrega": f"2026-03-{azar.randint(10, 31):02d}" if cliente else ""})
                r = srv.replanifica(web=False)
                self.assertEqual(r.validacion["errores"], [], r.texto_validacion)
                en_plan = {o["pedido"] for o in r.plan["ordenes"] if o.get("nueva")}
                self.assertEqual(en_plan, {o["pedido"] for o in srv.ordenes_nuevas()})

    def test_entre_lotes_del_mismo_articulo_las_nuevas_van_detras(self):
        srv = Planificador(self.raiz)
        srv.alta({"articulo": "MO-20", "cantidad": 200, "cliente": "Deportes Ejemplo", "entrega": "2026-03-20"})
        plan = srv.replanifica(web=False).plan
        mo20 = sorted((o for o in plan["ordenes"] if o["art"] == "MO-20"), key=lambda o: o["rank"])
        self.assertEqual(mo20[-1]["pedido"], "N001")

    def test_replanificar_escribe_la_web_con_el_tema(self):
        srv = Planificador(self.raiz)
        srv.replanifica()
        html = (self.raiz / "salida" / "planning.html").read_text(encoding="utf-8")
        self.assertIn('data-tema="neutro"', html)
        self.assertIn('content="noindex', html)
        self.assertNotIn("--sibol-mark", html)              # el tema interno no se cuela en el neutro
        self.assertTrue((self.raiz / "salida" / "plan_tareas.csv").exists())


if __name__ == "__main__":
    unittest.main()
