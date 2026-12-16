# -*- coding: utf-8 -*-
"""Configuración del taller (config/taller.json): se lee, se valida entera y se entrega como objeto inmutable.

Si algo no cuadra (una persona que no existe en una tarea fija, un tramo fuera del día, una fecha mal escrita)
se avisa de todo a la vez con ErrorConfig, antes de planificar nada.
"""
from __future__ import annotations

import datetime
import io
import json
import pathlib
from dataclasses import dataclass, field
from typing import Optional

from .errores import ErrorConfig, Problema

ORIGEN = "config/taller.json"


@dataclass(frozen=True)
class Persona:
    nombre: str
    tramos: tuple            # ((desde, hasta), ...) en horas desde el inicio del día del plan

    @property
    def capacidad(self) -> float:
        return sum(b - a for a, b in self.tramos)


@dataclass(frozen=True)
class TareaFija:
    persona: str
    recursos: tuple = ()
    palabras: tuple = ()


@dataclass(frozen=True)
class Subcontrata:
    palabra: str             # texto de la operación que la identifica («SERIGRAF»)
    almacen: str             # almacén donde está su material


@dataclass(frozen=True)
class Config:
    nombre: str
    nota: str
    hoy: datetime.date
    inicio: datetime.date
    festivos: tuple
    horizonte_dias: int
    hora_inicio: float
    horas_dia_plan: float
    personas: tuple
    maquinas_con_operario: dict
    tareas_fijas: tuple
    centros_de_trabajo: tuple
    puestos_por_operacion: dict
    alias_maquinas: dict
    recurso_subcontrata: str
    almacen_taller: str
    almacen_terminado: str
    subcontratas: tuple
    cliente_stock: str
    clientes_bajo_pedido: tuple
    jornada: float
    horas_efectivas: float
    min_tarea: float
    min_sentada: float
    min_arranque: float
    max_dias_seguidos: int
    intentos: int
    semilla: int
    turno_maquina: Optional[str] = None
    dias_entrega_stock: int = 30
    tema: str = "neutro"     # aspecto de la web: uno de TEMAS
    crudo: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def almacenes(self) -> tuple:
        """Almacenes de los que tira la fabricación: el del taller y los de las subcontratas."""
        return (self.almacen_taller,) + tuple(s.almacen for s in self.subcontratas)

    def persona(self, nombre: str) -> Persona:
        return next(p for p in self.personas if p.nombre == nombre)

    def para_web(self) -> dict:
        """Lo que la web necesita para explicar las reglas (en el formato del JSON)."""
        claves = ("centros_de_trabajo", "puestos_por_operacion", "subcontratas", "almacen_taller", "almacen_terminado",
                  "tareas_fijas", "recurso_subcontrata", "cliente_stock", "jornada", "horas_efectivas")
        return {k: self.crudo.get(k) for k in claves}


TEMAS = ("neutro", "sibol")     # «sibol»: el aspecto de la CRM de Sibol; «neutro»: sin marca

# ---------------------------------------------------------------- validación
class _Lector:
    """Lee campos del JSON acumulando los problemas en vez de parar en el primero."""

    def __init__(self, crudo: dict):
        self.c = crudo
        self.problemas: list = []

    def mal(self, campo: str, mensaje: str):
        self.problemas.append(Problema(mensaje, ORIGEN, campo=campo))

    def obligatorio(self, campo: str):
        if campo not in self.c:
            self.mal(campo, "falta este campo")
            return None
        return self.c[campo]

    def texto(self, campo: str, defecto=None, vacio=False) -> str:
        v = self.c.get(campo, defecto) if defecto is not None else self.obligatorio(campo)
        if v is None:
            return ""
        if not isinstance(v, str) or (not vacio and not v.strip()):
            self.mal(campo, "tiene que ser un texto" + ("" if vacio else " no vacío"))
            return ""
        return v

    def numero(self, campo: str, minimo=None, maximo=None, entero=False, defecto=None) -> float:
        v = self.c.get(campo, defecto) if defecto is not None else self.obligatorio(campo)
        if v is None:
            return 0
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (entero and float(v) != int(v)):
            self.mal(campo, "tiene que ser un número" + (" entero" if entero else ""))
            return 0
        if minimo is not None and v < minimo:
            self.mal(campo, f"no puede ser menor que {minimo}")
        if maximo is not None and v > maximo:
            self.mal(campo, f"no puede ser mayor que {maximo}")
        return int(v) if entero else float(v)

    def fecha(self, campo: str, v=None) -> Optional[datetime.date]:
        v = self.obligatorio(campo) if v is None else v
        if v is None:
            return None
        try:
            return datetime.date.fromisoformat(str(v))
        except ValueError:
            self.mal(campo, f"«{v}» no es una fecha AAAA-MM-DD")
            return None

    def lista(self, campo: str, defecto=()) -> list:
        v = self.c.get(campo, list(defecto))
        if not isinstance(v, list):
            self.mal(campo, "tiene que ser una lista")
            return []
        return v

    def dic(self, campo: str) -> dict:
        v = self.c.get(campo, {})
        if not isinstance(v, dict):
            self.mal(campo, "tiene que ser un objeto {clave: valor}")
            return {}
        return v


def valida_config(crudo: dict) -> Config:
    """Convierte el JSON en Config. Lanza ErrorConfig con todos los problemas si algo no vale."""
    if not isinstance(crudo, dict):
        raise ErrorConfig([Problema("el archivo tiene que ser un objeto JSON", ORIGEN)])
    L = _Lector(crudo)
    dia = L.numero("horas_dia_plan", minimo=1, maximo=24)

    personas, nombres = [], set()
    for i, x in enumerate(L.lista("personas")):
        campo = f"personas[{i}]"
        if not isinstance(x, dict) or not isinstance(x.get("nombre"), str) or not x["nombre"].strip():
            L.mal(campo, "cada persona necesita «nombre» (texto) y «tramos»"); continue
        n = x["nombre"]
        if n in nombres:
            L.mal(campo, f"la persona «{n}» está repetida")
        nombres.add(n)
        tramos = x.get("tramos")
        ok = isinstance(tramos, list) and tramos and all(
            isinstance(t, list) and len(t) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in t)
            for t in tramos)
        if not ok:
            L.mal(campo, f"los tramos de {n} tienen que ser una lista de [desde, hasta]"); continue
        tr = tuple((float(a), float(b)) for a, b in tramos)
        if any(not (0 <= a < b <= dia) for a, b in tr):
            L.mal(campo, f"cada tramo de {n} tiene que cumplir 0 ≤ desde < hasta ≤ horas_dia_plan ({dia:g})")
        if any(b1 > a2 for (_, b1), (a2, _) in zip(tr, tr[1:])):
            L.mal(campo, f"los tramos de {n} tienen que ir en orden y sin pisarse")
        personas.append(Persona(n, tr))
    if not personas and "personas" in crudo:
        L.mal("personas", "hace falta al menos una persona")

    operarios = {}
    for m, ns in L.dic("maquinas_con_operario").items():
        if not isinstance(ns, list) or not ns:
            L.mal(f"maquinas_con_operario.{m}", "tiene que ser una lista de personas"); continue
        for n in ns:
            if n not in nombres:
                L.mal(f"maquinas_con_operario.{m}", f"«{n}» no está en personas")
        operarios[m] = tuple(ns)

    fijas = []
    for i, x in enumerate(L.lista("tareas_fijas")):
        campo = f"tareas_fijas[{i}]"
        if not isinstance(x, dict) or x.get("persona") not in nombres:
            L.mal(campo, "necesita «persona» de la lista de personas"); continue
        rec, pal = x.get("recursos", []), x.get("palabras", [])
        if not isinstance(rec, list) or not isinstance(pal, list) or not (rec or pal):
            L.mal(campo, "necesita «recursos» o «palabras» (listas)"); continue
        fijas.append(TareaFija(x["persona"], tuple(rec), tuple(p.lower() for p in pal)))

    puestos = {}
    for rec, pares in L.dic("puestos_por_operacion").items():
        if not isinstance(pares, list) or not all(isinstance(p, list) and len(p) == 2 for p in pares):
            L.mal(f"puestos_por_operacion.{rec}", "tiene que ser una lista de [palabra, puesto]"); continue
        puestos[rec] = tuple(tuple(p) for p in pares)

    subs = []
    for i, x in enumerate(L.lista("subcontratas")):
        if not isinstance(x, dict) or not x.get("palabra") or not x.get("almacen"):
            L.mal(f"subcontratas[{i}]", "necesita «palabra» y «almacen»"); continue
        subs.append(Subcontrata(str(x["palabra"]), str(x["almacen"])))

    hoy, inicio = L.fecha("hoy"), L.fecha("inicio")
    if hoy and inicio and inicio < hoy:
        L.mal("inicio", "el plan no puede empezar antes de «hoy»")
    festivos = tuple(f for f in (L.fecha(f"festivos[{i}]", v) for i, v in enumerate(L.lista("festivos"))) if f)

    jornada = L.numero("jornada", minimo=0.5, maximo=24)
    efectivas = L.numero("horas_efectivas", minimo=0.5, maximo=24)
    if efectivas > jornada:
        L.mal("horas_efectivas", "no puede ser mayor que la jornada")
    tema = L.texto("tema", defecto="neutro")
    if tema not in TEMAS:
        L.mal("tema", f"tiene que ser uno de: {', '.join(TEMAS)}")
    turno = crudo.get("turno_maquina")
    if turno is not None and turno not in operarios:
        L.mal("turno_maquina", "tiene que ser una máquina de maquinas_con_operario")

    cfg = Config(
        nombre=L.texto("nombre", defecto="", vacio=True), nota=L.texto("nota", defecto="", vacio=True),
        hoy=hoy, inicio=inicio, festivos=festivos,
        horizonte_dias=L.numero("horizonte_dias", minimo=5, maximo=400, entero=True),
        hora_inicio=L.numero("hora_inicio", minimo=0, maximo=23), horas_dia_plan=dia,
        personas=tuple(personas), maquinas_con_operario=operarios, tareas_fijas=tuple(fijas),
        centros_de_trabajo=tuple(L.lista("centros_de_trabajo")), puestos_por_operacion=puestos,
        alias_maquinas=L.dic("alias_maquinas"),
        recurso_subcontrata=L.texto("recurso_subcontrata", defecto="SCT"),
        almacen_taller=L.texto("almacen_taller"), almacen_terminado=L.texto("almacen_terminado"),
        subcontratas=tuple(subs), cliente_stock=L.texto("cliente_stock"),
        clientes_bajo_pedido=tuple(L.lista("clientes_bajo_pedido")),
        jornada=jornada, horas_efectivas=efectivas,
        min_tarea=L.numero("min_tarea", minimo=0), min_sentada=L.numero("min_sentada", minimo=0),
        min_arranque=L.numero("min_arranque", minimo=0),
        max_dias_seguidos=L.numero("max_dias_seguidos", minimo=1, maximo=60, entero=True),
        intentos=L.numero("intentos", minimo=1, entero=True, defecto=20000),
        semilla=L.numero("semilla", entero=True, defecto=7),
        turno_maquina=turno, dias_entrega_stock=L.numero("dias_entrega_stock", minimo=1, entero=True, defecto=30),
        tema=tema, crudo=crudo)
    if L.problemas:
        raise ErrorConfig(L.problemas)
    return cfg


def carga_config(ruta: pathlib.Path) -> Config:
    try:
        with io.open(ruta, encoding="utf-8") as fh:
            crudo = json.load(fh)
    except FileNotFoundError:
        raise ErrorConfig([Problema(f"no existe {ruta}", ORIGEN)])
    except json.JSONDecodeError as e:
        raise ErrorConfig([Problema(f"JSON mal formado: {e.msg}", ORIGEN, fila=e.lineno)])
    return valida_config(crudo)
