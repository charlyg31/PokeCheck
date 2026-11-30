"""Évolutions de la 1re génération (pret/pokered, data/pokemon/evos_moves.asm) : pokecheck/data/gen1_evos.json,
espèce -> espèces vers lesquelles elle évolue directement."""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from pokecheck.core import gen1 as g

SRC = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "pokered", "data", "pokemon", "evos_moves.asm")
keys = {k.replace("_", ""): k for k in g.data()["species"]}
out, cur = {}, None
for line in open(SRC, encoding="utf-8"):
    m = re.match(r"^(\w+)EvosMoves:", line)
    if m:
        cur = keys.get(m.group(1).upper())
        continue
    m = re.match(r"^\s*db EVOLVE_\w+,(?:\s*\w+,)+\s*(\w+)", line)
    if m and cur:
        to = keys.get(m.group(1).replace("_", ""))
        if to and to not in out.setdefault(cur, []):
            out[cur].append(to)
json.dump(dict(sorted(out.items())), open(os.path.join(ROOT, "pokecheck", "data", "gen1_evos.json"), "w"), indent=0)
print(len(out), "espèces qui évoluent")
