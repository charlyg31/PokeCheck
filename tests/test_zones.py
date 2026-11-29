"""Zone de jeu donnée à la main (zones.json) : approximative, recalée, et la run est refaite quand elle change."""
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core import gbscreen
from pokecheck.core.models import Regions
from pokecheck.core.pipeline import analyze_full

HERE = os.path.dirname(os.path.abspath(__file__))
video = os.path.join(HERE, "gb_run.mp4")
true = (100, 60, 480, 432)
approx = (112, 50, 470, 450)            # « à peu près », lu sur les graduations
out = analyze_full(video, ("red", "blue"), regions=Regions(game=approx), audio=False, reuse=False)
g = out["regions"]["game"]
err = max(abs(g[0] - true[0]), abs(g[1] - true[1]), abs(g[0] + g[2] - true[0] - true[2]),
          abs(g[1] + g[3] - true[1] - true[3])) / 3
print("zone donnée", approx, "→ recalée", g, f"(écart {err:.2f} px GB)", "lecture", out["screen_status"])
assert err <= 0.5 and out["screen_status"]["ok"]
assert out.get("framing_preview"), "image de contrôle du cadrage manquante"

# batch : la run qui a une zone dans zones.json est refaite si sa zone a changé
from pokecheck import batch
d = "/tmp/pc_zones"
shutil.rmtree(d, ignore_errors=True)
os.makedirs(os.path.join(d, "resultats"))
runs = [{"id": "aaa", "board": "b", "rank": 1, "players": [], "time": 60, "video": "x", "version": "redblue",
         "game": "Pokémon Red/Blue", "category": "Any%", "subcategory": "", "date": "", "weblink": ""}]
json.dump({"run": runs[0], "status": "ok"}, open(os.path.join(d, "resultats", "aaa.json"), "w"))
json.dump({"aaa": list(approx)}, open(os.path.join(d, "zones.json"), "w"))
seen = []
batch.discover_runs = lambda *a, **k: [dict(r) for r in runs]
batch.analyze_one = lambda r, *a, **k: (seen.append(dict(r)), {"run": r, "status": "ok"})[1]
batch.SrcClient = lambda *a, **k: None
batch.main(["--nouvelles", "--dossier", d])
assert seen and seen[0].get("zone") == list(approx), seen
seen.clear()
batch.main(["--nouvelles", "--dossier", d])          # zone inchangée : rien à refaire
assert not seen, seen
print("ok")
