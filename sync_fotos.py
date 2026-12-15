#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_fotos.py · Pone foto a los jugadores sin foto real (jugadores.foto_url).

Cascada (se detiene en la primera fuente que da una imagen válida):
  1. Plantilla ESPN del equipo (headshot por espn_id, o por nombre dentro del equipo)
  2. CDN de ESPN por espn_id
  3. API core de ESPN por espn_id
  4. Wikipedia (es y en): foto de la ficha, verificando que sea el futbolista correcto
  5. TheSportsDB (gratis)
  Sin foto -> foto_url queda NULL y la app muestra silueta con escudo e iniciales.

Nunca pisa fotos reales ya guardadas (salvo --forzar). Cada foto se guarda al
encontrarla, así que si el tiempo se agota la siguiente ejecución continúa.

Uso
  python sync_fotos.py --dry-run          # no escribe en Supabase, crea fotos_preview.csv
  python sync_fotos.py                    # carga real
  python sync_fotos.py --limite 20        # prueba con 20 jugadores
  python sync_fotos.py --forzar           # reemplaza también fotos reales
  python sync_fotos.py --laxo             # acepta Wikipedia/TheSportsDB sin verificar equipo/país

Variables de entorno: SUPABASE_URL (sin /rest/v1) y SUPABASE_SERVICE_KEY.
"""
import argparse, csv, os, re, sys, time, unicodedata
import requests

ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/col.1"
ESPN_CDN = "https://a.espncdn.com/i/headshots/soccer/players/full/{id}.png"
ESPN_CORE = "https://sports.core.api.espn.com/v2/sports/soccer/leagues/col.1/athletes/{id}?lang=es"
WIKI = "https://{lang}.wikipedia.org/w/api.php"
SPORTSDB = "https://www.thesportsdb.com/api/v1/json/3/searchplayers.php"
UA = {"User-Agent": "FantasyBetPlay/1.0 (fotos de jugadores; contacto: fantasy-betplay) Mozilla/5.0"}
PAUSA = {"espn": 0.3, "wiki": 0.4, "sdb": 2.2}   # TheSportsDB gratis: ~30 pet/min
_ultimo = {}


def esperar(host):
    dt = time.time() - _ultimo.get(host, 0)
    if dt < PAUSA[host]:
        time.sleep(PAUSA[host] - dt)
    _ultimo[host] = time.time()


def pedir_json(url, host, params=None, reintentos=3):
    for i in range(reintentos):
        esperar(host)
        try:
            r = requests.get(url, params=params, headers=UA, timeout=25)
        except requests.RequestException:
            time.sleep(2 * (i + 1)); continue
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                return None
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(5 * (i + 1)); continue
        return None
    return None


def foto_valida(url):
    """True si la URL responde 200, es una imagen y no es un placeholder minúsculo."""
    if not url or not url.startswith("http"):
        return False
    try:
        r = requests.get(url, headers=UA, timeout=20, stream=True)
        ok = r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image")
        n = int(r.headers.get("Content-Length") or 5000)
        r.close()
        return ok and n > 1500
    except (requests.RequestException, ValueError):
        return False


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", s)).strip()


def tokens(s):
    return {t for t in norm(s).split() if len(t) > 2}


def coincide(nombre, otro):
    """Mismo jugador por nombre: comparten al menos 2 palabras (o todas si tiene 1)."""
    a, b = tokens(nombre), tokens(otro)
    return bool(a and b) and len(a & b) >= min(2, len(a))


def sin_foto(u):
    return not u or "ui-avatars.com" in u


# ----------------------------- fuentes -----------------------------
def roster_espn(equipo_id):
    """-> ({espn_id: url}, {nombre_norm: url}) con los headshots de la plantilla."""
    d = pedir_json(f"{ESPN}/teams/{equipo_id}/roster", "espn") or {}
    ath = d.get("athletes") or []
    if ath and isinstance(ath[0], dict) and "items" in ath[0]:
        ath = [x for g in ath for x in g.get("items", [])]
    por_id, por_nombre = {}, {}
    for a in ath:
        h = (a.get("headshot") or {}).get("href")
        if not h:
            continue
        if a.get("id") is not None:
            por_id[int(a["id"])] = h
        por_nombre[norm(a.get("displayName") or a.get("fullName") or "")] = h
    return por_id, por_nombre


def f_roster(j, rosters):
    por_id, por_nombre = rosters.get(j["equipo_id"], ({}, {}))
    u = por_id.get(j.get("espn_id")) or por_nombre.get(norm(j["nombre"]))
    return u if u and foto_valida(u) else None


def f_cdn(j, *_):
    if not j.get("espn_id"):
        return None
    u = ESPN_CDN.format(id=j["espn_id"])
    esperar("espn")
    return u if foto_valida(u) else None


def f_core(j, *_):
    if not j.get("espn_id"):
        return None
    d = pedir_json(ESPN_CORE.format(id=j["espn_id"]), "espn") or {}
    u = (d.get("headshot") or {}).get("href")
    return u if u and foto_valida(u) else None


def f_wiki(j, _r, equipo, estricto):
    for lang in ("es", "en"):
        d = pedir_json(WIKI.format(lang=lang), "wiki", params={
            "action": "query", "format": "json", "generator": "search", "gsrlimit": 5,
            "gsrsearch": f'{j["nombre"]} {"fútbol" if lang == "es" else "footballer"}',
            "prop": "pageimages|extracts", "piprop": "thumbnail", "pithumbsize": 400,
            "exintro": 1, "explaintext": 1, "exchars": 500, "exlimit": 5, "redirects": 1}) or {}
        pags = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for p in pags:
            u = (p.get("thumbnail") or {}).get("source")
            if not u or not coincide(j["nombre"], p.get("title", "")):
                continue
            ext = norm(p.get("extract", ""))
            if not re.search(r"futbol|footballer|football", ext):
                continue
            if estricto and not (tokens(equipo) & set(ext.split()) or "colomb" in ext):
                continue
            if foto_valida(u):
                return u
    return None


def f_sdb(j, _r, equipo, estricto):
    d = pedir_json(SPORTSDB, "sdb", params={"p": j["nombre"]}) or {}
    for p in d.get("player") or []:
        if p.get("strSport") != "Soccer" or not coincide(j["nombre"], p.get("strPlayer", "")):
            continue
        if estricto and not (tokens(equipo) & tokens(p.get("strTeam", "")) or "colombia" in norm(p.get("strNationality", ""))):
            continue
        u = p.get("strCutout") or p.get("strThumb")
        if u and foto_valida(u):
            return u
    return None


FUENTES = [("roster ESPN", f_roster), ("CDN ESPN", f_cdn), ("core ESPN", f_core), ("Wikipedia", f_wiki), ("TheSportsDB", f_sdb)]


# ----------------------------- principal -----------------------------
def leer_todo(sb, tabla, cols):
    out, i = [], 0
    while True:
        r = sb.table(tabla).select(cols).range(i, i + 999).execute().data or []
        out += r
        if len(r) < 1000:
            return out
        i += 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="no escribe en Supabase; crea fotos_preview.csv")
    ap.add_argument("--forzar", action="store_true", help="también reemplaza fotos reales")
    ap.add_argument("--laxo", action="store_true", help="no verifica equipo/país en Wikipedia ni TheSportsDB")
    ap.add_argument("--limite", type=int, default=0, help="procesa solo N jugadores")
    ap.add_argument("--max-minutos", type=float, default=22, help="tiempo máximo de la ejecución")
    a = ap.parse_args()

    url, key = os.environ.get("SUPABASE_URL", "").strip(), os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    if not url or not key:
        sys.exit("Faltan SUPABASE_URL y/o SUPABASE_SERVICE_KEY.")
    if "/rest/v1" in url:
        sys.exit("SUPABASE_URL debe ser solo https://TU_PROYECTO.supabase.co (sin /rest/v1)")
    from supabase import create_client
    sb = create_client(url, key)

    muestra = sb.table("jugadores").select("*").limit(1).execute().data or [{}]
    col = "foto_url" if "foto_url" in muestra[0] or "foto" not in muestra[0] else "foto"
    jug = leer_todo(sb, "jugadores", f"id,nombre,equipo_id,espn_id,activo,{col}")
    eq = {e["id"]: e["nombre"] for e in leer_todo(sb, "equipos", "id,nombre")}
    pend = [j for j in jug if a.forzar or sin_foto(j.get(col))]
    pend.sort(key=lambda j: (not j.get("activo"), j["nombre"]))
    if a.limite:
        pend = pend[:a.limite]
    print(f"Jugadores: {len(jug)} · con foto real: {len(jug) - sum(sin_foto(j.get(col)) for j in jug)} · a procesar: {len(pend)}")

    rosters = {}
    for eid in sorted({j["equipo_id"] for j in pend if j.get("equipo_id") is not None}):
        rosters[eid] = roster_espn(eid)

    fin = time.time() + a.max_minutos * 60
    stats = {n: 0 for n, _ in FUENTES}
    filas, hechos, cortado = [], 0, False
    for k, j in enumerate(pend, 1):
        if time.time() > fin:
            cortado = True; print("Se agotó el tiempo: la próxima ejecución continúa."); break
        equipo = eq.get(j.get("equipo_id"), "")
        u, fuente = None, ""
        for nombre, fn in FUENTES:
            u = fn(j, rosters, equipo, not a.laxo) if fn in (f_wiki, f_sdb) else fn(j, rosters)
            if u:
                fuente = nombre; break
        if u:
            stats[fuente] += 1; hechos += 1
            if not a.dry_run:
                sb.table("jugadores").update({col: u}).eq("id", j["id"]).execute()
        filas.append({"id": j["id"], "nombre": j["nombre"], "equipo": equipo, "fuente": fuente or "SIN FOTO", "url": u or ""})
        if k % 25 == 0:
            print(f"  {k}/{len(pend)} · con foto: {hechos}")

    # Sin foto real: se limpia el avatar genérico para que la app use silueta con iniciales
    if not a.dry_run and not cortado:
        for f in filas:
            if f["url"]:
                continue
            j = next(x for x in pend if x["id"] == f["id"])
            if j.get(col) and "ui-avatars.com" in j[col]:
                sb.table("jugadores").update({col: None}).eq("id", j["id"]).execute()

    nombre_csv = "fotos_preview.csv" if a.dry_run else "fotos_resumen.csv"
    with open(nombre_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["id", "nombre", "equipo", "fuente", "url"]); w.writeheader(); w.writerows(filas)

    print("\nResumen" + (" (dry-run, nada guardado)" if a.dry_run else ""))
    for n, c in stats.items():
        print(f"  {n}: {c}")
    print(f"  Con foto nueva: {hechos} · quedan con silueta: {len(filas) - hechos} · detalle en {nombre_csv}")


if __name__ == "__main__":
    main()
