"""Vidéo 1080p : début de run avec la boîte de texte Gen 1 (intro), écran à une position/échelle « bizarre »."""
import subprocess, sys
import cv2, numpy as np
sys.path.insert(0, ".")
from pokecheck.core.framing import textbox_template
from pokecheck.core.gbscreen import _CODES, DATA
font = cv2.imread(DATA + "/gen1_font.png", 0)
rev = {c: k for k, c in _CODES.items() if len(c) == 1}
def put(s, col, row, txt):
    for i, ch in enumerate(txt):
        if ch == " ": continue
        k = rev[ch] - 0x80; r, c = divmod(k, 16)
        s[row*8:(row+1)*8, (col+i)*8:(col+i+1)*8] = font[r*8:(r+1)*8, c*8:(c+1)*8]
box, _ = textbox_template()
X, Y, GW, GH = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
lines = ["Hello there!", "Welcome to the", "world of POKéMON!", "My name is OAK!", "People call me", "the POKéMON PROF!"]
rng = np.random.default_rng(2)
def gb(t):
    s = np.full((144, 160), 245, np.uint8)
    if t < 25:
        s[16:80, 56:104] = 120                         # sprite du professeur
        s[96:144] = box
        k = int(t / 4) % 3
        put(s, 1, 14, lines[2*k][:int((t % 4) * 10)]); put(s, 1, 16, lines[2*k+1][:max(0, int((t % 4) * 10) - 10)])
    else:
        s = (rng.integers(0, 4, (18, 20)) * 70).astype(np.uint8).repeat(8, 0).repeat(8, 1)
    return s
cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1920x1080", "-r", "30", "-i", "-",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", sys.argv[1]]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
bg = np.full((1080, 1920, 3), 25, np.uint8)
cv2.rectangle(bg, (40, 100), (600, 900), (60, 60, 70), -1)
for k in range(12): cv2.putText(bg, f"Split {k}  1:0{k}", (60, 160 + k * 50), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (230, 230, 230), 2)
for i in range(40 * 30):
    f = bg.copy()
    g = cv2.resize(gb(i / 30), (GW, GH), interpolation=cv2.INTER_NEAREST)
    f[Y:Y+GH, X:X+GW] = np.stack([g * 0.85 + 20, g * 0.95, g * 0.9 + 10], -1).astype(np.uint8)
    p.stdin.write(f.tobytes())
p.stdin.close(); p.wait()
