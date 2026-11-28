"""Génère une fausse run truquée pour tester PokeCheck.

- 0-60 s de "jeu" + webcam + timer + overlay fixe
- à 30 s : 5 s retirées (splice) -> timer et webcam sautent, micro-coupure audio
- de 40 à 45 s : overlay décalé de 2 px (portion recollée)
- de 50 à 56 s : copie exacte de la séquence 10-16 s (vidéo réutilisée)
"""
import subprocess
import sys
import wave

import cv2
import numpy as np

W, H, FPS, DUR = 1280, 720, 30, 60
out = sys.argv[1] if len(sys.argv) > 1 else "fake_run.mp4"
CLEAN = "--clean" in sys.argv
rng = np.random.default_rng(1)
world = (rng.integers(0, 4, (200, 4000)) * 80).astype(np.uint8)
world = cv2.resize(world, (4000 * 4, 200 * 4), interpolation=cv2.INTER_NEAREST)

overlay = np.full((H, W, 3), 40, np.uint8)
cv2.rectangle(overlay, (20, 600), (420, 700), (200, 120, 50), -1)
cv2.putText(overlay, "POKECHECK RUN", (35, 665), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 3)
for k in range(0, 400, 16):
    cv2.line(overlay, (20 + k, 600), (20 + k, 610), (255, 255, 0), 2)


def game_at(src_t):
    off = int(src_t * 90) % (world.shape[1] - 640)
    g = world[100:676, off:off + 640]
    g = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    # sprite qui bouge selon un "RNG" dépendant du temps
    px = int(320 + 200 * np.sin(src_t * 1.7 + np.sin(src_t * 0.3) * 3))
    cv2.circle(g, (px, 300), 30, (0, 0, 255), -1)
    return g


def frame_at(video_t):
    src = video_t if (video_t < 30 or CLEAN) else video_t + 5          # splice : 5 s retirées
    game_src = src
    if 50 <= video_t < 56 and not CLEAN:
        game_src = video_t - 40                             # réutilise 10-16 s
    f = overlay.copy()
    shift = 2 if (40 <= video_t < 45 and not CLEAN) else 0
    if shift:
        f = np.roll(f, shift, axis=1)
    f[40:616, 40:680] = game_at(game_src)
    # webcam
    cam = (rng.integers(90, 110, (240, 320, 3))).astype(np.uint8)
    cx = int(160 + 60 * np.sin(src * 0.5))
    cv2.circle(cam, (cx, 120), 50, (180, 160, 140), -1)
    f[40:280, 920:1240] = cam
    # timer
    cv2.rectangle(f, (920, 320), (1240, 400), (0, 0, 0), -1)
    m, s = divmod(src, 60)
    cv2.putText(f, f"{int(m)}:{s:05.2f}", (940, 380), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (0, 255, 0), 3)
    return f


# audio : musique carrée + coupure de 60 ms au splice
sr = 44100
t = np.arange(int(DUR * sr)) / sr
src_t = t if CLEAN else np.where(t < 30, t, t + 5)
audio = 0.3 * np.sign(np.sin(2 * np.pi * 220 * (1 + 0.5 * (np.floor(src_t * 2) % 3)) * src_t))
if not CLEAN:
    audio[int(30 * sr):int(30.06 * sr)] = 0
with wave.open("fake_audio.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes((audio * 32767).astype(np.int16).tobytes())

cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
       "-i", "-", "-i", "fake_audio.wav", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
       "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for i in range(DUR * FPS):
    p.stdin.write(frame_at(i / FPS).tobytes())
p.stdin.close()
p.wait()
print("ok", out)
