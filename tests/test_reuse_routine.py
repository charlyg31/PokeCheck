"""Vraie copie recollée → signalée ; routine répétée (chiffres qui changent, boucle) → pas signalée comme copie."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck.core.compare import classify_reuse, fingerprint, find_reuse, reuse_findings

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "reuse_routine.mp4")
FPS, SC = 30, 3


def scene(seed, n, digits=None):
    rng = np.random.default_rng(seed)
    tex = (rng.random((144 * 2, 160 * 2)) > 0.5).astype(np.uint8)
    tex = cv2.resize(tex, (160 * 2 * 8, 144 * 2 * 8), interpolation=cv2.INTER_NEAREST)[:144 * 8, :160 * 8] * 200 + 30
    out = []
    for k in range(n):
        dx, dy = (k * 2) % (tex.shape[1] - 160), (k // 3) % (tex.shape[0] - 144)
        f = tex[dy:dy + 144, dx:dx + 160].copy()
        if digits is not None:
            cv2.rectangle(f, (96, 0), (159, 23), 255, -1)
            cv2.putText(f, str(digits), (100, 18), cv2.FONT_HERSHEY_PLAIN, 1.3, 0, 2)
        out.append(cv2.cvtColor(cv2.resize(f, (160 * SC, 144 * SC), interpolation=cv2.INTER_NEAREST),
                                cv2.COLOR_GRAY2BGR))
    return out


if not os.path.exists(PATH):
    N = 20 * FPS
    B = scene(2, N)
    parts = [scene(1, N), B,
             scene(3, N, 100), scene(3, N, 150), scene(3, N, 200),     # boucle x3 (achat de pièces)
             scene(4, N), B,                                           # vraie copie de B
             scene(5, N, 50), scene(5, N, 90),                         # routine x2, seuls les chiffres changent
             scene(6, N)]
    vw = cv2.VideoWriter(PATH, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (160 * SC, 144 * SC))
    for p in parts:
        for f in p:
            vw.write(f)
    vw.release()

rect = (0, 0, 160 * SC, 144 * SC)
fp = fingerprint(PATH, rect)
segs = find_reuse(fp, fp, same=True, min_seconds=5)
cls = classify_reuse(segs, PATH, rect, PATH, rect, same=True)
for c in cls:
    print(f"{c[0]:6.1f}-{c[1]:6.1f} = {c[2]:6.1f}-{c[3]:6.1f}  {c[5]}")
copies = [c for c in cls if c[5] == "copy"]
assert copies and all(18 <= c[0] <= 42 and 118 <= c[2] <= 142 for c in copies), copies
assert any(c[5] == "routine" and 40 <= c[0] < 100 for c in cls)
assert not any(c[5] == "copy" and 138 <= c[0] for c in cls), "routine x2 prise pour une copie"
F = reuse_findings(cls, "", True)
print([(f.severity, f.kind) for f in F])
assert [f.kind for f in F].count("reuse") == len(copies) and any(f.kind == "reuse_routine" for f in F)
print("ok")
