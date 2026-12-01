"""Expérience de la 1re génération (pret/pokered) : pokecheck/data/gen1_exp.json
- base_exp et courbe de croissance de chaque espèce (data/pokemon/base_stats/*.asm)
- courbes (data/growth_rates.asm) : a/b*n^3 + c*n^2 + d*n - e

    python tools/extract_exp.py chemin/pokered
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from pokecheck.core import gen1 as g

POKERED = sys.argv[1] if len(sys.argv) > 1 else "pokered"
GROWTH = ["GROWTH_MEDIUM_FAST", "GROWTH_SLIGHTLY_FAST", "GROWTH_SLIGHTLY_SLOW", "GROWTH_MEDIUM_SLOW",
          "GROWTH_FAST", "GROWTH_SLOW"]
rates = []
for line in open(os.path.join(POKERED, "data", "growth_rates.asm"), encoding="utf-8"):
    m = re.match(r"\s*growth_rate\s+(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)", line)
    if m:
        rates.append([int(x) for x in m.groups()])
assert len(rates) == 6, rates
dex = {v["dex"]: k for k, v in g.data()["species"].items()}
species = {}
bs_dir = os.path.join(POKERED, "data", "pokemon", "base_stats")
for fn in sorted(os.listdir(bs_dir)):
    txt = open(os.path.join(bs_dir, fn), encoding="utf-8").read()
    m = re.search(r"db DEX_(\w+)", txt)
    be = re.search(r"db (\d+) ; base exp", txt)
    gr = re.search(r"db (GROWTH_\w+) ; growth rate", txt)
    key = m.group(1) if m else None
    if key not in g.data()["species"]:
        key = {k.replace("_", ""): k for k in g.data()["species"]}.get((key or "").replace("_", ""))
    if key and be and gr:
        species[key] = [int(be.group(1)), GROWTH.index(gr.group(1))]
assert len(species) == 151, len(species)
json.dump({"growth": rates, "species": dict(sorted(species.items()))},
          open(os.path.join(ROOT, "pokecheck", "data", "gen1_exp.json"), "w"), indent=0)
print(len(species), "espèces")
