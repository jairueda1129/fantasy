// Ligas privadas: crear, unirse con código, compartir y ver ranking por liga.
// Usa el cliente `sb` creado en app.js.
(() => {
  const $ = id => document.getElementById(id);
  const db = () => sb;
  let ligas = [], sel = 'general', pendiente = null;

  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt !== undefined) e.textContent = txt; return e; };
  const msg = (t, ok) => { const m = $('lMsg'); m.textContent = t; m.style.color = ok ? '#2ee59d' : '#ff5c6c'; };
  const fallo = e => /PGRST202|schema cache|does not exist|Could not find/i.test((e.code || '') + (e.message || ''))
    ? 'Faltan las tablas o funciones de ligas en Supabase: ejecuta el SQL de ligas.' : (e.message || 'Error desconocido');
  const linkWA = l => 'https://wa.me/?text=' + encodeURIComponent(`Únete a mi liga "${l.nombre}" en Fantasy BetPlay con el código ${l.codigo}: ${location.origin + location.pathname}`);

  async function copiar(l) {
    try { await navigator.clipboard.writeText(l.codigo); msg('Código ' + l.codigo + ' copiado.', true); }
    catch { msg('El código de la liga es ' + l.codigo, true); }
  }

  function tarjeta(l, nueva) {
    const c = el('div', 'liga-card' + (nueva ? ' nueva' : ''));
    c.append(el('h3', null, l.nombre), el('small', null, 'Código para tus amigos'), el('div', 'codigo', l.codigo));
    const a = el('div', 'acciones');
    const b1 = el('button', 'alt', 'Copiar'); b1.onclick = () => copiar(l);
    const b2 = el('a', 'btn-wa', 'WhatsApp'); b2.href = linkWA(l); b2.target = '_blank'; b2.rel = 'noopener';
    const b3 = el('button', null, 'Ver miembros'); b3.onclick = () => abrir(l);
    const mio = l.creador === user.id;
    const b4 = el('button', 'alt peligro', mio ? 'Borrar' : 'Salir'); b4.onclick = () => mio ? borrar(l) : salir(l);
    a.append(b1, b2, b3, b4); c.append(a);
    return c;
  }

  async function borrar(l) {
    if (!confirm(`¿Borrar la liga "${l.nombre}"? Se elimina para todos sus miembros.`)) return;
    const { error } = await db().rpc('borrar_liga', { p_liga: l.id });
    if (error) return msg('No se pudo borrar: ' + fallo(error));
    $('lDet').hidden = true; msg('Liga borrada.', true); await cargar(null, true);
  }

  async function salir(l) {
    if (!confirm(`¿Salir de la liga "${l.nombre}"?`)) return;
    const { error } = await db().from('liga_miembros').delete().eq('liga_id', l.id).eq('user_id', user.id);
    if (error) return msg('No se pudo salir: ' + fallo(error));
    $('lDet').hidden = true; msg('Saliste de la liga.', true); await cargar(null, true);
  }

  async function cargar(nuevaId, conservar) {
    const { data, error } = await db().from('ligas').select('id,nombre,codigo,creador').order('created_at', { ascending: false });
    if (error) { msg(fallo(error)); return false; }
    ligas = data || [];
    if (!nuevaId && !conservar) $('lMsg').textContent = ''; // limpia errores viejos
    const box = $('lLista'); box.replaceChildren(...ligas.map(l => tarjeta(l, l.id === nuevaId)));
    if (!ligas.length) box.append(el('p', 'msg', 'Aún no estás en ninguna liga. Crea una o entra con un código.'));
    return true;
  }

  // Tabla ordenada por puntos; cada fila abre la plantilla del usuario (verPlantilla está en plantilla.js)
  function tablaMiembros(t, data) {
    t.replaceChildren();
    const h = t.createTHead().insertRow();
    ['#', 'Jugador', 'Puntos'].forEach(x => h.appendChild(el('th', null, x)));
    const body = t.createTBody();
    (data || []).forEach((r, i) => {
      const tr = body.insertRow(); tr.className = 'click';
      [i + 1, r.nombre || 'Sin nombre', r.puntos ?? 0].forEach(v => tr.appendChild(el('td', null, v)));
      tr.onclick = () => verPlantilla(r.user_id, r.nombre || 'Sin nombre');
    });
  }
  async function abrir(l) {
    const { data, error } = await db().rpc('ranking_liga', { p_liga: l.id });
    if (error) return msg('No pudimos cargar los miembros: ' + fallo(error));
    $('lDet').hidden = false; $('lDetC').textContent = l.codigo;
    $('lDetT').textContent = l.nombre + ' · ' + (data || []).length + ' miembro' + ((data || []).length === 1 ? '' : 's');
    tablaMiembros($('lDetTabla'), data);
    $('lDet').scrollIntoView({ behavior: 'smooth' });
  }

  // ---- Ranking (pestaña Ranking: General + cada liga) ----
  function chips() {
    const box = $('rkSel'); box.replaceChildren();
    const mk = (txt, key) => { const b = el('button', key === sel ? 'on' : '', txt); b.onclick = () => elegir(key); box.append(b); };
    mk('General', 'general'); ligas.forEach(l => mk(l.nombre, l.id));
  }

  async function elegir(key) {
    sel = key; chips(); $('rkMsg').textContent = '';
    const g = key === 'general';
    $('tabla').hidden = !g; $('lTabla').hidden = g;
    if (g) return;
    const { data, error } = await db().rpc('ranking_liga', { p_liga: key });
    const t = $('lTabla'); t.replaceChildren();
    if (error) { $('rkMsg').textContent = 'No pudimos cargar el ranking: ' + fallo(error); return; }
    tablaMiembros(t, data);
  }

  // ---- Acciones ----
  $('btnCrear').onclick = async () => {
    const n = $('lNombre').value.trim();
    if (n.length < 3) return msg('Ponle un nombre de al menos 3 letras.');
    $('btnCrear').disabled = true;
    const { data, error } = await db().rpc('crear_liga', { p_nombre: n });
    $('btnCrear').disabled = false;
    if (error) return msg('No se pudo crear la liga: ' + fallo(error));
    const r = Array.isArray(data) ? data[0] : data;
    $('lNombre').value = '';
    msg(`¡Liga "${r.nombre}" creada! Ya estás dentro. Comparte el código ${r.codigo} con tus amigos.`, true);
    await cargar(r.id);
  };

  $('btnUnir').onclick = async () => {
    const c = $('lCodigo').value.trim();
    if (!c) return msg('Escribe el código de la liga.');
    const { data, error } = await db().rpc('unirse_liga', { p_codigo: c });
    if (error) return msg(/inválido/i.test(error.message) ? 'Ese código no existe. Revísalo e inténtalo de nuevo.' : 'No pudimos unirte: ' + fallo(error));
    $('lCodigo').value = '';
    msg('¡Listo, ya estás dentro de la liga!', true);
    await cargar(data);
  };

  document.querySelector('[data-tab="ligas"]').addEventListener('click', () => cargar());
  document.querySelector('[data-tab="ranking"]').addEventListener('click', async () => {
    await cargar();
    const key = pendiente || sel; pendiente = null;
    elegir(key === 'general' || ligas.some(l => l.id === key) ? key : 'general');
  });
})();
