"""Vidéos de test pour le cadrage automatique : étirement, palettes, bordure Super Game Boy, petit et grand écran,
longue attente avant la run, overlays pleins de rectangles. Écrit tests/framing/<cas>.mp4 et cases.json
(zone exacte de chaque cas : le pixel Game Boy i couvre [x + i·l/160, x + (i+1)·l/160])."""
import json
import os
import subprocess
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.framing import textbox_template
from pokecheck.core.gbscreen import _CODES, DATA

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "framing")
font = cv2.imread(DATA + "/gen1_font.png", 0)
rev = {c: k for k, c in _CODES.items() if len(c) == 1}
box, _ = textbox_template()
LINES = ["Hello there!", "Welcome to the", "world of POKéMON!", "My name is OAK!", "People call me", "the POKéMON PROF!",
         "Wild PIDGEY", "appeared!", "Enemy RATTATA", "fainted!", "NIDORAN♂ grew", "to level 7!", "RED got", "POTION!"]
PALETTES = {
    "gris": [(255, 255, 255), (170, 170, 170), (85, 85, 85), (0, 0, 0)],
    "vert": [(155, 188, 15), (139, 172, 15), (48, 98, 48), (15, 56, 15)],          # DMG / bgb (RGB)
    "sgb": [(248, 232, 208), (216, 160, 120), (160, 80, 64), (40, 24, 24)],
    "gbc": [(255, 255, 255), (255, 214, 0), (214, 0, 0), (0, 0, 0)],               # Jaune sur GBC
}


def put(s, col, row, txt):
    for i, ch in enumerate(txt):
        if ch == " " or ch not in rev:
            continue
        k = rev[ch] - 0x80
        r, c = divmod(k, 16)
        s[row * 8:(row + 1) * 8, (col + i) * 8:(col + i + 1) * 8] = font[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]


def gb_screen(rng, kind):
    s = np.full((144, 160), 255, np.uint8)
    if kind == "carte":                                    # carte : tuiles au hasard
        t = rng.integers(0, 4, (18, 20)) * 85
        s = (255 - t).astype(np.uint8).repeat(8, 0).repeat(8, 1)
    elif kind in ("texte", "combat"):
        if kind == "combat":
            s[20:60, 96:150] = 85
            s[56:92, 8:60] = 170
        else:
            t = rng.integers(0, 3, (12, 20)) * 85
            s[:96] = (255 - t).astype(np.uint8).repeat(8, 0).repeat(8, 1)
        s[96:144] = box
        a = int(rng.integers(0, len(LINES) // 2)) * 2
        put(s, 1, 14, LINES[a])
        put(s, 1, 16, LINES[a + 1])
    return s


def colorize(sc, pal):
    lv = np.digitize(255 - sc.astype(int), [42, 127, 212])
    out = np.zeros(sc.shape + (3,), np.uint8)
    for k, col in enumerate(pal):
        out[lv == k] = col[::-1]
    return out


def make(name, W, H, rect, pal="gris", seconds=90, fps=10, pre=0, overlays=False, border=None, blur=0.0):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".mp4")
    rng = np.random.default_rng(abs(hash(name)) % 2 ** 31)
    X, Y, w, h = rect
    sx, sy = w / 160, h / 144
    M = np.float32([[sx, 0, X + sx / 2 - 0.5], [0, sy, Y + sy / 2 - 0.5]])
    bg = np.full((H, W, 3), (40, 30, 30), np.uint8)
    if border is not None:                                 # bordure Super Game Boy : 256 x 224 autour de l'écran
        bx, by = X - 48 * sx, Y - 40 * sy
        cv2.rectangle(bg, (int(bx), int(by)), (int(bx + 256 * sx), int(by + 224 * sy)), border, -1)
        for k in range(12):
            cx, cy = int(bx + rng.uniform(0, 256 * sx)), int(by + rng.uniform(0, 224 * sy))
            cv2.circle(bg, (cx, cy), int(6 * sx), (200, 200, 230), -1)
    if overlays:                                           # panneaux type LiveSplit, cadres, textes
        for k in range(5):
            x0 = int(rng.uniform(0, W * 0.25)) if k % 2 else int(rng.uniform(W * 0.75, W - 60))
            y0 = int(rng.uniform(0, H - 120))
            ww, hh = int(rng.uniform(150, 300)), int(rng.uniform(40, 110))
            x0 = min(x0, W - ww - 1)
            cv2.rectangle(bg, (x0, y0), (x0 + ww, y0 + hh), (230, 230, 230), -1)
            cv2.rectangle(bg, (x0, y0), (x0 + ww, y0 + hh), (20, 20, 20), 3)
            cv2.rectangle(bg, (x0 + 6, y0 + 6), (x0 + ww - 6, y0 + hh - 6), (20, 20, 20), 1)
            cv2.putText(bg, "Split %d  1:2%d.4" % (k, k), (x0 + 12, y0 + hh // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, (20, 20, 20), 2)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    kinds = ["texte", "texte", "combat", "carte", "carte"]
    cur = None
    for i in range((pre + seconds) * fps):
        t = i / fps
        if t < pre:                                        # avant la run : webcam, discussion, rien du jeu
            if i % fps == 0:
                cur = np.clip(bg.astype(int) + rng.integers(-25, 25, bg.shape), 0, 255).astype(np.uint8)
                cv2.circle(cur, (W // 2 + int(80 * np.sin(t / 7)), H // 2), 120, (120, 140, 170), -1)
            frame = cur
        else:
            if i % (2 * fps) == 0:
                cur = colorize(gb_screen(rng, kinds[(i // (2 * fps)) % len(kinds)]), PALETTES[pal])
            frame = bg.copy()
            cv2.warpAffine(cur, M, (W, H), dst=frame, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT)
            if blur:
                frame = cv2.GaussianBlur(frame, (0, 0), blur)
        p.stdin.write(frame.tobytes())
    p.stdin.close()
    p.wait()
    return path


CASES = {
    "etire_169": dict(W=1280, H=720, rect=(0, 0, 1280, 720)),
    "etire_43": dict(W=1280, H=720, rect=(160, 0, 960, 720), overlays=False),
    "vert_overlays": dict(W=1280, H=720, rect=(420.5, 90.25, 480, 432), pal="vert", overlays=True),
    "sgb_bordure": dict(W=1280, H=720, rect=(448, 120, 384, 345.6), pal="sgb", border=(90, 60, 140)),
    "gbc_couleur": dict(W=1280, H=720, rect=(300, 36, 720, 648), pal="gbc"),
    "petit_1080": dict(W=1920, H=1080, rect=(1500.3, 700.6, 240, 216), blur=0.6),
    "grand_1080": dict(W=1920, H=1080, rect=(360, 0, 1200, 1080)),
    "preambule": dict(W=1280, H=720, rect=(500, 100, 480, 432), pre=480, seconds=60, fps=5, overlays=True),
    "etire_overlays": dict(W=1280, H=720, rect=(330, 40, 860, 640), pal="vert", overlays=True),
}

if __name__ == "__main__":
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    meta = {}
    for name, kw in CASES.items():
        if only and name not in only:
            continue
        make(name, **kw)
        meta[name] = list(kw["rect"])
        print("écrit", name, kw["rect"], flush=True)
    old = {}
    jp = os.path.join(OUT, "cases.json")
    if os.path.exists(jp):
        old = json.load(open(jp))
    old.update(meta)
    json.dump(old, open(jp, "w"), indent=1)
