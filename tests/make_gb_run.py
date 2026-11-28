"""Fausse vidéo Gen 1 : textes, level up, résumé, IGT, à l'échelle x3 dans une scène 720p."""
import subprocess, sys
import cv2, numpy as np
sys.path.insert(0, ".")
from pokecheck.core import gen1 as g
from pokecheck.core.gbscreen import _CODES, DATA
font = cv2.imread(DATA + "/gen1_font.png", 0)
rev = {}
for code, ch in _CODES.items():
    if len(ch) == 1 and ch not in rev:
        rev[ch] = code
def tile(ch):
    k = rev[ch] - 0x80; r, c = divmod(k, 16)
    return font[r*8:(r+1)*8, c*8:(c+1)*8]
def screen(texts, bg=None):
    s = np.full((144, 160), 255, np.uint8) if bg is None else bg.copy()
    for (col, row, txt) in texts:
        for i, ch in enumerate(txt):
            if ch != " ":
                s[row*8:(row+1)*8, (col+i)*8:(col+i+1)*8] = tile(ch)
            else:
                s[row*8:(row+1)*8, (col+i)*8:(col+i+1)*8] = 255
    return s
rng = np.random.default_rng(3)
def battle_bg():
    b = np.full((144, 160), 255, np.uint8)
    b[24:56, 96:150] = 120; b[60:100, 10:60] = 90
    return b
dvs = (15, 14, 13, 12)
se = g.statexp_from_kos([("PIDGEY", 1)])
st5 = g.calc_stats("NIDORAN_M", 5, dvs, se)
def r3(v): return f"{v:>3}"
scenes = []
scenes.append((0, 2, screen([(5, 1, "3"), (10, 7, "NIDORAN♂"), (1, 14, "Wild PIDGEY"), (1, 16, "appeared!")], battle_bg())))
scenes.append((2, 4, screen([(10, 7, "NIDORAN♂"), (1, 14, "Enemy PIDGEY"), (1, 16, "fainted!")], battle_bg())))
scenes.append((4, 5, screen([(10, 7, "NIDORAN♂"), (1, 14, "NIDORAN♂ grew"), (1, 16, "to level 5!")], battle_bg())))
scenes.append((5, 7, screen([(11, 3, "ATTACK"), (15, 4, r3(st5["atk"])), (11, 5, "DEFENSE"), (15, 6, r3(st5["def"])),
                            (11, 7, "SPEED"), (15, 8, r3(st5["spd"])), (11, 9, "SPECIAL"), (15, 10, r3(st5["spc"]))], battle_bg())))
scenes.append((7, 9, screen([(9, 1, "NIDORAN♂"), (15, 2, "5"), (12, 4, f"{st5['hp']:>3}/{st5['hp']:>3}"), (3, 7, "032"),
                            (1, 9, "ATTACK"), (6, 10, r3(st5["atk"])), (1, 11, "DEFENSE"), (6, 12, r3(st5["def"])),
                            (1, 13, "SPEED"), (6, 14, r3(st5["spd"])), (1, 15, "SPECIAL"), (6, 16, r3(st5["spc"]))])))
scenes.append((9, 11, screen([(2, 4, "NAME/RED"), (2, 6, "MONEY/"), (2, 8, "TIME/   0:12")])))
scenes.append((20, 22, screen([(5, 1, "5"), (10, 7, "NIDORAN♂"), (1, 14, "Wild MEWTWO"), (1, 16, "appeared!")], battle_bg())))
scenes.append((50, 52, screen([(2, 4, "NAME/RED"), (2, 6, "MONEY/"), (2, 8, "TIME/   0:15")])))
def gb_at(t):
    for a, b, s in scenes:
        if a <= t < b: return s
    o = int(t * 8) % 160
    s = np.full((144, 160), 200, np.uint8); s[60:80, :] = np.roll(np.tile(np.arange(160) % 32 * 6, (20, 1)), o, axis=1).astype(np.uint8)
    return s
W, H, FPS, DUR = 1280, 720, 30, 60
X, Y = 100, 60
cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", sys.argv[1] if len(sys.argv) > 1 else "tests/gb_run.mp4"]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for i in range(DUR * FPS):
    f = np.full((H, W, 3), 30, np.uint8)
    gb = cv2.resize(gb_at(i / FPS), (480, 432), interpolation=cv2.INTER_NEAREST)
    pal = np.stack([gb * 0.9 + 10, gb * 0.95 + 5, gb], -1).astype(np.uint8)   # légère teinte
    f[Y:Y + 432, X:X + 480] = pal
    p.stdin.write(f.tobytes())
p.stdin.close(); p.wait(); print("ok", st5)
