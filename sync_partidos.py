#!/usr/bin/env python3
"""
sync_partidos.py · Liga BetPlay Fantasy
Lee partidos terminados de ESPN, calcula minutos y puntos por jugador, guarda
partidos + stats_partido, puntos_usuario por jornada y bonos_jornada (0.1M por punto, una vez).

Uso (PC o GitHub Actions):
  SUPABASE_URL=... SUPABASE_SERVICE_KEY=... python sync_partidos.py
  python sync_partidos.py --desde 2026-01-01 --hasta 2026-12-31 --recalcular
(En PC también puede leer las variables de un archivo .env junto al script.)
Requiere: pip install requests supabase beautifulsoup4
EJECUTAR DESPUÉS de la migración SQL (archivo 2).
"""
import os, re, sys, time, argparse, unicodedata
from datetime import datetime, timedelta, timezone, date

import requests
from supabase import create_client

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

# ============================ CONFIGURACIÓN ============================
LIGA = "col.1"
BASE = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{LIGA}"
URL_TABLA = "https://www.espn.com/soccer/player-stats/_/gameId/{}"
H = {"User-Agent": "Mozilla/5.0", "Accept-Language": "es-CO,es;q=0.9,en;q=0.8"}
TZ_COL = timedelta(hours=-5)          # Colombia UTC-5
MONTO_POR_PUNTO = 0.1                 # 1 punto = 0.1M (100 mil)

# ---- PANEL DE PUNTOS (editable). Si tu stats_partido ya tiene otras reglas, ajústalas aquí ----
R = {
    "minutos":   {"umbral": 60, "menos": 1, "mas": 2},
    "gol":       {"POR": 6, "DEF": 6, "MED": 5, "DEL": 4},
    "asistencia": 3,
    "valla":     {"POR": 4, "DEF": 3, "MED": 1, "DEL": 0},     # sin goles recibidos y 60+ min
    "gol_propio": -2,
    "amarilla": -1, "roja": -3,
    # campo: (cada N eventos, puntos, posiciones o None=todas)
    "cada": {
        "atajadas":          (3, 1, ["POR"]),
        "tiros_arco":        (2, 1, None),
        "ocasiones_creadas": (2, 1, None),    # BCC (solo con tabla)
        "ocasiones_falladas": (1, -1, None),  # BCM (solo con tabla)
        "intervenciones_def": (4, 1, None),   # DINT (solo con tabla)
        "duelos_ganados":    (4, 1, None),    # DUELW (solo con tabla)
        "pases_precisos":    (30, 1, None),   # AC.PASS (solo con tabla)
        "faltas_cometidas":  (3, -1, None),
        "faltas_recibidas":  (4, 1, None),
        "goles_recibidos":   (2, -1, ["POR", "DEF"]),
    },
}
# ======================================================================

def cargar_env():
    for ruta in (".env", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
        if os.path.exists(ruta):
            for l in open(ruta, encoding="utf-8"):
                l = l.strip()
                if l and not l.startswith("#") and "=" in l:
                    k, v = l.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

cargar_env()
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])

def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", s)).strip()

def http(url, as_json=True, intentos=3):
    for i in range(intentos):
        try:
            r = requests.get(url, headers=H, timeout=30)
            if r.ok:
                return r.json() if as_json else r.text
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1.5 * (i + 1))
    return {} if as_json else ""

def todo(fn):
    """Pagina cualquier consulta (fn devuelve el query builder)."""
    out, i = [], 0
    while True:
        r = fn().range(i, i + 999).execute().data or []
        out += r
        if len(r) < 1000: return out
        i += 1000

def lotes(lista, n):
    for i in range(0, len(lista), n): yield lista[i:i + n]

def num(x):
    x = str(x).replace("%", "").replace(",", "").strip()
    try:
        f = float(x); return int(f) if f == int(f) else f
    except ValueError:
        return 0

def lunes_de(dt_utc):
    d = (dt_utc + TZ_COL).date()
    return d - timedelta(days=d.weekday())

# ============================ ESPN ============================
def _scoreboard(a, b):
    """Eventos de ESPN entre a y b. Devuelve (eventos, ok). Sin 'limit' (ESPN responde 400 con algunos valores)."""
    dates = f"{a:%Y%m%d}" if a == b else f"{a:%Y%m%d}-{b:%Y%m%d}"
    for i in range(3):
        try:
            r = requests.get(f"{BASE}/scoreboard", params={"dates": dates}, headers=H, timeout=30)
            if r.ok: return r.json().get("events", []), True
            if r.status_code == 400: break
        except (requests.RequestException, ValueError): pass
        time.sleep(1.5 * (i + 1))
    return [], False

def _rango(a, b):
    ev, ok = _scoreboard(a, b)
    if ok or a == b:
        if not ok: print(f"  aviso: ESPN rechazó {a:%Y-%m-%d}")
        return ev
    m = a + (b - a) // 2          # si falla un rango, se parte en dos hasta llegar a un día
    return _rango(a, m) + _rango(m + timedelta(days=1), b)

def eventos(desde, hasta):
    out, cur = [], desde
    while cur <= hasta:
        fin = min(cur + timedelta(days=6), hasta)
        d = {"events": _rango(cur, fin)}
        for e in d.get("events", []):
            c = (e.get("competitions") or [{}])[0]
            st = ((e.get("status") or c.get("status") or {}).get("type")) or {}
            eq = {x.get("homeAway"): x for x in c.get("competitors", [])}
            if "home" not in eq or "away" not in eq: continue
            out.append(dict(
                id=int(e["id"]),
                fecha=datetime.fromisoformat(e["date"].replace("Z", "+00:00")),
                terminado=bool(st.get("completed")),
                anulado=st.get("name") in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED"),
                local=(str(eq["home"]["team"].get("id")), eq["home"]["team"].get("displayName", "")),
                visita=(str(eq["away"]["team"].get("id")), eq["away"]["team"].get("displayName", "")),
                gl=int(num(eq["home"].get("score", 0))), gv=int(num(eq["away"].get("score", 0)))))
        cur = fin + timedelta(days=1)
    vistos, uniq = set(), []
    for e in out:
        if e["id"] not in vistos: vistos.add(e["id"]); uniq.append(e)
    return uniq

def minuto(clock):
    if isinstance(clock, dict):
        clock = clock.get("displayValue") if clock.get("displayValue") is not None else clock.get("value")
    if clock is None: return None
    if isinstance(clock, (int, float)): return int(clock / 60) if clock > 130 else int(clock)
    n = re.findall(r"\d+", str(clock))
    return sum(int(x) for x in n[:2]) if n else None

def flag(x): return bool(x.get("didSub")) if isinstance(x, dict) else bool(x)
def clk(x): return minuto(x.get("clock")) if isinstance(x, dict) else None
POS_ESPN = {"G": "POR", "GK": "POR", "D": "DEF", "M": "MED", "F": "DEL", "FW": "DEL", "A": "DEL"}

def leer_resumen(event_id):
    """Devuelve {athlete_id: info} con minutos calculados, y la duración del partido."""
    data = http(f"{BASE}/summary?event={event_id}")
    J = {}
    for r in data.get("rosters", []):
        tid = str(r.get("team", {}).get("id"))
        for p in r.get("roster", []):
            a = p.get("athlete", {}) or {}
            aid = str(a.get("id"))
            st = {s["name"]: s.get("value", 0) or 0 for s in p.get("stats", []) if "name" in s}
            J[aid] = dict(team=tid, nombre=a.get("displayName") or a.get("fullName") or "",
                          pos=POS_ESPN.get(((p.get("position") or {}).get("abbreviation") or "").upper()),
                          starter=bool(p.get("starter")), sub_in=flag(p.get("subbedIn")), sub_out=flag(p.get("subbedOut")),
                          min_in=clk(p.get("subbedIn")), min_out=clk(p.get("subbedOut")), stats=st)
    evs = []
    for e in data.get("keyEvents", []):
        tp = e.get("type") or {}
        t = (tp.get("type") or tp.get("text") or "").lower()
        evs.append((minuto(e.get("clock")) or 0, t, [str((x.get("athlete") or {}).get("id")) for x in e.get("participants", [])]))
    evs.sort(key=lambda x: x[0])
    duracion = min(max([90] + [m for m, _, _ in evs]), 130)
    ev_in, ev_out, rojas = {}, {}, {}
    for m, t, ids in evs:
        if "substitution" in t:
            for i in ids:
                if i not in J: continue
                if J[i]["starter"] or i in ev_in: ev_out.setdefault(i, m)
                else: ev_in.setdefault(i, m)
        elif "red" in t and ids:
            rojas.setdefault(ids[0], m)
    for aid, j in J.items():
        entro = j["starter"] or j["sub_in"] or aid in ev_in or j["stats"].get("appearances", 0) > 0
        if not entro: j["minutos"] = 0; continue
        ini = 0 if j["starter"] else (ev_in.get(aid) or j["min_in"] or max(duracion - 20, 1))
        fin = duracion
        if aid in ev_out: fin = ev_out[aid]
        elif j["sub_out"]: fin = j["min_out"] or 70
        if aid in rojas: fin = min(fin, rojas[aid])
        j["minutos"] = max(1, fin - ini)
    return J, duracion

def leer_tabla(event_id):
    """{athlete_id: {TCH, G, A, ... }} desde la tabla HTML de ESPN (vacío si no existe)."""
    if BeautifulSoup is None: return {}
    html = http(URL_TABLA.format(event_id), as_json=False)
    if not html: return {}
    soup = BeautifulSoup(html, "html.parser")
    tablas = []
    for t in soup.find_all("table"):
        filas = t.find_all("tr")
        if len(filas) < 2: continue
        cab = [c.get_text(strip=True).upper() for c in filas[0].find_all(["th", "td"])]
        rows = []
        for f in filas[1:]:
            a = f.find("a", href=re.compile(r"/id/\d+"))
            pid = re.search(r"/id/(\d+)", a["href"]).group(1) if a else None
            rows.append((pid, [c.get_text(strip=True) for c in f.find_all(["th", "td"])]))
        tablas.append((cab, rows))
    out, i = {}, 0
    while i < len(tablas):
        cab, rows = tablas[i]
        # Diseño ESPN "izquierda (nombres) + derecha (stats)": se unen por posición
        if i + 1 < len(tablas) and any(p for p, _ in rows) and not any(p for p, _ in tablas[i + 1][1]) \
                and len(rows) == len(tablas[i + 1][1]):
            cab2, rows2 = tablas[i + 1]
            cab = cab + cab2
            rows = [(p, c1 + c2) for (p, c1), (_, c2) in zip(rows, rows2)]
            i += 1
        for pid, cel in rows:
            if not pid: continue
            off = len(cel) - len(cab)
            d = out.setdefault(pid, {})
            for k, h in enumerate(cab):
                j = k + off
                if h and 0 <= j < len(cel): d[h] = num(cel[j])
        i += 1
    return out

# ============================ PUNTOS ============================
def calcular(st, pos):
    d, m = {}, st["minutos"]
    if m > 0: d["minutos"] = R["minutos"]["mas"] if m >= R["minutos"]["umbral"] else R["minutos"]["menos"]
    if st["goles"]: d["goles"] = st["goles"] * R["gol"][pos]
    if st["asistencias"]: d["asistencias"] = st["asistencias"] * R["asistencia"]
    if st["valla_invicta"]: d["valla_invicta"] = R["valla"][pos]
    if st["goles_propios"]: d["goles_propios"] = st["goles_propios"] * R["gol_propio"]
    if st["amarillas"]: d["amarillas"] = st["amarillas"] * R["amarilla"]
    if st["rojas"]: d["rojas"] = st["rojas"] * R["roja"]
    for campo, (cada, pts, poss) in R["cada"].items():
        if poss and pos not in poss: continue
        n = int(st.get(campo, 0) // cada)
        if n: d[campo] = n * pts
    d = {k: v for k, v in d.items() if v}
    return sum(d.values()), d

def fila_stats(partido_id, j_db, info, tabla, conced, tiene_tabla):
    s, t = info["stats"], info.get("_tabla", {})
    pos, m = j_db["posicion"], info["minutos"]
    st = dict(
        minutos=m, titular=info["starter"], goles=int(s.get("totalGoals", 0)), asistencias=int(s.get("goalAssists", 0)),
        amarillas=int(s.get("yellowCards", 0)), rojas=int(s.get("redCards", 0)), goles_propios=int(s.get("ownGoals", 0)),
        atajadas=int(max(s.get("saves", 0), t.get("SV", 0))), tiros=int(s.get("totalShots", 0)), tiros_arco=int(s.get("shotsOnTarget", 0)),
        faltas_cometidas=int(s.get("foulsCommitted", 0)), faltas_recibidas=int(s.get("foulsSuffered", 0)),
        toques=int(t.get("TCH", 0)), pases_precisos=int(t.get("AC.PASS", 0)), ocasiones_creadas=int(t.get("BCC", 0)),
        ocasiones_falladas=int(t.get("BCM", 0)), intervenciones_def=int(t.get("DINT", 0)), duelos_ganados=int(t.get("DUELW", 0)),
        goles_recibidos=int(conced) if m >= 45 else 0,
        valla_invicta=int(conced == 0 and m >= R["minutos"]["umbral"]))
    pts, desglose = calcular(st, pos)
    return dict(partido_id=partido_id, jugador_id=j_db["id"], **st, puntos=pts, desglose=desglose, tiene_tabla=tiene_tabla)

# ============================ SINCRONIZACIÓN ============================
def mapa_equipos():
    try: rows = sb.table("equipos").select("id,nombre,espn_id").execute().data
    except Exception: rows = sb.table("equipos").select("id,nombre").execute().data
    por_espn = {str(r["espn_id"]): r["id"] for r in rows if r.get("espn_id")}
    por_nombre = {norm(r["nombre"]): r["id"] for r in rows}
    def resolver(espn_id, nombre):
        if espn_id in por_espn: return por_espn[espn_id]
        n = norm(nombre)
        if n in por_nombre: return por_nombre[n]
        for k, v in por_nombre.items():
            if k and n and (k in n or n in k): return v
        return None
    return resolver

def procesar_partido(ev, jornada_id, resolver, jug, por_espn, por_nombre, global_nombre):
    eq_l, eq_v = resolver(*ev["local"]), resolver(*ev["visita"])
    fila = dict(espn_id=ev["id"], fecha=ev["fecha"].isoformat(), jornada_id=jornada_id, equipo_local_id=eq_l, equipo_visitante_id=eq_v,
                goles_local=ev["gl"], goles_visitante=ev["gv"], estado="terminado")
    pid = sb.table("partidos").upsert(fila, on_conflict="espn_id").execute().data[0]["id"]
    J, _ = leer_resumen(ev["id"])
    tabla = leer_tabla(ev["id"])
    tiene_tabla = bool(tabla)
    equipo_de = {ev["local"][0]: (eq_l, ev["gv"]), ev["visita"][0]: (eq_v, ev["gl"])}
    filas, sin_match, nuevos_espn = [], [], []
    for aid, info in J.items():
        if not info["minutos"]: continue
        eq_id, conced = equipo_de.get(info["team"], (None, 0))
        j = por_espn.get(aid) or por_nombre.get((eq_id, norm(info["nombre"]))) or global_nombre.get(norm(info["nombre"]))
        if not j: sin_match.append(info["nombre"]); continue
        if not j.get("espn_id"): nuevos_espn.append((j["id"], aid)); j["espn_id"] = aid
        info["_tabla"] = tabla.get(aid, {})
        filas.append(fila_stats(pid, j, info, tabla, conced, tiene_tabla and aid in tabla))
    sb.table("stats_partido").delete().eq("partido_id", pid).execute()
    for lote in lotes(filas, 200): sb.table("stats_partido").insert(lote).execute()
    for jid, aid in nuevos_espn: sb.table("jugadores").update({"espn_id": aid}).eq("id", jid).execute()
    sb.table("partidos").update({"puntuado": True, "tiene_tabla": tiene_tabla}).eq("id", pid).execute()
    print(f"  ✔ {ev['local'][1]} {ev['gl']}-{ev['gv']} {ev['visita'][1]} · {len(filas)} jugadores · tabla={'sí' if tiene_tabla else 'no'}"
          + (f" · sin cruzar: {len(sin_match)}" if sin_match else ""))
    if sin_match: print("    sin cruzar:", ", ".join(sin_match[:15]))

def puntuar_jornada(jid, completa):
    partidos = [p["id"] for p in todo(lambda: sb.table("partidos").select("id").eq("jornada_id", jid).eq("puntuado", True))]
    pts = {}
    for lote in lotes(partidos, 50):
        for r in todo(lambda: sb.table("stats_partido").select("jugador_id,puntos").in_("partido_id", lote)):
            pts[r["jugador_id"]] = pts.get(r["jugador_id"], 0) + (r["puntos"] or 0)
    al = todo(lambda: sb.table("alineaciones_jornada").select("user_id,jugador_id").eq("jornada_id", jid).eq("es_titular", True))
    suma = {}
    for a in al: suma[a["user_id"]] = suma.get(a["user_id"], 0) + pts.get(a["jugador_id"], 0)
    if not suma: return
    filas = [dict(user_id=u, jornada_id=jid, puntos=p) for u, p in suma.items()]
    for lote in lotes(filas, 200): sb.table("puntos_usuario").upsert(lote, on_conflict="user_id,jornada_id").execute()
    if completa:  # bono UNA sola vez por usuario y jornada (clave única + ignore_duplicates)
        bonos = [dict(user_id=u, jornada_id=jid, puntos=p, monto=round(max(p, 0) * MONTO_POR_PUNTO, 2)) for u, p in suma.items()]
        for lote in lotes(bonos, 200):
            sb.table("bonos_jornada").upsert(lote, on_conflict="user_id,jornada_id", ignore_duplicates=True).execute()
    print(f"  Jornada {jid}: {len(suma)} usuarios puntuados" + (" · bonos aplicados" if completa else " · (jornada incompleta, sin bono)"))

def main():
    ap = argparse.ArgumentParser()
    hoy = datetime.now(timezone.utc).date()
    ap.add_argument("--desde", type=date.fromisoformat, default=hoy - timedelta(days=21))
    ap.add_argument("--hasta", type=date.fromisoformat, default=hoy + timedelta(days=14))
    ap.add_argument("--recalcular", action="store_true", help="reprocesa también partidos ya puntuados")
    a = ap.parse_args()

    evs = eventos(a.desde, a.hasta)
    if not evs: return print("ESPN no devolvió partidos en ese rango.")
    semanas = {}
    for e in evs:
        if not e["anulado"]: semanas.setdefault(lunes_de(e["fecha"]), []).append(e)

    resolver = mapa_equipos()
    jug = todo(lambda: sb.table("jugadores").select("id,nombre,posicion,equipo_id,espn_id"))
    por_espn = {str(j["espn_id"]): j for j in jug if j.get("espn_id")}
    por_nombre = {(j["equipo_id"], norm(j["nombre"])): j for j in jug}
    cuenta = {}
    for j in jug: cuenta[norm(j["nombre"])] = cuenta.get(norm(j["nombre"]), 0) + 1
    global_nombre = {norm(j["nombre"]): j for j in jug if cuenta[norm(j["nombre"])] == 1}

    for lun in sorted(semanas):
        lista = semanas[lun]
        cierre = min(e["fecha"] for e in lista)
        completa = all(e["terminado"] for e in lista)
        jid = sb.table("jornadas").upsert(dict(inicio=lun.isoformat(), fin=(lun + timedelta(days=6)).isoformat(), cierre=cierre.isoformat()),
                                          on_conflict="inicio").execute().data[0]["id"]
        terminados = [e for e in lista if e["terminado"]]
        if not terminados: continue
        print(f"Jornada {lun} → {len(terminados)}/{len(lista)} partidos terminados")
        ya = {r["espn_id"]: r for r in sb.table("partidos").select("espn_id,puntuado").in_("espn_id", [e["id"] for e in terminados]).execute().data}
        for e in terminados:
            if ya.get(e["id"], {}).get("puntuado") and not a.recalcular: continue
            try: procesar_partido(e, jid, resolver, jug, por_espn, por_nombre, global_nombre)
            except Exception as ex: print(f"  ✖ evento {e['id']}: {ex}")
        puntuar_jornada(jid, completa)
    print("Listo.")

if __name__ == "__main__":
    main()
