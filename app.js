// Fantasy BetPlay · app.js (v3) · reemplaza app.js + plantilla.js. Mantén ligas.js tal cual.
// ====== CONFIGURA AQUÍ ======
const SUPABASE_URL = 'https://mgorueiqihldjawyjome.supabase.co';
const SUPABASE_ANON_KEY = 'sb_publishable_8Hwciyj9_pzLA-9iLM5SIA_zy7qqsfX';
// ============================
const sb = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
const $ = s => document.querySelector(s);
const MAX_FICHAS = 24;
const ORDEN = ['DEL', 'MED', 'DEF', 'POR'];
const MIN_POS = { POR: 1, DEF: 3, MED: 3, DEL: 1 };   // formación válida: 1 POR, 3-5 DEF, 3-5 MED, 1-3 DEL
const MAX_POS = { POR: 1, DEF: 5, MED: 5, DEL: 3 };
const TZ = 'America/Bogota';
const M = n => Number(n || 0).toFixed(1) + 'M';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sil = n => `https://ui-avatars.com/api/?background=13306b&color=ffd100&name=${encodeURIComponent(n)}`;
const ini = n => String(n || '?').trim().split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
const avatar = j => `<span class="foto av">${j.escudo ? `<img src="${esc(j.escudo)}" alt="" onerror="this.remove()">` : ''}<b>${esc(ini(j.nombre))}</b></span>`;
const img = j => (j.foto_url && !j.foto_url.includes('ui-avatars.com'))
  ? `<img class="foto" src="${esc(j.foto_url)}" data-n="${esc(j.nombre)}" data-e="${esc(j.escudo || '')}" onerror="fotoFalla(this)" alt="">`
  : avatar(j);
function fotoFalla(el) { const t = document.createElement('template'); t.innerHTML = avatar({ nombre: el.dataset.n, escudo: el.dataset.e }); el.replaceWith(t.content.firstChild); }
const fDia = s => new Date(s + 'T12:00:00').toLocaleDateString('es-CO', { day: 'numeric', month: 'short' });
const fHora = s => new Date(s).toLocaleString('es-CO', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: TZ });
const PROXIMA = { id: 'base', virtual: true };   // "Próxima jornada": se usa cuando no hay ninguna abierta
const cerrada = j => !j || (!j.virtual && (!j.cierre || new Date(j.cierre) <= new Date()));
const sinFoto = j => !j.foto_url || j.foto_url.includes('ui-avatars.com');

let user, perfil, jug = [], JM = new Map(), EQUIPOS = [], team = [], tit = new Set();
let baseSet = new Set(), jornadas = [], jSel = null, prefill = false, falta = false;
let pres = { base: 100, bonos: 0, total: 100, valor: 0, libre: 100 }, ptsJ = {}, bonoJ = {};

const valor = () => team.reduce((s, j) => s + Number(j.precio), 0);
const jornadaActual = () => jornadas.find(j => j.id === jSel) || null;
const tits = () => [...tit].map(id => JM.get(id)).filter(Boolean);
const cuenta = (arr, p) => arr.filter(j => j.posicion === p).length;

// ---- Sesión y carga ----
async function entrar() {
  const { data: { session } } = await sb.auth.getSession();
  $('#auth').hidden = !!session; $('#app').hidden = !session;
  if (!session) return;
  user = session.user;
  await cargar();
  $('#tabAdmin').hidden = !perfil?.es_admin;
}

async function cargar() {
  const [rj, re, rt, ra, rjo, rp, rpu, rb, rpf, rab, rbs] = await Promise.all([
    sb.from('jugadores').select('*').order('precio', { ascending: false }),
    sb.from('equipos').select('id,nombre,escudo_url'),
    sb.from('totales_jugador').select('*'),
    sb.from('alineaciones').select('jugador_id').eq('user_id', user.id),
    sb.from('jornadas').select('*').order('inicio'),
    sb.rpc('mi_presupuesto'),
    sb.from('puntos_usuario').select('jornada_id,puntos').eq('user_id', user.id),
    sb.from('bonos_jornada').select('jornada_id,monto').eq('user_id', user.id),
    sb.from('perfiles').select('*').eq('id', user.id).single(),
    sb.rpc('jornada_abierta'),
    sb.from('alineacion_base').select('jugador_id').eq('user_id', user.id)]);
  falta = !!(rp.error || rjo.error);
  perfil = rpf.data;
  jug = rj.data || []; EQUIPOS = re.data || [];
  const nomEq = Object.fromEntries(EQUIPOS.map(e => [e.id, e.nombre])), escEq = Object.fromEntries(EQUIPOS.map(e => [e.id, e.escudo_url]));
  const tot = Object.fromEntries((rt.data || []).map(t => [t.jugador_id, t]));
  jug.forEach(j => {
    if (!j.equipo && j.equipo_id != null) j.equipo = nomEq[j.equipo_id] || '';
    j.escudo = escEq[j.equipo_id] || '';
    j.t = tot[j.id] || {};
    j.puntos_totales = Number(j.t.puntos ?? j.puntos_totales ?? 0);
  });
  JM = new Map(jug.map(j => [j.id, j]));
  team = (ra.data || []).map(a => JM.get(a.jugador_id)).filter(Boolean);
  jornadas = rjo.data || [];
  baseSet = new Set((rbs.data || []).map(x => x.jugador_id));
  if (!jornadas.some(j => !cerrada(j))) jornadas.push(PROXIMA);
  const p = Array.isArray(rp.data) ? rp.data[0] : rp.data;
  if (p) pres = { base: +p.base, bonos: +p.bonos, total: +p.total, valor: +p.valor, libre: +p.libre };
  ptsJ = Object.fromEntries((rpu.data || []).filter(x => x.jornada_id).map(x => [x.jornada_id, Number(x.puntos)]));
  bonoJ = Object.fromEntries((rb.data || []).map(x => [x.jornada_id, Number(x.monto)]));
  if (!jornadas.some(j => j.id === jSel)) jSel = rab.data || 'base';
  const eq = [...new Set(jug.filter(j => j.activo).map(j => j.equipo))].sort();
  $('#fEquipo').innerHTML = '<option value="">Todos los equipos</option>' + eq.map(e => `<option>${esc(e)}</option>`).join('');
  await cargarTitulares();
  pintar();
}

async function cargarTitulares() {
  tit = new Set(); prefill = false;
  const J = jornadaActual(); if (!J) return;
  const deBase = () => baseSet.forEach(id => { if (team.some(t => t.id === id)) tit.add(id); });
  if (J.virtual) return deBase();
  const { data } = await sb.from('alineaciones_jornada').select('jugador_id').eq('user_id', user.id).eq('jornada_id', J.id);
  (data || []).forEach(a => { if (cerrada(J) || team.some(t => t.id === a.jugador_id)) tit.add(a.jugador_id); });
  if (!tit.size && !cerrada(J)) { deBase(); prefill = tit.size > 0; }   // sugiere tu alineación guardada
}
function pintar() { mercado(); cancha(); admin(); }

// ---- Auth ----
const msgA = t => $('#authMsg').textContent = t;
$('#btnLogin').onclick = async () => { const { error } = await sb.auth.signInWithPassword({ email: $('#email').value, password: $('#pass').value }); error ? msgA(error.message) : entrar(); };
$('#btnReg').onclick = async () => { const { error } = await sb.auth.signUp({ email: $('#email').value, password: $('#pass').value }); error ? msgA(error.message) : (msgA('Cuenta creada. Inicia sesión.'), entrar()); };
$('#btnOut').onclick = async () => { await sb.auth.signOut(); location.reload(); };
document.querySelectorAll('nav [data-tab]').forEach(b => b.onclick = () => {
  document.querySelectorAll('.tab').forEach(t => t.hidden = true); $('#' + b.dataset.tab).hidden = false;
  document.querySelectorAll('nav [data-tab]').forEach(x => x.classList.toggle('on', x === b));
  if (b.dataset.tab === 'ranking') ranking();
});
$('#modal').onclick = e => { if (e.target.id === 'modal') $('#modal').hidden = true; };

// ---- Mercado ----
['#fEquipo', '#fPos', '#fOrden'].forEach(s => $(s).onchange = mercado);
function mercado() {
  const e = $('#fEquipo').value, p = $('#fPos').value, o = $('#fOrden').value;
  const k = j => o === 'puntos' ? j.puntos_totales : o === 'goles' ? Number(j.t.goles || 0) : Number(j.precio);
  const l = jug.filter(j => j.activo && (!e || j.equipo === e) && (!p || j.posicion === p)).sort((a, b) => k(b) - k(a));
  $('#grid').innerHTML = l.map(j => {
    const c = Number(j.cambio_precio || 0), f = c > 0 ? `<span class="up">▲ +${M(c)}</span>` : c < 0 ? `<span class="down">▼ ${M(c)}</span>` : '';
    return `<div class="pc" data-id="${j.id}">${img(j)}<b>${esc(j.nombre)}</b><small>${esc(j.equipo)} · <span class="pos">${j.posicion}</span></small>
      <div class="precio">${M(j.precio)}</div>${f}<small>${j.puntos_totales} pts${team.some(t => t.id === j.id) ? ' · ✔ en tu plantel' : ''}</small></div>`;
  }).join('') || '<p>Sin jugadores.</p>';
  document.querySelectorAll('.pc').forEach(c => c.onclick = () => modal(JM.get(Number(c.dataset.id))));
}
function modal(j) {
  const t = j.t || {};
  const r = [['Partidos', t.partidos], ['Minutos', t.minutos], ['Goles', t.goles], ['Asistencias', t.asistencias], ['Atajadas', t.atajadas],
    ['Amarillas', t.amarillas], ['Rojas', t.rojas], ['Vallas invictas', t.vallas], ['Puntos totales', j.puntos_totales]];
  const en = team.some(x => x.id === j.id);
  $('#modalBody').innerHTML = `<div style="text-align:center">${img(j)}<h3>${esc(j.nombre)}</h3><p>${esc(j.equipo)} · ${j.posicion} · <b class="precio">${M(j.precio)}</b></p></div>
    <table>${r.map(x => `<tr><td>${x[0]}</td><td><b>${x[1] ?? 0}</b></td></tr>`).join('')}</table><br>
    <button id="mF">${en ? 'Quitar de mi plantel' : 'Fichar'}</button> <button class="alt" id="mC">Cerrar</button>`;
  $('#modal').hidden = false; $('#mC').onclick = () => $('#modal').hidden = true;
  $('#mF').onclick = () => {
    if (en) { team = team.filter(x => x.id !== j.id); tit.delete(j.id); $('#msg').textContent = 'Jugador quitado. Pulsa Guardar en Mi cancha.'; }
    else if (!fichar(j)) return;
    else $('#msg').textContent = 'Jugador fichado. Pulsa Guardar en Mi cancha.';
    $('#modal').hidden = true; pintar();
  };
}
function fichar(j) {
  if (!j.activo) return alert('Jugador no disponible.'), false;
  if (team.length >= MAX_FICHAS) return alert('Tu plantel ya tiene ' + MAX_FICHAS + ' jugadores.'), false;
  if (valor() + Number(j.precio) > pres.total + 1e-9) return alert('Presupuesto insuficiente.'), false;
  team.push(j); return true;
}

// ---- Mi cancha: plantel de 24 + 11 titulares por jornada ----
function validar(T) {
  const n = p => cuenta(T, p);
  if (T.length !== 11) return `Faltan titulares: ${T.length}/11.`;
  if (n('POR') !== 1 || n('DEF') < 3 || n('DEF') > 5 || n('MED') < 3 || n('MED') > 5 || n('DEL') < 1 || n('DEL') > 3)
    return 'Formación inválida: 1 POR, 3-5 DEF, 3-5 MED y 1-3 DEL.';
  return '';
}
function cancha() {
  const J = jornadaActual(), lock = cerrada(J), T = tits(), B = team.filter(j => !tit.has(j.id));
  const v = valor(), n = p => cuenta(T, p);
  $('#jSel').innerHTML = jornadas.length
    ? jornadas.map(j => `<option value="${j.id}"${j.id === jSel ? ' selected' : ''}>${j.virtual ? 'Próxima jornada' : `Jornada ${fDia(j.inicio)} – ${fDia(j.fin)}${cerrada(j) ? ' 🔒' : ''}`}</option>`).join('')
    : '<option>Sin jornadas todavía</option>';
  $('#jInfo').textContent = falta ? 'Falta ejecutar la migración SQL en Supabase.'
    : !J ? 'Aún no hay jornadas programadas (se crean al ejecutar sync_partidos.py).'
    : J.virtual ? '✏️ Aún no hay jornada programada. Arma tu equipo y pulsa Guardar: se usará en cuanto se abra la próxima jornada.'
    : lock ? `🔒 Alineación bloqueada${ptsJ[J.id] != null ? ' · Puntos: ' + ptsJ[J.id] : ''}${bonoJ[J.id] ? ' · Bono: +' + M(bonoJ[J.id]) : ''}`
    : `✏️ Puedes cambiar tus titulares hasta ${fHora(J.cierre)}. Se usarán en esta y las próximas jornadas hasta que los cambies.${prefill ? ' (Cargamos tu alineación guardada: pulsa Guardar para confirmar.)' : ''}`;
  $('#resumen').innerHTML = `<span>Presupuesto: <b>${M(pres.total)}</b>${pres.bonos ? ` <span class="up">+${M(pres.bonos)} en bonos</span>` : ''}</span>
    <span>Valor plantel: <b>${M(v)}</b></span><span>Libre: <b>${M(pres.total - v)}</b></span>
    <span>Fichas: <b>${team.length}/${MAX_FICHAS}</b></span>
    <span>Titulares: <b>${T.length}/11</b>${T.length ? ` · ${n('DEF')}-${n('MED')}-${n('DEL')}` : ''}</span>
    <span>Puntos totales: <b>${perfil?.puntos_acumulados ?? 0}</b></span>`;
  $('#campo').innerHTML = ORDEN.map(p => {
    const l = T.filter(j => j.posicion === p), c = Math.max(l.length, MIN_POS[p]);
    return `<div class="fila">${Array.from({ length: c }, (_, i) => l[i]
      ? `<div class="slot" data-q="${l[i].id}">${img(l[i])}<div>${esc(l[i].nombre.split(' ').pop())}</div></div>`
      : `<div class="slot vacio"><img class="foto" src="${sil(p)}" alt=""><div>${p}</div></div>`).join('')}</div>`;
  }).join('');
  const ord = [...B].sort((a, b) => ORDEN.indexOf(b.posicion) - ORDEN.indexOf(a.posicion));
  $('#banco').innerHTML = ord.length
    ? ord.map(j => `<div class="bj" data-b="${j.id}">${img(j)}<b>${esc(j.nombre)}</b><small>${j.posicion} · ${esc(j.equipo)}</small></div>`).join('')
    : '<p class="msg">Sin suplentes. Ficha jugadores en el Mercado (hasta ' + MAX_FICHAS + ').</p>';
  document.querySelectorAll('#campo [data-q]').forEach(e => e.onclick = () => bajar(Number(e.dataset.q)));
  document.querySelectorAll('#banco [data-b]').forEach(e => e.onclick = () => subir(Number(e.dataset.b)));
}
function subir(id) {
  const j = JM.get(id), J = jornadaActual(), T = tits();
  if (!J || cerrada(J)) return $('#msg').textContent = 'La alineación de esta jornada está bloqueada.';
  if (T.length >= 11) return $('#msg').textContent = 'Ya tienes 11 titulares: toca uno del campo para bajarlo.';
  if (cuenta(T, j.posicion) >= MAX_POS[j.posicion]) return $('#msg').textContent = `Máximo ${MAX_POS[j.posicion]} ${j.posicion} en el campo.`;
  $('#msg').textContent = ''; tit.add(id); prefill = false; cancha();
}
function bajar(id) {
  const J = jornadaActual();
  if (!J || cerrada(J)) return $('#msg').textContent = 'La alineación de esta jornada está bloqueada.';
  $('#msg').textContent = ''; tit.delete(id); prefill = false; cancha();
}
$('#jSel').onchange = async e => { jSel = e.target.value === 'base' ? 'base' : Number(e.target.value); $('#msg').textContent = ''; await cargarTitulares(); cancha(); };

$('#btnGuardar').onclick = async () => {
  const btn = $('#btnGuardar'), out = t => $('#msg').textContent = t, J = jornadaActual();
  btn.disabled = true; out('Guardando...');
  try {
    let { error } = await sb.rpc('guardar_plantel', { p_jugadores: team.map(j => j.id) });
    if (error) return out(/guardar_plantel/.test(error.message) ? 'Falta ejecutar la migración SQL.' : error.message);
    if (!cerrada(J)) {   // jornada abierta o "próxima": siempre editable
      const v = validar(tits());
      if (v) { await cargar(); return out('✅ Plantel guardado. ' + v); }
      ({ error } = await sb.rpc('guardar_titulares', { p_jornada: J.virtual ? null : J.id, p_jugadores: [...tit] }));
      if (error) { await cargar(); return out('Plantel guardado, pero: ' + error.message); }
      await cargar(); return out('✅ Plantel y titulares guardados');
    }
    await cargar(); out('✅ Plantel guardado. Esta jornada ya empezó: para cambiar titulares ve a la jornada abierta o a "Próxima jornada".');
  } finally { btn.disabled = false; }
};

// ---- Ranking general (puntos acumulados de todas las jornadas) ----
async function ranking() {
  const { data } = await sb.from('ranking').select('user_id,nombre,puntos,valor_equipo').order('puntos', { ascending: false }).order('valor_equipo', { ascending: false });
  $('#tabla').innerHTML = '<tr><th>#</th><th>Usuario</th><th>Puntos</th><th>Valor equipo</th></tr>' +
    (data || []).map((p, i) => `<tr class="click" data-u="${p.user_id}" data-n="${esc(p.nombre)}"><td>${i + 1}</td><td>${esc(p.nombre)}</td><td>${p.puntos}</td><td>${M(p.valor_equipo)}</td></tr>`).join('');
  document.querySelectorAll('#tabla tr[data-u]').forEach(r => r.onclick = () => verPlantilla(r.dataset.u, r.dataset.n));
}

// ---- Ver alineación de otro usuario (última jornada cerrada) + su plantel ----
async function verPlantilla(uid, nombre) {
  const J = [...jornadas].reverse().find(cerrada);
  const [rp, ra] = await Promise.all([
    sb.from('alineaciones').select('jugador_id').eq('user_id', uid),
    J ? sb.from('alineaciones_jornada').select('jugador_id').eq('user_id', uid).eq('jornada_id', J.id) : Promise.resolve({ data: [] })]);
  const pts = {};
  if (J) {
    const { data: ps } = await sb.from('partidos').select('id').eq('jornada_id', J.id);
    const ids = (ps || []).map(p => p.id);
    if (ids.length) (await sb.from('stats_partido').select('jugador_id,puntos').in('partido_id', ids)).data?.forEach(s => pts[s.jugador_id] = (pts[s.jugador_id] || 0) + Number(s.puntos || 0));
  }
  const T = (ra.data || []).map(a => JM.get(a.jugador_id)).filter(Boolean), tid = new Set(T.map(j => j.id));
  const B = (rp.data || []).map(a => JM.get(a.jugador_id)).filter(j => j && !tid.has(j.id));
  const fila = p => `<div class="fila">${T.filter(j => j.posicion === p).map(j =>
    `<div class="slot">${img(j)}<div>${esc(j.nombre.split(' ').pop())}</div><small>${pts[j.id] ?? 0} pts</small></div>`).join('')}</div>`;
  $('#modalBody').innerHTML = `<h3>${esc(nombre)}</h3>
    <p class="msg">${T.length ? `Alineación de la jornada ${fDia(J.inicio)} – ${fDia(J.fin)}` : 'Aún no hay alineaciones de jornadas cerradas.'}</p>
    ${T.length ? `<div class="campo-mini">${ORDEN.map(fila).join('')}</div>` : ''}
    ${B.length ? `<h3 style="margin-top:1rem">Resto del plantel</h3><div class="banco">${B.map(j => `<div class="bj">${img(j)}<b>${esc(j.nombre)}</b><small>${j.posicion}</small></div>`).join('')}</div>` : ''}
    <br><button class="alt" id="mC">Cerrar</button>`;
  $('#modal').hidden = false; $('#mC').onclick = () => $('#modal').hidden = true;
}

// ---- Admin: buscar, editar jugadores (incluye foto) y añadir nuevos ----
function admin() {
  if (!perfil?.es_admin) return;
  const sel = $('#aEquipo');
  if (!sel.options.length) sel.innerHTML = EQUIPOS.map(e => `<option value="${e.id}">${esc(e.nombre)}</option>`).join('');
  const q = ($('#aBuscar').value || '').toLowerCase(), f = $('#aFiltro').value;
  const L = jug.filter(j => (!q || j.nombre.toLowerCase().includes(q) || (j.equipo || '').toLowerCase().includes(q)) && (f !== 'sinfoto' || sinFoto(j)));
  $('#aLista').innerHTML = `<p class="msg">${L.length} jugadores${L.length > 60 ? ' (se muestran 60: afina la búsqueda)' : ''} · sin foto en total: ${jug.filter(sinFoto).length}</p>` +
    L.slice(0, 60).map(j => `<div class="fila-a">${img(j)}<span>${esc(j.nombre)} · ${esc(j.equipo)} · ${M(j.precio)} ${j.activo ? '' : '(inactivo)'}</span>
      <button class="alt" data-e="${j.id}">Editar</button><button class="alt" data-t="${j.id}">${j.activo ? 'Desactivar' : 'Activar'}</button></div>`).join('');
  document.querySelectorAll('#aLista [data-e]').forEach(b => b.onclick = () => editarJugador(JM.get(Number(b.dataset.e))));
  document.querySelectorAll('#aLista [data-t]').forEach(b => b.onclick = async () => {
    const j = JM.get(Number(b.dataset.t)); await sb.from('jugadores').update({ activo: !j.activo }).eq('id', j.id); cargar();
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

entrar();
