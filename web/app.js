/* Monitor de sensores - interfaz local
   Recibe las muestras por Server-Sent Events y dibuja todo con canvas (sin librerias externas). */

const SENSORES = [
  { id: "bpm",           nombre: "Pulso",       sensor: "V1706 / A0",      unidad: "BPM", color: "#f85149", dec: 0 },
  { id: "distancia_cm",  nombre: "Distancia",   sensor: "HY-SRF05 / D7-D8", unidad: "cm", color: "#4da3ff", dec: 1 },
  { id: "lux",           nombre: "Iluminancia", sensor: "BH1750 / I2C",    unidad: "lx",  color: "#e3b341", dec: 1 },
  { id: "temperatura_c", nombre: "Temperatura", sensor: "DHT11 / D4",      unidad: "°C", color: "#ff8a65", dec: 1 },
  { id: "humedad_pct",   nombre: "Humedad",     sensor: "DHT11 / D4",      unidad: "%",   color: "#3fb950", dec: 1 },
  { id: "movimiento",    nombre: "Movimiento",  sensor: "HC-SR501 / D9",   unidad: "0/1", color: "#bc8cff", dec: 0 },
];

const ORIGEN_COLUMNA = {
  tiempo_s: "millis() del Arduino, medido desde el fin de setup()",
  bpm: "Sensor de pulso V1706 (variable derivada por PulseSensorPlayground)",
  distancia_cm: "HY-SRF05: duracion de ECHO convertida con 0.0343/2  (-1 = sin eco)",
  lux: "BH1750 / GY-30 por bus I2C (readLightLevel)",
  temperatura_c: "DHT11 (readTemperature)",
  humedad_pct: "DHT11 (readHumidity)",
  movimiento: "HC-SR501 (digitalRead): 1 = deteccion, 0 = reposo",
};

const estado = {
  muestras: [],
  stats: {},
  activaciones: 0,
  registrando: false,
  seleccion: "lux",
  columnas: [],
};

const $ = (sel) => document.querySelector(sel);
const MAX_PUNTOS = 600;

/* ------------------------------------------------------------------ utilidades */
function fmt(valor, dec) {
  if (valor === null || valor === undefined || Number.isNaN(valor)) return "--";
  return Number(valor).toFixed(dec);
}

function valorVisible(id, muestra) {
  if (!muestra) return null;
  const v = muestra[id];
  if (id === "distancia_cm" && v < 0) return null;   // -1 = sin eco
  return v;
}

/* ------------------------------------------------------------------ tarjetas */
function construirTarjetas() {
  const cont = $("#tarjetas");
  cont.innerHTML = "";
  for (const s of SENSORES) {
    const el = document.createElement("article");
    el.className = "tarjeta" + (s.id === estado.seleccion ? " activa" : "");
    el.dataset.id = s.id;
    el.innerHTML = `
      <div class="tarjeta-cabecera">
        <span class="tarjeta-nombre">${s.nombre}</span>
        <span class="tarjeta-sensor">${s.sensor}</span>
      </div>
      <div class="tarjeta-valor">
        <span class="valor" data-valor>--</span>
        <span class="unidad" data-unidad>${s.id === "movimiento" ? "" : s.unidad}</span>
      </div>
      <div class="tarjeta-extra" data-extra></div>
      <canvas class="spark" data-spark></canvas>`;
    el.addEventListener("click", () => seleccionar(s.id));
    cont.appendChild(el);
  }
}

function seleccionar(id) {
  estado.seleccion = id;
  document.querySelectorAll(".tarjeta").forEach((t) => {
    t.classList.toggle("activa", t.dataset.id === id);
  });
  const s = SENSORES.find((x) => x.id === id);
  $("#grafico-titulo").textContent = `${s.nombre} (${s.unidad})`;
  $("#grafico-ayuda").textContent = `${s.sensor} · ultimas ${MAX_PUNTOS} muestras`;
  dibujarPrincipal();
}

function actualizarTarjetas() {
  const ultima = estado.muestras[estado.muestras.length - 1];
  for (const s of SENSORES) {
    const tarjeta = document.querySelector(`.tarjeta[data-id="${s.id}"]`);
    if (!tarjeta) continue;
    const elValor = tarjeta.querySelector("[data-valor]");
    const elExtra = tarjeta.querySelector("[data-extra]");
    const st = estado.stats[s.id];

    if (s.id === "movimiento") {
      const activo = ultima && ultima.movimiento === 1;
      elValor.innerHTML = `<span class="insignia ${activo ? "activo" : "inactivo"}">${activo ? "ACTIVO" : "REPOSO"}</span>`;
      elValor.style.fontSize = "20px";
      elExtra.textContent = `${estado.activaciones} activacion(es) en la sesion`;
    } else if (s.id === "distancia_cm" && ultima && ultima.distancia_cm < 0) {
      elValor.innerHTML = `<span class="insignia sin-eco">SIN ECO</span>`;
      elValor.style.fontSize = "20px";
      tarjeta.querySelector("[data-unidad]").textContent = "";
      elExtra.textContent = "no retorno eco en 30 ms (fuera de rango)";
    } else {
      const v = ultima ? ultima[s.id] : null;
      elValor.style.fontSize = "";
      tarjeta.querySelector("[data-unidad]").textContent = s.unidad;
      elValor.textContent = (s.id === "bpm" && v === 0) ? "--" : fmt(v, s.dec);
      if (s.id === "bpm" && v === 0) {
        elExtra.textContent = "sin latido detectado todavia";
      } else if (st && st.min !== undefined) {
        elExtra.textContent = `min ${fmt(st.min, s.dec)}  ·  max ${fmt(st.max, s.dec)}  ·  prom ${fmt(st.prom, s.dec)}`;
      } else {
        elExtra.textContent = "";
      }
    }
    dibujarSpark(tarjeta.querySelector("[data-spark]"), s);
  }
}

/* ------------------------------------------------------------------ canvas */
function preparar(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 300;
  const h = canvas.clientHeight || 60;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}

function serie(id, n) {
  const datos = estado.muestras.slice(-n);
  return datos.map((m) => ({ t: m.tiempo_s, v: valorVisible(id, m) }));
}

function rango(puntos, id) {
  const vals = puntos.map((p) => p.v).filter((v) => v !== null && v !== undefined);
  if (!vals.length) return null;
  let min = Math.min(...vals), max = Math.max(...vals);
  if (id === "movimiento") return { min: 0, max: 1 };
  if (min === max) { min -= 1; max += 1; }
  const margen = (max - min) * 0.12;
  return { min: min - margen, max: max + margen };
}

function segmentos(puntos) {
  // agrupa los puntos en tramos continuos, cortando donde el valor es nulo ("sin eco")
  const tramos = [];
  let actual = [];
  puntos.forEach((p, i) => {
    if (p.v === null || p.v === undefined) {
      if (actual.length) { tramos.push(actual); actual = []; }
    } else {
      actual.push({ i, t: p.t, v: p.v });
    }
  });
  if (actual.length) tramos.push(actual);
  return tramos;
}

function dibujarSpark(canvas, s) {
  const { ctx, w, h } = preparar(canvas);
  const puntos = serie(s.id, 120);
  const r = rango(puntos, s.id);
  if (!r || puntos.length < 2) return;
  const x = (i) => (i / (puntos.length - 1)) * w;
  const y = (v) => h - 3 - ((v - r.min) / (r.max - r.min)) * (h - 6);

  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, s.color + "40");
  grad.addColorStop(1, s.color + "00");

  const trazo = (tramo) => {
    ctx.beginPath();
    tramo.forEach((p, k) => (k ? ctx.lineTo(x(p.i), y(p.v)) : ctx.moveTo(x(p.i), y(p.v))));
  };

  for (const tramo of segmentos(puntos)) {
    if (tramo.length < 2) continue;
    trazo(tramo);
    ctx.lineTo(x(tramo[tramo.length - 1].i), h);
    ctx.lineTo(x(tramo[0].i), h);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    trazo(tramo);
    ctx.strokeStyle = s.color;
    ctx.lineWidth = 1.8;
    ctx.lineJoin = "round";
    ctx.stroke();
  }

  const ult = [...puntos].reverse().find((p) => p.v !== null);
  if (ult) {
    const i = puntos.lastIndexOf(ult);
    ctx.beginPath();
    ctx.arc(x(i), y(ult.v), 2.6, 0, Math.PI * 2);
    ctx.fillStyle = s.color;
    ctx.fill();
  }
}

function colorTexto() {
  return getComputedStyle(document.body).getPropertyValue("--texto-2").trim() || "#9aa7b5";
}
function colorBorde() {
  return getComputedStyle(document.body).getPropertyValue("--borde").trim() || "#253040";
}

function dibujarPrincipal() {
  const canvas = $("#grafico-principal");
  const { ctx, w, h } = preparar(canvas);
  const s = SENSORES.find((x) => x.id === estado.seleccion);
  const puntos = serie(s.id, MAX_PUNTOS);
  const padI = 52, padD = 30, padS = 12, padB = 26;
  const gw = w - padI - padD, gh = h - padS - padB;

  ctx.font = "11px ui-monospace, monospace";
  ctx.fillStyle = colorTexto();

  const r = rango(puntos, s.id);
  if (!r || puntos.length < 2) {
    ctx.textAlign = "center";
    ctx.fillText("Esperando muestras del Arduino…", w / 2, h / 2);
    return;
  }

  const t0 = puntos[0].t, t1 = puntos[puntos.length - 1].t;
  const span = Math.max(t1 - t0, 1);
  const X = (t) => padI + ((t - t0) / span) * gw;
  const Y = (v) => padS + gh - ((v - r.min) / (r.max - r.min)) * gh;

  // rejilla + eje Y
  const pasos = s.id === "movimiento" ? 1 : 4;
  ctx.strokeStyle = colorBorde();
  ctx.lineWidth = 1;
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= pasos; i++) {
    const v = r.min + ((r.max - r.min) * i) / pasos;
    const y = Y(v);
    ctx.beginPath();
    ctx.moveTo(padI, y);
    ctx.lineTo(w - padD, y);
    ctx.stroke();
    ctx.fillText(fmt(v, s.id === "movimiento" ? 0 : s.dec), padI - 8, y);
  }

  // eje X (segundos)
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (let i = 0; i <= 4; i++) {
    const t = t0 + (span * i) / 4;
    ctx.textAlign = i === 0 ? "left" : i === 4 ? "right" : "center";
    ctx.fillText(`${t.toFixed(0)} s`, X(t), padS + gh + 7);
  }

  // serie
  if (s.id === "movimiento") {
    ctx.beginPath();
    puntos.forEach((p, i) => {
      const x = X(p.t), y = Y(p.v);
      if (i === 0) ctx.moveTo(x, y);
      else { ctx.lineTo(x, Y(puntos[i - 1].v)); ctx.lineTo(x, y); }
    });
    ctx.strokeStyle = s.color;
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.lineTo(X(t1), Y(r.min));
    ctx.lineTo(X(t0), Y(r.min));
    ctx.closePath();
    ctx.fillStyle = s.color + "2e";
    ctx.fill();
  } else {
    for (const tramo of segmentos(puntos)) {
      if (tramo.length < 2) continue;
      ctx.beginPath();
      tramo.forEach((p, k) => (k ? ctx.lineTo(X(p.t), Y(p.v)) : ctx.moveTo(X(p.t), Y(p.v))));
      ctx.strokeStyle = s.color;
      ctx.lineWidth = 2;
      ctx.lineJoin = "round";
      ctx.stroke();
    }
  }

  // ultimo valor destacado
  const ult = [...puntos].reverse().find((p) => p.v !== null);
  if (ult) {
    ctx.beginPath();
    ctx.arc(X(ult.t), Y(ult.v), 3.5, 0, Math.PI * 2);
    ctx.fillStyle = s.color;
    ctx.fill();
  }
}

/* ------------------------------------------------------------------ paneles */
function actualizarCrudas(lineas) {
  $("#crudas").textContent = lineas.length ? lineas.join("\n") : "Esperando datos…";
}

function actualizarEventos(eventos) {
  const ul = $("#eventos");
  if (!eventos.length) {
    ul.innerHTML = '<li class="tenue">Sin eventos todavia.</li>';
    return;
  }
  ul.innerHTML = eventos
    .map((e) => `<li><span class="hora">${e.hora}</span><span class="${e.clase}">${e.texto}</span></li>`)
    .join("");
}

function actualizarRegistro(reg) {
  estado.registrando = reg.registrando;
  $("#rec-punto").classList.toggle("activo", reg.registrando);
  $("#rec-titulo").textContent = reg.registrando ? "Registrando en CSV" : "Registro detenido";
  $("#rec-archivo").textContent = reg.nombre_archivo || "Sin archivo";
  $("#filas").textContent = reg.filas;
  const pct = Math.min(100, (reg.filas / reg.meta) * 100);
  $("#progreso-barra").style.width = pct + "%";
  const faltan = Math.max(0, reg.meta - reg.filas);
  $("#progreso-pie").textContent = faltan
    ? `Faltan ${faltan} registros (~${Math.ceil(faltan / 60)} min a 1 Hz)`
    : `Requisito cumplido: ${reg.filas} registros validos`;

  const btn = $("#btn-registro");
  btn.textContent = reg.registrando ? "Detener registro" : "Iniciar registro";
  btn.className = "btn " + (reg.registrando ? "btn-detener" : "btn-primario");
  $("#btn-descargar").classList.toggle("oculto", !reg.nombre_archivo);
}

function actualizarConexion(e) {
  const punto = $("#punto");
  punto.className = "punto " + e.conexion;
  const titulos = {
    conectado: "Conectado", esperando: "Esperando datos", buscando: "Sin puerto",
    error: "Error de conexion", iniciando: "Iniciando",
  };
  $("#estado-titulo").textContent = titulos[e.conexion] || e.conexion;
  $("#estado-detalle").textContent = e.mensaje + (e.puerto && e.conexion !== "buscando" ? ` (${e.puerto})` : "");
}

function construirTablaColumnas(columnas) {
  const tbody = $("#tabla-columnas tbody");
  tbody.innerHTML = columnas
    .map((c) => `<tr><td>${c.id}</td><td>${c.nombre}</td><td>${c.unidad}</td><td>${ORIGEN_COLUMNA[c.id] || ""}</td></tr>`)
    .join("");
}

/* ------------------------------------------------------------------ datos */
function agregarMuestra(m) {
  estado.muestras.push(m);
  if (estado.muestras.length > MAX_PUNTOS * 2) estado.muestras.splice(0, estado.muestras.length - MAX_PUNTOS * 2);
}

function redibujar() {
  actualizarTarjetas();
  dibujarPrincipal();
}

async function cargarEstado() {
  const r = await fetch("/api/estado");
  const d = await r.json();
  estado.muestras = d.historial || [];
  estado.stats = d.stats || {};
  estado.activaciones = d.activaciones || 0;
  estado.columnas = d.columnas || [];
  construirTablaColumnas(estado.columnas);
  $("#encabezado-csv").textContent = d.encabezado;
  actualizarConexion(d.estado);
  actualizarRegistro(d.registro);
  actualizarEventos(d.eventos || []);
  actualizarCrudas(d.crudas || []);
  redibujar();
}

function conectarStream() {
  const es = new EventSource("/api/stream");
  const crudas = [];
  es.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.tipo === "muestra") {
      agregarMuestra(msg.muestra);
      estado.stats = msg.stats;
      estado.activaciones = msg.activaciones;
      actualizarRegistro(msg.registro);
      crudas.unshift(msg.cruda);
      if (crudas.length > 12) crudas.pop();
      actualizarCrudas(crudas);
      redibujar();
    } else if (msg.tipo === "estado") {
      actualizarConexion(msg);
    } else if (msg.tipo === "registro") {
      actualizarRegistro(msg);
    } else if (msg.tipo === "evento") {
      cargarEventos();
    } else if (msg.tipo === "reinicio") {
      estado.muestras = [];
      estado.stats = {};
      estado.activaciones = 0;
      crudas.length = 0;
      actualizarRegistro(msg.registro);
      actualizarCrudas([]);
      redibujar();
    }
  };
  es.onerror = () => {
    $("#estado-titulo").textContent = "Servidor no disponible";
    $("#estado-detalle").textContent = "Se perdio la conexion con monitor.py. Reintentando…";
    $("#punto").className = "punto error";
  };
}

let pendienteEventos = false;
async function cargarEventos() {
  if (pendienteEventos) return;
  pendienteEventos = true;
  setTimeout(async () => {
    pendienteEventos = false;
    try {
      const d = await (await fetch("/api/estado")).json();
      actualizarEventos(d.eventos || []);
      actualizarConexion(d.estado);
    } catch (_) { /* servidor caido */ }
  }, 200);
}

async function accionRegistro(accion) {
  try {
    const r = await fetch("/api/registro", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ accion }),
    });
    actualizarRegistro(await r.json());
  } catch (_) { /* servidor caido */ }
}

/* ------------------------------------------------------------------ arranque */
construirTarjetas();
seleccionar(estado.seleccion);
cargarEstado().then(conectarStream);

$("#btn-registro").addEventListener("click", () => accionRegistro(estado.registrando ? "detener" : "iniciar"));
$("#btn-nuevo").addEventListener("click", () => {
  if (confirm("Se cerrara el archivo actual y se creara uno nuevo. Continuar?")) accionRegistro("nuevo");
});
window.addEventListener("resize", redibujar);
