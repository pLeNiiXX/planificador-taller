"use strict";
/* Planning del taller · web por páginas.
   Lee DATOS, que mete scripts/entregables.py. Sin librerías y sin conexión.
   Páginas por #: planning (tablero persona × día × hora), ordenes, material, personas, maquinas, reglas.
   La ficha de una orden se abre en un cajón lateral con ?o=<pedido>.
   El enrutado aplica la ruta por dentro: funciona aunque el visor no deje cambiar el # (copias estáticas, data:). */

const E = DATOS.escenarios.prudente;
const P = DATOS.personas;
const DIAS = E.dias, ND = DIAS.length;
const ORD = new Map(E.ordenes.map(o => [o.pedido, o]));
const FACTOR = DATOS.factor;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const norm = s => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const suma = xs => xs.reduce((a, b) => a + b, 0);
const mayus = s => s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
const lista = xs => xs.length < 2 ? xs.join("") : xs.slice(0, -1).join(", ") + " y " + xs[xs.length - 1];
const MIN_CAP = Math.min(...P.map(p => p.cap));
const capTxt = pe => num(pe.cap, pe.cap % 1 ? 1 : 0);
// el día del plan: DIA horas desde la hora HI (de 6:00 a 17:00); cada persona trabaja en sus tramos
const J = DATOS.jornada || {dia: 8, inicio: 8, operarios: {}};
const DIA = J.dia, HI = J.inicio;
const TR = P.map(pe => pe.tramos || [[0, pe.cap]]);

/* ---------------------------------------------------------------- estado (se recuerdan el color y el zoom) */
const EST = {modo: "motivo", zoom: "todo", buscar: "", fijado: null, cajon: null, filtro: "todas", texto: ""};
try {
  const g = JSON.parse(localStorage.getItem("planning-taller-web") || "{}");
  if (["motivo", "margen", "material"].includes(g.modo)) EST.modo = g.modo;
  if (["todo", "quincena", "semana"].includes(g.zoom)) EST.zoom = g.zoom;
} catch (e) {}
const guarda = () => { try { localStorage.setItem("planning-taller-web", JSON.stringify({modo: EST.modo, zoom: EST.zoom})); } catch (e) {} };

/* ---------------------------------------------------------------- números y fechas en español */
function num(x, dec = 0) {
  if (x === null || x === undefined || !isFinite(x)) return "—";
  const r = Math.abs(x).toFixed(dec);
  const [ent, fr] = r.split(".");
  return (x < 0 && Number(r) !== 0 ? "−" : "") + ent.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (fr ? "," + fr : "");
}
const plural = (n, uno, varios) => `${num(n)} ${n === 1 ? uno : varios}`;
const hh = (x, dec = 1) => num(x, dec) + " h";
const PLUS = num((FACTOR - 1) * 100, 1);
const MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const SEM = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];
const aFecha = iso => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d, 12); };
const ddmm = iso => iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "—";
const ddmmaa = iso => iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "—";
const largo = iso => { const f = aFecha(iso); return `${SEM[f.getDay()]} ${f.getDate()} ${MES[f.getMonth()]}`; };
const diaSem = iso => SEM[aFecha(iso).getDay()];
const reloj = x => { const m = Math.round((HI + x) * 60); return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; };
// t = horas de plan desde el arranque (8 por día laborable)
const iniDe = t => { const d = Math.min(Math.floor(t / DIA + 1e-9), ND - 1); return {d, r: t - d * DIA}; };
const finDe = t => { let d = Math.floor(t / DIA + 1e-9), r = t - d * DIA; if (r < 1e-6 && d > 0) { d -= 1; r = DIA; } return {d: Math.min(d, ND - 1), r}; };
// horario de cada persona en palabras, y los ratos del día en que no trabaja
function horario(q) {
  const tr = TR[q], pausas = tr.slice(1).map((t, i) => [tr[i][1], t[0]]);
  return `${reloj(tr[0][0])}–${reloj(tr[tr.length - 1][1])}` + (pausas.length ? ` · comida ${pausas.map(([a, b]) => `${reloj(a)}–${reloj(b)}`).join(", ")}` : "");
}
function fueraDe(q) {
  const out = []; let t = 0;
  for (const [a, b] of TR[q]) { if (a - t > 1e-6) out.push([t, a]); t = b; }
  if (DIA - t > 1e-6) out.push([t, DIA]);
  return out;
}
const cuandoIni = t => { const {d, r} = iniDe(t); return `${largo(DIAS[d].iso)} ${reloj(r)}`; };
const cuandoFin = t => { const {d, r} = finDe(t); return `${largo(DIAS[d].iso)} ${reloj(r)}`; };
function diaDe(iso) {           // primer día laborable del plan igual o posterior; -1 si es anterior al arranque, ND si es posterior
  if (iso < DIAS[0].iso) return -1;
  for (let i = 0; i < ND; i++) if (DIAS[i].iso >= iso) return i;
  return ND;
}
function semanaISO(iso) {
  const f = aFecha(iso), t = new Date(Date.UTC(f.getFullYear(), f.getMonth(), f.getDate()));
  const dia = t.getUTCDay() || 7; t.setUTCDate(t.getUTCDate() + 4 - dia);
  return Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / 864e5 + 1) / 7);
}
const SEMANAS = (() => { const s = []; DIAS.forEach((d, i) => { const w = semanaISO(d.iso), u = s[s.length - 1];
  if (u && u.w === w) u.i1 = i; else s.push({w, i0: i, i1: i}); }); return s; })();

/* ---------------------------------------------------------------- el plan, bloque a bloque */
const BLOQ = [];
E.tareas.forEach(t => t.seq.forEach(s => BLOQ.push({t, s, o: ORD.get(t.pedido), p: t.p, d: s.d, a: s.a, b: s.b})));
const SPAN = new Map();
BLOQ.forEach(x => {
  if (!SPAN.has(x.o.pedido)) SPAN.set(x.o.pedido, {ini: Infinity, fin: -Infinity, quien: new Set()});
  const z = SPAN.get(x.o.pedido);
  z.ini = Math.min(z.ini, x.d * DIA + x.a); z.fin = Math.max(z.fin, x.d * DIA + x.b); z.quien.add(x.p);
});
const FIN_NEC = Math.max(...BLOQ.filter(x => !x.o.relleno).map(x => x.d * DIA + x.b));
// tramos: operaciones seguidas de la misma orden, en la misma fila y el mismo día, se dibujan como un solo bloque
const TRAMOS = new Map();
function tramos(xs, fila, pre) {
  const out = [];
  for (const x of xs) {
    const u = out[out.length - 1];
    if (u && u.fila === fila(x) && u.d === x.d && u.o === x.o && Math.abs(u.b - x.a) < 1e-6) { u.b = x.b; u.xs.push(x); }
    else out.push({fila: fila(x), o: x.o, d: x.d, a: x.a, b: x.b, xs: [x]});
  }
  out.forEach((t, i) => { t.id = pre + i; TRAMOS.set(t.id, t); });
  return out;
}
const TP = tramos(BLOQ.slice().sort((u, v) => u.p - v.p || u.d - v.d || u.a - v.a), x => x.p, "p");
const TM = tramos(BLOQ.filter(x => x.s.maq).sort((u, v) => u.s.maq.localeCompare(v.s.maq) || u.d - v.d || u.a - v.a), x => x.s.maq, "m");
// los pedidos comparten el principio: se escribe en fino para que se lean los dígitos que cambian
const PREF = (() => { const ps = E.ordenes.map(o => o.pedido); let k = 0;
  while (ps.every(p => p.length > k + 3 && p[k] === ps[0][k])) k++; return k >= 2 ? ps[0].slice(0, k) : ""; })();
const pedidoHTML = p => PREF && p.startsWith(PREF) ? `<span class="b-pre">${esc(PREF)}</span>${esc(p.slice(PREF.length))}` : esc(p);

const CAT = {cliente: "Para un cliente", stock: "Reposición de stock", relleno: "Relleno: no hace falta ahora"};
const catTxt = o => o.ultimo ? "Bajo pedido: va lo último" : CAT[o.cat];     // bajo pedido sin pedido de cliente
const MARGEN = o => o.relleno ? "relleno" : o.estado !== "plan" ? "fuera" : o.margen === null ? "sinfecha"
  : o.margen < 0 ? "tarde" : o.margen <= 3 ? "justo" : "holgado";
const MATERIAL = o => {
  const t = new Set(o.raiz.map(r => r[0]));
  return t.has("insuficiente") || t.has("sin_semi") ? "falta" : t.has("sin_dato") ? "sindato"
    : (t.has("espera") || t.has("subcontratado")) ? "camino" : "ok";
};
const colorDe = (o, modo = EST.modo) => modo === "motivo" ? "c-" + o.cat : modo === "margen" ? "m-" + MARGEN(o) : "x-" + MATERIAL(o);
const TIPO = {insuficiente: "Falta", espera: "En camino", sin_dato: "Sin dato", sin_semi: "Nadie lo fabrica", subcontratado: "De subcontrata"};
const DESC_MAT = {};
DATOS.desbloqueo.forEach(d => { DESC_MAT[d.art] = d.desc; });
E.ordenes.forEach(o => o.lineas.forEach(l => { DESC_MAT[l[0]] ??= l[1]; }));
const esOT = o => (o.via || "").startsWith("fecha de la orden");
// una orden que acaba en el taller y luego tiene un paso de subcontrata: el margen no cuenta ese paso
const pasoFueraDespues = o => { const i = o.ruta.findIndex(r => r.rec === "SCT"); return i > 0 && o.ruta.slice(0, i).some(r => r.rec !== "SCT") ? o.ruta[i] : null; };

function clienteDe(o, visto = new Set()) {
  if (!o || (o.cat !== "cliente" && !o.bajo_pedido) || visto.has(o.pedido)) return null;
  visto.add(o.pedido);
  const pc = o.pedidos_cliente || [];
  if (pc.length) return (pc.find(x => x.fecha === o.fecha_nec) || pc[0]).cliente;
  if (o.cli && o.cli !== (DATOS.cfg || {}).cliente_stock) return o.cli.replace(/^C\d+\s+/, "");
  const v = o.via || "";
  if (v.startsWith("hereda de la ")) return clienteDe(ORD.get(v.split(" ").pop()), visto);
  return null;
}
function corto(nombre) {
  if (!nombre) return "";
  const ps = nombre.replace(/[.,\-]/g, " ").split(/\s+/).filter(Boolean);
  const w = ps.find(p => p.length > 3) || ps[0];
  return w.charAt(0) + w.slice(1).toLowerCase();
}
function porque(o) {             // de dónde sale la fecha, en corto
  const v = o.via || "";
  if (o.ultimo) return "Bajo pedido: va lo último";
  if (o.relleno) return "Relleno: no hace falta ahora";
  if (v.startsWith("pedido de")) return "Pedido de " + v.slice(10).replace(/ para el .*/, "");
  if (v.startsWith("consumo medio")) return mayus(v.replace("consumo medio", "consumo").replace("(", "").replace(")", ""));
  if (v.startsWith("hereda de la")) return `Lo usa la ${v.split(" ").pop()}`;
  if (esOT(o)) return "Fecha de la OT, sin pedido pendiente";
  return mayus(v);
}
function margenTxt(o, corta = false) {
  const m = o.margen;
  if (m === null) return "";
  if (m < 0) return `${plural(-m, "día", "días")} tarde`;
  if (m === 0) return corta ? "sin margen" : "acaba el mismo día que hace falta";
  return corta ? plural(m, "día", "días") : `${plural(m, "día", "días")} de margen`;
}
const pilotoMargen = o => ({tarde: "rojo", justo: "ambar", holgado: "verde"})[MARGEN(o)] || "gris";
function cierre(p, campo) {      // órdenes unidas por semielaborados en un sentido: deps = lo que usa; sirve = quién lo usa
  const vistos = new Set(), cola = [p];
  while (cola.length) {
    const o = ORD.get(cola.pop()); if (!o) continue;
    for (const q of o[campo] || []) if (q !== p && ORD.has(q) && !vistos.has(q)) { vistos.add(q); cola.push(q); }
  }
  return vistos;
}
const arriba = p => cierre(p, "deps");
const abajo = p => cierre(p, "sirve");
const enlazadas = p => new Set([...arriba(p), ...abajo(p)]);
function stockTxt(st, camino) {
  if (st === null || st === undefined) return "sin dato de stock";
  const ks = Object.entries(st).filter(([, v]) => Math.abs(v) >= 0.5);
  return (ks.length ? ks.map(([k, v]) => `${k} ${num(v)}`).join(" · ") : "0 en todos los almacenes")
    + (camino ? ` · en camino ${num(camino)}` : " · nada en camino");
}
const ORDEN_AVISO = ["insuficiente", "sin_semi", "sin_dato", "espera", "subcontratado"];
function materialCorto(o) {
  const r = o.raiz.slice().sort((a, b) => ORDEN_AVISO.indexOf(a[0]) - ORDEN_AVISO.indexOf(b[0]));
  if (!r.length) return "";
  const [tipo, art] = r[0];
  const via = o.directos.some(d => d.art === art && d.tipo !== "dependencia") ? "" : " (en un semielaborado)";
  return `${TIPO[tipo] || tipo} ${art}${DESC_MAT[art] ? " · " + DESC_MAT[art] : ""}${via}${r.length > 1 ? ` · y ${r.length - 1} más` : ""}`;
}
function huecos(q) {             // ratos sin tarea dentro de la jornada de cada persona (sus tramos de trabajo)
  const out = [];
  for (let d = 0; d < ND; d++) {
    const iv = BLOQ.filter(x => x.p === q && x.d === d).map(x => [x.a, x.b]).sort((u, v) => u[0] - v[0]);
    for (const [ta, tb] of TR[q]) {
      let t = ta;
      for (const [a, b] of iv) { if (b <= ta + 1e-6 || a >= tb - 1e-6) continue; if (a - t > 0.05) out.push({d, a: t, b: a}); t = Math.max(t, b); }
      if (tb - t > 0.05) out.push({d, a: t, b: tb});
    }
  }
  return out;
}
function finalLibre(q) {         // lo que queda sin tarea al final del plan, desde el último bloque de la persona
  const cap = P[q].cap, bs = BLOQ.filter(x => x.p === q);
  if (!bs.length) return {d: -1, r: 0, parcial: 0, enteros: ND, h: cap * ND};
  const {d, r} = finDe(Math.max(...bs.map(x => x.d * DIA + x.b)));
  const parcial = suma(TR[q].map(([a, b]) => Math.max(0, b - Math.max(a, r)))), enteros = ND - 1 - d;
  return {d, r, parcial, enteros, h: parcial + enteros * cap};
}
const FC = (() => {              // fechas de cliente: taller y subcontrata
  const g = new Map();
  E.ordenes.filter(o => o.cat === "cliente" && o.fecha_nec).forEach(o => { if (!g.has(o.fecha_nec)) g.set(o.fecha_nec, []); g.get(o.fecha_nec).push(o); });
  return [...g.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([iso, os]) => {
    const taller = os.filter(o => o.estado === "plan"), fuera = os.filter(o => o.estado !== "plan");
    const ms = taller.map(o => o.margen).filter(m => m !== null);
    const peor = ms.length ? Math.min(...ms) : null;
    const lamp = peor !== null && peor < 0 ? "rojo" : (peor !== null && peor <= 3) || fuera.length ? "ambar" : "verde";
    const nombres = [...new Set(os.map(o => clienteDe(o)).filter(Boolean))];
    return {iso, os, taller, fuera, peor, lamp, nombres, i: diaDe(iso), ot: os.every(esOT),
            nombre: nombres.length ? corto(nombres[0]) + (nombres.length > 1 ? ` +${nombres.length - 1}` : "") : ""};
  });
})();
function coinciden(q) {
  const t = norm(q.trim()), s = new Set();
  if (!t) return s;
  E.ordenes.forEach(o => {
    const campos = [o.pedido, o.ot, o.art, o.desc, o.cli, clienteDe(o), ...o.ruta.map(r => r.op), ...o.ruta.map(r => r.rec)];
    if (campos.some(v => norm(v).includes(t))) s.add(o.pedido);
  });
  return s;
}

/* ---------------------------------------------------------------- librea: barras «///», banderas y el día de hoy */
const BARRAS = `<svg class="barras" viewBox="0 0 26 16" aria-hidden="true"><path d="M6 0h5L5 16H0z"/><path d="M14 0h5l-6 16H8z"/><path class="hv" d="M22 0h4l-6 16h-4z"/></svg>`;
function banderaIc(tipo) {       // roja, amarilla, verde, box (naranja) o cuadros (la meta)
  const tela = tipo === "cuadros"
    ? `<rect class="fondo" x="2" y="1" width="9.5" height="7"/><path class="cuadro" d="M2 1h3.17v3.5H2zM8.33 1h3.17v3.5H8.33zM5.17 4.5h3.16V8H5.17z"/>`
    : `<path class="tela" d="M2 1h9.5v7H2z"/>`;
  return `<svg class="bandera-ic ic--${tipo}" viewBox="0 0 12 14" aria-hidden="true"><path class="asta" d="M1.2.5v13"/>${tela}</svg>`;
}
const LAMPARA = {rojo: "roja", ambar: "amarilla", verde: "verde", box: "box", gris: "verde"};
// hoy, en el calendario de quien mira: su columna va en amarillo alta visibilidad
// «hoy» es la fecha de los datos del plan (en la demo, la del ejemplo); con DATOS.hoy_real se usaría la del día
const HOY_ISO = DATOS.hoy_real ? (() => { const f = new Date(); return `${f.getFullYear()}-${String(f.getMonth() + 1).padStart(2, "0")}-${String(f.getDate()).padStart(2, "0")}`; })() : DATOS.hoy;
const I_HOY = DIAS.findIndex(d => d.iso === HOY_ISO);
// cuánto queda para una fecha, en días naturales desde hoy: «hoy», «mañana», «en 4 días» o, si ya pasó, «hace 2 días»
function plazo(iso) {
  const n = Math.round((aFecha(iso) - aFecha(HOY_ISO)) / 864e5);
  const t = n === 0 ? "hoy" : n === 1 ? "mañana" : n > 1 ? `en ${num(n)} días` : `hace ${plural(-n, "día", "días")}`;
  return `<b class="plazo${n === 0 ? " plazo--hoy" : n < 0 ? " plazo--pasado" : ""}">${t}</b>`;
}
// distintivo: un código de recurso o de máquina (LASER, COST, EMBALAJE…) como placa
const dist = c => `<span class="dist">${esc(c)}</span>`;
const distCli = c => `<span class="dist dist--cli" title="${esc(c)}">${esc(c)}</span>`;   // el cliente, en placa

/* ---------------------------------------------------------------- iconos (trazo propio, sin librerías) */
const ICO = {
  lupa: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="7" cy="7" r="4.6"/><path d="m10.4 10.4 3.6 3.6" stroke-linecap="round"/></svg>`,
  cerrar: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/></svg>`,
  chev: `<svg class="chev" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg>`,
  imprimir: `<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 6V2h7v4M4.5 11.5h-2V6h11v5.5h-2"/><path d="M4.5 9.5h7V14h-7z"/></svg>`,
};
const piloto = (color, on = true, aro = false, extra = "") => `<i class="piloto piloto--${color}${on ? " on" : ""}${aro ? " piloto--aro" : ""}${extra}" aria-hidden="true"></i>`;

/* ================================================================= cabecera y navegación */
function huecosAntesDelUltimo() {   // la regla que manda: horas de jornada sin tarea antes del último día
  return suma(P.map((pe, q) => suma(huecos(q).filter(l => l.d < ND - 1).map(l => l.b - l.a))));
}
function pintaCabecera() {
  const taller = E.ordenes.filter(o => o.estado === "plan");
  const tarde = taller.filter(o => o.margen !== null && o.margen < 0);
  const festivos = (DATOS.reglas || {}).festivos || [];
  const dn = DIAS[E.span_nec - 1];
  const justas = taller.filter(o => !o.relleno && o.margen !== null && o.margen >= 0).sort((a, b) => a.margen - b.margen);
  const justa = justas[0];
  const mat = DATOS.desbloqueo;
  const primera = mat.map(d => d.primera_iso).filter(Boolean).sort()[0];
  const hu = huecosAntesDelUltimo();
  const cs = [
    {href: "#/planning", lab: "Lo necesario acaba", ic: "cuadros", v: ddmm(dn.iso), voz: largo(dn.iso),
     sub: `${diaSem(dn.iso)} · día ${E.span_nec} de ${E.span}`,
     tit: justa ? `Lo necesario acaba el ${largo(dn.iso)}. La más justa, ${justa.pedido}, acaba con ${margenTxt(justa)}.` : ""},
    {href: tarde.length === 1 ? `#/${RUTA.pag}?o=${tarde[0].pedido}` : "#/ordenes", lab: "Tarde", ic: tarde.length ? "roja" : "verde",
     v: String(tarde.length), cls: tarde.length ? "mk--roja" : "",
     sub: tarde.length ? tarde.slice(0, 2).map(o => `${o.pedido} ${corto(clienteDe(o))}`).join(" · ") + (tarde.every(esOT) ? " · fecha de OT" : "") : "ninguna orden",
     tit: tarde.length ? (tarde.every(esOT) ? "Tarde solo contra la fecha de la OT: el cliente no tiene pedido pendiente" : "") : ""},
    {href: "#/personas", lab: "Huecos", ic: hu >= 0.5 ? "amarilla" : "verde", v: num(hu, 1), u: "h", voz: `${num(hu, 1)} horas`,
     sub: "antes del último día", tit: "Horas de jornada sin tarea antes del último día. La regla que manda: todo el mundo hace su jornada entera."},
    {href: "#/material", lab: "Material", ic: "box", v: String(mat.length), cls: mat.length ? "mk--box" : "",
     sub: primera ? `llamadas · la 1.ª, ${ddmm(primera)}` : "ninguna llamada", tit: "Material que hay que tener antes de que empiece cada orden"},
    {href: "#/planning", lab: "Días", ic: "verde", v: String(E.span), voz: plural(E.span, "día", "días"),
     sub: `${ddmm(DIAS[0].iso)} → ${ddmm(DIAS[ND - 1].iso)}`,
     tit: `Días laborables del plan, de lunes a viernes, del ${largo(DIAS[0].iso)} al ${largo(DIAS[ND - 1].iso)}${festivos.length ? `, sin ${lista(festivos.map(f => `el ${ddmm(f)}`))} (festivo)` : ""}`},
  ];
  $("#cab-dyn").innerHTML = `<div class="cab-tit">
      <span class="cab-titulo">Planning del taller ${BARRAS}</span>
      <span class="cab-meta">${largo(DIAS[0].iso)} → ${largo(DIAS[ND - 1].iso)} · datos del ${esc(DATOS.datos_del)}</span></div>
    <div class="marcadores">${cs.map(c => `<a class="mk${c.cls ? " " + c.cls : ""}" href="${c.href}"${c.tit ? ` title="${esc(c.tit)}"` : ""}
        aria-label="${esc(`${c.lab}: ${c.voz || c.v}. ${c.sub}`)}">
      <span class="mk-lab">${banderaIc(c.ic)}${esc(c.lab)}</span><span class="mk-v" aria-hidden="true">${esc(c.v)}${c.u ? `<small>${c.u}</small>` : ""}</span>
      <span class="mk-sub" aria-hidden="true">${esc(c.sub)}</span></a>`).join("")}</div>`;
}
const PAGS = [["planning", "Planning"], ["ordenes", "Órdenes"], ["nuevas", "Órdenes nuevas"], ["material", "Material"], ["personas", "Personas"], ["maquinas", "Máquinas"], ["reglas", "Reglas"]];
function pintaNav() {
  $("#nav").innerHTML = `<div class="nav-pestanas">${PAGS.map(([k, t]) => `<a href="#/${k}"${k === RUTA.pag ? ' aria-current="page"' : ""}>${t}${
      k === "material" && DATOS.desbloqueo.length ? `<span class="nav-cuenta">${DATOS.desbloqueo.length}<span class="vh"> llamadas</span></span>` : ""}</a>`).join("")}</div>
    <div class="nav-extra"><span class="nav-datos">Generado el ${esc(DATOS.generado)}</span></div>`;
  const n = $(".nav-pestanas");
  const mira = () => n.classList.toggle("desborda", n.scrollWidth > n.clientWidth + n.scrollLeft + 2);
  n.addEventListener("scroll", mira, {passive: true}); mira();
}

/* ================================================================= el tablero (Gantt) */
function pips(o) {
  const m = MATERIAL(o), tarde = MARGEN(o) === "tarde";
  if (m === "ok" && !tarde) return "";
  return `<span class="b-pips" aria-hidden="true">${m !== "ok" ? `<i class="b-aviso b-aviso--${m}"></i>` : ""}${tarde ? `<i class="b-aviso b-aviso--tarde"></i>` : ""}</span>`;
}
function bloque(t, pie) {
  const o = t.o, ops = [...new Set(t.xs.map(x => x.s.op))];
  const quien = lista([...new Set(t.xs.map(x => P[x.p].nombre))]);
  const avisos = [MARGEN(o) === "tarde" ? margenTxt(o) : "", MATERIAL(o) !== "ok" ? "aviso de material: " + materialCorto(o) : ""].filter(Boolean);
  const voz = `Orden ${o.pedido}, ${catTxt(o).split(":")[0].toLowerCase()}. ${lista(ops)}. ${quien}, ${largo(DIAS[t.d].iso)} de ${reloj(t.a)} a ${reloj(t.b)}.${avisos.length ? " " + mayus(avisos.join("; ")) + "." : ""}`;
  const pp = pips(o);
  return `<button type="button" class="blk ${colorDe(o)}${o.ultimo ? " ult" : ""}${pp ? " con-pip" : ""}" data-orden="${esc(o.pedido)}" data-t="${t.id}" style="--d:${t.d};--a:${t.a};--b:${t.b}"
    aria-label="${esc(voz)}"><span class="b-in"><span class="b-ped">${pedidoHTML(o.pedido)}</span><span class="b-op">${esc(ops[0])}${ops.length > 1 ? ` +${ops.length - 1}` : ""}</span><span class="b-h">${pie === "quien" ? esc(quien) : `${reloj(t.a)}–${reloj(t.b)}`}</span></span>${pp}</button>`;
}
function cabeceraTablero(tipo) {
  let h = `<div class="g-fila g-sem"><div class="g-lab g-lab--peq"><span>${tipo === "personas" ? "Persona" : "Máquina"}</span></div><div class="g-pista">${
    SEMANAS.map(s => `<span class="g-semana" style="--d:${s.i0};--n:${s.i1 - s.i0 + 1}"><span class="g-sem-larga">Semana</span><span class="g-sem-corta">Sem.</span> ${s.w}<em>${ddmm(DIAS[s.i0].iso)} – ${ddmm(DIAS[s.i1].iso)}</em></span>`).join("")}</div></div>`;
  h += `<div class="g-fila g-dias"><div class="g-lab g-lab--peq"><span>${tipo === "personas" ? "Jornada" : "Horas de reloj"}</span></div><div class="g-pista">${
    DIAS.map((d, i) => { const f = aFecha(d.iso); return `<span class="g-dia${i === I_HOY ? " hoy" : ""}" style="--d:${i}"${i === I_HOY ? ' title="Hoy"' : ""}><span class="g-dsem">${i === I_HOY ? "hoy" : diaSem(d.iso)}</span><b>${f.getDate()}</b><span class="g-dmes">${MES[f.getMonth()]}</span></span>`; }).join("")}</div></div>`;
  if (tipo === "personas") {
    const banderas = FC.map(g => {
      const x = g.i < 0 ? 0 : Math.min(g.i, ND) * DIA;
      const izq = g.i >= ND || (g.i >= 0 && x / (ND * DIA) > 0.84);
      const voz = `Hace falta el ${ddmm(g.iso)} para ${lista(g.nombres) || "un cliente"}: ${plural(g.os.length, "orden", "órdenes")}`;
      return `<button type="button" class="bandera${g.i < 0 ? " bandera--antes" : ""}${izq ? " bandera--izq" : ""}" style="--x:${x}" data-fija="${g.iso}"
        aria-pressed="${!!(EST.fijado && EST.fijado.clave === g.iso)}" aria-label="${esc(voz)}">${banderaIc(LAMPARA[g.lamp])}${ddmm(g.iso)}<span class="band-nom"> ${esc(g.nombre)}</span></button>`;
    }).join("");
    h += `<div class="g-fila g-marcas"><div class="g-lab"><span>Hace falta para el cliente</span></div><div class="g-pista">
      <span class="tramo-relleno" style="--x:${FIN_NEC}" title="Después de la meta, solo relleno: lo que no hace falta ahora"><span class="tr-larga">Solo relleno</span><span class="tr-corta">Relleno</span></span>
      <span class="marca-nec" style="--x:${FIN_NEC}">${banderaIc("cuadros")}Meta: lo necesario acaba <small>${cuandoFin(FIN_NEC)}</small></span>${banderas}</div></div>`;
  }
  return h;
}
function capaFondo(tipo) {
  let h = I_HOY >= 0 ? `<i class="hoy-col" style="--d:${I_HOY}"></i>` : "";
  for (let d = 1; d < ND; d++) h += `<i class="l${SEMANAS.some(s => s.i0 === d) ? " l--sem" : ""}" style="--x:${d * DIA}"></i>`;
  for (let d = 0; d < ND; d++) for (let k = 1; k < DIA; k++) if ((HI + k) % 2 === 0) h += `<i class="l l--hora" style="--x:${d * DIA + k}"></i>`;
  if (tipo === "personas") h += `<i class="despues-nec" style="--x:${FIN_NEC}"></i>`;
  return `<div class="g-capa" aria-hidden="true">${h}</div>`;
}
function capaSup(tipo) {
  if (tipo !== "personas") return "";
  let h = `<i class="meta-cuadros" style="--x:${FIN_NEC}"></i>`;
  FC.forEach(g => { if (g.i >= 0 && g.i < ND) h += `<i class="l l--fecha${g.lamp === "rojo" ? " rojo" : ""}" style="--x:${g.i * DIA}"></i>`; });
  return `<div class="g-capa-sup" aria-hidden="true">${h}</div>`;
}
function filasPersonas() {
  return P.map((pe, q) => {
    const libres = huecos(q), tLibre = suma(libres.filter(l => l.d < ND - 1).map(l => l.b - l.a));   // el último día se acaba el trabajo
    let pista = "";
    // fuera de jornada: gris; el día de hoy, amarillo translúcido (el gris sobre la columna de hoy salía oliva)
    for (let d = 0; d < ND; d++) for (const [a, b] of fueraDe(q)) pista += `<i class="g-fuera${d === I_HOY ? " g-fuera--hoy" : ""}" style="--d:${d};--a:${a};--b:${b}"></i>`;
    pista += libres.map(l => `<span class="g-libre" style="--d:${l.d};--a:${l.a};--b:${l.b}"><span class="g-libre-t">sin tarea</span></span>`).join("");
    pista += TP.filter(t => t.fila === q).map(t => bloque(t)).join("");
    // el dorsal es el número de carrera: las horas de fabricación al día, grande, con la «h» pequeña
    return `<div class="g-fila persona"><div class="g-lab g-lab--piloto"><i class="dorsal${pe.cap < 8 ? " dorsal--4" : ""}" title="${capTxt(pe)} h de fabricación al día">${capTxt(pe)}<small>h</small></i>
      <div class="g-lab-txt"><b>${esc(pe.nombre)}</b><span title="${esc(horario(q))}">${esc(horario(q).split(" · ")[0])}</span>
      <span class="${tLibre >= 0.05 ? "g-lab-libre" : "g-lab-ok"}">${tLibre >= 0.05 ? `${hh(tLibre)} de huecos` : "jornada completa"}</span></div></div><div class="g-pista">${pista}</div></div>`;
  }).join("");
}
function filaSct() {
  const sct = E.ordenes.filter(o => o.estado === "subcontratada");
  if (!sct.length) return "";
  const conFecha = sct.filter(o => o.fecha_nec), sinFecha = sct.filter(o => !o.fecha_nec);
  const despues = conFecha.filter(o => diaDe(o.fecha_nec) >= ND);
  const grupos = new Map();
  conFecha.filter(o => diaDe(o.fecha_nec) < ND).forEach(o => { const k = Math.max(-1, diaDe(o.fecha_nec));
    if (!grupos.has(k)) grupos.set(k, []); grupos.get(k).push(o); });
  const marcas = [...grupos.entries()].sort((a, b) => a[0] - b[0]).map(([i, os]) => {
    const uno = os.length === 1 ? os[0] : null, cli = uno ? clienteDe(uno) : null;
    const txt = uno ? `${pedidoHTML(uno.pedido)}${cli ? `<span class="sct-cli">${esc(corto(cli))}</span>` : ""}` : `${os.length} órdenes`;
    const voz = `Subcontrata: ${os.map(o => `${o.pedido}${clienteDe(o) ? " de " + corto(clienteDe(o)) : ""}, hace falta el ${ddmm(o.fecha_nec)}`).join("; ")}`;
    return `<button type="button" class="sct${i < 0 ? " sct--antes" : ""}${os.some(o => o.cat === "cliente") ? " sct--cliente" : ""}" style="--x:${Math.max(0, i) * DIA}"
      data-sct="${os.map(o => esc(o.pedido)).join(",")}" aria-label="${esc(voz)}">${txt}</button>`;
  }).join("");
  const resto = [despues.length ? `${despues.length} más tarde` : "", sinFecha.length ? `${sinFecha.length} sin fecha` : ""].filter(Boolean).join(" · ");
  return `<div class="g-fila g-sct"><div class="g-lab"><b class="g-lab-sct">Subcontrata · ${sct.length}</b><span>${resto || "por fecha"}</span></div><div class="g-pista">${marcas}</div></div>`;
}
function filaLibres() {
  const porDia = DIAS.map((_, d) => suma(P.map((pe, q) => Math.max(0, pe.cap - E.carga[q][d]))));
  return `<div class="g-fila g-libres"><div class="g-lab"><span>Horas sin tarea</span></div><div class="g-pista">${porDia.map((h, d) =>
    `<span class="libre-dia${h >= 0.25 ? " hay" : ""}" style="--d:${d}">${h >= 0.05 ? `${num(h, h < 10 ? 1 : 0)}<span class="libre-dia-u">&nbsp;h</span>` : "—"}</span>`).join("")}</div></div>`;
}
const horasMaq = (m, soloNec = false) => suma(BLOQ.filter(x => x.s.maq === m && (!soloNec || !x.o.relleno)).map(x => x.s.h));
const MAQS = Object.keys(E.maquinas).sort((a, b) => (b === E.cuello) - (a === E.cuello) || horasMaq(b) - horasMaq(a));
function filasMaquinas() {
  return MAQS.map(m => {
    const res = E.tareas.filter(t => t.maqs.includes(m)).map(t => ({i: t.dias[0].d * DIA + t.dias[0].a, f: t.dias[t.dias.length - 1].d * DIA + t.dias[t.dias.length - 1].b}));
    const pista = res.map(r => `<i class="g-reserva" style="--i:${r.i};--f:${r.f}"></i>`).join("")
      + TM.filter(t => t.fila === m).map(t => bloque(t, "quien")).join("");
    return `<div class="g-fila maquina"><div class="g-lab"><b>${piloto(m === E.cuello ? "ambar" : "verde")}${esc(m)}</b><span>${hh(horasMaq(m))} de reloj</span>${m === E.cuello ? `<span class="g-lab-cuello">cuello de botella</span>` : ""}</div><div class="g-pista">${pista}</div></div>`;
  }).join("");
}
function tablero(tipo) {
  return `<div class="g-cuadro">${capaFondo(tipo)}${cabeceraTablero(tipo)}${tipo === "personas" ? filasPersonas() + filaSct() + filaLibres() : filasMaquinas()}${capaSup(tipo)}</div>`;
}
function colocaBanderas(g) {     // banderas que se pisan: primero sin el nombre; si aún se pisan, al carril de arriba
  const fs = $$(".bandera", g);
  fs.forEach(f => f.classList.remove("bandera--corta", "bandera--alta"));
  fs.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
  let fin = -Infinity;
  for (const f of fs) {
    let r = f.getBoundingClientRect();
    if (r.left < fin + 4) { f.classList.add("bandera--corta"); r = f.getBoundingClientRect(); }
    if (r.left < fin + 4) { f.classList.add("bandera--alta"); continue; }
    fin = r.right;
  }
}
function ajustaTableros() {
  $$(".gantt").forEach(g => {
    const cs = getComputedStyle(g);
    const namew = parseFloat(cs.getPropertyValue("--namew")) || 184;
    const hwAntes = parseFloat(g.style.getPropertyValue("--hw")) || 0;
    const t0 = hwAntes ? g.scrollLeft / hwAntes : 0;
    const w = g.clientWidth - namew - 2;
    const dias = EST.zoom === "semana" ? 5 : EST.zoom === "quincena" ? 10 : ND;
    const hw = Math.max(EST.zoom === "todo" ? 4 : 7, w / (Math.min(dias, ND) * DIA));
    g.style.setProperty("--nd", ND);
    g.style.setProperty("--dia", DIA);
    g.style.setProperty("--hw", hw.toFixed(3) + "px");
    g.dataset.modo = EST.modo;
    g.classList.toggle("fino", hw < 15);
    if (hwAntes && Math.abs(hwAntes - hw) > 0.01) g.scrollLeft = t0 * hw;
    colocaBanderas(g);
  });
}

/* ---------------------------------------------------------------- resaltar una orden en el tablero */
function baseFoco() {
  if (EST.cajon) return {foco: new Set([EST.cajon]), rel: enlazadas(EST.cajon)};
  if (EST.fijado) return {foco: EST.fijado.pedidos, rel: EST.fijado.rel || null};
  if (EST.buscar.trim()) return {foco: coinciden(EST.buscar), rel: null};
  return null;
}
function marca(f) {
  $$(".gantt").forEach(g => {
    g.classList.toggle("con-foco", !!f);
    $$(".blk", g).forEach(b => {
      const p = b.dataset.orden;
      b.classList.toggle("foco", !!f && f.foco.has(p));
      b.classList.toggle("rel", !!f && !!f.rel && f.rel.has(p) && !f.foco.has(p));
    });
  });
}
const aplicaFoco = tmp => marca(tmp || baseFoco());
function sincronizaBanderas() {
  $$(".bandera").forEach(b => b.setAttribute("aria-pressed", String(!!(EST.fijado && EST.fijado.clave === b.dataset.fija))));
}

/* ================================================================= tooltip */
const TIP = $("#tip");
let tipUltimo = 0, tipTimer = 0, tipXY = [0, 0], sobre = null;
function lineaFecha(o) {
  if (o.ultimo) return `<div class="t-l">${piloto("gris")}Bajo pedido, sin pedido de cliente: va lo último</div>`;
  if (o.relleno) return `<div class="t-l">${piloto("gris")}Relleno: no hace falta ahora</div>`;
  if (!o.fecha_nec) return "";
  const fuera = pasoFueraDespues(o);
  return `<div class="t-l">${piloto(o.estado === "plan" ? pilotoMargen(o) : "ambar")}Hace falta el ${ddmm(o.fecha_nec)}${o.margen !== null ? " · " + margenTxt(o) : o.estado !== "plan" ? " · va entera a subcontrata" : ""}${fuera ? " · sin contar el paso en subcontrata" : ""}</div>`;
}
function tipTramo(t) {
  const o = t.o, quien = lista([...new Set(t.xs.map(x => P[x.p].nombre))]);
  const ops = t.xs.map(x => `<div class="t-paso"><b>${esc(x.s.op)}</b> ${dist(x.s.rec)}${x.s.maq && x.s.maq !== x.s.rec ? " " + dist(x.s.maq) : ""} <span class="t-m">${reloj(x.a)}–${reloj(x.b)} · ${hh(x.s.h, 2)}</span></div>`).join("");
  const mat = MATERIAL(o) !== "ok" ? `<div class="t-l">${piloto(MATERIAL(o) === "sindato" ? "gris" : "box", true, MATERIAL(o) !== "falta")}${esc(materialCorto(o))}</div>` : "";
  return `<div class="tip-cab"><b>${esc(o.pedido)}</b><span>prioridad ${o.rank} · ${esc(catTxt(o).split(":")[0].toLowerCase())}</span></div>
    <div class="t-art">${esc(o.art)} · ${esc(o.desc)} · ${num(o.cant)} uds</div>
    <div class="t-op">${esc(quien)} · ${largo(DIAS[t.d].iso)} · horas de reloj${ops}</div>${lineaFecha(o)}${mat}`;
}
function tipSct(pedidos) {
  const os = pedidos.split(",").map(p => ORD.get(p)).filter(Boolean);
  return `<div class="tip-cab"><b>Subcontrata</b><span>${plural(os.length, "orden", "órdenes")}</span></div>` + os.map(o => {
    const sale = [...arriba(o.pedido)].filter(q => ORD.get(q).estado === "plan");
    const espera = [...abajo(o.pedido)].filter(q => ORD.get(q).estado === "plan");
    const cli = clienteDe(o);
    return `<div class="t-op"><b>${esc(o.pedido)}</b> · ${esc(o.desc)}${cli ? ` · ${esc(cli)}` : ""}<br><span class="t-m">${o.fecha_nec ? `Hace falta el ${ddmm(o.fecha_nec)}; no se sabe cuánto tarda fuera` : "Sin fecha: no hace falta ahora"}${
      sale.length ? `<br>El semielaborado sale del taller: ${sale.map(q => `${esc(q)} (acaba ${ddmm(DIAS[finDe(SPAN.get(q).fin).d].iso)})`).join(", ")}` : ""}${
      espera.length ? `<br>Lo espera en el taller: ${espera.map(esc).join(", ")}` : ""}</span></div>`;
  }).join("");
}
function tipBandera(iso) {
  const g = FC.find(x => x.iso === iso);
  if (!g) return "";
  return `<div class="tip-cab"><b>${ddmm(iso)}</b><span>${esc(g.nombres.join(" · "))}</span></div>` + g.os.map(o =>
    `<div class="t-l">${piloto(o.estado === "plan" ? pilotoMargen(o) : "ambar")}${esc(o.pedido)} · ${esc(o.desc)} · ${o.estado === "plan" ? margenTxt(o) : "va entera a subcontrata"}</div>`).join("")
    + (g.ot ? `<div class="t-op t-m">Es la fecha de la OT: el cliente no tiene pedido pendiente.</div>` : "");
}
function muestraTip(html, x, y, alMomento) {
  TIP.innerHTML = html;
  TIP.classList.toggle("al-momento", !!alMomento);
  TIP.classList.add("ver");
  colocaTip(x, y);
}
function colocaTip(x, y) {
  tipXY = [x, y];
  const r = TIP.getBoundingClientRect();
  let l = x + 16, t = y + 18;
  if (l + r.width > innerWidth - 10) l = x - r.width - 14;
  if (t + r.height > innerHeight - 10) t = y - r.height - 14;
  TIP.style.transform = `translate(${Math.max(8, Math.round(l))}px,${Math.max(8, Math.round(t))}px)`;
}
function escondeTip() { clearTimeout(tipTimer); if (TIP.classList.contains("ver")) tipUltimo = performance.now(); TIP.classList.remove("ver"); }
function contenidoTip(el) {
  if (el.classList.contains("blk")) return tipTramo(TRAMOS.get(el.dataset.t));
  if (el.dataset.sct) return tipSct(el.dataset.sct);
  if (el.dataset.fija) return tipBandera(el.dataset.fija);
  return "";
}
function programaTip(el, x, y) {
  clearTimeout(tipTimer);
  const html = contenidoTip(el); if (!html) return;
  const seguido = performance.now() - tipUltimo < 400 || TIP.classList.contains("ver");
  tipXY = [x, y];
  if (seguido) muestraTip(html, x, y, true);
  else tipTimer = setTimeout(() => muestraTip(html, tipXY[0], tipXY[1], false), 110);
}
function focoDe(el) {            // qué se ilumina al pasar por un elemento del tablero
  if (el.classList.contains("blk")) { const p = el.dataset.orden; return {foco: new Set([p]), rel: enlazadas(p)}; }
  if (el.dataset.fija) { const g = FC.find(x => x.iso === el.dataset.fija);
    return g ? {foco: new Set(g.os.map(o => o.pedido)), rel: new Set(g.os.flatMap(o => [...enlazadas(o.pedido)]))} : null; }
  if (el.dataset.sct) { const ps = el.dataset.sct.split(",");
    return {foco: new Set(ps.flatMap(p => [...arriba(p)])), rel: new Set(ps.flatMap(p => [...abajo(p)]))}; }
  return null;
}

/* ================================================================= página: Planning */
function leyenda(tipo = "personas") {
  const taller = E.ordenes.filter(o => o.estado === "plan");
  const n = f => `${taller.filter(f).length} en el taller`;
  const L = {
    motivo: [["c-cliente", "Para un cliente", n(o => o.cat === "cliente")], ["c-stock", "Reposición de stock", n(o => o.cat === "stock")],
             ["c-relleno", "Relleno: no hace falta ahora", n(o => o.cat === "relleno")]],
    margen: [["m-tarde", "Tarde", n(o => MARGEN(o) === "tarde")], ["m-justo", "Justa: 3 días o menos", n(o => MARGEN(o) === "justo")],
             ["m-holgado", "Con margen", n(o => MARGEN(o) === "holgado")], ["m-relleno", "Relleno", n(o => o.relleno)]],
    material: [["x-falta", "Falta material", n(o => MATERIAL(o) === "falta")], ["x-camino", "En camino o en subcontrata", n(o => MATERIAL(o) === "camino")],
               ["x-sindato", "Sin dato de stock", n(o => MATERIAL(o) === "sindato")], ["x-ok", "Sin aviso", n(o => MATERIAL(o) === "ok")]],
  }[EST.modo];
  const extra = [];
  if (EST.modo !== "material") extra.push(`<span class="ley"><i class="ley-pip b-aviso b-aviso--falta"></i><i class="ley-pip b-aviso b-aviso--camino"></i>Aviso de material</span>`);
  if (EST.modo !== "margen" && E.ordenes.some(o => MARGEN(o) === "tarde")) extra.push(`<span class="ley"><i class="ley-pip b-aviso b-aviso--tarde"></i>Tarde</span>`);
  return `<div class="leyenda">${L.map(([c, t, k]) => `<span class="ley"><i class="sw ${c}"></i>${t}<em>${k}</em></span>`).join("")}${extra.join("")}${tipo === "personas"
    ? `<span class="ley"><i class="sw sw-libre"></i>Sin tarea</span><span class="ley"><i class="sw sw-fuera"></i>Fuera de jornada</span><span class="ley"><i class="sw sw-meta"></i>Meta: acaba lo necesario</span>`
    : `<span class="ley"><i class="sw sw-reserva"></i>Máquina reservada para la orden</span>`}</div>`;
}
function estadoResalte() {
  if (EST.cajon) return "";
  if (EST.fijado) return `<span class="resalte">${EST.fijado.texto}<button type="button" class="enlace" data-accion="quitar">Quitar</button></span>`;
  if (EST.buscar.trim()) {
    const s = coinciden(EST.buscar), k = s.size, enT = [...s].filter(p => SPAN.has(p)).length;
    return `<span class="resalte">${k ? `<b>${k}</b> ${k === 1 ? "orden coincide" : "órdenes coinciden"} con «${esc(EST.buscar.trim())}»${k !== enT ? ` · ${enT} en el taller` : ""}` : `Ninguna orden coincide con «${esc(EST.buscar.trim())}»`}
      <button type="button" class="enlace" data-accion="limpiar">Borrar</button></span>`;
  }
  return "";
}
const pintaEstado = () => { const el = $("#pl-estado"); if (el) el.innerHTML = leyenda(RUTA.pag === "maquinas" ? "maquinas" : "personas") + estadoResalte(); };
function segmentado(clave, etiqueta, opciones, actual) {
  return `<div class="seg" role="group" aria-label="${esc(etiqueta)}"><span class="seg-lab" aria-hidden="true">${esc(etiqueta)}</span>${
    opciones.map(([v, t]) => `<button type="button" data-${clave}="${v}" aria-pressed="${v === actual}">${esc(t)}</button>`).join("")}</div>`;
}
function textoLibre(q) {         // cómo se queda sin tarea cada persona, en palabras
  const pe = P[q], hs = E.carga[q], tot = pe.cap * ND - suma(hs);
  if (tot < 0.5) return {t: "Jornada entera todos los días", d: ""};
  const f = finalLibre(q);
  let t, d, alFinal;
  if (f.enteros > 0 && f.parcial < 1) {          // acaba al final de un día (o casi): se cuenta por días
    alFinal = f.enteros * pe.cap;
    t = `${plural(f.enteros, "día", "días")} sin tarea al final`;
    d = `del ${largo(DIAS[f.d + 1].iso)} al ${largo(DIAS[ND - 1].iso)}`;
  } else if (f.h >= 0.5) {
    alFinal = f.h;
    t = `Sin tarea desde el ${largo(DIAS[f.d].iso)} a las ${reloj(f.r)}`;
    d = `${hh(f.h)} al final${f.enteros ? `, con ${plural(f.enteros, "día entero", "días enteros")}` : ""}`;
  } else { alFinal = 0; t = `${hh(tot)} sin tarea en total`; d = "en ratos sueltos"; }
  const sueltas = tot - alFinal;
  if (alFinal && sueltas >= 0.5) d += ` · y ${hh(sueltas)} sueltas antes`;
  return {t, d};
}
function lectura() {
  const fc = FC.map(g => {
    const peor = g.taller.length ? g.taller.reduce((a, o) => ((o.margen ?? 99) < (a.margen ?? 99) ? o : a)) : null;
    const col = peor ? pilotoMargen(peor) : "ambar";
    return `<li><span class="f">${ddmm(g.iso)}<small>${g.i < 0 ? "ya pasó" : diaSem(g.iso)}</small></span><span class="q">
      <b>${esc(g.nombres.join(" · ") || "Cliente")}</b>
      <span>${g.os.map(o => `<button type="button" class="enlace" data-orden="${esc(o.pedido)}">${esc(o.pedido)}</button>`).join(" · ")}</span>
      ${peor ? `<span class="estado-l ${col}">${piloto(col)}${g.taller.length > 1 ? `La más justa, ${esc(peor.pedido)}: ` : ""}${margenTxt(peor)}</span>` : ""}
      ${g.fuera.length ? `<span class="estado-l ambar">${piloto("ambar")}${lista(g.fuera.map(o => o.pedido))} ${g.fuera.length === 1 ? "va entera" : "van enteras"} a subcontrata: no se sabe cuánto ${g.fuera.length === 1 ? "tarda" : "tardan"}</span>` : ""}
      ${g.ot ? `<span>Es la fecha de la OT: no hay pedido pendiente.</span>` : ""}</span></li>`;
  }).join("");
  const mats = DATOS.desbloqueo.slice().sort((a, b) => (a.primera_iso || "9").localeCompare(b.primera_iso || "9") || (b.h + b.h_otras) - (a.h + a.h_otras));
  const lm = mats.slice(0, 4).map(d => `<li><span class="f">${d.primera_iso ? ddmm(d.primera_iso) : "—"}<small>${d.primera_iso ? `${diaSem(d.primera_iso)} · ${plazo(d.primera_iso)}` : "sin fecha"}</small></span><span class="q">
      <b>${esc(d.art)} · ${esc(d.desc)}</b><span>${esc(TIPO[d.tipo] || d.tipo)}: ${esc(stockTxt(d.stock, d.camino))}</span>
      <span class="estado-l box">${piloto(d.tipo === "sin_dato" ? "gris" : "box", true, d.tipo !== "insuficiente")}${plural(d.solo.length + d.otras.length, "orden", "órdenes")} · ${hh(d.h + d.h_otras)} de taller</span></span></li>`).join("");
  const lp = P.map((pe, q) => { const x = textoLibre(q);
    return `<li><span class="f">${esc(pe.nombre)}<small>${capTxt(pe)} h al día</small></span><span class="q"><b>${x.t}</b>${x.d ? `<span>${x.d}</span>` : ""}</span></li>`; }).join("");
  const largos = E.tareas.filter(t => t.relleno && t.h > DATOS.max_dias * MIN_CAP + 1e-6);
  const nota = largos.length ? `<p class="peq nota-lectura">Al final quedan sobre todo rellenos de más de ${num(DATOS.max_dias * MIN_CAP)} h (${
    [...new Set(largos.map(t => t.pedido))].map(p => `<button type="button" class="enlace" data-orden="${esc(p)}">${esc(p)}</button>`).join(", ")}): a ${num(MIN_CAP)} h al día no caben en ${DATOS.max_dias} días, así que los hacen ${lista([...new Set(largos.map(t => P[t.p].nombre))])}.</p>` : "";
  return `<section><h2>Fechas de cliente <a href="#/ordenes">Órdenes</a></h2><ul class="lista">${fc}</ul></section>
    <section><h2>Material que hace falta primero <a href="#/material">Las ${DATOS.desbloqueo.length}</a></h2><ul class="lista lista--plazo">${lm}</ul></section>
    <section><h2>Quién se queda sin tarea <a href="#/personas">Personas</a></h2><ul class="lista">${lp}</ul>${nota}</section>`;
}
function pgPlanning() {
  return `<section class="pagina pagina--ancha">
    <div class="cab cab--plan"><div><h1>Quién hace qué ${BARRAS}</h1>
      <p class="meta">${ND} días · ${P.length} personas · ${hh(E.h_plan)} de reloj</p></div>
      <div class="ctrl">
        ${segmentado("modo", "Color por", [["motivo", "Motivo"], ["margen", "Margen"], ["material", "Material"]], EST.modo)}
        ${segmentado("zoom", "Zoom", [["todo", "Todo"], ["quincena", "2 semanas"], ["semana", "Semana"]], EST.zoom)}
        <label class="buscar"><span class="vh">Buscar en el plan: pedido, artículo, cliente u operación</span>${ICO.lupa}<input id="buscar" type="search" placeholder="Pedido, artículo, cliente…" value="${esc(EST.buscar)}" autocomplete="off"></label>
      </div></div>
    <div class="pl-estado" id="pl-estado">${leyenda()}${estadoResalte()}</div>
    <a class="saltar saltar--tablero" href="#lectura" data-salta="lectura">Saltar el tablero</a>
    <div class="gantt" id="g-personas" role="region" aria-label="Tablero del taller: persona por persona y hora a hora" data-modo="${EST.modo}">${tablero("personas")}</div>
    <div class="lectura" id="lectura" tabindex="-1">${lectura()}</div>
  </section>`;
}

/* ================================================================= página: Órdenes */
const FILTROS = [
  ["todas", "Todas", () => true],
  ["taller", "En el taller", o => o.estado === "plan"],
  ["fuera", "Subcontrata", o => o.estado === "subcontratada"],
  ...(E.ordenes.some(o => o.nueva) ? [["nuevas", "Nuevas", o => o.nueva]] : []),
  ["cliente", "Para un cliente", o => o.cat === "cliente"],
  ["stock", "Reposición de stock", o => o.cat === "stock"],
  ["relleno", "Relleno", o => o.cat === "relleno"],
  ["material", "Con aviso de material", o => MATERIAL(o) !== "ok"],
  ["riesgo", "Tarde o justas", o => ["tarde", "justo"].includes(MARGEN(o))],
];
function tira(o) {
  if (!SPAN.has(o.pedido)) return `<span class="tira-fuera">${o.h_propias ? "—" : "No pasa por el taller"}</span>`;
  const z = SPAN.get(o.pedido), i = o.fecha_nec ? diaDe(o.fecha_nec) : null;
  const f = i === null ? "" : `<i class="tira-f${i < 0 ? " antes" : i >= ND ? " despues" : ""}" style="--f:${Math.max(0, Math.min(i, ND))}"></i>`;
  return `<span class="tira" style="--nd:${ND}" aria-hidden="true"><i class="tira-r ${colorDe(o, "motivo")}" style="--i0:${z.ini / DIA};--i1:${z.fin / DIA}"></i>${f}</span>`;
}
function margenCelda(o) {
  if (o.ultimo) return `<span class="peq">bajo pedido, lo último</span>`;
  if (o.relleno) return `<span class="peq">relleno</span>`;
  if (o.estado !== "plan") return `<span class="peq">no se sabe cuánto tarda fuera</span>`;
  if (o.margen === null) return "—";
  const c = pilotoMargen(o), fuera = pasoFueraDespues(o);
  return `<span class="estado-l ${c}">${piloto(c)}${margenTxt(o, true)}</span>${fuera ? `<span class="peq">+ paso en subcontrata</span>` : ""}`;
}
function materialCelda(o) {
  const m = MATERIAL(o);
  if (m === "ok") return `<span class="peq">—</span>`;
  return `<span class="estado-l box">${piloto(m === "sindato" ? "gris" : "box", true, m !== "falta")}${esc(materialCorto(o).split(" · ")[0])}</span>${o.raiz.length > 1 ? `<span class="peq">y ${o.raiz.length - 1} más</span>` : ""}`;
}
function tablaOrdenes() {
  const f = FILTROS.find(x => x[0] === EST.filtro) || FILTROS[0];
  const q = EST.texto.trim(), ok = q ? coinciden(q) : null;
  const os = E.ordenes.filter(o => f[2](o) && (!ok || ok.has(o.pedido))).sort((a, b) => a.rank - b.rank);
  if (!os.length) return `<p class="vacio">Ninguna orden cumple «${esc(f[1])}»${q ? ` con «${esc(q)}»` : ""}. <button type="button" class="enlace" data-accion="todas">Ver todas</button></p>`;
  return `<table class="tabla tabla--ordenes"><thead><tr><th class="n">#</th><th>Pedido</th><th>Artículo</th><th>Cliente</th><th>Hace falta</th><th>En el taller · ${ddmm(DIAS[0].iso)} a ${ddmm(DIAS[ND - 1].iso)}</th><th>Margen</th><th class="n">Taller</th><th>Material</th></tr></thead>
    <tbody>${os.map(o => {
      const z = SPAN.get(o.pedido), cli = clienteDe(o), pq = porque(o);
      return `<tr class="fila-orden" data-orden="${esc(o.pedido)}">
        <td class="n rango">${o.rank}</td>
        <td><button type="button" class="ped" data-orden="${esc(o.pedido)}">${esc(o.pedido)}</button>${o.nueva ? `<span class="etq-nueva">Nueva</span>` : ""}<span class="peq">${o.nueva ? "Alta en el planificador" : `OT ${esc(o.ot)}`}</span></td>
        <td><b>${esc(o.art)}</b><span class="peq trunc" title="${esc(o.desc)}">${esc(o.desc)} · ${num(o.cant)} uds</span></td>
        <td>${cli ? distCli(cli) : `<span class="peq">Almacén</span>`}</td>
        <td>${o.fecha_nec ? `<b>${ddmm(o.fecha_nec)}</b>` : "—"}<span class="peq trunc" title="${esc(pq)}">${esc(pq)}</span></td>
        <td>${tira(o)}<span class="peq trunc">${z ? `${ddmm(DIAS[iniDe(z.ini).d].iso)} → ${ddmm(DIAS[finDe(z.fin).d].iso)} · ${esc([...z.quien].map(q => P[q].nombre).join(", "))}` : o.estado === "subcontratada" ? "Va entera a subcontrata" : ""}</span></td>
        <td>${margenCelda(o)}</td>
        <td class="n">${o.h_propias ? hh(o.h_propias, 2) : "—"}${o.h_sct ? `<span class="peq">+ ${hh(o.h_sct, 2)} fuera</span>` : ""}</td>
        <td>${materialCelda(o)}</td></tr>`;
    }).join("")}</tbody></table>`;
}
const chipsOrdenes = () => FILTROS.map(([k, t, fn]) => `<button type="button" class="chip" data-filtro="${k}" aria-pressed="${EST.filtro === k}">${t}<b>${E.ordenes.filter(fn).length}</b></button>`).join("");
function pgOrdenes() {
  return `<section class="pagina">
    <div class="cab"><div><h1>Órdenes ${BARRAS}</h1><p class="meta">${E.ordenes.length} órdenes, de la que más prisa corre a la que menos: ${E.cuenta.plan || 0} en el taller y ${E.cuenta.subcontratada || 0} en subcontrata</p></div>
      <div class="ctrl"><label class="buscar"><span class="vh">Buscar órdenes: pedido, artículo, cliente u operación</span>${ICO.lupa}<input id="buscar-ord" type="search" placeholder="Pedido, artículo, cliente…" value="${esc(EST.texto)}" autocomplete="off"></label></div></div>
    <p class="lede">La prioridad es <b>el día en que hace falta cada orden</b>: el primer pedido de cliente pendiente que el stock ya no cubre o el día en que se acaba el stock al consumo medio (proyección del ${DATOS.datos_del.slice(0, 5)}), lo que llegue antes. Un semielaborado hace falta cuando hace falta lo que alimenta. <b>Margen</b> son los días entre que se acaba en el taller y cuando hace falta; lo que sigue en una subcontrata necesita además ese tiempo.</p>
    <div class="chips" id="chips-ord" role="group" aria-label="Filtrar órdenes">${chipsOrdenes()}</div>
    <div class="marco marco--scroll" id="tabla-ord">${tablaOrdenes()}</div>
  </section>`;
}

/* ================================================================= página: Material */
function pgMaterial() {
  const ll = DATOS.desbloqueo.slice().sort((a, b) => (a.primera_iso || "9").localeCompare(b.primera_iso || "9") || (b.h + b.h_otras) - (a.h + a.h_otras));
  const fila = d => {
    const ps = d.solo.concat(d.otras);
    const fichas = DATOS.fichas.filter(f => f.material === d.art);
    const alm = d.stock ? Object.entries(d.stock).filter(([, v]) => Math.abs(v) >= 0.5) : null;
    const stock = alm === null ? `<span class="alm">Sin dato de stock</span>`
      : (alm.length ? alm.map(([k, v]) => `<span class="alm"><i>${esc(k)}</i>${num(v)}</span>`).join("") : `<span class="alm">0 en todos los almacenes</span>`)
        + `<span class="alm">${d.camino ? `<i>en camino</i>${num(d.camino)}` : "nada en camino"}</span>`;
    // el estado va con el stock y detrás del material: en estrecho no queda encima del material como un antetítulo
    return `<details class="llamada"><summary>
        <span class="ll-fecha">${d.primera_iso ? ddmm(d.primera_iso) : "—"}<small>${d.primera_iso ? `${diaSem(d.primera_iso)} · ${plazo(d.primera_iso)}` : "sin fecha"}</small></span>
        <span class="ll-mat"><b>${esc(d.art)}</b><span>${esc(d.desc)}</span></span>
        <span class="ll-det"><span class="ll-tipo">${piloto(d.tipo === "sin_dato" ? "gris" : "box", true, d.tipo !== "insuficiente")}${esc(TIPO[d.tipo] || d.tipo)}</span>
        <span class="ll-stock">${stock}${d.necesidad ? `<span class="alm"><i>entre todas piden</i>${num(d.necesidad)}</span>` : ""}</span></span>
        <span class="ll-ord"><b>${plural(ps.length, "orden", "órdenes")}</b>${d.h + d.h_otras ? hh(d.h + d.h_otras) + " de taller" : "fuera del taller"}</span>
        ${ICO.chev}</summary>
      <div class="ll-cuerpo">
        <p class="ll-que">${esc(mayus(d.que))}.</p>
        <div class="ordenes-chips">${ps.map(p => `<button type="button" class="o-chip" data-orden="${esc(p)}"><b>${esc(p)}</b><span>${SPAN.has(p) ? "empieza " + ddmm(DIAS[iniDe(SPAN.get(p).ini).d].iso) : "subcontrata"}</span></button>`).join("")}</div>
        ${fichas.length ? `<div class="marco"><table class="tabla"><thead><tr><th>Orden</th><th class="n">Necesita</th><th>Déficit</th><th>Hace falta tenerlo</th><th>Qué hacer</th></tr></thead><tbody>${
          fichas.map(f => `<tr><td><button type="button" class="ped" data-orden="${esc(f.pedido)}">${esc(f.pedido)}</button><span class="peq">${esc(f.art_orden)} · ${num(f.cant_orden)} uds</span></td>
            <td class="n">${num(f.necesita)}</td><td>${esc(f.deficit)}</td><td>${SPAN.has(f.pedido) ? `el ${largo(DIAS[iniDe(SPAN.get(f.pedido).ini).d].iso)}<span class="peq">cuando empieza la orden</span>` : `<span class="peq">${esc(mayus(f.cuando))}</span>`}</td><td>${esc(f.accion)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      </div></details>`;
  };
  const crit = DATOS.fichas.filter(f => f.clase === "crítico");
  return `<section class="pagina">
    <div class="cab"><div><h1>Material ${BARRAS}</h1><p class="meta">${plural(ll.length, "llamada de material", "llamadas de material")} · ${plural(new Set(ll.flatMap(d => d.solo.concat(d.otras))).size, "orden afectada", "órdenes afectadas")}</p></div>
      <a class="btn no-imprimir" href="control_stock.csv">Control de stock (CSV)</a></div>
    <p class="lede"><b>Ninguna orden se queda fuera por material.</b> Esto es lo que hay que tener y para cuándo: la fecha es el día en que empieza en el plan la primera orden que lo necesita. Las horas son de taller, teóricas. Abre una llamada para ver orden por orden cuánto falta y qué hacer.</p>
    <div class="llamadas">${ll.map(fila).join("")}</div>
    ${crit.length ? `<h2 class="sec">Stock justo<small>llega para estas órdenes, pero no para todas las que lo usan</small></h2>
      <div class="marco"><table class="tabla"><thead><tr><th>Material</th><th>Orden</th><th>Stock</th><th class="n">Queda</th><th>Qué hacer</th></tr></thead><tbody>${
        crit.map(f => `<tr><td><b>${esc(f.material)}</b><span class="peq">${esc(f.desc)}</span></td><td><button type="button" class="ped" data-orden="${esc(f.pedido)}">${esc(f.pedido)}</button><span class="peq">${esc(f.art_orden)}</span></td>
          <td class="peq">${esc(f.stock)}</td><td class="n">${esc(f.restante)}</td><td>${esc(f.accion)}</td></tr>`).join("")}</tbody></table></div>` : ""}
    <h2 class="sec">Cómo se cuenta el stock</h2>
    <p class="nota">El stock se cuenta almacén por almacén. Lo que se hace en el taller tira de <b>${esc(CF.almacen_taller)}</b>; lo que va a una subcontrata tira primero de lo que ya está allí (${lista(SUBS.map(x => `<b>${esc(x.almacen)}</b>`))}) y después del taller. Se revisa cada material de cada orden por orden de prioridad, descontando lo que reservan las que van antes. Lo que está <b>en camino</b> no lleva fecha y no cuenta como stock.</p>
  </section>`;
}

/* ================================================================= página: Personas */
const COMPLETO = 0.25;           // un día cuenta como completo si le quedan menos de 15 min sin tarea
function pgPersonas() {
  const puestos = P.map((pe, q) => {
    const hs = E.carga[q], tot = suma(hs), llenos = hs.filter(h => h > pe.cap - COMPLETO).length, libre = pe.cap * ND - tot;
    const porDia = DIAS.map((d, i) => BLOQ.filter(x => x.p === q && x.d === i).sort((u, v) => u.a - v.a));
    const x = textoLibre(q), huecosAntes = suma(huecos(q).filter(l => l.d < ND - 1).map(l => l.b - l.a));
    return `<article class="pers">
      <div class="pers-cab">
        <h2 class="placa">${piloto(huecosAntes >= 0.5 ? "ambar" : "verde")}${esc(pe.nombre)}</h2>
        <span class="d">${capTxt(pe)} h de trabajo al día · ${esc(horario(q))}</span>
        <p class="pers-cifras"><b>${num(tot, 1)} h</b> de trabajo, <b>${llenos} de ${ND}</b> días completos y <b class="libre">${num(libre, 1)} h</b> sin tarea${libre >= 0.5 ? ` · ${x.t.charAt(0).toLowerCase() + x.t.slice(1)}` : ""}</p></div>
      <div class="carga" style="--nd:${ND}">${hs.map((h, i) => `<div class="carga-d" title="${esc(`${largo(DIAS[i].iso)}: ${num(h, 2)} h de ${capTxt(pe)}`)}"><div class="carga-b${h > pe.cap - COMPLETO ? " lleno" : ""}"><i style="--p:${Math.min(h / pe.cap, 1).toFixed(3)}"></i></div><span>${diaSem(DIAS[i].iso).slice(0, 2)} ${aFecha(DIAS[i].iso).getDate()}</span></div>`).join("")}</div>
      <details class="hoja"><summary>${ICO.chev}Hoja de trabajo de ${esc(pe.nombre)}</summary>
        ${porDia.map((xs, i) => `<div class="hoja-dia"><b>${largo(DIAS[i].iso)}<small>${num(hs[i], 2)} h de ${capTxt(pe)}</small></b><div>${
          xs.length ? xs.map(x => `<div class="hoja-t"><span class="hr">${reloj(x.a)}–${reloj(x.b)}</span><button type="button" class="ped" data-orden="${esc(x.o.pedido)}">${esc(x.o.pedido)}</button><span>${esc(x.s.op)} ${dist(x.s.rec)}${x.o.ultimo ? ` <span class="peq en-linea">bajo pedido, lo último</span>` : x.o.relleno ? ` <span class="peq en-linea">relleno</span>` : ""}</span><span class="n">${hh(x.s.h, 2)}</span></div>`).join("")
          : `<span class="hoja-sin">Sin tarea</span>`}${xs.length && hs[i] < pe.cap - 0.05 ? `<div class="hoja-sin">${hh(pe.cap - hs[i], 2)} sin tarea</div>` : ""}</div></div>`).join("")}
      </details></article>`;
  }).join("");
  return `<section class="pagina">
    <div class="cab"><div><h1>Personas ${BARRAS}</h1><p class="meta">${P.length} personas · ${num(E.capacidad)} h de jornada en ${ND} días · ${hh(E.h_plan)} de trabajo · ${hh(E.sin_tarea)} sin tarea</p></div>
      <button type="button" class="btn no-imprimir" data-accion="imprimir">${ICO.imprimir}Imprimir las hojas de trabajo</button></div>
    <p class="lede no-imprimir">Cada puesto, día a día: lo de color es trabajo; lo amarillo, jornada sin tarea. Un día cuenta como completo si le quedan menos de 15 min sin tarea. Las hojas de trabajo dicen qué hace cada persona, hora a hora, y se imprimen una por página.</p>
    <div class="personas">${puestos}</div>
  </section>`;
}

/* ================================================================= página: Máquinas */
const OPER = J.operarios || {};    // máquinas con quién puede llevarlas: {LASER: ["Ane", "Jon"], ...}
const CF = DATOS.cfg || {}, SUBS = CF.subcontratas || [], CENTROS = CF.centros_de_trabajo || [], SCTR = CF.recurso_subcontrata || "SCT";
const MAQ_OPER = Object.keys(OPER);
function reglaMaquina() {        // «LASER la llevan Ane y Jon» en palabras
  if (!MAQ_OPER.length) return "";
  const quien = [...new Set(MAQ_OPER.flatMap(m => OPER[m]))], ex = J.excepcion;
  const no = P.map(pe => pe.nombre).filter(n => !quien.includes(n) && !(ex && ex.persona === n));
  const alias = "";
  let turno = "";
  if (J.turno && OPER[J.turno]) {
    const seq = E.tareas.filter(t => t.maqs.includes(J.turno)).sort((a, b) => (a.dias[0].d * DIA + a.dias[0].a) - (b.dias[0].d * DIA + b.dias[0].a)).map(t => P[t.p].nombre);
    const cuenta = quien.map(n => `${n} ${plural(seq.filter(x => x === n).length, "orden", "órdenes")}`);
    turno = ` Se la reparten (${lista(cuenta)}) y se turnan siempre que el relevo no deja a nadie sin tarea: la jornada completa manda.`;
  }
  const lleva = quien.length === 1 ? `la lleva ${quien[0]}` : `la llevan ${lista(quien)}, que la tienen como prioridad`;
  return `${lista(MAQ_OPER)}${alias}: ${lleva}.${turno} ${lista(no)} no van.`
    + (ex ? ` Por la tarde no se usa salvo excepción, con ${esc(ex.persona)} de ${reloj(ex.desde)} a ${reloj(ex.hasta)}: el plan no cuenta con ello.` : "");
}
function pgMaquinas() {
  const hNec = horasMaq(E.cuello, true), hTot = horasMaq(E.cuello);
  return `<section class="pagina pagina--ancha">
    <div class="cab"><div><h1>Máquinas ${BARRAS}</h1><p class="meta">${MAQS.length} puestos de una sola persona${E.cuello ? ` · cuello de botella: ${esc(E.cuello)}, ${hh(hNec)} necesarias${hTot - hNec >= 0.05 ? ` + ${hh(hTot - hNec)} de relleno` : ""}` : ""}</p></div>
      <div class="ctrl">${segmentado("modo", "Color por", [["motivo", "Motivo"], ["margen", "Margen"], ["material", "Material"]], EST.modo)}
        ${segmentado("zoom", "Zoom", [["todo", "Todo"], ["quincena", "2 semanas"], ["semana", "Semana"]], EST.zoom)}</div></div>
    <p class="lede">Una persona a la vez en cada máquina, y la orden la ocupa desde que empieza hasta que acaba: la línea de puntos es el tiempo que la máquina queda reservada. ${E.cuello ? `<b>${esc(E.cuello)}</b> es el cuello de botella: la que más horas necesarias acumula. ` : ""}${reglaMaquina()} ${lista(CENTROS)} no salen aquí: son centros de trabajo con varias personas a la vez.</p>
    <div class="pl-estado" id="pl-estado">${leyenda("maquinas")}</div>
    <div class="gantt" id="g-maquinas" role="region" aria-label="Tablero de máquinas" data-modo="${EST.modo}">${tablero("maquinas")}</div>
    <div class="marco"><table class="tabla"><thead><tr><th>Máquina</th><th class="n">Horas de reloj</th><th>Órdenes, en el orden en que pasan</th><th>Ocupada</th></tr></thead><tbody>${
      MAQS.map(m => { const ts = E.tareas.filter(t => t.maqs.includes(m)).sort((a, b) => a.dias[0].d * DIA + a.dias[0].a - (b.dias[0].d * DIA + b.dias[0].a));
        const i = Math.min(...ts.map(t => t.dias[0].d * DIA + t.dias[0].a)), f = Math.max(...ts.map(t => t.dias[t.dias.length - 1].d * DIA + t.dias[t.dias.length - 1].b));
        return `<tr><td>${dist(m)}${m === E.cuello ? `<span class="peq">cuello de botella</span>` : ""}</td><td class="n">${hh(horasMaq(m), 2)}</td>
          <td>${ts.map(t => `<button type="button" class="enlace" data-orden="${esc(t.pedido)}">${esc(t.pedido)}</button> <span class="peq en-linea">${esc(P[t.p].nombre)}${t.ultimo ? ", bajo pedido, lo último" : t.relleno ? ", relleno" : ""}</span>`).join(" · ")}</td>
          <td class="peq">${cuandoIni(i)} → ${cuandoFin(f)}</td></tr>`; }).join("")}</tbody></table></div>
  </section>`;
}

/* ================================================================= página: Reglas */
function pgReglas() {
  const R = DATOS.reglas || {};
  const ots = E.ordenes.filter(esOT);
  const ULTIMAS = E.ordenes.filter(o => o.ultimo);
  const puestos = Object.entries(CF.puestos_por_operacion || {}).map(([r, xs]) => `${r} son ${xs.length} (${lista(xs.map(x => x[1].toLowerCase()))})`);
  const reglas = [
    `<b>Prioridad: el día en que hace falta cada orden.</b> Sale de los pedidos de cliente pendientes (con su fecha de entrega) y del consumo medio de la proyección, lo que llegue antes, contando el stock de producto terminado (${esc(CF.almacen_terminado || "")}) y lo que fabrican las órdenes anteriores del mismo artículo. En los artículos «bajo pedido» solo cuentan los pedidos. Un semielaborado hace falta cuando hace falta lo que alimenta.`,
    `<b>Relleno es lo que no hace falta ahora:</b> la proyección no pide nada en los próximos tres meses y no hay pedidos, o es un semielaborado que ya cubre el stock. Va siempre detrás de lo necesario, solo para que nadie se quede parado.`,
    ...(ULTIMAS.length ? [`<b>Clientes bajo pedido</b> (${lista((DATOS.clientes_bajo_pedido || []).map(esc))}): si no tienen pedido pendiente no se priorizan y van lo último del plan, detrás del relleno. La fecha de su orden no cuenta. En este plan: ${lista(ULTIMAS.map(o => `${o.pedido} (${esc(o.art)}, ${hh(o.h_propias)} teóricas${SPAN.has(o.pedido) ? `, del ${ddmm(DIAS[finDe(SPAN.get(o.pedido).ini).d].iso)} al ${ddmm(DIAS[finDe(SPAN.get(o.pedido).fin).d].iso)}` : ""})`))}.`] : []),
    `<b>Orden de los pasos:</b> el de la secuencia oficial de cada artículo. Qué pasos se hacen lo dice cada orden: si no trae un paso, se salta al siguiente; nunca se añade.`,
    `<b>Dentro de una orden los pasos van seguidos.</b> El relevo entre personas puede ser a media jornada: si alguien acaba a las 10:20, el siguiente paso arranca a las 10:20.`,
    `<b>Horas de fabricación:</b> ${lista(P.map((pe, q) => `${esc(pe.nombre)} ${capTxt(pe)} h (${esc(horario(q))})`))}.`,
    ...((CF.tareas_fijas || []).length ? [`<b>Tareas con persona fija:</b> ${lista(CF.tareas_fijas.map(x => `${lista([...(x.recursos || []), ...(x.palabras || []).map(w => `«${esc(w)}»`)])}, ${esc(x.persona)}`))}. Son ${plural((J.fijas || []).length, "tarea", "tareas")} del plan.`] : []),
    `<b>Horas efectivas: ${num(CF.horas_efectivas ?? 7.5, 1)} de cada ${num(CF.jornada ?? 8, 0)}</b>, por las pausas. Cada operación lleva un +${PLUS} % sobre sus horas teóricas (horas de reloj) y la jornada de cada persona se llena con horas de reloj.`,
    `<b>Todo el mundo hace su jornada de fabricación entera, todos los días: es la regla que manda.</b> El reparto busca primero cero horas sin tarea antes del último día y después acabar antes; solo el último día puede quedar a medias porque se acaba el trabajo.`,
    `<b>Cada operación la hace entera una persona</b>, en días seguidos y sin pasar de ${DATOS.max_dias} días laborables. Las de menos de ${num(R.min_sentada ?? 1.5, 1)} h, de una sentada; nadie empieza una con menos de ${num(R.min_arranque ?? 1, 0)} h de jornada por delante; nadie hace dos cosas a la vez.`,
    `<b>${lista(CENTROS)} son centros de trabajo</b>, con varias personas a la vez. El resto de recursos son máquinas de una persona${puestos.length ? `; ${lista(puestos)}` : ""}. La máquina se ocupa de principio a fin de la orden. ${reglaMaquina()}`,
    `<b>${esc(SCTR)} es subcontratación:</b> no ocupa horas del taller y no se sabe cuánto tarda en volver. Si una orden del taller usa un semielaborado que se hace en otra orden del taller, va después de ella.`,
    `<b>El stock se reparte por orden de prioridad.</b> El taller tira de ${esc(CF.almacen_taller || "")}; lo que va a una subcontrata, primero de su almacén (${lista(SUBS.map(x => esc(x.almacen)))}) y después del taller. Lo que está en camino no cuenta como stock.`,
    `<b>Ninguna orden se queda fuera por material:</b> todas se planifican y lo que falta se avisa, con el día en que hace falta tenerlo.`,
    `<b>Arranque el ${largo(DIAS[0].iso)}</b>, de lunes a viernes${(R.festivos || []).length ? `, sin ${lista(R.festivos.map(f => `el ${ddmm(f)}`))} (festivo)` : ""}. Horas teóricas de la ruta, sin descontar nada ya hecho. El reparto se busca entre ${num(R.intentos ?? 3000)} intentos y se queda, por este orden, con el que no deja nada tarde, deja menos horas sin tarea y acaba antes.`,
  ];
  const pend = [
    ...(ots.length ? [["rojo", `<b>Fecha de la orden:</b> ${lista(ots.map(o => `${o.pedido} (${ddmm(o.fecha_nec)}${clienteDe(o) ? ", " + corto(clienteDe(o)) : ""})`))} ${ots.length === 1 ? "usa" : "usan"} la fecha de la orden porque el cliente no tiene pedido pendiente.`]] : []),
  ];
  const secs = DATOS.secuencias.map(s => `<tr><td class="n rango">${s.rank}</td><td><button type="button" class="ped" data-orden="${esc(s.pedido)}">${esc(s.pedido)}</button><span class="peq">${esc(s.art)}</span></td>
    <td><div class="pasos">${s.pasos.map((p, k) => `<span class="paso${p.rec === "SCT" ? " paso--fuera" : ""}"><i>${k + 1}</i>${esc(p.op)}${dist(p.rec)}<small>${hh(p.h, 2)}</small></span>`).join('<span class="flecha" aria-hidden="true">→</span>')}</div>
      ${s.saltados.length ? `<span class="peq saltados">Se salta, porque la orden no lo trae: ${s.saltados.map(x => `<span class="saltado">${esc(x)}</span>`).join(", ")}</span>` : ""}</td>
    <td>${s.estado === "confirmada" ? `<span class="etq ok">${piloto("verde")}Confirmada</span>` : `<span class="etq pdte">${piloto("ambar")}Sin confirmar</span>`}</td></tr>`).join("");
  return `<section class="pagina">
    <div class="cab"><div><h1>Reglas del plan ${BARRAS}</h1><p class="meta">Lo que el plan da por supuesto y de dónde salen los datos</p></div>
      <div class="ctrl no-imprimir"><a class="btn" href="plan_tareas.csv">Plan de tareas (CSV)</a><a class="btn" href="control_stock.csv">Control de stock (CSV)</a></div></div>
    <ol class="reglas">${reglas.map(r => `<li>${r}</li>`).join("")}</ol>
    ${pend.length ? `<h2 class="sec">Pendiente de confirmar</h2>
    <ul class="pendientes">${pend.map(([c, t]) => `<li>${piloto(c)}<span>${t}</span></li>`).join("")}</ul>` : ""}
    <h2 class="sec">De dónde salen los datos</h2>
    <dl class="fuentes">${(DATOS.fuentes || []).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}<dt>Este plan</dt><dd>Calculado el ${ddmmaa(DATOS.hoy)}; página generada el ${esc(DATOS.generado)} con los scripts de «Plan Fabricacion/scripts».</dd></dl>
    <h2 class="sec">Pasos de cada orden<small>las que tienen más de un paso o se saltan alguno</small></h2>
    <div class="marco"><table class="tabla"><thead><tr><th class="n">#</th><th>Orden</th><th>Pasos, en orden</th><th>Secuencia</th></tr></thead><tbody>${secs}</tbody></table></div>
  </section>`;
}

/* ================================================================= cajón: la ficha de una orden */
function pasosDe(o) {
  return o.ruta.map(r => {
    if (r.rec === "SCT") return {...r, fuera: true};
    const bs = BLOQ.filter(x => x.o.pedido === o.pedido && x.s.op === r.op);
    if (!bs.length) return {...r};
    return {...r, ini: Math.min(...bs.map(x => x.d * DIA + x.a)), fin: Math.max(...bs.map(x => x.d * DIA + x.b)),
            quien: [...new Set(bs.map(x => P[x.p].nombre))]};
  });
}
function lineaMaterial(l) {
  const [art, desc, cant, antes, despues, clase, alm, camino] = l;
  const col = {insuficiente: ["box", false], espera: ["box", true], "sin dato": ["gris", true], "crítico": ["ambar", false], suficiente: ["verde", false]}[clase] || ["gris", true];
  const x = clase === "insuficiente" ? `Falta ${num(cant - (antes || 0))}: hay ${num(antes || 0)} en ${alm}${camino ? ` y en camino ${num(camino)}` : " y nada en camino"}`
    : clase === "espera" ? `Hoy no llega (hay ${num(antes || 0)} en ${alm}); en camino ${num(camino)}, sin fecha`
    : clase === "sin dato" ? "El código no tiene dato de stock"
    : clase === "crítico" ? `Llega para esta orden (quedan ${num(despues)}), pero no para todas las que lo usan`
    : `Hay ${num(antes)} en ${alm}; quedan ${num(despues)}`;
  return `<li class="${clase === "suficiente" ? "" : "aviso"}">${piloto(col[0], true, col[1])}<span class="m-c"><b>${esc(art)}</b><span>${esc(desc)}</span></span>
    <span class="m-q">${num(cant)}</span><span class="m-x">${esc(x)}</span></li>`;
}
function fichaOrden(p) {
  const o = ORD.get(p), z = SPAN.get(p), cli = clienteDe(o), mg = MARGEN(o), mt = MATERIAL(o), fuera = pasoFueraDespues(o);
  const pil = [`<span>${piloto(o.estado === "plan" ? "verde" : "gris")}${o.estado === "plan" ? "En el taller" : "Va a subcontrata"}</span>`,
               `<span>${esc(catTxt(o))}</span>`];
  if (["tarde", "justo", "holgado"].includes(mg)) pil.push(`<span>${piloto(pilotoMargen(o))}${esc(mayus(margenTxt(o)))}</span>`);
  if (mt !== "ok") pil.push(`<span>${piloto(mt === "sindato" ? "gris" : "box")}Llamada de material</span>`);
  const pasos = pasosDe(o);
  const ruta = pasos.map((r, k) => `<li class="${r.fuera ? "fuera" : ""}"><span class="k">${k + 1}</span>
      <span class="op">${esc(r.op)}${dist(r.rec)}</span><span class="h">${hh(r.h, 2)}</span>
      <span class="quien">${r.fuera ? "Subcontrata: sale del taller y vuelve; no se sabe cuánto tarda" : r.quien ? `${esc(lista(r.quien))} · ${cuandoIni(r.ini)} → ${cuandoFin(r.fin)}` : "—"}</span></li>`).join("")
    + o.saltados.map(s => `<li class="salto"><span class="k">–</span><span class="op">${esc(s)}</span><span class="h"></span><span class="quien">Se salta: la orden no lo trae</span></li>`).join("");
  const avisos = o.lineas.filter(l => l[5] !== "suficiente"), buenas = o.lineas.filter(l => l[5] === "suficiente");
  const fichas = DATOS.fichas.filter(f => f.pedido === p);
  const indirectos = o.raiz.filter(([, art]) => !o.lineas.some(l => l[0] === art));
  const enlaza = (ps, txt) => ps.length ? `<div class="enlazadas"><span class="peq">${txt}</span>${ps.map(q => { const r = ORD.get(q); return r ? `<button type="button" class="o-chip" data-orden="${esc(q)}"><b>${esc(q)}</b><span>${esc(r.art)} · ${r.estado === "plan" && SPAN.has(q) ? "acaba " + ddmm(DIAS[finDe(SPAN.get(q).fin).d].iso) : "subcontrata"}</span></button>` : ""; }).join("")}</div>` : "";
  const nBuenas = avisos.length ? 3 : 6;
  return `<div class="cj-cab">
      <button type="button" class="cj-cerrar" data-accion="cerrar" aria-label="Cerrar la ficha">${ICO.cerrar}</button>
      <h2 id="cajon-titulo">${esc(o.pedido)} ${BARRAS}</h2>
      <p class="cj-art"><b>${esc(o.art)}</b>${esc(o.desc)} · ${num(o.cant)} ${esc(o.ud === "udc" ? "uds" : o.ud)}</p>
      <p class="cj-kicker">Prioridad ${o.rank} de ${E.ordenes.length} · ${o.nueva ? "orden nueva, dada de alta en el planificador" : `OT ${esc(o.ot)}`}</p>
      <div class="cj-pilotos">${pil.join("")}</div></div>
    <div class="cj-cuerpo">
      <dl class="cj-datos">
        <dt>Cliente</dt><dd>${cli ? distCli(cli) : o.cat === "cliente" ? "—" : "Almacén: reposición de stock"}</dd>
        <dt>Hace falta el</dt><dd>${o.fecha_nec ? `${largo(o.fecha_nec)} ${o.fecha_nec.slice(0, 4)}` : "—"}<small>${esc(mayus(o.via || (o.relleno ? "no hace falta ahora" : "")))}</small></dd>
        <dt>En el taller</dt><dd>${z ? `${cuandoIni(z.ini)} → ${cuandoFin(z.fin)}<small>${esc(lista([...z.quien].map(q => P[q].nombre)))}</small>` : o.h_propias ? "—" : "No pasa por el taller: va entera a subcontrata"}</dd>
        ${o.margen !== null ? `<dt>Margen</dt><dd>${esc(mayus(margenTxt(o)))}${fuera ? `<small>Sin contar el paso en subcontrata («${esc(fuera.op)}»), que va después y no se sabe cuánto tarda.</small>` : ""}</dd>` : ""}
        <dt>Horas</dt><dd>${o.h_propias ? `${hh(o.h_propias, 2)} teóricas en el taller · ${hh(o.h_propias * FACTOR, 2)} de reloj` : "Ninguna en el taller"}${o.h_sct ? `<small>+ ${hh(o.h_sct, 2)} en subcontrata</small>` : ""}</dd>
        <dt>Entrega en la OT</dt><dd>${esc(o.entrega || "—")}</dd>
      </dl>
      <section class="cj-sec"><h3>Recorrido <small>${plural(pasos.length, "paso", "pasos")}, en el orden oficial</small></h3><ol class="ruta">${ruta}</ol></section>
      <section class="cj-sec"><h3>Material <small>${avisos.length ? plural(avisos.length, "aviso", "avisos") : indirectos.length ? "aviso en un semielaborado" : "todo llega"}</small></h3>
        ${fichas.filter(f => f.clase !== "crítico").map(f => `<p class="nota cj-accion">${piloto("box")} <b>${esc(f.accion)}</b> ${esc(f.impacto)}</p>`).join("")}
        ${indirectos.length ? `<p class="nota cj-accion">${piloto("box", true, true)} Lleva un semielaborado con aviso: ${indirectos.map(([t, a]) => `${esc((TIPO[t] || t).toLowerCase())} ${esc(a)}${DESC_MAT[a] ? " (" + esc(DESC_MAT[a]) + ")" : ""}`).join(", ")}.</p>` : ""}
        <ul class="mat">${avisos.map(lineaMaterial).join("")}${buenas.slice(0, nBuenas).map(lineaMaterial).join("")}</ul>
        ${buenas.length > nBuenas ? `<details class="mat-mas"><summary class="enlace">Ver ${plural(buenas.length - nBuenas, "material más", "materiales más")} sin aviso</summary><ul class="mat">${buenas.slice(nBuenas).map(lineaMaterial).join("")}</ul></details>` : ""}
      </section>
      ${o.deps.length || o.sirve.length ? `<section class="cj-sec"><h3>Semielaborados</h3>${enlaza(o.deps, "Usa lo que fabrica")}${enlaza(o.sirve, "Lo usa")}</section>` : ""}
      ${o.pedidos_cliente.length ? `<section class="cj-sec"><h3>Pedidos de cliente pendientes <small>de este artículo</small></h3><div class="marco"><table class="tabla"><thead><tr><th>Entrega</th><th class="n">Pendiente</th><th>Cliente</th><th>Pedido</th></tr></thead><tbody>${
        o.pedidos_cliente.map(pc => `<tr><td>${ddmmaa(pc.fecha)}</td><td class="n">${num(pc.pendiente)}</td><td>${esc(pc.cliente)}</td><td class="peq">${esc(pc.pedido)}</td></tr>`).join("")}</tbody></table></div></section>` : ""}
    </div>`;
}
const CAJON = $("#cajon");
CAJON.inert = true;
let volverA = null;
function abreCajon(p) {          // devuelve si ha cambiado algo
  if (p === EST.cajon) return false;
  const antes = EST.cajon;
  EST.cajon = p;
  if (!p) {
    if (CAJON.contains(document.activeElement)) {
      const destino = (volverA && document.contains(volverA) && volverA)
        || (antes && $(`#pagina [data-orden="${CSS.escape(antes)}"]`)) || $("#pagina");
      destino.focus({preventScroll: true});
    }
    CAJON.classList.remove("abierto"); CAJON.setAttribute("aria-hidden", "true"); CAJON.inert = true;
    document.body.classList.remove("con-cajon");
    volverA = null; return true;
  }
  if (!antes) volverA = document.activeElement;
  CAJON.innerHTML = fichaOrden(p);
  CAJON.scrollTop = 0;
  CAJON.inert = false; CAJON.setAttribute("aria-hidden", "false");
  CAJON.classList.add("abierto");
  document.body.classList.add("con-cajon");
  escondeTip();
  requestAnimationFrame(() => { const c = $(".cj-cerrar", CAJON); if (c) c.focus({preventScroll: true}); });
  return true;
}
function llevaA(p) {             // que el principio de la orden quede a la vista en el tablero
  $$(".gantt").forEach(g => {
    const bs = $$(`.blk[data-orden="${CSS.escape(p)}"]`, g); if (!bs.length) return;
    const b = bs.reduce((m, x) => x.offsetLeft < m.offsetLeft ? x : m);
    const namew = parseFloat(getComputedStyle(g).getPropertyValue("--namew")) || 184;
    const x = b.offsetLeft, vis0 = g.scrollLeft, vis1 = g.scrollLeft + g.clientWidth - namew;
    if (x < vis0 || x > vis1 - 40) g.scrollTo({left: Math.max(0, x - (g.clientWidth - namew) / 4), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  });
}

/* ================================================================= órdenes nuevas (alta desde la web)
   Con el servidor local (python3 -m planificador servidor) la página habla con la API: alta por formulario o con una
   hoja (CSV o Excel), lista con baja y botón para replanificar. Abierta como archivo, explica cómo arrancarlo. */
const API = /^https?:$/.test(location.protocol);
const NV = {catalogo: null, ordenes: [], estado: null, ocupado: false, aviso: null, errores: {}, hoja: null};
async function api(metodo, ruta, cuerpo, cabeceras = {}) {
  const op = {method: metodo, headers: {"X-Planificador": "1", ...cabeceras}};
  if (cuerpo instanceof ArrayBuffer) op.body = cuerpo;
  else if (cuerpo !== undefined) { op.body = JSON.stringify(cuerpo); op.headers["Content-Type"] = "application/json"; }
  let r;
  try { r = await fetch(ruta, op); } catch (e) { const x = new Error("No hay conexión con el planificador. ¿Sigue abierto el servidor?"); x.problemas = []; throw x; }
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { const x = new Error(d.error || `Error ${r.status}`); x.problemas = d.problemas || []; x.status = r.status; throw x; }
  return d;
}
const ORIGEN_TXT = {"formulario": "Formulario", "hoja": "Hoja importada", "línea de órdenes": "Línea de órdenes"};
const clientesConocidos = () => [...new Set(E.ordenes.map(o => clienteDe(o)).filter(Boolean)
  .concat(Object.values(E.ordenes).flatMap(o => (o.pedidos_cliente || []).map(x => mayus(String(x.cliente).toLowerCase())))))].sort();
const hoyISO = () => DATOS.hoy;

function pgNuevas() {
  const cab = `<div class="cab"><div><h1>Órdenes nuevas ${BARRAS}</h1><p class="meta">Órdenes que aún no están en el ERP: entran en el plan al replanificar</p></div></div>`;
  if (!API) return `<section class="pagina">${cab}
    <div class="nv-tarjeta nv-sin-api"><h2 class="sec">Para dar de alta órdenes, abre el planificador con el servidor</h2>
      <p class="lede">Esta copia del planning es un archivo y no puede guardar nada. En la carpeta del planificador, ejecuta:</p>
      <pre class="nv-codigo"><code>python3 -m planificador servidor</code></pre>
      <p class="lede">y entra en <b>http://127.0.0.1:8765/#/nuevas</b>. También puedes darlas de alta desde la terminal:
      <code>python3 -m planificador orden alta MO-20 200 --cliente "Cliente" --entrega 30/03/2026</code>.</p></div>
    ${E.ordenes.some(o => o.nueva) ? `<h2 class="sec">En este plan</h2>${tablaNuevasPlan()}` : ""}</section>`;
  return `<section class="pagina">${cab}
    <div id="nv-estado" aria-live="polite"></div>
    <div class="nv-rejilla">
      <form class="nv-tarjeta" id="nv-form" novalidate>
        <h2 class="sec">Añadir una orden</h2>
        <p class="nota">La ruta y los materiales salen del catálogo. Si es para un cliente, cuenta como su pedido y se prioriza por la fecha de entrega.</p>
        <div class="nv-campo nv-campo--ancho"><label for="nv-art">Artículo</label>
          <select id="nv-art" name="articulo" required aria-describedby="nv-art-info nv-art-err"><option value="">Cargando el catálogo…</option></select>
          <p class="nv-info" id="nv-art-info"></p><p class="nv-err" id="nv-art-err"></p></div>
        <div class="nv-campo"><label for="nv-cant">Cantidad</label>
          <input id="nv-cant" name="cantidad" type="number" inputmode="numeric" min="1" step="1" required placeholder="Unidades" aria-describedby="nv-cant-info nv-cant-err">
          <p class="nv-info" id="nv-cant-info"></p><p class="nv-err" id="nv-cant-err"></p></div>
        <div class="nv-campo"><label for="nv-ent">Entrega</label>
          <input id="nv-ent" name="entrega" type="date" min="${hoyISO()}" aria-describedby="nv-ent-info nv-ent-err">
          <p class="nv-info" id="nv-ent-info">Obligatoria si es para un cliente</p><p class="nv-err" id="nv-ent-err"></p></div>
        <div class="nv-campo nv-campo--ancho"><label for="nv-cli">Cliente</label>
          <input id="nv-cli" name="cliente" list="nv-clientes" autocomplete="off" placeholder="Vacío: para stock (${esc(CF.cliente_stock || "Almacén")})" aria-describedby="nv-cli-err">
          <datalist id="nv-clientes">${clientesConocidos().map(c => `<option value="${esc(c)}">`).join("")}</datalist>
          <p class="nv-err" id="nv-cli-err"></p></div>
        <div class="nv-acciones"><button type="submit" class="btn" id="nv-enviar">Añadir orden</button></div>
      </form>
      <form class="nv-tarjeta" id="nv-hoja" novalidate>
        <h2 class="sec">Importar desde una hoja</h2>
        <p class="nota">CSV o Excel (.xlsx) con las columnas <b>articulo</b> y <b>cantidad</b>, y si hace falta <b>cliente</b> y <b>entrega</b>. Si una fila tiene un problema no se añade ninguna: se corrige y se vuelve a importar.</p>
        <div class="nv-campo nv-campo--ancho"><label for="nv-archivo">Archivo</label>
          <input id="nv-archivo" name="archivo" type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"></div>
        <div class="nv-acciones"><button type="submit" class="btn" id="nv-importar">Importar hoja</button>
          <a class="enlace" href="/api/ordenes-nuevas/plantilla.csv" download>Descargar plantilla</a></div>
        <div id="nv-hoja-res" aria-live="polite"></div>
      </form>
    </div>
    <h2 class="sec">Dadas de alta <small id="nv-cuenta"></small></h2>
    <div class="marco" id="nv-lista"><p class="vacio">Cargando…</p></div>
  </section>`;
}
function tablaNuevasPlan() {
  const os = E.ordenes.filter(o => o.nueva).sort((a, b) => a.rank - b.rank);
  return `<div class="marco"><table class="tabla"><thead><tr><th class="n">#</th><th>Pedido</th><th>Artículo</th><th>Cliente</th><th>Hace falta</th><th>Margen</th></tr></thead><tbody>${
    os.map(o => `<tr class="fila-orden" data-orden="${esc(o.pedido)}"><td class="n rango">${o.rank}</td><td><button type="button" class="ped" data-orden="${esc(o.pedido)}">${esc(o.pedido)}</button></td>
      <td><b>${esc(o.art)}</b><span class="peq">${esc(o.desc)} · ${num(o.cant)} uds</span></td><td>${clienteDe(o) ? distCli(clienteDe(o)) : `<span class="peq">Almacén</span>`}</td>
      <td>${o.fecha_nec ? `<b>${ddmm(o.fecha_nec)}</b>` : "—"}</td><td>${margenCelda(o)}</td></tr>`).join("")}</tbody></table></div>`;
}
async function montaNuevas() {
  if (!API) return;
  try {
    const [c, l, s] = await Promise.all([api("GET", "/api/catalogo"), api("GET", "/api/ordenes-nuevas"), api("GET", "/api/estado")]);
    NV.catalogo = c.articulos; NV.ordenes = l.ordenes; NV.estado = s;
  } catch (e) { NV.aviso = {tipo: "error", texto: e.message}; }
  if (RUTA.pag !== "nuevas") return;
  const sel = $("#nv-art");
  if (sel && NV.catalogo) {
    sel.innerHTML = `<option value="">Elige un artículo</option>` + NV.catalogo.map(a =>
      `<option value="${esc(a.codigo)}">${esc(a.codigo)} · ${esc(a.descripcion)}</option>`).join("");
  }
  pintaNuevas();
}
function infoArticulo() {
  const a = NV.catalogo && NV.catalogo.find(x => x.codigo === $("#nv-art").value);
  const q = Number($("#nv-cant").value) || 0;
  $("#nv-art-info").textContent = a ? `${a.ruta.map(p => p.recurso).join(" → ")} · ${num(a.horas_por_100, 2)} h por cada 100 uds` : "";
  $("#nv-cant-info").textContent = a && q > 0 ? `≈ ${hh(a.horas_por_100 * q / 100, 1)} teóricas, ${hh(a.horas_por_100 * q / 100 * FACTOR, 1)} de reloj` : "";
}
function pintaNuevas() {
  const enPlan = new Set(E.ordenes.filter(o => o.nueva).map(o => o.pedido));
  const pend = NV.estado && NV.estado.pendiente;
  const av = NV.aviso;
  $("#nv-estado").innerHTML = (av ? `<div class="nv-aviso nv-aviso--${av.tipo}" role="${av.tipo === "error" ? "alert" : "status"}">${av.html || esc(av.texto)}</div>` : "") +
    (pend ? `<div class="nv-aviso nv-aviso--pendiente"><span><b>Hay cambios sin planificar.</b> Las órdenes nuevas entran en el plan al replanificar (unos segundos).</span>
      <button type="button" class="btn" data-accion="replanificar"${NV.ocupado ? " disabled" : ""}>${NV.ocupado ? "Calculando el plan…" : "Replanificar"}</button></div>` : "");
  $("#nv-cuenta").textContent = NV.ordenes.length ? plural(NV.ordenes.length, "orden", "órdenes") : "";
  $("#nv-lista").innerHTML = !NV.ordenes.length ? `<p class="vacio">Todavía no hay órdenes nuevas. Las que añadas aparecerán aquí.</p>` :
    `<table class="tabla"><thead><tr><th>Pedido</th><th>Artículo</th><th class="n">Cantidad</th><th>Cliente</th><th>Entrega</th><th class="n">Horas</th><th>Estado</th><th><span class="vh">Acciones</span></th></tr></thead><tbody>${
    NV.ordenes.map(o => { const p = ORD.get(o.pedido); return `<tr>
      <td>${enPlan.has(o.pedido) ? `<button type="button" class="ped" data-orden="${esc(o.pedido)}">${esc(o.pedido)}</button>` : `<b class="ped">${esc(o.pedido)}</b>`}<span class="peq">${esc(ORIGEN_TXT[o.origen] || o.origen)} · ${ddmm(o.alta.slice(0, 10))}</span></td>
      <td><b>${esc(o.articulo)}</b><span class="peq trunc">${esc(o.descripcion)}</span></td>
      <td class="n">${num(o.cantidad)}</td>
      <td>${o.cliente === (CF.cliente_stock || "Almacén") ? `<span class="peq">Stock</span>` : distCli(o.cliente)}</td>
      <td>${ddmmaa(o.entrega)}</td>
      <td class="n">${o.horas === null ? "—" : hh(o.horas, 2)}</td>
      <td>${p ? `<span class="nv-estado nv-estado--plan">En el plan · prioridad ${p.rank}</span>` : `<span class="nv-estado">Sin planificar</span>`}</td>
      <td class="n"><button type="button" class="enlace" data-accion="baja" data-pedido="${esc(o.pedido)}" aria-label="Quitar la orden ${esc(o.pedido)}">Quitar</button></td></tr>`; }).join("")}</tbody></table>`;
}
function limpiaErrores() { $$(".nv-err").forEach(x => { x.textContent = ""; }); $$("#nv-form [aria-invalid]").forEach(x => x.removeAttribute("aria-invalid")); }
function muestraErrores(e) {
  limpiaErrores();
  const ids = {articulo: "nv-art", cantidad: "nv-cant", entrega: "nv-ent", cliente: "nv-cli"};
  let primero = null, sueltos = [];
  for (const p of e.problemas || []) {
    const id = ids[p.campo];
    if (!id) { sueltos.push(p.mensaje); continue; }
    $(`#${id}-err`).textContent = mayus(p.mensaje);
    $(`#${id}`).setAttribute("aria-invalid", "true");
    primero = primero || $(`#${id}`);
  }
  NV.aviso = {tipo: "error", texto: sueltos.length ? `${e.message}: ${sueltos.join("; ")}` : e.message};
  pintaNuevas();
  if (primero) primero.focus();
}
async function altaNueva(form) {
  const datos = Object.fromEntries(new FormData(form));
  limpiaErrores();
  const local = [];
  if (!datos.articulo) local.push({campo: "articulo", mensaje: "elige un artículo"});
  if (!(Number(datos.cantidad) > 0) || !Number.isInteger(Number(datos.cantidad))) local.push({campo: "cantidad", mensaje: "escribe un número entero de unidades"});
  if (datos.cliente.trim() && !datos.entrega) local.push({campo: "entrega", mensaje: "si es para un cliente, pon la fecha de entrega"});
  if (local.length) return muestraErrores({message: "Revisa la orden", problemas: local});
  const b = $("#nv-enviar"); b.disabled = true;
  try {
    const r = await api("POST", "/api/ordenes-nuevas", datos);
    const o = r.orden;
    NV.aviso = {tipo: "ok", texto: `Orden ${o.pedido} añadida: ${num(o.cantidad)} × ${o.articulo}${o.cliente !== (CF.cliente_stock || "Almacén") ? ` para ${o.cliente}` : " para stock"}, entrega ${ddmmaa(o.entrega)}.`};
    form.reset(); infoArticulo();
    await recargaNuevas();
    $("#nv-art").focus();
  } catch (e) { muestraErrores(e); } finally { b.disabled = false; }
}
async function importaHoja(form) {
  const f = $("#nv-archivo").files[0], res = $("#nv-hoja-res");
  if (!f) { res.innerHTML = `<p class="nv-err">Elige un archivo CSV o Excel.</p>`; $("#nv-archivo").focus(); return; }
  const b = $("#nv-importar"); b.disabled = true; res.innerHTML = `<p class="nota">Leyendo ${esc(f.name)}…</p>`;
  try {
    const r = await api("POST", "/api/ordenes-nuevas/importar", await f.arrayBuffer(), {"X-Nombre-Archivo": encodeURIComponent(f.name), "Content-Type": "application/octet-stream"});
    res.innerHTML = "";
    NV.aviso = {tipo: "ok", texto: `${plural(r.ordenes.length, "orden añadida", "órdenes añadidas")} desde ${f.name}: ${r.ordenes.map(o => o.pedido).join(", ")}.`};
    form.reset(); await recargaNuevas();
  } catch (e) {
    res.innerHTML = `<div class="nv-aviso nv-aviso--error" role="alert"><b>${esc(e.message)}</b>${e.problemas && e.problemas.length ? `<ul class="nv-problemas">${
      e.problemas.slice(0, 30).map(p => `<li>${p.fila ? `Fila ${p.fila}` : esc(p.origen)}${p.campo ? `, ${esc(p.campo)}` : ""}: ${esc(p.mensaje)}</li>`).join("")}${e.problemas.length > 30 ? `<li>… y ${e.problemas.length - 30} más</li>` : ""}</ul>` : ""}</div>`;
  } finally { b.disabled = false; }
}
async function recargaNuevas() {
  const [l, s] = await Promise.all([api("GET", "/api/ordenes-nuevas"), api("GET", "/api/estado")]);
  NV.ordenes = l.ordenes; NV.estado = s; pintaNuevas();
}
async function bajaNueva(pedido) {
  if (!confirm(`¿Quitar la orden nueva ${pedido}? Saldrá del plan al replanificar.`)) return;
  try { await api("DELETE", `/api/ordenes-nuevas/${encodeURIComponent(pedido)}`); NV.aviso = {tipo: "ok", texto: `Orden ${pedido} quitada.`}; await recargaNuevas(); }
  catch (e) { NV.aviso = {tipo: "error", texto: e.message}; pintaNuevas(); }
}
async function replanifica() {
  NV.ocupado = true; NV.aviso = null; pintaNuevas();
  try {
    const r = await api("POST", "/api/replanificar");
    try { sessionStorage.setItem("planning-replan", JSON.stringify(r)); } catch (e) {}
    location.reload();
  } catch (e) {
    NV.ocupado = false;
    NV.aviso = {tipo: "error", html: `<b>No se ha podido replanificar.</b> ${esc(e.message)}${e.problemas && e.problemas.length ? `<ul class="nv-problemas">${e.problemas.slice(0, 20).map(p => `<li>${esc(String(p.mensaje))} (${esc(p.origen)}${p.fila ? `, fila ${p.fila}` : ""})</li>`).join("")}</ul>` : ""}`};
    pintaNuevas();
  }
}
function avisoReplan() {      // tras recargar: lo que ha salido de la replanificación
  let r = null;
  try { r = JSON.parse(sessionStorage.getItem("planning-replan") || "null"); sessionStorage.removeItem("planning-replan"); } catch (e) {}
  if (!r) return;
  NV.aviso = {tipo: r.ok ? "ok" : "error", texto: r.ok
    ? `Plan actualizado en ${num(r.segundos, 1)} s: ${plural(r.dias, "día", "días")}, ${plural(r.ordenes, "orden", "órdenes")} (${plural(r.nuevas, "nueva", "nuevas")}), ${r.tarde ? plural(r.tarde, "orden tarde", "órdenes tarde") : "ninguna tarde"}.`
    : `El plan nuevo no pasa la revisión: ${r.errores.slice(0, 3).join("; ")}`};
}
avisoReplan();
document.addEventListener("submit", e => {
  if (e.target.id === "nv-form") { e.preventDefault(); altaNueva(e.target); }
  if (e.target.id === "nv-hoja") { e.preventDefault(); importaHoja(e.target); }
});
function limpiaCampo(el) {     // al corregir un campo, su error desaparece
  if (!el.closest || !el.closest("#nv-form")) return;
  el.removeAttribute("aria-invalid");
  const err = document.getElementById(`${el.id}-err`); if (err) err.textContent = "";
}
document.addEventListener("change", e => { if (e.target.id === "nv-art") infoArticulo(); limpiaCampo(e.target); });
document.addEventListener("input", e => { if (e.target.id === "nv-cant") infoArticulo(); limpiaCampo(e.target); });

/* ================================================================= rutas */
const PAGINAS = {planning: pgPlanning, ordenes: pgOrdenes, nuevas: pgNuevas, material: pgMaterial, personas: pgPersonas, maquinas: pgMaquinas, reglas: pgReglas};
const esPagina = p => Object.hasOwn(PAGINAS, p);
let RUTA = {pag: "planning", o: null};
function leeRuta() {
  const raw = location.hash;
  if (raw && !raw.startsWith("#/")) return {...RUTA};          // anclas como #pagina: no son rutas
  let h = raw.replace(/^#\/?/, "");
  try { h = decodeURIComponent(h); } catch (e) {}
  const [pag, qs] = h.split("?");
  const o = new URLSearchParams(qs || "").get("o");
  return {pag: esPagina(pag) ? pag : "planning", o: o && ORD.has(o) ? o : null};
}
let primera = true;
function aplicaRuta(r = leeRuta()) {
  const cambia = r.pag !== RUTA.pag || primera;
  RUTA = r;
  if (cambia) {
    EST.fijado = null; sobre = null;
    $("#pagina").innerHTML = PAGINAS[r.pag]();
    if (r.pag === "nuevas") montaNuevas();
    pintaNav(); pintaCabecera();
    document.title = `${PAGS.find(x => x[0] === r.pag)[1]} · Planning del taller ${ddmm(DIAS[0].iso)} → ${ddmm(DIAS[ND - 1].iso)}`;
    if (!primera) { window.scrollTo(0, 0); $("#pagina").focus({preventScroll: true}); }
    primera = false;
  }
  const cambiaCajon = abreCajon(r.o);
  if (cambia || cambiaCajon) { ajustaTableros(); aplicaFoco(); pintaEstado(); if (EST.cajon) llevaA(EST.cajon); }
}
function apunta(pag, o, reemplaza) {     // deja la dirección al día si el navegador lo permite; si no, sigue igual
  const h = `#/${pag}${o ? "?o=" + encodeURIComponent(o) : ""}`;
  try {
    if (location.hash === h) return true;
    if (reemplaza) history.replaceState(history.state, "", h);
    else history.pushState(o ? {cajon: 1} : null, "", h);
    return location.hash === h;
  } catch (e) { return false; }
}
function irA(pag, o) {
  pag = esPagina(pag) ? pag : "planning"; o = o && ORD.has(o) ? o : null;
  if (pag === RUTA.pag && EST.cajon && !o) {                                  // cerrar el cajón
    const empujado = !!(history.state && history.state.cajon);
    aplicaRuta({pag, o: null});
    if (empujado) { try { history.back(); } catch (e) {} } else apunta(pag, null, true);
    return;
  }
  if (pag === RUTA.pag && EST.cajon && o) apunta(pag, o, true);               // otra orden con el cajón ya abierto
  else apunta(pag, o, false);
  aplicaRuta({pag, o});
}

/* ================================================================= eventos */
function quitaFijado() { EST.fijado = null; sincronizaBanderas(); aplicaFoco(); pintaEstado(); }
document.addEventListener("click", e => {
  const salto = e.target.closest("a.saltar");
  if (salto) {
    e.preventDefault();
    const d = salto.dataset.salta ? $("#" + salto.dataset.salta) : $("#pagina");
    if (d) d.focus();
    return;
  }
  const a = e.target.closest('a[href^="#/"]');
  if (a && !e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
    e.preventDefault();
    const [pag, qs] = a.getAttribute("href").slice(2).split("?");
    irA(pag, new URLSearchParams(qs || "").get("o")); return;
  }
  const el = e.target.closest("[data-accion],[data-modo],[data-zoom],[data-fija],[data-sct],[data-filtro],[data-orden]");
  if (!el) return;
  if (el.dataset.accion) {
    const ac = el.dataset.accion;
    if (ac === "cerrar") irA(RUTA.pag);
    else if (ac === "quitar") quitaFijado();
    else if (ac === "limpiar") { EST.buscar = ""; const i = $("#buscar"); if (i) { i.value = ""; i.focus(); } aplicaFoco(); pintaEstado(); }
    else if (ac === "todas") { EST.filtro = "todas"; EST.texto = ""; $("#chips-ord").innerHTML = chipsOrdenes(); $("#tabla-ord").innerHTML = tablaOrdenes();
      const i = $("#buscar-ord"); if (i) { i.value = ""; i.focus(); } }
    else if (ac === "imprimir") print();
    else if (ac === "replanificar") replanifica();
    else if (ac === "baja") bajaNueva(el.dataset.pedido);
    return;
  }
  if (el.dataset.modo) {
    EST.modo = el.dataset.modo; guarda();
    $$("[data-modo]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.modo === EST.modo)));
    $$(".gantt").forEach(g => { g.dataset.modo = EST.modo; });
    $$(".blk").forEach(b => { const o = ORD.get(b.dataset.orden); b.className = b.className.replace(/\b[cmx]-[a-z]+\b/, colorDe(o)); });
    pintaEstado(); return;
  }
  if (el.dataset.zoom) {
    EST.zoom = el.dataset.zoom; guarda();
    $$("[data-zoom]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.zoom === EST.zoom)));
    ajustaTableros(); if (EST.cajon) llevaA(EST.cajon); return;
  }
  if (el.dataset.fija) {
    const iso = el.dataset.fija, g = FC.find(x => x.iso === iso);
    const ya = EST.fijado && EST.fijado.clave === iso;
    EST.fijado = ya || !g ? null : {clave: iso, pedidos: new Set(g.os.map(o => o.pedido)), rel: new Set(g.os.flatMap(o => [...enlazadas(o.pedido)])),
      texto: `Resaltadas las órdenes que hacen falta el <b>${ddmm(iso)}</b> (${esc(g.nombres.join(", "))}) y sus semielaborados.`};
    sincronizaBanderas();
    if (EST.cajon) irA(RUTA.pag); else { aplicaFoco(); pintaEstado(); }
    return;
  }
  if (el.dataset.sct) {
    const ps = el.dataset.sct.split(",");
    if (ps.length === 1) { escondeTip(); irA(RUTA.pag, ps[0]); return; }
    const sale = new Set(ps.flatMap(p => [...arriba(p)]).filter(q => ORD.get(q).estado === "plan"));
    const espera = new Set(ps.flatMap(p => [...abajo(p)]).filter(q => ORD.get(q).estado === "plan"));
    EST.fijado = {clave: "sct:" + el.dataset.sct, pedidos: sale, rel: espera,
      texto: sale.size || espera.size ? `Resaltado lo que sale del taller para ${ps.map(esc).join(", ")} (subcontrata)${espera.size ? " y, más claro, lo que las espera en el taller" : ""}.`
                                      : `Las órdenes de subcontrata ${ps.map(esc).join(", ")} no llevan nada que salga del taller.`};
    sincronizaBanderas(); escondeTip();
    if (EST.cajon) irA(RUTA.pag); else { aplicaFoco(); pintaEstado(); }
    return;
  }
  if (el.dataset.filtro) {
    EST.filtro = el.dataset.filtro;
    $$("[data-filtro]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.filtro === EST.filtro)));
    $("#tabla-ord").innerHTML = tablaOrdenes(); return;
  }
  if (el.dataset.orden) { escondeTip(); irA(RUTA.pag, el.dataset.orden); }
});
document.addEventListener("input", e => {
  if (e.target.id === "buscar") {
    EST.buscar = e.target.value; EST.fijado = null; sincronizaBanderas();
    if (EST.cajon) irA(RUTA.pag); else { aplicaFoco(); pintaEstado(); }
  }
  if (e.target.id === "buscar-ord") { EST.texto = e.target.value; $("#tabla-ord").innerHTML = tablaOrdenes(); }
});
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  if (EST.cajon) { irA(RUTA.pag); e.preventDefault(); }
  else if (EST.fijado) quitaFijado();
  escondeTip();
});
const TIPABLE = ".gantt .blk,.sct,.bandera";
document.addEventListener("pointerover", e => {
  if (e.pointerType !== "mouse") return;
  const el = e.target.closest(TIPABLE);
  if (!el || el === sobre) return;
  sobre = el;
  aplicaFoco(focoDe(el));
  programaTip(el, e.clientX, e.clientY);
});
document.addEventListener("pointermove", e => {
  if (e.pointerType !== "mouse" || !TIP.classList.contains("ver")) { tipXY = [e.clientX, e.clientY]; return; }
  if (e.target.closest(TIPABLE)) colocaTip(e.clientX, e.clientY);
}, {passive: true});
document.addEventListener("pointerout", e => {
  const el = e.target.closest(TIPABLE); if (!el) return;
  if (e.relatedTarget && el.contains(e.relatedTarget)) return;
  sobre = null; escondeTip(); aplicaFoco();
});
document.addEventListener("focusin", e => {
  const el = e.target.closest && e.target.closest(TIPABLE); if (!el || !el.matches(":focus-visible")) return;
  const r = el.getBoundingClientRect();
  aplicaFoco(focoDe(el));
  const html = contenidoTip(el); if (html) muestraTip(html, r.left, r.bottom - 10, true);
});
document.addEventListener("focusout", e => { if (e.target.closest && e.target.closest(TIPABLE)) { escondeTip(); aplicaFoco(); } });
let rafResize = 0;
addEventListener("resize", () => { cancelAnimationFrame(rafResize); rafResize = requestAnimationFrame(() => { ajustaTableros(); const n = $(".nav-pestanas"); if (n) n.dispatchEvent(new Event("scroll")); }); });
addEventListener("popstate", () => aplicaRuta(leeRuta()));
addEventListener("hashchange", () => { const r = leeRuta(); if (r.pag !== RUTA.pag || r.o !== EST.cajon) aplicaRuta(r); });
addEventListener("scroll", escondeTip, {passive: true});
// imprimir: las hojas de trabajo salen abiertas, se imprima con el botón o con Cmd+P
let hojasAbiertas = null;
addEventListener("beforeprint", () => { const hs = $$("details.hoja"); hojasAbiertas = hs.map(d => d.open); hs.forEach(d => { d.open = true; }); });
addEventListener("afterprint", () => { if (hojasAbiertas) $$("details.hoja").forEach((d, i) => { d.open = !!hojasAbiertas[i]; }); hojasAbiertas = null; });

/* ---------------------------------------------------------------- arranque */
try { history.scrollRestoration = "manual"; } catch (e) {}
aplicaRuta();
