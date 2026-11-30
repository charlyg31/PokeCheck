"""Atlas des sprites de dos (pret/pokered et pret/pokeyellow, gfx/pokemon/back/*b.png, 32 x 32, 4 gris) pour
reconnaître le Pokémon du joueur en combat : pokecheck/data/gen1_back_<version>.png (16 par ligne) et
gen1_back.json (ordre des espèces)."""
import json
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from pokecheck.core import gen1 as g

POKERED = sys.argv[1] if len(sys.argv) > 1 else "pokered"
SRC = {"rb": os.path.join(POKERED, "gfx", "pokemon", "back")}   # identiques dans pokeyellow
OUT = os.path.join(ROOT, "pokecheck", "data")


def file_for(key):
    name = {"MR_MIME": "mr.mime", "NIDORAN_F": "nidoranf", "NIDORAN_M": "nidoranm"}.get(key, key.lower())
    return name.replace("_", "") + "b.png"


keys = sorted(g.data()["species"])
for ver, folder in SRC.items():
    atlas = np.full((((len(keys) + 15) // 16) * 32, 16 * 32), 255, np.uint8)
    for k, key in enumerate(keys):
        p = os.path.join(folder, file_for(key))
        if not os.path.exists(p):
            alt = [f for f in os.listdir(folder) if f.replace(".", "").replace("_", "") == file_for(key).replace(".", "")]
            p = os.path.join(folder, alt[0]) if alt else None
        if not p:
            print("manque", ver, key)
            continue
        im = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        r, c = divmod(k, 16)
        atlas[r * 32:(r + 1) * 32, c * 32:(c + 1) * 32] = im[:32, :32]
    cv2.imwrite(os.path.join(OUT, "gen1_back.png"), atlas)
json.dump(keys, open(os.path.join(OUT, "gen1_back.json"), "w"))
print("ok", len(keys))
