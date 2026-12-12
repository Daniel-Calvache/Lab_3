// Cliente 2: consulta la API HTTP del servidor cada 2 segundos y actualiza el panel.

const INTERVALO_MS = 2000;
const N_MEDICIONES = 60;

const $ = (id) => document.getElementById(id);
let sensorSeleccionado = null;

function escapar(texto) {
  return String(texto ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function hora(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleTimeString();
}

function fechaHora(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString();
}

async function obtener(ruta) {
  const r = await fetch(ruta, { cache: "no-store" });
  if (!r.ok) throw new Error(`${ruta}: HTTP ${r.status}`);
  return r.json();
}

// --------------------------------------------------------------- sensores
const INACTIVO_S = 15; // sin mediciones durante este tiempo = sensor detenido

function pintarSensores(sensores, horaServidor) {
  const cont = $("sensores");
  if (!sensores.length) {
    cont.innerHTML = '<p class="vacio">Esperando datos del sensor por UDP…</p>';
    return;
  }
  const ahora = new Date(horaServidor);
  cont.innerHTML = sensores.map((s) => {
    const alarma = s.estado_alarma === "ALARMA";
    const inactivo = !s.ultima_medicion || (ahora - new Date(s.ultima_medicion)) / 1000 > INACTIVO_S;
    const udp = s.udp;
    const valor = s.ultimo_valor ?? "–";
    const clase = inactivo ? "inactivo" : alarma ? "en-alarma" : "";
    const etiqueta = inactivo ? "SIN DATOS" : alarma ? "ALARMA" : "NORMAL";
    return `
      <article class="sensor ${clase}">
        <div class="sensor-cabecera">
          <h3>${escapar(s.sensor_id)}</h3>
          <span class="estado">${etiqueta}</span>
        </div>
        <div class="valor">${escapar(valor)} <small>${escapar(s.unidad ?? "")}</small></div>
        <dl class="detalles">
          <dt>Variable</dt><dd>${escapar(s.tipo ?? "–")}</dd>
          <dt>Umbral</dt><dd>${escapar(s.umbral ?? "–")} ${escapar(s.unidad ?? "")}</dd>
          <dt>Última medición</dt><dd>${hora(s.ultima_medicion)}</dd>
          <dt>Última alarma</dt><dd>${hora(s.ultima_alarma)}</dd>
          <dt>Datagramas UDP</dt><dd>${udp.recibidos}</dd>
          <dt>Perdidos / desordenados</dt><dd>${udp.perdidos} / ${udp.fuera_de_orden}</dd>
          <dt>Origen UDP</dt><dd>${escapar(s.origen_udp ?? "–")}</dd>
        </dl>
      </article>`;
  }).join("");
}

function actualizarFiltro(sensores) {
  const select = $("filtro-sensor");
  const ids = sensores.map((s) => s.sensor_id);
  if (!sensorSeleccionado || !ids.includes(sensorSeleccionado)) {
    sensorSeleccionado = ids[0] ?? null;
  }
  const actuales = [...select.options].map((o) => o.value).join("|");
  if (actuales !== ids.join("|")) {
    select.innerHTML = ids.map((id) => `<option value="${escapar(id)}">${escapar(id)}</option>`).join("");
  }
  select.value = sensorSeleccionado ?? "";
  select.hidden = ids.length <= 1;
}

// ------------------------------------------------------------- mediciones
function pintarMediciones(mediciones) {
  const filas = [...mediciones].reverse().map((m) => `
    <tr>
      <td>${m.seq}</td>
      <td>${hora(m.recibido)}</td>
      <td class="${m.valor > m.umbral ? "sobre" : ""}">${m.valor} ${escapar(m.unidad)}</td>
      <td>${m.umbral} ${escapar(m.unidad)}</td>
      <td>${escapar(m.origen)}</td>
    </tr>`).join("");
  $("tabla-mediciones").innerHTML = filas ||
    '<tr><td colspan="5" class="vacio">Sin mediciones</td></tr>';
}

function dibujarGrafica(mediciones) {
  const canvas = $("grafica");
  const ctx = canvas.getContext("2d");
  const ratio = window.devicePixelRatio || 1;
  const ancho = canvas.clientWidth;
  const alto = canvas.clientHeight;
  canvas.width = ancho * ratio;
  canvas.height = alto * ratio;
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, ancho, alto);

  const datos = mediciones.filter((m) => m.en_orden);
  ctx.font = "12px system-ui, sans-serif";
  if (datos.length < 2) {
    ctx.fillStyle = "#6b7486";
    ctx.fillText("Esperando mediciones…", 10, 20);
    return;
  }

  const umbral = datos[datos.length - 1].umbral;
  const valores = datos.map((m) => m.valor).concat(umbral);
  let min = Math.min(...valores);
  let max = Math.max(...valores);
  const margen = (max - min) * 0.15 || 1;
  min -= margen;
  max += margen;

  const izq = 44, der = 10, arr = 10, abj = 24;
  const w = ancho - izq - der;
  const h = alto - arr - abj;
  const x = (i) => izq + (i / (datos.length - 1)) * w;
  const y = (v) => arr + (1 - (v - min) / (max - min)) * h;

  // Ejes y cuadrícula
  ctx.strokeStyle = "#e1e5ec";
  ctx.fillStyle = "#6b7486";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = min + ((max - min) * i) / 4;
    const yy = y(v);
    ctx.beginPath(); ctx.moveTo(izq, yy); ctx.lineTo(ancho - der, yy); ctx.stroke();
    ctx.fillText(v.toFixed(1), 4, yy + 4);
  }
  ctx.fillText(hora(datos[0].recibido), izq, alto - 6);
  const fin = hora(datos[datos.length - 1].recibido);
  ctx.fillText(fin, ancho - der - ctx.measureText(fin).width, alto - 6);

  // Umbral
  ctx.strokeStyle = "#d64545";
  ctx.setLineDash([6, 4]);
  ctx.beginPath(); ctx.moveTo(izq, y(umbral)); ctx.lineTo(ancho - der, y(umbral)); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = "#d64545";
  ctx.fillText(`Umbral ${umbral}`, izq + 4, y(umbral) - 4);

  // Serie
  ctx.strokeStyle = "#1f5fbf";
  ctx.lineWidth = 2;
  ctx.beginPath();
  datos.forEach((m, i) => (i ? ctx.lineTo(x(i), y(m.valor)) : ctx.moveTo(x(i), y(m.valor))));
  ctx.stroke();

  // Puntos sobre el umbral
  ctx.fillStyle = "#d64545";
  datos.forEach((m, i) => {
    if (m.valor > m.umbral) {
      ctx.beginPath(); ctx.arc(x(i), y(m.valor), 3, 0, Math.PI * 2); ctx.fill();
    }
  });
}

// ---------------------------------------------------------------- alarmas
function pintarAlarmas(alarmas) {
  const filas = alarmas.map((a) => `
    <tr>
      <td>${a.id}</td>
      <td>${fechaHora(a.recibido)}</td>
      <td>${escapar(a.sensor_id)}</td>
      <td class="evento-${escapar(a.evento)}">${escapar(a.evento)}</td>
      <td>${a.valor} ${escapar(a.unidad)}</td>
      <td>${a.umbral} ${escapar(a.unidad)}</td>
      <td>${escapar(a.socket_cliente)} → ${escapar(a.socket_servidor)}</td>
    </tr>`).join("");
  $("tabla-alarmas").innerHTML = filas ||
    '<tr><td colspan="7" class="vacio">Sin alarmas registradas</td></tr>';
}

// ------------------------------------------------------------------ ciclo
let ultimasMediciones = [];

async function actualizar() {
  const indicador = $("conexion");
  try {
    const estado = await obtener("/api/estado");
    actualizarFiltro(estado.sensores);
    const filtro = sensorSeleccionado ? `&sensor_id=${encodeURIComponent(sensorSeleccionado)}` : "";
    const [mediciones, alarmas] = await Promise.all([
      obtener(`/api/mediciones?n=${N_MEDICIONES}${filtro}`),
      obtener("/api/alarmas?n=100"),
    ]);

    $("total-mediciones").textContent = estado.servidor.total_mediciones;
    $("total-alarmas").textContent = estado.servidor.total_alarmas;
    $("inicio").textContent = fechaHora(estado.servidor.inicio);
    pintarSensores(estado.sensores, estado.servidor.hora);
    pintarMediciones(mediciones);
    pintarAlarmas(alarmas);
    ultimasMediciones = mediciones;
    dibujarGrafica(mediciones);

    indicador.textContent = `Actualizado ${new Date().toLocaleTimeString()}`;
    indicador.className = "conexion ok";
  } catch (err) {
    indicador.textContent = "Sin conexión con el servidor";
    indicador.className = "conexion error";
    console.error(err);
  }
}

$("filtro-sensor").addEventListener("change", (e) => {
  sensorSeleccionado = e.target.value;
  actualizar();
});
window.addEventListener("resize", () => dibujarGrafica(ultimasMediciones));

actualizar();
setInterval(actualizar, INTERVALO_MS);
