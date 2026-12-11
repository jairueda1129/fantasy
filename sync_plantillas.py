"""Sincroniza plantillas, fotos y tasación inicial de la Liga BetPlay (Sofascore).
Uso: SUPABASE_URL=... SUPABASE_SERVICE_KEY=... python sync_plantillas.py [--seed]
NOTA: Sofascore es API no oficial; puede cambiar o bloquear IPs de GitHub Actions.
"""
import os, sys, time
from curl_cffi import requests  # imita un navegador real (evita bloqueos)
from supabase import create_client

TORNEO = 11536  # Primera A Colombia (unique tournament id en Sofascore)
H = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
API = "https://api.sofascore.com/api/v1"
POS = {"G": "POR", "D": "DEF", "M": "MED", "F": "DEL"}
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])

def get(path):
    for i in range(3):
        try:
            r = requests.get(API + path, headers=H, timeout=25, impersonate="chrome")
            if r.status_code == 200: return r.json()
            print(f"  HTTP {r.status_code} en {path}")
        except Exception as e:
            print(f"  Error de red en {path}: {e}")
        time.sleep(2 * (i + 1))
    return {}

def foto(pid): return f"https://api.sofascore.app/api/v1/player/{pid}/image"
def silueta(n): return f"https://ui-avatars.com/api/?background=0a1f44&color=ffd100&name={n.replace(' ','+')}"

def tasar(stats):
    """Precio inicial según temporada anterior (en millones)."""
    if not stats: return 3.5                      # sin historial
    rating, mins = stats.get("rating") or 0, stats.get("minutesPlayed") or 0
    if rating >= 7.0 and mins >= 1000:            # estrella: 12.0 - 20.0
        return round(min(20, 12 + (rating - 7.0) * 8 + mins / 3000), 1)
    if mins >= 900 and rating >= 6.4:             # titular regular: 6.0 - 11.5
        return round(min(11.5, 6 + (rating - 6.4) * 6 + mins / 3000), 1)
    if mins >= 300:                               # rotación
        return round(min(5.0, 3.5 + mins / 1500), 1)
    return 2.5                                    # juvenil/desconocido

def sync():
    seasons = get(f"/unique-tournament/{TORNEO}/seasons").get("seasons", [])
    if len(seasons) < 2:
        print("ERROR: Sofascore no respondió (bloqueo de IP). Ejecuta el script desde tu PC.")
        sys.exit(1)
    actual, previa = seasons[0]["id"], seasons[1]["id"]
    equipos = get(f"/unique-tournament/{TORNEO}/season/{actual}/standings/total")
    equipos = [r["team"] for r in equipos.get("standings", [{}])[0].get("rows", [])]
    print(f"{len(equipos)} equipos encontrados")
    if not equipos: print("ERROR: sin equipos."); sys.exit(1)
    vistos = set()
    existentes = {j["sofascore_id"]: j for j in sb.table("jugadores").select("*").execute().data if j["sofascore_id"]}
    for t in equipos:
        for p in get(f"/team/{t['id']}/players").get("players", []):
            p = p["player"]; vistos.add(p["id"])
            ex = existentes.get(p["id"])
            if ex:  # NO se toca el precio; solo club/foto/activo (fichajes)
                sb.table("jugadores").update({"equipo": t["name"], "activo": True, "foto_url": foto(p["id"])}).eq("id", ex["id"]).execute()
                continue
            st = get(f"/player/{p['id']}/unique-tournament/{TORNEO}/season/{previa}/statistics/overall").get("statistics")
            sb.table("jugadores").insert({
                "sofascore_id": p["id"], "nombre": p["name"], "equipo": t["name"],
                "posicion": POS.get(p.get("position"), "MED"), "foto_url": foto(p["id"]),
                "precio": tasar(st)}).execute()
            time.sleep(0.3)
        print(f"  {t['name']} ok")
    # salidas: ya no aparecen en Primera A
    for sid, j in existentes.items():
        if sid not in vistos and j["activo"]:
            sb.table("jugadores").update({"activo": False}).eq("id", j["id"]).execute()

def seed_data():
    """Respaldo para pruebas. Equipos/precios aproximados: verifica con sync()."""
    d = [("Alfredo Morelos","Atlético Nacional","DEL",15.5),("David Ospina","Atlético Nacional","POR",11.0),
     ("Dorlan Pabón","Atlético Nacional","DEL",9.5),("Radamel Falcao","Millonarios","DEL",14.0),
     ("Daniel Cataño","Millonarios","MED",10.5),("Leonardo Castro","Millonarios","DEL",8.0),
     ("Juan Fernando Quintero","América de Cali","MED",13.5),("Carlos Bacca","Junior","DEL",12.5),
     ("Teófilo Gutiérrez","Junior","DEL",10.0),("Santiago Mele","Junior","POR",9.0),
     ("Hugo Rodallega","Independiente Santa Fe","DEL",9.0),("Baldomero Perlaza","Independiente Medellín","DEL",8.5),
     ("Anderson Plata","Deportes Tolima","MED",7.5),("Luis Marín","Deportes Tolima","DEF",6.5),
     ("Andrés Mosquera","Independiente Medellín","DEF",6.0),("Cristian Arango","Millonarios","DEL",11.0),
     ("Jáder Valencia","Atlético Nacional","DEF",6.5),("Kevin Mantilla","Atlético Nacional","DEF",6.0),
     ("Jorge Soto","Millonarios","MED",6.5),("Jefferson Duque","Atlético Nacional","DEL",8.0),
     ("Jean Pestaña","Junior","MED",5.5),("Jorge Arias","Independiente Santa Fe","DEF",5.5),
     ("Yimmi Chará","Junior","MED",8.5),("Nicolás Hernández","Millonarios","DEF",7.0),
     ("Brayan León","Real Cartagena","DEL",3.5)]
    sb.table("jugadores").insert([{"nombre":n,"equipo":e,"posicion":p,"precio":pr,"foto_url":silueta(n)} for n,e,p,pr in d]).execute()
    print(len(d), "jugadores de prueba insertados")

if __name__ == "__main__":
    seed_data() if "--seed" in sys.argv else sync()
