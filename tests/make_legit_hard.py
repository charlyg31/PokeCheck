"""Run LÉGITIME « difficile », proche de la vidéo de SlNNED : rien ne doit être signalé.

- 1920x1080, 60 i/s mais source à 30 i/s (une image sur deux dupliquée)
- jeu à droite (720, 0, 1200, 1080) avec changements de scène brusques et écrans fixes
- timer LiveSplit qui défile (370, 470, 250, 90)
- overlay sombre et peu contrasté (0, 740, 95, 180)
- double ré-encodage (comme YouTube)
"""
import subprocess
import sys

import cv2
import numpy as np

W, H, FPS, DUR = 1920, 1080, 60, int(sys.argv[2]) if len(sys.argv) > 2 else 180
out = sys.argv[1] if len(sys.argv) > 1 else "tests/legit_hard.mp4"
rng = np.random.default_rng(7)

bg = np.full((H, W, 3), 18, np.uint8)
# overlay sombre : léger dégradé + texture faible
ov = np.zeros((180, 95, 3), np.uint8)
for y in range(180):
    ov[y] = 22 + y // 30
ov += (rng.integers(0, 4, ov.shape)).astype(np.uint8)
cv2.putText(ov, "SR", (10, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (40, 40, 46), 2)
bg[740:920, 0:95] = ov
cv2.rectangle(bg, (360, 300), (700, 700), (30, 30, 34), -1)          # fond des splits

scenes = []
t = 0.0
while t < DUR:
    d = float(rng.uniform(1.5, 5))
    kind = rng.choice(["walk", "menu", "battle", "black", "text"])
    scenes.append((t, t + d, kind, int(rng.integers(0, 1e6))))
    t += d


def game_frame(t):
    for a, b, kind, seed in scenes:
        if a <= t < b:
            break
    r = np.random.default_rng(seed)
    g = np.full((144, 160), 230, np.uint8)
    if kind == "black":
        g[:] = 8
    elif kind == "walk":
        tiles = (r.integers(0, 4, (18 * 2, 20 * 2)) * 70).astype(np.uint8)
        tiles = cv2.resize(tiles, (320, 288), interpolation=cv2.INTER_NEAREST)
        off = int((t - a) * 30) % 160
        g = tiles[off // 2 % 144: off // 2 % 144 + 144, off % 160: off % 160 + 160]
        if g.shape != (144, 160):
            g = cv2.resize(tiles, (160, 144), interpolation=cv2.INTER_NEAREST)
        cv2.rectangle(g, (72, 64), (88, 80), 20, -1)
    elif kind == "battle":
        g[20:60, 90:150] = 90
        g[60:100, 10:60] = 60
        hp = int(48 * max(0.1, 1 - (t - a) / 6))
        g[18:20, 30:30 + hp] = 40
        g[96:144] = 250
        cv2.rectangle(g, (2, 98), (157, 141), 20, 1)
    elif kind == "menu":
        cv2.rectangle(g, (80, 0), (159, 100), 20, 1)
        for k in range(5):
            g[10 + k * 16:16 + k * 16, 96:150] = 60
    else:
        g[96:144] = 250
        cv2.rectangle(g, (2, 98), (157, 141), 20, 1)
        n = min(30, int((t - a) * 20))
        for k in range(n):
            g[110 + (k // 15) * 16:116 + (k // 15) * 16, 10 + (k % 15) * 9:16 + (k % 15) * 9] = 40
    return g


cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
       "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "/tmp/_lh1.mp4"]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for i in range(DUR * FPS):
    t_src = (i // 2) * 2 / FPS                       # source 30 i/s dupliquée
    f = bg.copy()
    gb = cv2.resize(game_frame(t_src), (1200, 1080), interpolation=cv2.INTER_NEAREST)
    f[0:1080, 720:1920] = cv2.cvtColor(gb, cv2.COLOR_GRAY2BGR)
    cv2.rectangle(f, (370, 470), (620, 560), (0, 0, 0), -1)
    m, s = divmod(t_src + 12.0, 60)
    cv2.putText(f, f"{int(m)}:{s:05.2f}", (380, 540), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (60, 220, 60), 3)
    for k in range(8):                                # splits
        cv2.putText(f, f"Split {k}", (370, 330 + k * 16), cv2.FONT_HERSHEY_PLAIN, 1, (200, 200, 200), 1)
    p.stdin.write(f.tobytes())
p.stdin.close()
p.wait()
# 2e encodage façon plateforme vidéo
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "/tmp/_lh1.mp4", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "28", "-pix_fmt", "yuv420p", out], check=True)
print("ok", out)
