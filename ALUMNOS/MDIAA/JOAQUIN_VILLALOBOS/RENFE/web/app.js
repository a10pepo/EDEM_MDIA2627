"use strict";
/* Frontend (Fase 6): pide datos a la API cada 5 s y mueve los trenes suavemente por el mapa.
   El navegador SOLO habla con /api (nginx lo reenvia a FastAPI): nunca con la base de datos. */

// ------------------------------------------------------------------ Configuracion
const API = "/api";
// Renfe actualiza cada ~15 s, pero se pregunta cada 5 s para enterarse de cada lectura nueva con poco retraso:
// si se preguntara cada 15 s, el retraso variaria entre 0 y 15 s y los trenes irian a tirones
const SONDEO_MS = 5000;
const HISTORIAL_MIN = 30;                // Ventana de "alertas anteriores"
const MAX_ALERTAS = 500;                 // Maximo que devuelve /getAlertas por peticion
const FUNDIDO_ENTRADA_MS = 800;
const FUNDIDO_SALIDA_MS = 1500;
const COLOR = { tren: "#22d3ee", alerta: "#ff3b5c", borde: "#0d1117" };
const TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/";
const ATRIBUCION = "Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ";
const ESTADOS = { IN_TRANSIT_TO: "En camino a", STOPPED_AT: "Parado en", INCOMING_AT: "Llegando a" };

const esMovil = () => window.matchMedia("(max-width: 767px)").matches;
const fmtHora = new Intl.DateTimeFormat("es-ES", { timeZone: "Europe/Madrid", hour: "2-digit", minute: "2-digit", second: "2-digit" });
const hora = (iso) => (iso ? fmtHora.format(new Date(iso)) : "—");
const metros = (m) => (m >= 1000 ? `${(m / 1000).toLocaleString("es-ES", { maximumFractionDigits: 1 })} km` : `${Math.round(m)} m`);
const hace = (iso) => {
  const s = Math.max(0, Math.round((Date.now() - new Date(iso)) / 1000));
  return s < 90 ? `hace ${s} s` : s < 5400 ? `hace ${Math.round(s / 60)} min` : `hace ${Math.round(s / 3600)} h`;
};
const escapar = (t) => String(t ?? "—").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = (id) => document.getElementById(id);

// ------------------------------------------------------------------ Mapa
// preferCanvas: los ~150 puntos se dibujan en un <canvas>, mucho mas fluido al animar que 150 elementos SVG
const PENINSULA = [[36.0, -9.3], [43.8, 3.3]];
const mapa = L.map("mapa", { preferCanvas: true, minZoom: 5, maxZoom: 16, zoomSnap: 0.5 }).setView([40.2, -3.7], 6);
L.tileLayer(TILES + "World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", { attribution: ATRIBUCION, maxZoom: 16 }).addTo(mapa);
L.tileLayer(TILES + "World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", { maxZoom: 16 }).addTo(mapa);
L.control.scale({ imperial: false, position: "bottomleft" }).addTo(mapa);

const capaLineas = L.layerGroup().addTo(mapa);      // lineas entre parejas en alerta ahora
const capaSeleccion = L.layerGroup().addTo(mapa);   // linea de una alerta anterior seleccionada

// ------------------------------------------------------------------ Estado
const trenes = new Map();      // vehicle_id -> { marcador, halo, desde, hasta, actual, t0, dur, nacido, saliendo, alerta, opacidad }
let ultimaLectura = null;      // last_received_at de la ultima respuesta (texto ISO)
let alertasAhora = [];         // [{ alerta, linea }]
let seleccion = null;          // "idA|idB" de la alerta seleccionada
let atenuado = false;          // true si los datos son antiguos o la API no responde
let freshnessMs = 120000;

// ------------------------------------------------------------------ Trenes en el mapa
function crearTren(t, ahora) {
  const pos = [t.latitude, t.longitude];
  const marcador = L.circleMarker(pos, { radius: 4.5, weight: 1, color: COLOR.borde, fillColor: COLOR.tren, fillOpacity: 0, opacity: 0 })
    .bindTooltip(`Tren ${escapar(t.vehicle_id)}`, { direction: "top", offset: [0, -6] })
    .on("click", () => abrirFicha(t.vehicle_id))
    .addTo(mapa);
  return { id: t.vehicle_id, marcador, halo: null, desde: pos, hasta: pos, actual: pos, t0: ahora, dur: 1, nacido: ahora, saliendo: null, alerta: false, opacidad: -1 };
}

function marcarAlerta(tren, alerta) {
  if (tren.alerta === alerta) return;
  tren.alerta = alerta;
  // En alerta: rojo, mas grande y con halo pulsante (no depender solo del color)
  tren.marcador.setRadius(alerta ? 7 : 4.5).setStyle({ fillColor: alerta ? COLOR.alerta : COLOR.tren });
  if (alerta) {
    tren.halo = L.circleMarker(tren.actual, { radius: 8, weight: 2, color: COLOR.alerta, fill: false, interactive: false }).addTo(mapa);
    tren.marcador.bringToFront();
  } else if (tren.halo) {
    tren.halo.remove();
    tren.halo = null;
  }
}

/* Clave de la animacion: cuando llega una lectura nueva, cada tren sale desde donde se esta DIBUJANDO ahora
   y llega a la posicion nueva justo cuando toca la siguiente lectura. Asi se pinta "una lectura por detras"
   y el tren esta siempre en movimiento, sin saltos ni paradas. */
function aplicarPosiciones(datos) {
  const ahora = performance.now();
  const primera = ultimaLectura === null;
  if (datos.last_received_at === ultimaLectura) return;        // Renfe no ha actualizado: no hay nada que mover

  // Duracion = tiempo real entre esta lectura y la anterior (entre 5 y 30 s)
  const dur = primera ? 1 : Math.min(30000, Math.max(5000, new Date(datos.last_received_at) - new Date(ultimaLectura)));
  ultimaLectura = datos.last_received_at;

  if (datos.count === 0) return;                                // Sin datos recientes: se quedan los trenes que habia, atenuados

  const vistos = new Set();
  for (const t of datos.trains) {
    vistos.add(t.vehicle_id);
    let tren = trenes.get(t.vehicle_id);
    if (!tren) {
      tren = crearTren(t, ahora);
      trenes.set(t.vehicle_id, tren);
    } else {
      tren.desde = tren.actual;
      tren.hasta = [t.latitude, t.longitude];
      tren.t0 = ahora;
      tren.dur = dur;
      tren.saliendo = null;                                     // por si estaba desapareciendo y ha vuelto
    }
    marcarAlerta(tren, t.alerting);
  }
  for (const tren of trenes.values()) {                         // Los que ya no vienen en el feed se desvanecen
    if (!vistos.has(tren.id) && tren.saliendo === null) tren.saliendo = ahora;
  }
}

function cuadro(ahora) {
  for (const tren of trenes.values()) {
    // 1. Posicion: interpolacion lineal entre "desde" y "hasta"
    const k = Math.min(1, (ahora - tren.t0) / tren.dur);
    tren.actual = [tren.desde[0] + (tren.hasta[0] - tren.desde[0]) * k, tren.desde[1] + (tren.hasta[1] - tren.desde[1]) * k];
    tren.marcador.setLatLng(tren.actual);

    // 2. Opacidad: fundido de entrada/salida y atenuado si los datos no son recientes
    let op = Math.min(1, (ahora - tren.nacido) / FUNDIDO_ENTRADA_MS);
    if (tren.saliendo !== null) {
      op = Math.max(0, 1 - (ahora - tren.saliendo) / FUNDIDO_SALIDA_MS);
      if (op === 0) {
        tren.marcador.remove();
        tren.halo?.remove();
        trenes.delete(tren.id);
        continue;
      }
    }
    if (atenuado) op *= 0.35;
    op = Math.round(op * 20) / 20;                              // solo se redibuja el estilo cuando cambia de verdad
    if (op !== tren.opacidad) {
      tren.opacidad = op;
      tren.marcador.setStyle({ opacity: op, fillOpacity: op * 0.95 });
    }

    // 3. Halo pulsante de los trenes en alerta
    if (tren.halo) {
      const fase = (ahora % 1600) / 1600;
      tren.halo.setLatLng(tren.actual).setRadius(8 + 12 * fase).setStyle({ opacity: (1 - fase) * 0.7 * op });
    }
  }

  // 4. Las lineas de las parejas en alerta siguen a sus trenes
  for (const { alerta, linea } of alertasAhora) {
    const a = trenes.get(alerta.vehicle_id_a), b = trenes.get(alerta.vehicle_id_b);
    if (a && b) linea.setLatLngs([a.actual, b.actual]);
  }
  requestAnimationFrame(cuadro);
}

// ------------------------------------------------------------------ Alertas (panel y lineas)
const clave = (a) => `${a.vehicle_id_a}|${a.vehicle_id_b}`;

function itemAlerta(a, conHora) {
  const li = document.createElement("li");
  li.tabIndex = 0;
  li.dataset.clave = clave(a);
  li.innerHTML = `<span class="par">${escapar(a.vehicle_id_a)} ↔ ${escapar(a.vehicle_id_b)}</span>
                  <span class="dist">${metros(a.distance_meters)}</span>
                  ${conHora ? `<span class="hora">${hora(a.received_at)} · umbral ${metros(a.threshold_meters)}</span>` : ""}`;
  const elegir = () => seleccionarAlerta(a, conHora);
  li.addEventListener("click", elegir);
  li.addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), elegir()));
  if (seleccion === clave(a)) li.classList.add("seleccionada");
  return li;
}

function pintarAlertas(alertas, ultima) {
  const ahora = alertas.filter((a) => a.received_at === ultima).sort((x, y) => x.distance_meters - y.distance_meters);
  const clavesAhora = new Set(ahora.map(clave));

  // Anteriores: una fila por pareja (la mas reciente), sin las que siguen en alerta ahora
  const vistas = new Set();
  const antes = alertas.filter((a) => {
    const k = clave(a);
    if (clavesAhora.has(k) || vistas.has(k)) return false;
    vistas.add(k);
    return true;
  });

  // Lineas discontinuas entre las parejas en alerta ahora
  capaLineas.clearLayers();
  alertasAhora = ahora.map((alerta) => {
    const linea = L.polyline([[alerta.latitude_a, alerta.longitude_a], [alerta.latitude_b, alerta.longitude_b]], {
      color: COLOR.alerta, weight: seleccion === clave(alerta) ? 4 : 2, dashArray: "6 6", opacity: 0.9,
    }).bindTooltip(`${escapar(alerta.vehicle_id_a)} ↔ ${escapar(alerta.vehicle_id_b)}: ${metros(alerta.distance_meters)}`, { sticky: true });
    capaLineas.addLayer(linea);
    return { alerta, linea };
  });

  const listaAhora = $("alertas-ahora");
  listaAhora.replaceChildren(...(ahora.length ? ahora.map((a) => itemAlerta(a, false)) : [vacio("Sin alertas en la última lectura")]));
  const listaAntes = $("alertas-antes");
  listaAntes.replaceChildren(...(antes.length ? antes.map((a) => itemAlerta(a, true)) : [vacio(`Ninguna otra pareja en los últimos ${HISTORIAL_MIN} min`)]));

  // Si la API corto en el maximo de 500, la lista no cubre los 30 min enteros: el titulo dice desde cuando cubre de verdad
  const cubreTodo = alertas.length < MAX_ALERTAS;
  $("titulo-antes").textContent = cubreTodo || !alertas.length
    ? `Últimos ${HISTORIAL_MIN} minutos`
    : `Anteriores · desde las ${hora(alertas[alertas.length - 1].received_at).slice(0, 5)}`;

  $("kpi-alertas").textContent = ahora.length;
}

function vacio(texto) {
  const li = document.createElement("li");
  li.className = "vacio";
  li.textContent = texto;
  return li;
}

function seleccionarAlerta(a, anterior) {
  seleccion = clave(a);
  document.querySelectorAll(".alertas li").forEach((li) => li.classList.toggle("seleccionada", li.dataset.clave === seleccion));
  alertasAhora.forEach(({ alerta, linea }) => linea.setStyle({ weight: clave(alerta) === seleccion ? 4 : 2 }));

  // Una alerta anterior ya no tiene linea viva: se dibuja con las coordenadas que se guardaron en ese momento
  capaSeleccion.clearLayers();
  const puntos = [[a.latitude_a, a.longitude_a], [a.latitude_b, a.longitude_b]];
  if (anterior) {
    L.polyline(puntos, { color: COLOR.alerta, weight: 3, dashArray: "2 6", opacity: 0.8 })
      .bindTooltip(`${metros(a.distance_meters)} a las ${hora(a.received_at)}`, { permanent: true, direction: "top" })
      .addTo(capaSeleccion);
  }
  mapa.flyToBounds(L.latLngBounds(puntos).pad(0.5), { maxZoom: 14, duration: 0.8 });
  if (esMovil()) $("panel").classList.add("plegado");
}

// ------------------------------------------------------------------ Ficha de un tren (popup)
async function abrirFicha(id) {
  const tren = trenes.get(id);
  if (!tren) return;
  const popup = L.popup({ offset: [0, -4] }).setLatLng(tren.actual).setContent(`<div class="ficha"><h3>Tren ${escapar(id)}</h3>Cargando…</div>`).openOn(mapa);
  try {
    const t = await pedir(`/getTren/${encodeURIComponent(id)}`);
    const parejas = alertasAhora.filter(({ alerta }) => alerta.vehicle_id_a === id || alerta.vehicle_id_b === id)
      .map(({ alerta }) => `${escapar(alerta.vehicle_id_a === id ? alerta.vehicle_id_b : alerta.vehicle_id_a)} a ${metros(alerta.distance_meters)}`);
    popup.setContent(`<div class="ficha">
      <h3>Tren ${escapar(t.vehicle_id)}${parejas.length ? '<span class="etiqueta">EN ALERTA</span>' : ""}</h3>
      <table>
        ${parejas.length ? `<tr><td>Cerca de</td><td>${parejas.join("<br>")}</td></tr>` : ""}
        <tr><td>Viaje</td><td>${escapar(t.trip_id)}</td></tr>
        <tr><td>${escapar(ESTADOS[t.current_status] || "Parada")}</td><td>${escapar(t.stop_id)}</td></tr>
        <tr><td>Posición</td><td>${t.latitude.toFixed(5)}, ${t.longitude.toFixed(5)}</td></tr>
        <tr><td>Recibido</td><td>${hora(t.received_at)} (${hace(t.received_at)})</td></tr>
      </table></div>`);
  } catch {
    popup.setContent(`<div class="ficha"><h3>Tren ${escapar(id)}</h3>No se pudo cargar la ficha.</div>`);
  }
}

// ------------------------------------------------------------------ Estado del servicio
function pintarEstado(estado, datos) {
  const banda = $("banda");
  const punto = $("estado-punto");
  punto.className = `punto ${estado}`;
  atenuado = estado !== "ok";
  banda.hidden = estado === "ok";
  banda.className = `banda ${estado}`;
  if (estado === "caido") banda.textContent = `Servicio no disponible · reintentando cada ${SONDEO_MS / 1000} s`;
  if (estado === "antiguo") banda.textContent = `Sin datos recientes · última lectura ${datos?.last_received_at ? hace(datos.last_received_at) : "desconocida"}`;
  if (datos) {
    // Sin datos recientes la API devuelve 0 trenes, pero en el mapa siguen los ultimos (atenuados): se cuentan esos
    $("kpi-trenes").textContent = datos.count || trenes.size;
    $("kpi-umbral").textContent = metros(datos.threshold_meters);
  }
}

function pintarUltima() {
  $("ultima").textContent = ultimaLectura ? `Última lectura ${hora(ultimaLectura)} · ${hace(ultimaLectura)}` : "Sin conexión con la API";
}

// ------------------------------------------------------------------ Sondeo de la API
async function pedir(ruta) {
  // Tiempo maximo de 8 s: si la API no contesta, mejor mostrar el error que quedarse esperando para siempre
  const respuesta = await fetch(API + ruta, { cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (!respuesta.ok) throw new Error(`${ruta} → HTTP ${respuesta.status}`);
  return respuesta.json();
}

async function sondear() {
  try {
    const desde = new Date(Date.now() - HISTORIAL_MIN * 60000).toISOString();
    const [posiciones, alertas] = await Promise.all([
      pedir("/getPosiciones"),
      pedir(`/getAlertas?limit=${MAX_ALERTAS}&desde=${encodeURIComponent(desde)}`),
    ]);
    freshnessMs = posiciones.freshness_seconds * 1000;
    const nueva = posiciones.last_received_at !== ultimaLectura;
    aplicarPosiciones(posiciones);
    if (nueva) pintarAlertas(alertas, posiciones.last_received_at);   // misma lectura: no se repinta la lista (no parpadea)
    const reciente = posiciones.last_received_at && Date.now() - new Date(posiciones.last_received_at) < freshnessMs;
    pintarEstado(reciente ? "ok" : "antiguo", posiciones);
  } catch (error) {
    console.warn("API no disponible:", error.message);
    pintarEstado("caido");
  } finally {
    pintarUltima();
    setTimeout(sondear, SONDEO_MS);
  }
}

// ------------------------------------------------------------------ Arranque
$("cabecera").addEventListener("click", () => esMovil() && $("panel").classList.toggle("plegado"));
if (esMovil()) $("panel").classList.add("plegado");
// Encuadre inicial: la peninsula entera; en movil, por encima del panel inferior.
// Si la pestaña se abre en segundo plano el mapa mide 0 px y Leaflet pondria el zoom maximo: se espera a que tenga tamaño
(function encuadrar() {
  if ($("mapa").clientWidth === 0) return requestAnimationFrame(encuadrar);   // (no usar mapa.getSize(): guarda el primer valor)
  mapa.invalidateSize({ pan: false });                                        // que Leaflet vuelva a medir el contenedor
  mapa.fitBounds(PENINSULA, { paddingBottomRight: [0, esMovil() ? $("panel").offsetHeight : 0] });
})();
setInterval(pintarUltima, 1000);                 // el "hace X s" avanza cada segundo
requestAnimationFrame(cuadro);
sondear();
