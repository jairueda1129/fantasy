"""Procesa partidos terminados: puntos, mercado dinámico y puntos de usuarios.
Uso: SUPABASE_URL=... SUPABASE_SERVICE_KEY=... python scraper_jornada.py
"""
import os, re, unicodedata, requests
from supabase import create_client

# ======================= PANEL DE PUNTOS (editable) =======================
REGLAS_PUNTUACION_BETPLAY = {
    "minutos":        {"umbral": 60, "menos": 1, "igual_o_mas": 2},
    "gol":            {"POR": 6, "DEF": 6, "MED": 5, "DEL": 4},
    "asistencia":     3,
    "valla_invicta":  {"POR": 4, "DEF": 3, "MED": 1, "DEL": 0},  # requiere +60 min
    # "cada N eventos = pts": agrega nuevas métricas aquí y en stats_jugador()
    "paradas":        {"cada": 3, "pts": 1},
    "pases_clave":    {"cada": 2, "pts": 1},
    "recuperaciones": {"cada": 3, "pts": 1},
    "regates":        {"cada": 2, "pts": 1},
    "perdidas":       {"cada": 4, "pts": -1},
    "amarilla": -1, "roja": -3,
    "rating": [(8.5, 4), (7.5, 3), (6.5, 2), (5.0, 1), (0, 0)],  # (mínimo, puntos)
}
# ======================= MERCADO DINÁMICO (millones) ======================
REGLAS_MERCADO = {
    "muy_alto": {"min_pts": 10, "sube": (1.2, 2.0), "paso": 0.1},   # +1.2M..+2.0M
    "bueno":    {"min_pts": 6,  "sube": (0.4, 0.8), "paso": 0.1},   # +0.4M..+0.8M
    "bajo":     {"max_pts": 2,  "baja": (0.3, 1.0), "paso": 0.2},   # -0.3M..-1.0M
    "no_juega": -0.3,
    "piso": 1.0,
}
# ==========================================================================
TORNEO = 11536
API = "https://api.sofascore.com/api/v1"
H = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
R = REGLAS_PUNTUACION_BETPLAY

def get(p):
    r = requests.get(API + p, headers=H, timeout=20); return r.json() if r.ok else {}

def norm(s): return re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()).strip()

def stats_jugador(s, conceded):
    """Convierte estadísticas crudas de Sofascore a las métricas del juego."""
    return dict(minutos=s.get("minutesPlayed", 0), goles=s.get("goals", 0), asistencias=s.get("goalAssist", 0),
        paradas=s.get("saves", 0), pases_clave=s.get("keyPass", 0), recuperaciones=s.get("ballRecovery", 0),
        regates=s.get("wonContest", 0), balones_perdidos=s.get("possessionLostCtrl", 0),
        amarillas=int(bool(s.get("yellowCards", 0))), rojas=int(bool(s.get("redCards", 0))),
        valla=int(conceded == 0 and s.get("minutesPlayed", 0) > R["minutos"]["umbral"]), rating=s.get("rating", 0) or 0)

def puntos(st, pos):
    m = R["minutos"]; p = 0
    if st["minutos"] > 0: p += m["igual_o_mas"] if st["minutos"] >= m["umbral"] else m["menos"]
    p += st["goles"] * R["gol"][pos] + st["asistencias"] * R["asistencia"]
    if st["valla"]: p += R["valla_invicta"][pos]
    for k, campo in [("paradas","paradas"),("pases_clave","pases_clave"),("recuperaciones","recuperaciones"),
                     ("regates","regates"),("perdidas","balones_perdidos")]:
        cfg = R[k]; p += (st[campo] // cfg["cada"]) * cfg["pts"]
    p += st["amarillas"] * R["amarilla"] + st["rojas"] * R["roja"]
    p += next(pt for mn, pt in R["rating"] if st["rating"] >= mn)
    return p

def nuevo_cambio(pts, jugo):
    M = REGLAS_MERCADO
    if not jugo: return M["no_juega"]
    if pts >= M["muy_alto"]["min_pts"]:
        lo, hi = M["muy_alto"]["sube"]; return min(hi, lo + (pts - M["muy_alto"]["min_pts"]) * M["muy_alto"]["paso"])
    if pts >= M["bueno"]["min_pts"]:
        lo, hi = M["bueno"]["sube"]; return min(hi, lo + (pts - M["bueno"]["min_pts"]) * M["bueno"]["paso"])
    if pts <= M["bajo"]["max_pts"]:
        lo, hi = M["bajo"]["baja"]; return -min(hi, lo + (M["bajo"]["max_pts"] - pts) * M["bajo"]["paso"])
    return 0.0

def main():
    sid = get(f"/unique-tournament/{TORNEO}/seasons")["seasons"][0]["id"]
    eventos = get(f"/unique-tournament/{TORNEO}/season/{sid}/events/last/0").get("events", [])
    hechos = {e["event_id"] for e in sb.table("eventos_procesados").select("event_id").execute().data}
    nuevos = [e for e in eventos if e["status"]["type"] == "finished" and e["id"] not in hechos]
    if not nuevos: return print("Sin partidos nuevos.")
    jug = sb.table("jugadores").select("*").eq("activo", True).execute().data
    idx = {j["sofascore_id"]: j for j in jug if j["sofascore_id"]}
    por_nombre = {(norm(j["nombre"])): j for j in jug}
    pts_fecha, jugaron = {}, set()
    for ev in nuevos:
        lin = get(f"/event/{ev['id']}/lineups")
        for lado, rival in (("home", "away"), ("away", "home")):
            conceded = ev[rival + "Score"]["current"]
            for it in lin.get(lado, {}).get("players", []):
                s = it.get("statistics") or {}
                j = idx.get(it["player"]["id"]) or por_nombre.get(norm(it["player"]["name"]))
                if not j or not s.get("minutesPlayed"): continue
                st = stats_jugador(s, conceded); pts = puntos(st, j["posicion"]); jugaron.add(j["id"])
                pts_fecha[j["id"]] = pts_fecha.get(j["id"], 0) + pts
                sb.table("jugadores").update({
                    "puntos_totales": j["puntos_totales"] + pts, "puntos_ultima_fecha": pts,
                    "minutos": j["minutos"] + st["minutos"], "goles": j["goles"] + st["goles"],
                    "asistencias": j["asistencias"] + st["asistencias"], "paradas": j["paradas"] + st["paradas"],
                    "pases_clave": j["pases_clave"] + st["pases_clave"], "recuperaciones": j["recuperaciones"] + st["recuperaciones"],
                    "regates": j["regates"] + st["regates"], "balones_perdidos": j["balones_perdidos"] + st["balones_perdidos"],
                    "amarillas": j["amarillas"] + st["amarillas"], "rojas": j["rojas"] + st["rojas"],
                    "valla_invicta": j["valla_invicta"] + st["valla"], "rating_flashscore": st["rating"],
                }).eq("id", j["id"]).execute()
    # Mercado: precio nuevo para quienes jugaron y castigo a los disponibles que no
    equipos_jugaron = {e[k]["name"] for e in nuevos for k in ("homeTeam", "awayTeam")}
    for j in jug:
        if j["equipo"] not in equipos_jugaron: continue
        c = nuevo_cambio(pts_fecha.get(j["id"], 0), j["id"] in jugaron)
        precio = max(REGLAS_MERCADO["piso"], round(j["precio"] + c, 1))
        sb.table("jugadores").update({"precio": precio, "cambio_precio": round(precio - j["precio"], 1)}).eq("id", j["id"]).execute()
    # Puntos a usuarios (solo titulares)
    perfiles = {p["id"]: p for p in sb.table("perfiles").select("*").execute().data}
    suma = {}
    for a in sb.table("alineaciones").select("*").eq("es_titular", True).execute().data:
        suma[a["user_id"]] = suma.get(a["user_id"], 0) + pts_fecha.get(a["jugador_id"], 0)
    for uid, s in suma.items():
        sb.table("perfiles").update({"puntos_acumulados": perfiles[uid]["puntos_acumulados"] + s}).eq("id", uid).execute()
    sb.table("eventos_procesados").insert([{"event_id": e["id"]} for e in nuevos]).execute()
    print(f"{len(nuevos)} partidos procesados.")

if __name__ == "__main__": main()
