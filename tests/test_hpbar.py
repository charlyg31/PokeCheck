"""Lecture des barres de PV dans de mauvaises conditions : taille, flou, compression, palette, décalage."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck.core import gbscreen as gs

BF = cv2.imread(os.path.join(gs.DATA, "gen1_font_battle.png"), 0)


def btile(code):
    k = code - 0x62
    r, c = divmod(k, BF.shape[1] // 8)
    t = BF[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8].copy()
    t[(t > 64) & (t < 200)] = 85
    return t


def bar(sc, col, row, px):
    y = row * 8
    sc[y:y + 8, col * 8:(col + 1) * 8] = btile(0x71)
    sc[y:y + 8, (col + 1) * 8:(col + 2) * 8] = btile(0x62)
    for k in range(6):
        sc[y:y + 8, (col + 2 + k) * 8:(col + 3 + k) * 8] = btile(0x63 + max(0, min(8, px - 8 * k)))
    sc[y:y + 8, (col + 8) * 8:(col + 9) * 8] = btile(0x6d)


# palettes : Game Boy (gris), Game Boy Pocket, vert DMG, Super Game Boy (couleurs), 3DS
PALETTES = {
    "gris": [(255, 255, 255), (170, 170, 170), (85, 85, 85), (0, 0, 0)],
    "dmg": [(15, 188, 155), (15, 172, 139), (48, 98, 48), (15, 56, 15)],
    "sgb": [(208, 248, 248), (120, 200, 248), (232, 112, 72), (32, 16, 16)],
    "gbc": [(248, 248, 248), (120, 232, 112), (64, 160, 48), (8, 8, 8)],
}


def colorize(sc, pal):
    out = np.zeros(sc.shape + (3,), np.uint8)
    lv = np.digitize(255 - sc.astype(int), [42, 127, 212])          # 0 blanc … 3 noir
    for k, col in enumerate(pal):
        out[lv == k] = col[::-1]
    return out


rng = np.random.default_rng(7)
errors, misses, total, false_bars = [], 0, 0, 0
for trial in range(400):
    sc = np.full((144, 160), 255, np.uint8)
    sc[24:56, 96:150] = rng.integers(60, 200)                       # sprites
    sc[60:100, 10:60] = rng.integers(60, 200)
    pe, pp = int(rng.integers(0, 49)), int(rng.integers(0, 49))
    bar(sc, 2, 2, pe)
    bar(sc, 10, 9, pp)
    pal = list(PALETTES.values())[trial % 4]
    img = colorize(sc, pal)
    scale = float(rng.uniform(1.3, 5.0))
    W, H = 1280, 720
    w, h = 160 * scale, 144 * scale
    x, y = float(rng.uniform(0, W - w)), float(rng.uniform(0, H - h))
    canvas = np.full((H, W, 3), 30, np.uint8)
    M = np.float32([[scale, 0, x + scale / 2 - 0.5], [0, scale, y + scale / 2 - 0.5]])   # pixel i = [x+i·s, x+(i+1)·s]
    canvas = cv2.warpAffine(img, M, (W, H), dst=canvas, flags=cv2.INTER_LINEAR if trial % 2 else cv2.INTER_NEAREST,
                            borderMode=cv2.BORDER_TRANSPARENT)
    if trial % 3 == 0:
        canvas = cv2.GaussianBlur(canvas, (0, 0), 0.8)
    q = [int(cv2.IMWRITE_JPEG_QUALITY), int(rng.integers(35, 90))]
    canvas = cv2.imdecode(cv2.imencode(".jpg", canvas, q)[1], 1)
    # zone trouvée par le cadrage : à ±0,5 pixel Game Boy près
    jx, jy = rng.uniform(-0.5, 0.5, 2) * scale
    eb, pb = gs.read_hp_bars([canvas], (x + jx, y + jy, w, h))
    for side, got, want in (("adv", eb, pe), ("joueur", pb, pp)):
        if got is not None and abs(got - want) > 1 and os.environ.get("DBG"):
            print(side, "pal", trial % 4, f"échelle {scale:.2f}", "flou" if trial % 3 == 0 else "", "lin" if trial % 2 else "nn", "lu", got, "vrai", want)
        total += 1
        if got is None:
            misses += 1
        else:
            errors.append(abs(got - want))
    # écran sans barre (texte, carte) : aucune barre ne doit être inventée
    sc2 = np.where(rng.random((144, 160)) > 0.5, 255, 0).astype(np.uint8)
    sc2 = cv2.resize(cv2.resize(sc2, (20, 18), interpolation=cv2.INTER_NEAREST), (160, 144),
                     interpolation=cv2.INTER_NEAREST)
    false_bars += sum(b is not None for b in gs.read_hp_bars([cv2.warpAffine(colorize(sc2, pal), M, (W, H))],
                                                               (x, y, w, h)))

errors = np.array(errors)
print(f"{total} barres : lues {len(errors)} ({len(errors) / total:.0%}), exactes {np.mean(errors == 0):.0%}, "
      f"à 1 px {np.mean(errors <= 1):.1%}, pire écart {errors.max()} px ; barres inventées : {false_bars}/800")
assert len(errors) / total > 0.9, "trop de barres non lues"
assert np.mean(errors <= 1) > 0.97 and errors.max() <= 2, "lecture imprécise"
assert false_bars <= 4, "barres inventées"
print("ok")
