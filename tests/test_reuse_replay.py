"""Même séquence du jeu à deux endroits : recollée telle quelle (timer et webcam identiques) → alerte ;
rejouée par le jeu (timer et webcam différents, démarrage après un reset) → simple indice."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.compare import classify_reuse, find_reuse, fingerprint, reuse_findings

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "reuse_replay.mp4")
FPS, W, H = 30, 960, 540
GAME = (300, 54, 480, 432)


def game_frames(seed, n):
    rng = np.random.default_rng(seed)
    tex = (rng.random((144 * 2, 160 * 2)) > 0.5).astype(np.uint8)
    tex = cv2.resize(tex, (160 * 2 * 8, 144 * 2 * 8), interpolation=cv2.INTER_NEAREST)[:144 * 8, :160 * 8] * 200 + 30
    out = []
    for k in range(n):
        dx, dy = (k * 2) % (tex.shape[1] - 160), (k // 3) % (tex.shape[0] - 144)
        out.append(tex[dy:dy + 144, dx:dx + 160].copy())
    return out


def layout(gb, t, cam_seed):
    f = np.full((H, W), 60, np.uint8)
    x, y, w, h = GAME
    f[y:y + h, x:x + w] = cv2.resize(gb, (w, h), interpolation=cv2.INTER_NEAREST)
    cv2.putText(f, f"{int(t // 60)}:{t % 60:05.2f}", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 3)
    cam = np.random.default_rng(cam_seed + int(t * 3)).integers(0, 255, (12, 16)).astype(np.uint8)
    f[300:480, 20:260] = cv2.resize(cam, (240, 180), interpolation=cv2.INTER_LINEAR)     # webcam qui bouge
    return cv2.cvtColor(f, cv2.COLOR_GRAY2BGR)


if not os.path.exists(PATH):
    N = 20 * FPS
    B = game_frames(2, N)
    plan = [game_frames(1, N), B, game_frames(3, N), B]   # B rejoué par le jeu à 60 s
    frames = []
    for part in plan:
        for gb in part:
            frames.append(layout(gb, len(frames) / FPS, 7))
    pasted = frames[:N]                                      # puis les 20 premières s recollées telles quelles
    frames += [layout(gb, (len(frames) + k) / FPS, 7) for k, gb in enumerate(game_frames(4, N))] + pasted
    vw = cv2.VideoWriter(PATH, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for f in frames:
        vw.write(f)
    vw.release()

fa = fingerprint(PATH, GAME)
segs = classify_reuse(find_reuse(fa, fa, same=True), PATH, GAME, PATH, GAME, same=True)
for s in segs:
    print(f"  {s[0]:6.1f}-{s[1]:6.1f} = {s[2]:6.1f}-{s[3]:6.1f}  {s[5]}")
F = reuse_findings(segs, "", True)
print([(f.severity, f.kind, round(f.time_s)) for f in F])
replay = [s for s in segs if s[5] == "replay"]
copy = [s for s in segs if s[5] == "copy"]
assert any(abs(s[0] - 20) < 2 and abs(s[2] - 60) < 2 for s in replay), segs
assert any(abs(s[0]) < 2 and abs(s[2] - 100) < 2 for s in copy), segs
assert any(f.kind == "reuse_replay" and f.severity == 1 for f in F)
assert any(f.kind == "reuse" and f.severity >= 2 for f in F)
print("ok")
