// ====== CONFIGURA AQUÍ ======
const SUPABASE_URL = 'https://mgorueiqihldjawyjome.supabase.co';
const SUPABASE_ANON_KEY = 'sb_publishable_8Hwciyj9_pzLA-9iLM5SIA_zy7qqsfX';
// ============================
const sb = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
const $ = s => document.querySelector(s);
const FORM = { POR: 1, DEF: 4, MED: 3, DEL: 3 }, ORDEN = ['DEL', 'MED', 'DEF', 'POR'];
const M = n => Number(n || 0).toFixed(1) + 'M';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sil = n => `https://ui-avatars.com/api/?background=13306b&color=ffd100&name=${encodeURIComponent(n)}`;
const ini = n => String(n || '?').trim().split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
const escudo = j => j.escudo ? `<img class="esc" src="${esc(j.escudo)}" alt="" onerror="this.remove()">` : '';
const avatar = j => `<span class="foto av"><b>${esc(ini(j.nombre))}</b></span>`;
const img = j => `<span class="fw">${(j.foto_url && !j.foto_url.includes('ui-avatars.com'))
  ? `<img class="foto" src="${esc(j.foto_url)}" data-n="${esc(j.nombre)}" onerror="fotoFalla(this)" alt="">`
  : avatar(j)}${escudo(j)}</span>`;
function fotoFalla(el) { const t = document.createElement('template'); t.innerHTML = avatar({ nombre: el.dataset.n }); el.replaceWith(t.content.firstChild); }
let user, perfil, jug = [], team = [];

async function entrar() {
  const { data: { session } } = await sb.auth.getSession();
  $('#auth').hidden = !!session; $('#app').hidden = !session;
  if (!session) return;
  user = session.user;
  perfil = (await sb.from('perfiles').select('*').eq('id', user.id).single()).data;
  $('#tabAdmin').hidden = !perfil?.es_admin;
  await cargar();
}
async function cargar() {
  jug = (await sb.from('jugadores').select('*').order('precio', { ascending: false })).data || [];
  const al = (await sb.from('alineaciones').select('jugador_id').eq('user_id', user.id)).data || [];
  team = al.map(a => jug.find(j => j.id === a.jugador_id)).filter(Boolean);
  const eq = [...new Set(jug.filter(j => j.activo).map(j => j.equipo))].sort();
  $('#fEquipo').innerHTML = '<option value="">Todos los equipos</option>' + eq.map(e => `<option>${esc(e)}</option>`).join('');
  pintar();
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

// ---- Mercado ----
['#fEquipo', '#fPos', '#fOrden'].forEach(s => $(s).onchange = mercado);
function mercado() {
  const e = $('#fEquipo').value, p = $('#fPos').value, o = $('#fOrden').value;
  const k = { precio: 'precio', cambio: 'cambio_precio', puntos: 'puntos_totales' }[o];
  const l = jug.filter(j => j.activo && (!e || j.equipo === e) && (!p || j.posicion === p)).sort((a, b) => b[k] - a[k]);
  $('#grid').innerHTML = l.map(j => {
    const c = j.cambio_precio, f = c > 0 ? `<span class="up">▲ +${M(c)}</span>` : c < 0 ? `<span class="down">▼ ${M(c)}</span>` : '<small>—</small>';
    return `<div class="pc" data-id="${j.id}">${img(j)}<b>${esc(j.nombre)}</b><small>${esc(j.equipo)} · <span class="pos">${j.posicion}</span></small>
      <div class="precio">${M(j.precio)}</div>${f}<small>${j.puntos_totales} pts</small></div>`;
  }).join('') || '<p>Sin jugadores.</p>';
  document.querySelectorAll('.pc').forEach(c => c.onclick = () => modal(jug.find(j => j.id == c.dataset.id)));
}
function modal(j) {
  const r = [['Minutos', j.minutos], ['Goles', j.goles], ['Asistencias', j.asistencias], ['Paradas', j.paradas], ['Pases clave', j.pases_clave],
    ['Recuperaciones', j.recuperaciones], ['Regates', j.regates], ['Balones perdidos', j.balones_perdidos], ['Amarillas', j.amarillas], ['Rojas', j.rojas],
    ['Valla invicta', j.valla_invicta], ['Rating Flashscore', j.rating_flashscore], ['Puntos última fecha', j.puntos_ultima_fecha]];
  const en = team.some(t => t.id === j.id);
  $('#modalBody').innerHTML = `<div style="text-align:center">${img(j)}<h3>${esc(j.nombre)}</h3><p>${esc(j.equipo)} · ${j.posicion} · <b class="precio">${M(j.precio)}</b></p></div>
    <table>${r.map(x => `<tr><td>${x[0]}</td><td><b>${x[1] ?? 0}</b></td></tr>`).join('')}</table><br>
    <button id="mF">${en ? 'Quitar de mi equipo' : 'Fichar'}</button> <button class="alt" id="mC">Cerrar</button>`;
  $('#modal').hidden = false; $('#mC').onclick = () => $('#modal').hidden = true;
  $('#mF').onclick = () => { en ? team = team.filter(t => t.id !== j.id) : fichar(j); $('#modal').hidden = true; cancha(); };
}
function fichar(j) {
  if (team.filter(t => t.posicion === j.posicion).length >= FORM[j.posicion]) return alert('No hay cupo en esa posición.');
  if (valor() + j.precio > 100) return alert('Presupuesto insuficiente.');
  team.push(j);
}

// ---- Mi Cancha (4-3-3) ----
const valor = () => team.reduce((s, j) => s + Number(j.precio), 0);
function cancha() {
  const v = valor(), d = team.reduce((s, j) => s + Number(j.cambio_precio), 0);
  $('#resumen').innerHTML = `<span>Presupuesto: <b>100M</b></span><span>Valor equipo: <b>${M(v)}</b> <span class="${d >= 0 ? 'up' : 'down'}">${d >= 0 ? '▲' : '▼'} ${M(Math.abs(d))}</span></span><span>Libre: <b>${M(100 - v)}</b></span><span>Titulares: <b>${team.length}/11</b></span>`;
  $('#campo').innerHTML = ORDEN.map(p => {
    const l = team.filter(j => j.posicion === p);
    return `<div class="fila">${Array.from({ length: FORM[p] }, (_, i) => l[i]
      ? `<div class="slot" data-q="${l[i].id}">${img(l[i])}<div>${esc(l[i].nombre.split(' ').pop())}</div></div>`
      : `<div class="slot vacio"><img class="foto" src="${sil(p)}"><div>${p}</div></div>`).join('')}</div>`;
  }).join('');
  document.querySelectorAll('[data-q]').forEach(s => s.onclick = () => { team = team.filter(t => t.id != s.dataset.q); cancha(); });
}
$('#btnGuardar').onclick = async () => {
  if (team.length !== 11) return $('#msg').textContent = 'Necesitas 11 titulares (1 POR, 4 DEF, 3 MED, 3 DEL).';
  await sb.from('alineaciones').delete().eq('user_id', user.id);
  const { error } = await sb.from('alineaciones').insert(team.map(j => ({ user_id: user.id, jugador_id: j.id, es_titular: true, posicion_cancha: j.posicion })));
  await sb.from('perfiles').update({ presupuesto_disponible: 100 - valor(), valor_equipo: valor() }).eq('id', user.id);
  $('#msg').textContent = error ? error.message : '✅ Alineación guardada';
};

// ---- Ranking ----
async function ranking() {
  const { data } = await sb.from('perfiles').select('nombre_usuario,puntos_acumulados,valor_equipo').order('puntos_acumulados', { ascending: false }).order('valor_equipo', { ascending: false });
  $('#tabla').innerHTML = '<tr><th>#</th><th>Usuario</th><th>Puntos</th><th>Valor equipo</th></tr>' +
    (data || []).map((p, i) => `<tr><td>${i + 1}</td><td>${esc(p.nombre_usuario)}</td><td>${p.puntos_acumulados}</td><td>${M(p.valor_equipo)}</td></tr>`).join('');
}

// ---- Admin ----
function admin() {
  if (!perfil?.es_admin) return;
  $('#aLista').innerHTML = jug.map(j => `<div class="fila-a"><span>${esc(j.nombre)} · ${esc(j.equipo)} · ${M(j.precio)} ${j.activo ? '' : '(inactivo)'}</span>
    <button class="alt" data-e="${j.id}">Editar</button><button class="alt" data-t="${j.id}">${j.activo ? 'Desactivar' : 'Activar'}</button></div>`).join('');
  document.querySelectorAll('[data-e]').forEach(b => b.onclick = async () => {
    const j = jug.find(x => x.id == b.dataset.e), p = prompt('Precio (M):', j.precio); if (p === null) return;
    const e = prompt('Equipo:', j.equipo); if (e === null) return;
    await sb.from('jugadores').update({ precio: +p, equipo: e }).eq('id', j.id); cargar();
  });
  document.querySelectorAll('[data-t]').forEach(b => b.onclick = async () => {
    const j = jug.find(x => x.id == b.dataset.t); await sb.from('jugadores').update({ activo: !j.activo }).eq('id', j.id); cargar();
  });
}
$('#btnAdd').onclick = async () => {
  const n = $('#aNombre').value.trim(); if (!n) return;
  const { error } = await sb.from('jugadores').insert({ nombre: n, equipo: $('#aEquipo').value, posicion: $('#aPos').value, precio: +$('#aPrecio').value || 3, foto_url: $('#aFoto').value || sil(n) });
  error ? alert(error.message) : cargar();
};
entrar();
