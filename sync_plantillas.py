#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_plantillas.py  ·  Carga equipos y plantillas de la Liga BetPlay desde ESPN
hacia Supabase.

Qué hace
  1. Lee los equipos de la liga (cambian solos cuando ESPN actualiza la temporada).
  2. Lee la plantilla de cada equipo (nombre, posición, foto si existe).
  3. Jugadores NUEVOS: los inserta con un precio inicial calculado según su
     rendimiento en la temporada que ESPN muestre (ver tasar()).
  4. Jugadores que YA existen: solo actualiza su equipo (fichajes) y los marca
     activos. NUNCA toca su precio, su posición ni su nombre.
  5. Jugadores que dejaron de aparecer en la liga: activo = false.
  6. Fotos: usa el headshot de ESPN; si no trae, prueba el CDN de ESPN y solo
     la guarda si la imagen existe. Solo llena a quien NO tiene una foto real
     (no pisa las que pusiste a mano).

Uso
  python sync_plantillas.py --dry-run              # solo mira ESPN y escribe plantillas_preview.csv
  python sync_plantillas.py --dry-run --equipo 5484   # prueba con un solo equipo (Millonarios)
  python sync_plantillas.py                        # carga real en Supabase

Variables de entorno (solo para la carga real)
  SUPABASE_URL          https://TU_PROYECTO.supabase.co   (sin /rest/v1)
  SUPABASE_SERVICE_KEY  la clave secreta (secret / service_role). NUNCA la subas a GitHub.
"""
import argparse
import csv
import os
import sys
import time

import requests

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/col.1"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

# Foto alterna cuando la plantilla de ESPN no trae headshot (se verifica que exista)
FOTO_CDN = "https://a.espncdn.com/i/headshots/soccer/players/full/{id}.png"

# Posición de ESPN -> posición del juego
POSICIONES = {"G": "POR", "D": "DEF", "M": "MED", "F": "DEL"}

# Una plantilla con menos jugadores que esto se considera una respuesta rota
MIN_JUGADORES_EQUIPO = 15

# Puntos por gol según posición (los mismos de las reglas del juego)
PTS_GOL = {"POR": 6, "DEF": 6, "MED": 5, "DEL": 4}


class ErrorFuente(Exception):
    """ESPN no respondió bien."""


class ErrorSupabase(Exception):
    """Supabase rechazó una petición."""


# ---------------------------------------------------------------------------
# ESPN
# ---------------------------------------------------------------------------
def espn_get(path, reintentos=3):
    """Pide un JSON a ESPN. Reintenta si hay bloqueo temporal; si no, lanza error."""
    ultimo = "sin respuesta"
    for i in range(reintentos):
        try:
            r = requests.get(ESPN_BASE + path, headers=UA, timeout=30)
        except requests.RequestException as e:
            ultimo = f"error de red: {e}"
        else:
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    ultimo = "respuesta que no es JSON"
            else:
                ultimo = f"HTTP {r.status_code}"
                if r.status_code not in (403, 429, 500, 502, 503, 504):
                    break
        if i < reintentos - 1:
            espera = 10 * (i + 1)
            print(f"   ... {ultimo} en {path}; espero {espera}s y reintento")
            time.sleep(espera)
    raise ErrorFuente(f"{ultimo} en {path}")


def parsear_equipos(data):
    try:
        crudos = data["sports"][0]["leagues"][0]["teams"]
    except (KeyError, IndexError, TypeError):
        raise ErrorFuente("La lista de equipos no tiene el formato esperado")
    equipos = []
    for t in crudos:
        t = t.get("team", t)
        logos = t.get("logos") or []
        equipos.append({
            "id": int(t["id"]),
            "nombre": t.get("displayName") or t.get("name"),
            "abreviatura": t.get("abbreviation"),
            "escudo_url": logos[0].get("href") if logos else None,
        })
    return equipos


def parsear_jugador(a):
    """Convierte un jugador de ESPN al formato del juego. None si no sirve."""
    pos = POSICIONES.get((a.get("position") or {}).get("abbreviation"))
    nombre = a.get("displayName") or a.get("fullName")
    if not pos or not nombre or a.get("id") is None:
        return None
    stats = {}
    splits = (a.get("statistics") or {}).get("splits") or {}
    for cat in splits.get("categories") or []:
        for s in cat.get("stats") or []:
            stats[s.get("name")] = s.get("value") or 0
    return {
        "espn_id": int(a["id"]),
        "nombre": nombre.strip(),
        "posicion": pos,
        "foto_url": (a.get("headshot") or {}).get("href"),
        "stats": stats,
    }


def parsear_plantilla(data):
    """Devuelve (temporada, lista de jugadores) a partir de la respuesta de /roster."""
    crudos = data.get("athletes")
    if not isinstance(crudos, list) or not crudos:
        raise ErrorFuente("La plantilla no trae jugadores")
    if isinstance(crudos[0], dict) and "items" in crudos[0]:   # formato agrupado
        crudos = [x for g in crudos for x in g.get("items", [])]
    jugadores, vistos = [], set()
    for a in crudos:
        j = parsear_jugador(a)
        if j and j["espn_id"] not in vistos:
            vistos.add(j["espn_id"])
            jugadores.append(j)
    temporada = (data.get("season") or {}).get("displayName", "?")
    return temporada, jugadores


def sin_foto(url):
    """True si el jugador no tiene una foto real (vacía o avatar genérico del admin)."""
    return not url or "ui-avatars.com" in url


def foto_existe(url):
    try:
        r = requests.get(url, headers=UA, timeout=15, stream=True)
        ok = r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image")
        r.close()
        return ok
    except requests.RequestException:
        return False


def completar_fotos(jugadores, pausa=0.3):
    """A quien ESPN no le trae headshot en la plantilla, le prueba el CDN de ESPN."""
    n = 0
    for j in jugadores:
        if j.get("foto_url"):
            continue
        url = FOTO_CDN.format(id=j["espn_id"])
        time.sleep(pausa)
        if foto_existe(url):
            j["foto_url"] = url
            n += 1
    return n


# ---------------------------------------------------------------------------
# Precio inicial (tasación)
# ---------------------------------------------------------------------------
def puntos_estimados(j):
    """Puntos que habría sumado el jugador en la temporada con las reglas del juego."""
    s, pos = j["stats"], j["posicion"]
    apps, subs = int(s.get("appearances", 0)), int(s.get("subIns", 0))
    titular = max(apps - subs, 0)
    pts = 2 * titular + subs                                  # minutos
    pts += PTS_GOL[pos] * s.get("totalGoals", 0) + 3 * s.get("goalAssists", 0)
    if pos == "POR":
        pts += s.get("saves", 0)                              # 1 punto por parada
    pts -= s.get("yellowCards", 0) + 3 * s.get("redCards", 0)
    return pts


def _precio_por_percentil(p):
    """p entre 0 (peor) y 1 (mejor) dentro de su posición."""
    if p >= 0.90:                       # destacados: 12.0 a 20.0
        return 12.0 + (p - 0.90) / 0.10 * 8.0
    if p >= 0.40:                       # titulares regulares: 6.0 a 11.5
        return 6.0 + (p - 0.40) / 0.50 * 5.5
    return 3.5 + p / 0.40 * 2.4         # poco rendimiento: 3.5 a 5.9


def tasar(jugadores):
    """Pone j['precio'] a cada jugador.

    - Menos de 5 partidos o sin estadísticas (juveniles, recién llegados):
      entre 2.5 y 4.5.
    - El resto se ordena dentro de su posición por puntos estimados y se
      reparte: 10 % mejor -> 12.0-20.0, siguiente 50 % -> 6.0-11.5, resto -> 3.5-5.9.
    """
    elegibles = {}
    for j in jugadores:
        apps = int(j["stats"].get("appearances", 0))
        if apps < 5:
            j["precio"] = round(2.5 + 0.5 * min(apps, 4), 1)
        else:
            j["_pts"] = puntos_estimados(j)
            elegibles.setdefault(j["posicion"], []).append(j)
    for grupo in elegibles.values():
        n = len(grupo)
        puntos = [g["_pts"] for g in grupo]
        for g in grupo:
            menos = sum(1 for x in puntos if x < g["_pts"])
            iguales = sum(1 for x in puntos if x == g["_pts"])
            p = 0.5 if n == 1 else (menos + (iguales - 1) / 2) / (n - 1)
            g["precio"] = round(min(max(_precio_por_percentil(p), 1.0), 20.0), 1)
    return jugadores


# ---------------------------------------------------------------------------
# Supabase (API REST directa, solo con requests)
# ---------------------------------------------------------------------------
class Supa:
    def __init__(self, url, clave):
        self.base = url.rstrip("/") + "/rest/v1"
        self.h = {"apikey": clave, "Content-Type": "application/json"}
        if not clave.startswith("sb_"):          # clave antigua (JWT)
            self.h["Authorization"] = "Bearer " + clave

    def _pedir(self, metodo, ruta, **kw):
        extra = kw.pop("prefer", None)
        h = dict(self.h)
        if extra:
            h["Prefer"] = extra
        r = requests.request(metodo, self.base + ruta, headers=h, timeout=60, **kw)
        if r.status_code >= 300:
            pista = ""
            if r.status_code in (401, 403):
                pista = (" -> revisa que uses la clave SECRETA (secret / service_role), "
                         "que no tenga espacios y que hayas ejecutado 01_schema.sql completo")
            raise ErrorSupabase(f"{metodo} {ruta} -> HTTP {r.status_code}: {r.text[:300]}{pista}")
        return r

    def leer_todo(self, tabla, columnas, orden):
        filas, desde = [], 0
        while True:
            r = self._pedir("GET", f"/{tabla}", params={
                "select": columnas, "order": orden, "limit": 1000, "offset": desde})
            lote = r.json()
            filas += lote
            if len(lote) < 1000:
                return filas
            desde += 1000

    def upsert(self, tabla, filas, conflicto):
        for i in range(0, len(filas), 200):
            self._pedir("POST", f"/{tabla}", params={"on_conflict": conflicto},
                        json=filas[i:i + 200],
                        prefer="resolution=merge-duplicates,return=minimal")

    def insertar(self, tabla, filas):
        for i in range(0, len(filas), 200):
            self._pedir("POST", f"/{tabla}", json=filas[i:i + 200], prefer="return=minimal")

    def actualizar(self, tabla, filtro, datos):
        self._pedir("PATCH", f"/{tabla}?{filtro}", json=datos, prefer="return=minimal")


def _en(ids):
    return "in.(" + ",".join(str(i) for i in ids) + ")"


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Carga plantillas de la Liga BetPlay desde ESPN")
    ap.add_argument("--dry-run", action="store_true",
                    help="no escribe en Supabase; crea plantillas_preview.csv")
    ap.add_argument("--equipo", type=int, help="procesa solo este id de equipo de ESPN")
    ap.add_argument("--pausa", type=float, default=1.5, help="segundos entre peticiones a ESPN")
    args = ap.parse_args(argv)

    supa = None
    if not args.dry_run:
        url = os.environ.get("SUPABASE_URL", "").strip()
        clave = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
        if not url or not clave:
            sys.exit("Faltan SUPABASE_URL y/o SUPABASE_SERVICE_KEY. "
                     "Defínelas o usa --dry-run para probar sin Supabase.")
        if "/rest/v1" in url or not url.startswith("http"):
            sys.exit("SUPABASE_URL debe ser solo https://TU_PROYECTO.supabase.co (sin /rest/v1)")
        supa = Supa(url, clave)

    print("Leyendo equipos de ESPN ...")
    try:
        equipos = parsear_equipos(espn_get("/teams"))
    except ErrorFuente as e:
        sys.exit(f"ERROR: no pude leer la lista de equipos ({e}). No se escribió nada.")
    if args.equipo:
        equipos = [e for e in equipos if e["id"] == args.equipo]
        if not equipos:
            sys.exit(f"El equipo {args.equipo} no está en la liga.")
    print(f"{len(equipos)} equipos encontrados.")

    # --- plantillas ---
    por_equipo, fallos, temporada = {}, [], "?"
    for n, eq in enumerate(equipos, 1):
        time.sleep(args.pausa)
        try:
            temporada, plantilla = parsear_plantilla(espn_get(f"/teams/{eq['id']}/roster"))
            if len(plantilla) < MIN_JUGADORES_EQUIPO:
                raise ErrorFuente(f"solo {len(plantilla)} jugadores (se esperaban {MIN_JUGADORES_EQUIPO}+)")
        except ErrorFuente as e:
            fallos.append(eq["nombre"])
            print(f"[{n:>2}/{len(equipos)}] {eq['nombre']}: FALLÓ ({e})")
            continue
        por_equipo[eq["id"]] = plantilla
        print(f"[{n:>2}/{len(equipos)}] {eq['nombre']}: {len(plantilla)} jugadores")
    print(f"\nTemporada que muestra ESPN: {temporada}  (los precios iniciales se basan en ella)")

    # ESPN puede repetir un jugador en dos equipos: gana el último leído
    todos = {}
    for eid, plantilla in por_equipo.items():
        for j in plantilla:
            j["equipo_id"] = eid
            todos[j["espn_id"]] = j

    # --- leer lo que ya hay en Supabase ---
    existentes = {}
    if supa:
        try:
            for f in supa.leer_todo("jugadores", "id,espn_id,equipo_id,activo,foto_url", "id"):
                if f["espn_id"] is not None:
                    existentes[f["espn_id"]] = f
        except ErrorSupabase as e:
            sys.exit(f"ERROR leyendo Supabase: {e}")

    # Se tasa contra TODA la liga (así un fichaje estrella no se compara solo
    # con otros recién llegados); luego solo se usan los precios de los nuevos.
    tasar(list(todos.values()))
    nuevos = [j for k, j in todos.items() if k not in existentes]

    # Fotos: a los que ESPN no trae headshot (y no tienen foto real), se prueba el CDN
    pendientes = [j for k, j in todos.items() if not j.get("foto_url")
                  and (k not in existentes or sin_foto(existentes[k].get("foto_url")))]
    print(f"Buscando foto alterna para {len(pendientes)} jugadores sin headshot en la plantilla ...")
    print(f"   fotos encontradas en el CDN de ESPN: {completar_fotos(pendientes)}")
    print(f"   jugadores sin ninguna foto: {sum(1 for j in todos.values() if not j.get('foto_url'))} de {len(todos)}")

    if args.dry_run:
        with open("plantillas_preview.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["espn_id", "nombre", "equipo_id", "posicion", "precio", "foto"])
            for j in sorted(todos.values(), key=lambda x: (x["equipo_id"], x["posicion"], x["nombre"])):
                w.writerow([j["espn_id"], j["nombre"], j["equipo_id"], j["posicion"],
                            j.get("precio"), j["foto_url"] or ""])
        print(f"\nPrueba (dry-run): {len(todos)} jugadores. Revisa plantillas_preview.csv. No se escribió nada.")
        return 1 if fallos else 0

    # --- escribir ---
    fotos = 0
    try:
        supa.upsert("equipos", equipos, "id")

        if nuevos:
            filas = [{"espn_id": j["espn_id"], "nombre": j["nombre"], "equipo_id": j["equipo_id"],
                      "posicion": j["posicion"], "foto_url": j["foto_url"], "precio": j["precio"],
                      "activo": True} for j in nuevos]
            supa.insertar("jugadores", filas)

        # existentes: solo cambian de equipo / se reactivan (precio y posición intactos)
        cambios = 0
        por_destino = {}
        for k, j in todos.items():
            ex = existentes.get(k)
            if ex and (ex["equipo_id"] != j["equipo_id"] or not ex["activo"]):
                por_destino.setdefault(j["equipo_id"], []).append(k)
        for eid, ids in por_destino.items():
            for i in range(0, len(ids), 100):
                supa.actualizar("jugadores", "espn_id=" + _en(ids[i:i + 100]),
                                {"equipo_id": eid, "activo": True})
            cambios += len(ids)

        # fotos para los que ya existían y no tienen una foto real
        for k, j in todos.items():
            ex = existentes.get(k)
            if ex and j.get("foto_url") and sin_foto(ex.get("foto_url")):
                supa.actualizar("jugadores", f"espn_id=eq.{k}", {"foto_url": j["foto_url"]})
                fotos += 1

        # bajas: solo si se leyeron TODOS los equipos sin fallos
        bajas = []
        if not fallos and not args.equipo:
            bajas = [k for k, ex in existentes.items() if ex["activo"] and k not in todos]
            for i in range(0, len(bajas), 100):
                supa.actualizar("jugadores", "espn_id=" + _en(bajas[i:i + 100]), {"activo": False})
    except ErrorSupabase as e:
        sys.exit(f"ERROR escribiendo en Supabase: {e}")

    print(f"\nResumen: {len(nuevos)} jugadores nuevos | {cambios} con cambio de equipo o reactivados "
          f"| {len(bajas)} dados de baja | {len(todos) - len(nuevos)} ya existían | {fotos} fotos añadidas")
    if nuevos:
        precios = sorted(j["precio"] for j in nuevos)
        print(f"Precios nuevos: mínimo {precios[0]}  mediana {precios[len(precios)//2]}  máximo {precios[-1]}")
    if fallos:
        print("\nATENCIÓN: fallaron estos equipos y no se cargaron:", ", ".join(fallos))
        print("No se dio de baja a nadie. Vuelve a ejecutar el script más tarde.")
        return 1
    if args.equipo:
        print("\n(Prueba de un solo equipo: no se dio de baja a nadie.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
