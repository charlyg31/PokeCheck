"""YouTube « not a bot » : runs marquées « bloqué », arrêt après 3 blocages, jamais d'analyse écrasée,
runs bloquées refaites au lancement suivant."""
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck import batch
from pokecheck.core import download

d = "/tmp/pc_blocked"
shutil.rmtree(d, ignore_errors=True)
os.makedirs(os.path.join(d, "resultats"))
runs = [{"id": f"r{k}", "board": "b", "rank": k + 1, "players": [], "time": 60, "video": f"https://youtu.be/x{k}",
         "version": "redblue", "game": "Pokémon Red/Blue", "category": "Any%", "subcategory": "", "date": "",
         "weblink": ""} for k in range(6)]
# r0 déjà analysée avec succès
json.dump({"run": runs[0], "status": "ok", "analysis": {"findings": []}}, open(os.path.join(d, "resultats", "r0.json"), "w"))
calls = []


def blocked(url, *a, **k):
    calls.append(url)
    raise download.YouTubeBlocked("ERROR: [youtube] x: Sign in to confirm you're not a bot.")


download.download_video = blocked
batch.discover_runs = lambda *a, **k: [dict(r) for r in runs]
batch.SrcClient = lambda *a, **k: None
batch.analyze_runner = lambda *a, **k: []
batch.main(["--tout", "--dossier", d])
st = {f: json.load(open(os.path.join(d, "resultats", f)))["status"] for f in sorted(os.listdir(os.path.join(d, "resultats")))}
print("après le 1er lancement :", st, "téléchargements tentés :", len(calls))
assert st["r0.json"] == "ok", "une analyse réussie a été écrasée par un blocage"
assert len(calls) == 3, "il fallait s'arrêter après 3 blocages"
assert list(st.values()).count("bloqué") == 2
# 2e lancement, YouTube débloqué : les runs bloquées sont refaites même en --nouvelles
calls.clear()
download.download_video = lambda url, *a, **k: (calls.append(url), (_ for _ in ()).throw(RuntimeError("fin du test")))[1]
batch.main(["--nouvelles", "--dossier", d])
print("2e lancement, refaites :", sorted(calls))
assert {"https://youtu.be/x1", "https://youtu.be/x2"} <= set(calls)
print("ok")

# anciens résultats (avant 1.3.0) : blocage enregistré comme une erreur → reconnu, affiché et refait
from pokecheck.core.download import is_blocked
from pokecheck.exports import status_of
old = {"status": "erreur", "error": "ERROR: [youtube] HxA01frnEdI: Sign in to confirm you’re not a bot. This helps"}
assert is_blocked(old) and status_of(old) == "Bloqué par YouTube"
assert not is_blocked({"status": "erreur", "error": "Video unavailable"})
print("anciens blocages reconnus ok")

# cookies : chaque téléchargement travaille sur sa copie, le fichier donné n'est jamais réécrit (plusieurs
# instances en parallèle l'abîmaient en le réécrivant toutes en même temps)
import sys as _sys
import tempfile
import types

import importlib

from pokecheck.core import download as dl

dl = importlib.reload(dl)               # la vraie fonction (le test ci-dessus l'a remplacée)
seen = []


class FakeYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        with open(self.opts["cookiefile"], "w") as f:      # comme yt-dlp : réécrit les cookies à la fin
            f.write("# réécrit\n")

    def extract_info(self, url, download=True):
        seen.append(self.opts["cookiefile"])
        open(os.path.join(os.path.dirname(self.opts["outtmpl"]), "v [x].mp4"), "w").close()
        return {"id": "x"}

    def prepare_filename(self, info):
        return os.path.join(os.path.dirname(self.opts["outtmpl"]), "v [x].mp4")


_sys.modules["yt_dlp"] = types.SimpleNamespace(YoutubeDL=FakeYDL)
d = tempfile.mkdtemp()
ck = os.path.join(d, "cookies.txt")
open(ck, "w").write("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tabc\n")
before = open(ck).read()
for k in range(2):
    run = os.path.join(d, f"run{k}")
    os.makedirs(run)
    dl.download_video("https://youtu.be/x", run, cookies=ck)
assert open(ck).read() == before and len(set(seen)) == 2 and ck not in seen, seen
print("cookies jamais réécrits ok")
