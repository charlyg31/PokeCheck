"""Décalage son/image : constant dans un enregistrement continu ; il change d'un coup quand deux sessions
d'enregistrement sont recollées (run découpée avec des sauvegardes, meilleurs passages de plusieurs essais)."""
import os
import subprocess
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.audio import ffmpeg_exe
from pokecheck.core.models import Regions
from pokecheck.core.video import VideoAnalyzer

HERE = os.path.dirname(os.path.abspath(__file__))
FPS, W, H, SR, DUR = 30, 320, 288, 32000, 600


def make(path, offsets):
    """offsets(t) : décalage du son à l'instant t. Bruits du jeu calés sur les changements d'écran, plus de la
    musique (notes sans image) et des déplacements (image sans son)."""
    if os.path.exists(path):
        return
    rng = np.random.default_rng(7)
    ev = np.cumsum(rng.exponential(1.6, 2000))
    ev = ev[ev < DUR - 1]
    audio = np.zeros(int(DUR * SR), np.float32)
    tt = np.arange(int(0.06 * SR)) / SR
    beep = (np.sign(np.sin(2 * np.pi * 880 * tt)) * np.exp(-tt / 0.03) * 0.5).astype(np.float32)
    for t in ev:
        i = int((t + offsets(t)) * SR)
        audio[i:i + len(beep)] += beep[:max(0, min(len(beep), len(audio) - i))]
    for t in np.cumsum(rng.exponential(0.3, 4000)):      # musique : notes sans rien à l'image
        if t > DUR - 1:
            break
        f = 220 * 2 ** (rng.integers(0, 12) / 12)
        i = int(t * SR)
        n = int(0.2 * SR)
        audio[i:i + n] += 0.12 * np.sign(np.sin(2 * np.pi * f * np.arange(n) / SR)).astype(np.float32)
    wav = path + ".wav"
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(audio, -1, 1) * 32000).astype(np.int16).tobytes())
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    base = (rng.random((H // 8, W // 8)) * 255).astype(np.uint8)
    scene = np.kron(base, np.ones((8, 8), np.uint8))
    k = 0
    steps = np.cumsum(rng.exponential(0.4, 3000))         # déplacements à l'écran, sans son
    for i in range(DUR * FPS):
        t = i / FPS
        while k < len(ev) and ev[k] <= t:                   # changement d'écran brusque (menu, combat…)
            base = (rng.random((H // 8, W // 8)) * 255).astype(np.uint8)
            scene = np.kron(base, np.ones((8, 8), np.uint8))
            k += 1
        frame = np.roll(scene, int(np.searchsorted(steps, t)) % W, axis=1)
        p.stdin.write(frame.tobytes())
    p.stdin.close()
    p.wait()
    os.remove(wav)


def kinds(path):
    res = VideoAnalyzer(path, Regions(game=(0, 0, W, H))).run()
    return res, [f for f in res.findings if f.kind.startswith("av_offset")]


a = os.path.join(HERE, "avsync_continu.mp4")
b = os.path.join(HERE, "avsync_recolle.mp4")
make(a, lambda t: 0.040)
make(b, lambda t: 0.040 if t < 300 else 0.120)            # 2e session : 80 ms de plus
ra, fa = kinds(a)
rb, fb = kinds(b)
print("continu :", [(f.kind, f.severity, f.detail[:70]) for f in fa])
print("recollé :", [(f.kind, f.severity, f.time_s and round(f.time_s), f.detail[:90]) for f in fb])
assert any(f.kind == "av_offset" for f in fa) and not any(f.kind == "av_offset_jump" for f in fa)
jumps = [f for f in fb if f.kind == "av_offset_jump"]
assert len(jumps) == 1 and 150 <= jumps[0].time_s <= 300 <= jumps[0].end_s <= 450, jumps
print("ok")
