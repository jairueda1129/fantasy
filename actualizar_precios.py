#!/usr/bin/env python3
"""Ajusta los precios de los jugadores según su rendimiento semanal (mercado dinámico).
  python actualizar_precios.py --simular   # muestra los cambios sin guardar
  python actualizar_precios.py             # aplica (una sola vez por día)
Requiere SUPABASE_URL y SUPABASE_SERVICE_KEY (o un archivo .env junto al script) y haber ejecutado precios_dinamicos.sql."""
import argparse, os, sys
from supabase import create_client

for ruta in (".env", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    if os.path.exists(ruta):
        for l in open(ruta, encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

ap = argparse.ArgumentParser(); ap.add_argument("--simular", action="store_true"); a = ap.parse_args()
if not os.environ.get("SUPABASE_URL") or not os.environ.get("SUPABASE_SERVICE_KEY"):
    sys.exit("Faltan SUPABASE_URL y/o SUPABASE_SERVICE_KEY.")
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
try:
    filas = sb.rpc("actualizar_precios", {"p_aplicar": not a.simular}).execute().data or []
except Exception as e:
    msg = getattr(e, "message", None) or str(e)
    if "ya se actualizaron" in msg: sys.exit("Los precios ya se actualizaron hoy. Nada que hacer.")
    sys.exit(f"Error: {msg}")

sube = sorted([f for f in filas if f["delta"] > 0], key=lambda f: -f["delta"])
baja = sorted([f for f in filas if f["delta"] < 0], key=lambda f: f["delta"])
print(("SIMULACIÓN (nada guardado)\n" if a.simular else "") + f"Subieron: {len(sube)} · bajaron: {len(baja)} · sin cambio: {len(filas) - len(sube) - len(baja)}")
for t, L in (("Mayores subidas", sube), ("Mayores bajadas", baja)):
    print(f"\n{t}:")
    for f in L[:10]:
        print(f"  {f['nombre_jugador']}: {f['p_ant']} -> {f['p_nuevo']} ({f['delta']:+.1f}M) · prom. semana {float(f['prom_sem'] or 0):.1f}")
