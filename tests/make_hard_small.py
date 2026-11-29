"""Vidéo « pire cas » façon Game Boy Player sur YouTube : écran ×1,47 dans du 720p, flou, 15 i/s dupliquées,
teinte, forte compression. Textes Gen 1 (rencontres, K.O., level up, résumé, IGT) à des moments connus."""
import subprocess, sys
import cv2, numpy as np
sys.path.insert(0, ".")
from pokecheck.core.framing import textbox_template
from pokecheck.core.gbscreen import _CODES, DATA
from pokecheck.core import gen1 as g
font = cv2.imread(DATA + "/gen1_font.png", 0)
rev = {c: k for k, c in _CODES.items() if len(c) == 1}
box, _ = textbox_template()
def put(s, col, row, txt):
    for i, ch in enumerate(txt):
        if ch == " ": continue
        k = rev[ch] - 0x80; r, c = divmod(k, 16)
        s[row*8:(row+1)*8, (col+i)*8:(col+i+1)*8] = font[r*8:(r+1)*8, c*8:(c+1)*8]
def screen(lines, extra=None, textbox=True, sprites=True, clear=None):
    s = np.full((144, 160), 245, np.uint8)
    if sprites:
        s[20:60, 96:150] = 110; s[56:92, 8:60] = 80
    if clear:                                 # boîte blanche du jeu (ex. stats du level up en (9,2))
        c0, r0, c1, r1 = clear
        s[r0*8:r1*8, c0*8:c1*8] = 245
    if textbox:
        s[96:144] = box
    for col, row, txt in lines:
        put(s, col, row, txt)
    return s
st = g.calc_stats("NIDORAN_M", 5, (15, 14, 13, 12), g.statexp_from_kos([("PIDGEY", 1)]))
r3 = lambda v: f"{v:>3}"
SC = [
 (0, 20, screen([(1, 14, "Hello there!"), (1, 16, "Welcome to the")])),
 (24, 27, screen([(5, 1, "3"), (10, 7, "NIDORAN♂"), (1, 14, "Wild PIDGEY"), (1, 16, "appeared!")])),
 (27, 30, screen([(10, 7, "NIDORAN♂"), (1, 14, "Enemy PIDGEY"), (1, 16, "fainted!")])),
 (30, 32, screen([(10, 7, "NIDORAN♂"), (1, 14, "NIDORAN♂ grew"), (1, 16, "to level 5!")])),
 (32, 35, screen([(11, 3, "ATTACK"), (15, 4, r3(st["atk"])), (11, 5, "DEFENSE"), (15, 6, r3(st["def"])),
                  (11, 7, "SPEED"), (15, 8, r3(st["spd"])), (11, 9, "SPECIAL"), (15, 10, r3(st["spc"]))], clear=(9, 2, 20, 12))),
 (40, 43, screen([(9, 1, "NIDORAN♂"), (15, 2, "5"), (12, 4, f"{st['hp']:>3}/{st['hp']:>3}"), (3, 7, "032"),
                  (1, 9, "ATTACK"), (6, 10, r3(st["atk"])), (1, 11, "DEFENSE"), (6, 12, r3(st["def"])),
                  (1, 13, "SPEED"), (6, 14, r3(st["spd"])), (1, 15, "SPECIAL"), (6, 16, r3(st["spc"]))], textbox=False, sprites=False)),
 (50, 53, screen([(2, 4, "NAME/RED"), (2, 8, "TIME/   0:12")], textbox=False, sprites=False)),
]
rng = np.random.default_rng(5)
def gb(t):
    for a, b, s in SC:
        if a <= t < b: return s
    return (rng.integers(0, 4, (18, 20)) * 70).astype(np.uint8).repeat(8, 0).repeat(8, 1) if int(t) % 2 else screen([])
# géométrie : petit écran (défaut) ou layout de la capture (« coupe ») : grand écran coupé en haut
if "--coupe" in sys.argv:
    X, Y, W, H = 515.3, -18.0, 626.0, 563.4
else:
    X, Y, W, H = 807.4, 266.3, 236.0, 211.6       # position non entière, comme une vraie capture
out = [a for a in sys.argv[1:] if not a.startswith("--")][0] if len(sys.argv) > 1 else "tests/hard_small.mp4"
cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1280x720", "-r", "30000/1001",
       "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p", out]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
bg = np.full((720, 1280, 3), 28, np.uint8)
M = np.float32([[W / 160, 0, X], [0, H / 144, Y]])
for i in range(60 * 30):
    t = (i // 2) * 2 / 30                       # 15 i/s dupliquées
    s = gb(t).astype(np.float32)
    big = cv2.warpAffine(s, M, (1280, 720), flags=cv2.INTER_LINEAR, borderValue=-1)
    big = cv2.GaussianBlur(big, (0, 0), 0.7)
    mask = big >= 0
    f = bg.copy().astype(np.float32)
    if "--coupe" in sys.argv:       # palette Super Game Boy : fond blanc, gris -> rose / rouge
        col = np.stack([big * 0.75 + 40, big * 0.70 + 35, big * 0.98 + 5], -1)
    else:
        col = np.stack([big * 0.80 + 30, big * 0.92 + 10, big * 0.70 + 40], -1)
    f[mask] = col[mask]
    f = np.clip(f, 0, 255).astype(np.uint8)
    if "--coupe" in sys.argv:       # timer LiveSplit en bas à gauche
        cv2.rectangle(f, (130, 470), (450, 535), (20, 60, 30), -1)
        cv2.putText(f, f"{int(t // 60)}:{t % 60:05.2f}", (200, 520), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (60, 230, 120), 3)
    p.stdin.write(f.tobytes())
p.stdin.close(); p.wait(); print("ok", out)
