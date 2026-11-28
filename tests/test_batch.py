"""Test de bout en bout du mode « toutes les runs » + site (speedrun.com et YouTube simulés)."""
import os, sys, shutil, json
sys.path.insert(0, ".")
from pokecheck import batch
from pokecheck.core import download, history

FAKE = [
    {"id": "run_a", "game": "Pokémon Red/Blue", "game_id": "g", "category": "Any% Glitchless", "subcategory": "",
     "board": "Pokémon Red/Blue — Any% Glitchless", "players": ["Alice"], "time": 6220.0, "date": "2025-06-13",
     "weblink": "https://www.speedrun.com/x", "video": "https://youtu.be/AAAA", "version": "redblue", "rank": 1},
    {"id": "run_b", "game": "Pokémon Red/Blue", "game_id": "g", "category": "Any% Glitchless", "subcategory": "",
     "board": "Pokémon Red/Blue — Any% Glitchless", "players": ["Bob"], "time": 6243.0, "date": "2024-01-02",
     "weblink": "https://www.speedrun.com/y", "video": "https://www.twitch.tv/videos/123", "version": "redblue", "rank": 2},
]
VIDEOS = {"https://youtu.be/AAAA": "tests/intro_b.mp4", "https://www.twitch.tv/videos/123": "tests/gb_run.mp4"}
batch.discover_runs = lambda client, scope, g, c: [dict(r) for r in FAKE]
def fake_dl(url, folder, progress=None, max_height=720):
    dst = os.path.join(folder, "v.mp4"); shutil.copy(VIDEOS[url], dst); return dst
download.download_video = fake_dl
class H:
    findings = []
batch.analyze_runner = lambda name, gen1: H()
out = "/tmp/pc_batch"
shutil.rmtree(out, ignore_errors=True)
batch.main(["--nouvelles", "--dossier", out])
t1 = {f: os.path.getmtime(os.path.join(out, "resultats", f)) for f in os.listdir(os.path.join(out, "resultats"))}
batch.main(["--nouvelles", "--dossier", out])            # ne doit rien refaire
t2 = {f: os.path.getmtime(os.path.join(out, "resultats", f)) for f in os.listdir(os.path.join(out, "resultats"))}
print("--nouvelles relancé : rien refait =", t1 == t2)
batch.main(["--tout", "--dossier", out, "--limite", "1", "--site"])
t3 = {f: os.path.getmtime(os.path.join(out, "resultats", f)) for f in os.listdir(os.path.join(out, "resultats"))}
print("--tout : run recalculée =", t3["run_a.json"] != t2["run_a.json"])
for f in sorted(os.listdir(os.path.join(out, "resultats"))):
    d = json.load(open(os.path.join(out, "resultats", f)))
    a = d.get("analysis", {})
    print(f, d["status"], "cadrage", a.get("regions", {}).get("game"), "points",
          sum(1 for x in a.get("findings", []) if x["severity"] >= 1))
print(sorted(os.listdir(os.path.join(out, "site"))), os.listdir(os.path.join(out, "site", "runs")))
