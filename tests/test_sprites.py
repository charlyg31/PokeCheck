"""Espèce du Pokémon du joueur reconnue à son sprite de dos : 151 espèces, palettes et qualité de vidéo variées,
deux captures de vraies runs, et aucune espèce inventée hors combat."""
import json
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from pokecheck.core.sprites import X0, Y0, back_sprite_species, family, same_mon_possible

DATA = os.path.join(ROOT, "pokecheck", "data")
atlas = cv2.imread(os.path.join(DATA, "gen1_back.png"), cv2.IMREAD_GRAYSCALE)
keys = json.load(open(os.path.join(DATA, "gen1_back.json"), encoding="utf-8"))
rng = np.random.default_rng(3)

PALETTES = {"DMG": (255, 170, 85, 0), "vert": (196, 160, 100, 40), "GBC clair": (250, 200, 120, 30),
            "SGB": (240, 180, 110, 20)}


def screen(k, pal, scale, blur, q, shift=(0, 0)):
    r, c = divmod(k, 16)
    sp = atlas[r * 32:(r + 1) * 32, c * 32:(c + 1) * 32][:28, :28]
    lv = np.array(sorted({int(v) for v in np.unique(atlas)}, reverse=True))          # 4 gris du sprite
    idx = np.abs(sp[..., None].astype(int) - lv[None, None, :]).argmin(-1)
    gb = np.full((144, 160), pal[0], np.uint8)
    gb[Y0:Y0 + 56, X0:X0 + 56] = np.array(pal, np.uint8)[idx].repeat(2, 0).repeat(2, 1)
    gb[16:24, 32:80] = pal[2]                                                           # un peu de décor
    gb[72:80, 96:144] = pal[3]
    big = cv2.resize(gb, (int(160 * scale), int(144 * scale)), interpolation=cv2.INTER_NEAREST)
    M = np.float32([[1, 0, shift[0] * scale], [0, 1, shift[1] * scale]])
    big = cv2.warpAffine(big, M, big.shape[::-1], borderValue=int(pal[0]))
    if blur:
        big = cv2.GaussianBlur(big, (0, 0), blur * scale)
    big = cv2.imdecode(cv2.imencode(".jpg", big, [cv2.IMWRITE_JPEG_QUALITY, q])[1], 0)
    big = np.clip(big.astype(int) + rng.normal(0, 3, big.shape), 0, 255).astype(np.uint8)
    return cv2.resize(big, (160, 144), interpolation=cv2.INTER_AREA)


total = right = wrong = 0
for pal_name, pal in PALETTES.items():
    for k, key in enumerate(keys):
        cond = [(3, 0.0, 90, (0, 0)), (2.25, 0.35, 60, (0.5, 0)), (4, 0.5, 40, (0, 0.5))][k % 3]
        r = back_sprite_species(screen(k, pal, *cond))
        total += 1
        if r and r[0] == key:
            right += 1
        elif r:
            wrong += 1
            print("  erreur :", key, "lu", r, pal_name, cond)
rate = right / total
print(f"sprites synthétiques : {right}/{total} reconnus ({rate:.1%}), {wrong} erreurs")
assert wrong == 0 and rate >= 0.97, (right, wrong, total)

for name, want in (("combat_squirtle.png", "SQUIRTLE"), ("combat_nidoran_m.png", "NIDORAN_M")):
    r = back_sprite_species(cv2.imread(os.path.join(ROOT, "tests", "data", name), cv2.IMREAD_GRAYSCALE))
    assert r and r[0] == want, (name, r)
print("captures de vraies runs : ok")

# hors combat (carte, menus, bruit) : rien
for k in range(200):
    img = (rng.integers(0, 4, (18, 20)) * 85).astype(np.uint8).repeat(8, 0).repeat(8, 1)
    img = cv2.GaussianBlur(img, (0, 0), 0.6 + (k % 3) * 0.3)
    assert back_sprite_species(img) is None
assert back_sprite_species(np.full((144, 160), 255, np.uint8)) is None
print("hors combat : aucune espèce inventée")

assert family("NIDOKING") == "NIDORAN_M" and family("JOLTEON") == "EEVEE"
assert same_mon_possible("NIDORAN_M", "NIDOKING") and not same_mon_possible("NIDOKING", "NIDORAN_M")
assert not same_mon_possible("SQUIRTLE", "NIDORAN_M")
print("évolutions : ok")
