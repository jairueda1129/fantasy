// Plantilla de hasta 24 fichas: 11 titulares + banco, con cambios.
// Se carga DESPUÉS de app.js y reemplaza sus funciones cargar, fichar, cancha, ranking y el botón Guardar.
const MAX_FICHAS = 24;                              // fichas máximas en la plantilla
const PRESUP = 100;                                 // presupuesto total (M) → súbelo si 24 jugadores no caben
const MAX_POS = { POR: 3, DEF: 8, MED: 8, DEL: 5 }; // máximo por posición (suman 24)
let EQUIPOS = [], tit = new Set(), selId = null;                  // ids titulares y jugador seleccionado para cambio

const cnt = (arr, p) => arr.filter(j => j.posicion === p).length;
const titulares = () => team.filter(j => tit.has(j.id));
const banco = () => team.filter(j => !tit.has(j.id));

async function cargar() {
  jug = (await sb.from('jugadores').select('*').order('precio', { ascending: false })).data || [];
  // El sync guarda equipo_id: se toma el nombre del equipo de la tabla equipos (si ya hay columna equipo, se respeta)
  const eqs = (await sb.from('equipos').select('id,nombre,escudo_url')).data || [];
  EQUIPOS = eqs;
  const nomEq = Object.fromEntries(eqs.map(e => [e.id, e.nombre])), escEq = Object.fromEntries(eqs.map(e => [e.id, e.escudo_url]));
  jug.forEach(j => { if (!j.equipo && j.equipo_id != null) j.equipo = nomEq[j.equipo_id] || ''; j.escudo = escEq[j.equipo_id] || ''; });
  const al = (await sb.from('alineaciones').select('jugador_id,es_titular').eq('user_id', user.id)).data || [];
  team = []; tit = new Set(); selId = null;
  al.forEach(a => { const j = jug.find(x => x.id === a.jugador_id); if (j) { team.push(j); if (a.es_titular) tit.add(j.id); } });
  const eq = [...new Set(jug.filter(j => j.activo).map(j => j.equipo))].sort();
  $('#fEquipo').innerHTML = '<option value="">Todos los equipos</option>' + eq.map(e => `<option>${esc(e)}</option>`).join('');
  pintar();
}

function fichar(j) {
  if (team.length >= MAX_FICHAS) return alert('Tu plantilla ya tiene ' + MAX_FICHAS + ' fichas.');
  if (cnt(team, j.posicion) >= MAX_POS[j.posicion]) return alert('Máximo ' + MAX_POS[j.posicion] + ' jugadores de posición ' + j.posicion + '.');
  if (valor() + Number(j.precio) > PRESUP) return alert('Presupuesto insuficiente.');
  tit.delete(j.id); team.push(j);
  if (cnt(titulares(), j.posicion) < FORM[j.posicion]) tit.add(j.id); // si hay hueco en el campo, entra de titular
}

function cancha() {
  const v = valor(), d = team.reduce((s, j) => s + Number(j.cambio_precio), 0), T = titulares(), B = banco();
  $('#resumen').innerHTML = `<span>Presupuesto: <b>${PRESUP}M</b></span><span>Valor: <b>${M(v)}</b> <span class="${d >= 0 ? 'up' : 'down'}">${d >= 0 ? '▲' : '▼'} ${M(Math.abs(d))}</span></span><span>Libre: <b>${M(PRESUP - v)}</b></span><span>Fichas: <b>${team.length}/${MAX_FICHAS}</b></span><span>Titulares: <b>${T.length}/11</b></span>`;
  $('#campo').innerHTML = ORDEN.map(p => {
    const l = T.filter(j => j.posicion === p);
    return `<div class="fila">${Array.from({ length: FORM[p] }, (_, i) => l[i]
      ? `<div class="slot${l[i].id === selId ? ' sel' : ''}" data-q="${l[i].id}">${img(l[i])}<div>${esc(l[i].nombre.split(' ').pop())}</div></div>`
      : `<div class="slot vacio" data-v="${p}"><img class="foto" src="${sil(p)}" alt=""><div>${p}</div></div>`).join('')}</div>`;
  }).join('');
  $('#banco').innerHTML = B.length
    ? B.map(j => `<div class="bj${j.id === selId ? ' sel' : ''}" data-q="${j.id}">${img(j)}<b>${esc(j.nombre)}</b><small>${j.posicion} · ${esc(j.equipo)}</small></div>`).join('')
    : '<p class="msg">Sin suplentes. Ficha más jugadores en el Mercado (hasta ' + MAX_FICHAS + ').</p>';
  document.querySelectorAll('#cancha [data-q]').forEach(e => e.onclick = () => tocar(Number(e.dataset.q)));
  document.querySelectorAll('#cancha [data-v]').forEach(e => e.onclick = () => tocar(null, e.dataset.v));
}

// Toca un jugador (campo o banco). Primer toque selecciona; segundo toque cambia titular <-> suplente de la misma posición.
function tocar(id, vacioPos) {
  $('#msg').textContent = '';
  const S = selId != null ? team.find(t => t.id === selId) : null;
  if (vacioPos) {
    if (S && !tit.has(S.id) && S.posicion === vacioPos) { tit.add(S.id); selId = null; }
    else $('#msg').textContent = 'Primero toca un suplente ' + vacioPos + ' del banco.';
    return cancha();
  }
  const J = team.find(t => t.id === id);
  if (!S) { selId = J.id; return cancha(); }
  if (S.id === J.id) { selId = null; return cancha(); }
  if (tit.has(S.id) !== tit.has(J.id) && S.posicion === J.posicion) {
    if (tit.has(S.id)) { tit.delete(S.id); tit.add(J.id); } else { tit.add(S.id); tit.delete(J.id); }
    selId = null;
  } else {
    $('#msg').textContent = 'Solo puedes cambiar un titular por un suplente de la misma posición.';
    selId = J.id;
  }
  cancha();
}

$('#btnGuardar').onclick = async () => {
  const T = titulares();
  if (T.length !== 11 || !ORDEN.every(p => cnt(T, p) === FORM[p])) return $('#msg').textContent = 'Necesitas 11 titulares: 1 POR, 4 DEF, 3 MED y 3 DEL.';
  await sb.from('alineaciones').delete().eq('user_id', user.id);
  const { error } = await sb.from('alineaciones').insert(team.map(j => ({ user_id: user.id, jugador_id: j.id, es_titular: tit.has(j.id), posicion_cancha: j.posicion })));
  await sb.from('perfiles').update({ presupuesto_disponible: PRESUP - valor(), valor_equipo: valor() }).eq('id', user.id);
  $('#msg').textContent = error ? error.message : '✅ Plantilla guardada';
};

// ---- Ranking general con filas clicables ----
async function ranking() {
  const { data } = await sb.from('perfiles').select('id,nombre_usuario,puntos_acumulados,valor_equipo').order('puntos_acumulados', { ascending: false }).order('valor_equipo', { ascending: false });
  $('#tabla').innerHTML = '<tr><th>#</th><th>Usuario</th><th>Puntos</th><th>Valor equipo</th></tr>' +
    (data || []).map((p, i) => `<tr class="click" data-u="${p.id}" data-n="${esc(p.nombre_usuario)}"><td>${i + 1}</td><td>${esc(p.nombre_usuario)}</td><td>${p.puntos_acumulados}</td><td>${M(p.valor_equipo)}</td></tr>`).join('');
  document.querySelectorAll('#tabla tr[data-u]').forEach(r => r.onclick = () => verPlantilla(r.dataset.u, r.dataset.n));
}

// ---- Ver la plantilla de otro usuario ----
async function verPlantilla(uid, nombre) {
  const { data } = await sb.from('alineaciones').select('jugador_id,es_titular').eq('user_id', uid);
  const L = (data || []).map(a => ({ ...jug.find(j => j.id === a.jugador_id), tit: a.es_titular })).filter(x => x.id);
  const fila = p => `<div class="fila">${L.filter(j => j.tit && j.posicion === p).map(j =>
    `<div class="slot">${img(j)}<div>${esc(j.nombre.split(' ').pop())}</div><small>${j.puntos_ultima_fecha ?? 0} pts</small></div>`).join('')}</div>`;
  const B = L.filter(j => !j.tit);
  $('#modalBody').innerHTML = `<h3>${esc(nombre)}</h3><p class="msg">${L.length ? '' : 'Todavía no ha armado su plantilla.'}</p>
    <div class="campo-mini">${ORDEN.map(fila).join('')}</div>
    ${B.length ? `<h3 style="margin-top:1rem">Banco</h3><div class="banco">${B.map(j => `<div class="bj">${img(j)}<b>${esc(j.nombre)}</b><small>${j.posicion}</small></div>`).join('')}</div>` : ''}
    <br><button class="alt" id="mC">Cerrar</button>`;
  $('#modal').hidden = false; $('#mC').onclick = () => $('#modal').hidden = true;
}

// ---- Panel de admin: buscar, editar jugadores existentes (incluye URL de foto) y añadir nuevos ----
const sinFoto = j => !j.foto_url || j.foto_url.includes('ui-avatars.com');

function admin() {
  if (!perfil?.es_admin) return;
  const sel = $('#aEquipo');
  if (!sel.options.length) sel.innerHTML = EQUIPOS.map(e => `<option value="${e.id}">${esc(e.nombre)}</option>`).join('');
  const q = ($('#aBuscar').value || '').toLowerCase(), f = $('#aFiltro').value;
  const L = jug.filter(j => (!q || j.nombre.toLowerCase().includes(q) || (j.equipo || '').toLowerCase().includes(q)) && (f !== 'sinfoto' || sinFoto(j)));
  $('#aLista').innerHTML = `<p class="msg">${L.length} jugadores${L.length > 60 ? ' (se muestran 60: afina la búsqueda)' : ''} · sin foto en total: ${jug.filter(sinFoto).length}</p>` +
    L.slice(0, 60).map(j => `<div class="fila-a">${img(j)}<span>${esc(j.nombre)} · ${esc(j.equipo)} · ${M(j.precio)} ${j.activo ? '' : '(inactivo)'}</span>
      <button class="alt" data-e="${j.id}">Editar</button><button class="alt" data-t="${j.id}">${j.activo ? 'Desactivar' : 'Activar'}</button></div>`).join('');
  document.querySelectorAll('#aLista [data-e]').forEach(b => b.onclick = () => editarJugador(jug.find(x => x.id == b.dataset.e)));
  document.querySelectorAll('#aLista [data-t]').forEach(b => b.onclick = async () => {
    const j = jug.find(x => x.id == b.dataset.t); await sb.from('jugadores').update({ activo: !j.activo }).eq('id', j.id); cargar();
  });
}

function editarJugador(j) {
  $('#modalBody').innerHTML = `<h3>Editar jugador</h3><div class="form">
    <div id="eV" style="text-align:center">${img(j)}</div>
    <label>Nombre</label><input id="eN" value="${esc(j.nombre)}">
    <label>Equipo</label><select id="eE">${EQUIPOS.map(e => `<option value="${e.id}"${e.id === j.equipo_id ? ' selected' : ''}>${esc(e.nombre)}</option>`).join('')}</select>
    <label>Posición</label><select id="eP">${['POR', 'DEF', 'MED', 'DEL'].map(x => `<option${x === j.posicion ? ' selected' : ''}>${x}</option>`).join('')}</select>
    <label>Precio (M)</label><input id="eR" type="number" step="0.1" value="${j.precio}">
    <label>URL de la foto (vacío = avatar con escudo)</label><input id="eF" value="${esc(sinFoto(j) ? '' : j.foto_url)}" placeholder="https://...">
    <p class="msg" id="eM"></p>
    <div><button id="eG">Guardar</button> <button class="alt" id="eC">Cancelar</button></div></div>`;
  $('#eF').oninput = () => { $('#eV').innerHTML = img({ ...j, foto_url: $('#eF').value.trim() }); };
  $('#eC').onclick = () => $('#modal').hidden = true;
  $('#eG').onclick = async () => {
    const url = $('#eF').value.trim();
    if (url && !/^https?:\/\//i.test(url)) return $('#eM').textContent = 'La URL debe empezar por http:// o https://';
    const { error } = await sb.from('jugadores').update({
      nombre: $('#eN').value.trim() || j.nombre, equipo_id: Number($('#eE').value), posicion: $('#eP').value,
      precio: Number($('#eR').value) || j.precio, foto_url: url || null }).eq('id', j.id);
    if (error) return $('#eM').textContent = error.message;
    $('#modal').hidden = true; cargar();
  };
  $('#modal').hidden = false;
}

$('#aBuscar').oninput = admin; $('#aFiltro').onchange = admin;
$('#btnAdd').onclick = async () => {
  const n = $('#aNombre').value.trim(); if (!n) return;
  const { error } = await sb.from('jugadores').insert({ nombre: n, equipo_id: Number($('#aEquipo').value), posicion: $('#aPos').value,
    precio: +$('#aPrecio').value || 3, foto_url: $('#aFoto').value.trim() || null, activo: true });
  if (error) return alert(error.message);
  ['#aNombre', '#aPrecio', '#aFoto'].forEach(s => $(s).value = ''); cargar();
};

if (typeof user !== 'undefined' && user) cargar(); // por si app.js ya cargó antes de este archivo
