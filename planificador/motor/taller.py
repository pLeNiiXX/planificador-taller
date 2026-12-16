# -*- coding: utf-8 -*-
"""Reglas del taller y calendario de cada persona, en horas de plan.

El día del plan empieza a la hora_inicio y dura horas_dia_plan: los tramos de trabajo de cada persona son horas
desde ese inicio. Una hora de plan «s» es d * DIA + desfase, con d el día laborable del plan (0, 1, 2…).
"""
from __future__ import annotations

import datetime

from ..config import Config

EPS = 1e-7
INF = float("inf")


class Taller:
    """Reglas del taller ya resueltas (índices de persona, factores) y las cuentas de horario."""

    def __init__(self, cfg: Config, max_dias: int = None):
        self.cfg = cfg
        self.HORA_INICIO = float(cfg.hora_inicio)
        self.DIA = float(cfg.horas_dia_plan)
        self.PERSONAS = [(p.nombre, [tuple(t) for t in p.tramos]) for p in cfg.personas]
        self.TRAMOS = [tr for _, tr in self.PERSONAS]
        self.CAPS = [sum(b - a for a, b in tr) for tr in self.TRAMOS]
        self.NP = len(self.CAPS)
        idx = {n: q for q, (n, _) in enumerate(self.PERSONAS)}
        self.INDICE = idx
        # máquinas que solo pueden llevar ciertas personas
        self.OPERARIOS = {m: {idx[n] for n in ns} for m, ns in cfg.maquinas_con_operario.items()}
        # turno de una máquina entre dos personas (opcional; si no se configura, no hay turno)
        self.TURNA = cfg.turno_maquina
        self.FIJAS = cfg.tareas_fijas
        self.EXCEPCION_MAQ = None
        self.JORNADA, self.EFECTIVAS = float(cfg.jornada), float(cfg.horas_efectivas)
        self.FACTOR = self.JORNADA / self.EFECTIVAS          # horas de reloj sobre las teóricas: pausas, etc.
        self.MIN_TAREA = float(cfg.min_tarea)                # h teóricas: por debajo, se junta con la de al lado
        self.MIN_SENTADA = float(cfg.min_sentada)            # h de reloj: por debajo, de una sentada
        self.MIN_ARRANQUE = float(cfg.min_arranque)          # nadie arranca con menos de esto de jornada por delante
        self.MAX_DIAS = int(max_dias or cfg.max_dias_seguidos)
        self.HOY = cfg.hoy
        self.FESTIVOS = set(cfg.festivos)
        self.INICIO = cfg.inicio
        self.HORIZONTE = int(cfg.horizonte_dias)
        self.CENTROS = set(cfg.centros_de_trabajo)           # centros de trabajo: varias personas a la vez
        self.SCT = cfg.recurso_subcontrata
        self.PUESTOS = cfg.puestos_por_operacion
        self.ALIAS = cfg.alias_maquinas
        # horario rápido si todas las personas tienen un solo tramo al día
        self.UN_TRAMO = all(len(tr) == 1 for tr in self.TRAMOS)
        self.TA = [tr[0][0] for tr in self.TRAMOS]
        self.TB = [tr[0][1] for tr in self.TRAMOS]

    # ------------------------------------------------------------ reglas
    def laborable(self, d: datetime.date) -> bool:
        return d.weekday() < 5 and d not in self.FESTIVOS

    def dias_laborables(self, n: int) -> list:
        out, d = [], self.INICIO
        while len(out) < n:
            if self.laborable(d):
                out.append(d)
            d += datetime.timedelta(days=1)
        return out

    def fija_de(self, ops) -> set:
        """Personas fijas de un grupo de operaciones (por recurso o por palabras de la operación)."""
        quien = set()
        for r in ops:
            op, rec = r["op"].lower(), r["recurso"]
            for fx in self.FIJAS:
                if rec in fx.recursos or any(w in op for w in fx.palabras):
                    quien.add(fx.persona); break
        return quien

    def maquina(self, rec: str, op: str):
        """Puesto físico que ocupa una operación. None si es un centro de trabajo o subcontratación."""
        if rec in self.CENTROS or rec == self.SCT:
            return None
        for palabra, puesto in self.PUESTOS.get(rec, []):
            if op.lower().startswith(palabra.lower()):
                return puesto
        return self.ALIAS.get(rec, rec)

    # ------------------------------------------------------------ calendario general (varios tramos al día)
    def tramo_de(self, p, s):
        """(desde, hasta) en horas de plan del tramo de trabajo de p que contiene s, o del siguiente."""
        DIA, TRAMOS = self.DIA, self.TRAMOS
        d = int(s // DIA + 1e-9)
        while d <= self.HORIZONTE + 1:
            for a, b in TRAMOS[p]:
                if s < d * DIA + b - EPS:
                    return (max(s, d * DIA + a), d * DIA + b)
            d += 1; s = d * DIA
        return None

    def trabaja_desde(self, p, s):
        tr = self.tramo_de(p, s)
        return tr[0] if tr else INF

    def queda_dia(self, p, s):
        """Horas de trabajo que le quedan a p en el día de s, contando desde s."""
        DIA = self.DIA
        d = int(s // DIA + 1e-9); off = s - d * DIA
        return sum(max(0.0, b - max(a, off)) for a, b in self.TRAMOS[p])

    # ------------------------------------------------------------ calendario rápido (con vuelta al general)
    def desde(self, p, s):
        """Primer instante de trabajo de p a partir de s."""
        if not self.UN_TRAMO: return self.trabaja_desde(p, s)
        DIA = self.DIA
        d = int(s // DIA + 1e-9); off = s - d * DIA
        if off < self.TA[p]: return d * DIA + self.TA[p]
        if off < self.TB[p] - EPS: return s
        return (d + 1) * DIA + self.TA[p]

    def queda(self, p, s):
        """Horas de trabajo que le quedan a p en el día de s."""
        if not self.UN_TRAMO: return self.queda_dia(p, s)
        DIA = self.DIA
        d = int(s // DIA + 1e-9); off = s - d * DIA
        return max(0.0, self.TB[p] - max(self.TA[p], off))

    def segmentos(self, p, s, h):
        """Tramos de trabajo de p para una tarea de h horas que empieza justo en s (s ya es hora de trabajo de p).
           None si incumple el arranque, la sentada o los días seguidos."""
        DIA, MAX_DIAS, HORIZONTE = self.DIA, self.MAX_DIAS, self.HORIZONTE
        MIN_ARRANQUE, MIN_SENTADA = self.MIN_ARRANQUE, self.MIN_SENTADA
        if not self.UN_TRAMO:
            if self.queda_dia(p, s) < min(h, MIN_ARRANQUE) - EPS: return None
            cur, rem, segs = s, h, []
            while rem > EPS:
                tr = self.tramo_de(p, cur)
                if tr is None: return None
                cur, fin_j = tr
                d = int(cur // DIA + 1e-9)
                if (segs and d - segs[0][0] >= MAX_DIAS) or d >= HORIZONTE: return None
                take = min(rem, fin_j - cur)
                if not segs and h <= MIN_SENTADA + EPS and take < h - EPS: return None
                segs.append((d, cur, cur + take, take)); cur += take; rem -= take
            return segs
        TA, TB = self.TA, self.TB
        d = int(s // DIA + 1e-9); r = d * DIA + TB[p] - s
        if r < min(h, MIN_ARRANQUE) - EPS: return None
        if h <= r + EPS:
            take = min(h, r); return [(d, s, s + take, take)]
        if h <= MIN_SENTADA + EPS: return None                                    # de una sentada
        segs = [(d, s, s + r, r)]; rem = h - r; d0 = d; cap = TB[p] - TA[p]
        while rem > EPS:
            d += 1
            if d - d0 >= MAX_DIAS or d >= HORIZONTE: return None
            take = min(rem, cap); a = d * DIA + TA[p]
            segs.append((d, a, a + take, take)); rem -= take
        return segs

    def reloj(self, p, s):
        """Horas de trabajo de p desde el inicio del plan hasta s."""
        DIA = self.DIA
        d = int(s // DIA + 1e-9); off = s - d * DIA
        if self.UN_TRAMO:
            return d * self.CAPS[p] + min(max(off - self.TA[p], 0.0), self.TB[p] - self.TA[p])
        return d * self.CAPS[p] + sum(min(max(off - a, 0.0), b - a) for a, b in self.TRAMOS[p])

    def mas_horas(self, p, s, h):
        """Instante en que p acaba h horas de trabajo empezando en s."""
        s = self.desde(p, s)
        while h > EPS:
            q = self.queda(p, s)
            if h <= q + EPS: return s + h
            h -= q; s = self.desde(p, s + q + 2 * EPS)
        return s
