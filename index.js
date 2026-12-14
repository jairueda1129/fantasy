// Ligas privadas. Requiere que app.js exponga el cliente de Supabase como window.sb
// (en app.js:  window.sb = supabase.createClient(URL, KEY); ).
(() => {
  const $ = id => document.getElementById(id);
  const db = () => sb; // cliente creado en app.js
  let actual = null;

  const msg = (t, ok) => { $('lMsg').textContent = t; $('lMsg').style.color = ok ? '#2ee59d' : '#ff5c6c'; };
  const celda = (tr, txt) => { const td = document.createElement('td'); td.textContent = txt; tr.appendChild(td); };

  async function cargar() {
    const { data, error } = await db().from('ligas').select('id,nombre,codigo').order('created_at');
    if (error) return msg('No pudimos cargar tus ligas.');
    const box = $('lLista'); box.replaceChildren();
    if (!data.length) { msg('Aún no estás en ninguna liga. Crea una o entra con un código.', true); $('lDetalle').hidden = true; return; }
    data.forEach(l => {
      const b = document.createElement('button');
      b.textContent = l.nombre; b.className = actual && actual.id === l.id ? 'on' : '';
      b.onclick = () => abrir(l);
      box.appendChild(b);
    });
    if (!actual) abrir(data[0]);
  }

  async function abrir(l) {
    actual = l;
    $('lTitulo').textContent = l.nombre;
    $('lDetalle').hidden = false;
    [...$('lLista').children].forEach(b => b.classList.toggle('on', b.textContent === l.nombre));
    const { data, error } = await db().rpc('ranking_liga', { p_liga: l.id });
    const t = $('lTabla'); t.replaceChildren();
    if (error) return msg('No pudimos cargar el ranking de la liga.');
    const h = t.createTHead().insertRow();
    ['#', 'Jugador', 'Puntos'].forEach(x => { const th = document.createElement('th'); th.textContent = x; h.appendChild(th); });
    const body = t.createTBody();
    data.forEach((r, i) => { const tr = body.insertRow(); celda(tr, i + 1); celda(tr, r.nombre || 'Sin nombre'); celda(tr, r.puntos ?? 0); });
  }

  $('btnCrear').onclick = async () => {
    const n = $('lNombre').value.trim();
    if (n.length < 3) return msg('Ponle un nombre de al menos 3 letras.');
    const { data, error } = await db().rpc('crear_liga', { p_nombre: n });
    if (error) return msg('No se pudo crear la liga: ' + error.message);
    $('lNombre').value = ''; actual = null;
    msg('Liga creada. Comparte el código ' + data.codigo + ' con tus amigos.', true);
    cargar();
  };

  $('btnUnir').onclick = async () => {
    const c = $('lCodigo').value.trim();
    if (!c) return msg('Escribe el código de la liga.');
    const { error } = await db().rpc('unirse_liga', { p_codigo: c });
    if (error) return msg(error.message.includes('inválido') ? 'Ese código no existe. Revísalo e inténtalo de nuevo.' : 'No pudimos unirte a la liga.');
    $('lCodigo').value = ''; actual = null;
    msg('¡Listo, ya estás dentro!', true);
    cargar();
  };

  $('btnCopiar').onclick = async () => {
    if (!actual) return;
    try { await navigator.clipboard.writeText(actual.codigo); msg('Código ' + actual.codigo + ' copiado.', true); }
    catch { msg('El código de la liga es ' + actual.codigo, true); }
  };

  document.querySelector('[data-tab="ligas"]').addEventListener('click', cargar);
})();
