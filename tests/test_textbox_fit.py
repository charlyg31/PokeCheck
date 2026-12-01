"""Grand écran (1080p, ~7 pixels vidéo par pixel Game Boy) : la boîte de texte est recalée sur les traits de sa
bordure, même partant d'une zone trop étroite d'une tuile (cas réels : runs mr5x75gy et ydo5qpvz, cadrées une
tuile trop à droite puis illisibles)."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.framing import fit_textbox, textbox_template

box, mask = textbox_template()
rng = np.random.default_rng(5)


def frame(x0, y0, sx, sy, pal=(232, 168, 96, 24), W=1920, H=1080):
    gb = np.full((144, 160), 255, np.uint8)
    gb[96:144] = box
    # un peu de texte et un décor au-dessus de la boîte
    for k in range(14):
        gb[104 + 16 * (k % 2):111 + 16 * (k % 2), 8 + 8 * k + 1:8 + 8 * k + 6] = 0
    gb[10:90, 20:140] = (rng.random((80, 120)) > 0.6) * 170 + 60
    img = np.choose(np.digitize(255 - gb, [64, 128, 192]), np.array(pal, np.uint8))     # 4 teintes de la palette
    big = cv2.resize(img.astype(np.uint8), (int(round(160 * sx)), int(round(144 * sy))), interpolation=cv2.INTER_NEAREST)
    f = np.full((H, W), 40, np.uint8)
    f[:, :200] = 200                                           # overlay clair à gauche
    f[y0:y0 + big.shape[0], x0:x0 + big.shape[1]] = big[:H - y0, :W - x0]
    f = cv2.GaussianBlur(f, (0, 0), 0.8)
    return cv2.imdecode(cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 70])[1], 0)


worst = 0.0
for (x0, y0, sx, sy) in ((240, 5, 7.42, 7.42), (518, 8, 7.31, 7.36), (60, 30, 6.4, 6.9), (700, 100, 5.0, 5.0)):
    true = (x0, y0, 160 * sx, 144 * sy)
    g = frame(x0, y0, sx, sy)
    for k in (1280 / 1920,):                                     # la détection travaille en 1280 de large
        gk = cv2.resize(g, (int(1920 * k), int(1080 * k)), interpolation=cv2.INTER_AREA) if k < 1 else g
        for approx in ((x0 + 8 * sx, y0, 152 * sx, 144 * sy), (x0, y0 + 4 * sy, 150 * sx, 140 * sy)):
            r, sc = fit_textbox(gk, tuple(v * k for v in approx), box, mask)
            r = tuple(v / k for v in r)
            err = max(abs(r[0] - true[0]) / sx, abs(r[1] - true[1]) / sy,
                      abs(r[0] + r[2] - true[0] - true[2]) / sx, abs(r[1] + r[3] - true[1] - true[3]) / sy)
            worst = max(worst, err)
            assert err <= 1.0, (true, approx, r, round(err, 2), k)
print(f"boîte de texte recalée sur sa bordure : écart max {worst:.2f} pixel Game Boy")
