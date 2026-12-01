"""Analyse de la piste audio : trous numériques et sauts de niveau brusques.

La musique Game Boy (ondes carrées) rend la détection de « clics » peu fiable,
donc l'audio sert surtout d'indice complémentaire, croisé avec la vidéo.
"""
from __future__ import annotations

import shutil
import subprocess

import numpy as np

from .models import Finding, fmt_time

SR = 16000
WIN = 160  # 10 ms


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:
        raise RuntimeError("ffmpeg introuvable (installe imageio-ffmpeg)") from e


class _Flux:
    """Attaques du son (flux spectral) toutes les 10 ms : un bruit du jeu qui démarre (bip de menu, coup,
    entrée en combat) fait monter d'un coup l'énergie de certaines fréquences."""
    N = 512

    def __init__(self):
        self.buf = np.zeros(0, dtype=np.float32)
        self.prev = None
        self.out = []
        self.win = np.hanning(self.N).astype(np.float32)

    def feed(self, x):
        y = np.concatenate([self.buf, x])
        n = (len(y) - self.N) // WIN + 1 if len(y) >= self.N else 0
        if n <= 0:
            self.buf = y
            return
        idx = np.arange(n)[:, None] * WIN + np.arange(self.N)[None, :]
        spec = np.abs(np.fft.rfft(y[idx] * self.win, axis=1)).astype(np.float32)
        spec = np.log1p(100 * spec)
        prev = self.prev if self.prev is not None else spec[:1]
        d = np.diff(np.concatenate([prev, spec]), axis=0)
        self.out.append(np.maximum(d, 0).sum(axis=1))
        self.prev = spec[-1:]
        self.buf = y[n * WIN:]

    def envelope(self):
        return np.concatenate(self.out) if self.out else np.zeros(0, dtype=np.float32)


def analyze_audio(path: str, progress=None, onsets: list = None):
    """onsets : liste à remplir avec l'enveloppe des attaques du son (une valeur toutes les 10 ms)."""
    progress = progress or (lambda p, m: None)
    cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags = subprocess.CREATE_NO_WINDOW
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
    rms_list = []
    zero_run = 0
    zero_start = 0
    total = 0
    dropouts = []        # (t_debut, durée)
    carry = np.zeros(0, dtype=np.float32)
    flux = _Flux() if onsets is not None else None
    chunk_bytes = SR * 4 * 2
    while True:
        buf = proc.stdout.read(chunk_bytes)
        if not buf:
            break
        x = np.frombuffer(buf[: len(buf) // 4 * 4], dtype=np.float32)
        if flux is not None:
            flux.feed(x)
        # trous numériques (silence parfait au milieu du son)
        silent = np.abs(x) < 1e-5
        # parcours vectorisé des séquences de silence
        if silent.any() or zero_run:
            edges = np.diff(np.concatenate([[0], silent.astype(np.int8), [0]]))
            starts = np.where(edges == 1)[0]
            ends = np.where(edges == -1)[0]
            for s, e in zip(starts, ends):
                if s == 0 and zero_run:
                    run = zero_run + e
                    st = zero_start
                else:
                    run = e - s
                    st = total + s
                if e == len(x):
                    zero_run, zero_start = run, st
                else:
                    if run >= SR * 0.02:
                        dropouts.append((st / SR, run / SR))
                    zero_run = 0
            if not silent[-1]:
                zero_run = 0
        # énergie par fenêtres de 10 ms
        y = np.concatenate([carry, x])
        nwin = len(y) // WIN
        if nwin:
            w = y[: nwin * WIN].reshape(nwin, WIN)
            rms_list.append(np.sqrt((w.astype(np.float64) ** 2).mean(axis=1)))
        carry = y[nwin * WIN:]
        total += len(x)
        if total % (SR * 60) < len(x):
            progress(0.0, f"Audio : {fmt_time(total / SR)}")
    proc.wait()
    if flux is not None:
        onsets.append(flux.envelope())
    findings, events = [], []
    if total == 0:
        findings.append(Finding("audio", "no_audio", 0, "Pas de piste audio"))
        return findings, events, None
    duration = total / SR
    rms = np.concatenate(rms_list) if rms_list else np.zeros(0)
    loud = rms > 1e-3

    # trous : silence parfait encadré de son
    real_drops = []
    for st, d in dropouts:
        i0 = int(st * 100) - 3
        i1 = int((st + d) * 100) + 3
        if i0 > 0 and i1 < len(rms) and loud[max(0, i0 - 5):i0].any() and loud[i1:i1 + 5].any():
            real_drops.append((st, d))
    hours = max(total / SR / 3600, 1e-6) if total else 1.0
    gate = sum(1 for _, d in real_drops if d < 10) / hours > 60
    for st, d in real_drops:
        if d < 10 and not gate:
            events.append((st, "audio", d))
    long_mutes = [(st, d) for st, d in real_drops if d >= 10]
    if long_mutes:
        txt = ", ".join(f"{fmt_time(s)} ({d:.0f} s)" for s, d in long_mutes[:5])
        findings.append(Finding("audio", "muted", 0, "Longs passages muets",
                                f"Silence complet : {txt}. Souvent un passage coupé pour droits d'auteur (Twitch).",
                                long_mutes[0][0]))
    short = [x for x in real_drops if x[1] < 10]
    if short:
        if gate:
            findings.append(Finding("audio", "dropouts", 0, "Micro-coupures audio très fréquentes",
                                    f"{len(short)} coupures nettes du son ({len(short) / hours:.0f} par heure) : c'est "
                                    "le traitement du son de la capture (porte de bruit qui coupe les silences), pas "
                                    "un montage. Elles ne sont pas utilisées pour chercher des coupures.",
                                    short[0][0]))
        else:
            findings.append(Finding("audio", "dropouts", 1 if len(short) >= 3 else 0, "Micro-coupures audio",
                                    f"{len(short)} coupure(s) nette(s) du son (silence parfait de 20 ms à 10 s). "
                                    "Croisées avec la vidéo dans « Coupure probable ».",
                                    short[0][0]))

    # sauts de niveau brusques (> 18 dB d'une fenêtre de 10 ms à l'autre, stable avant/après)
    if len(rms) > 20:
        db = 20 * np.log10(np.maximum(rms, 1e-6))
        before = np.convolve(db, np.ones(5) / 5, mode="same")
        jumps = 0
        for i in range(5, len(db) - 6):
            b = before[i - 3]
            a = before[i + 3]
            if abs(a - b) > 18 and b > -50 and a > -50:
                if np.std(db[i - 5:i]) < 3 and np.std(db[i + 1:i + 6]) < 3:
                    events.append((i / 100.0, "audio_level", float(a - b)))
                    jumps += 1
        if jumps:
            findings.append(Finding("audio", "level_jumps", 0, "Sauts de volume brusques",
                                    f"{jumps} saut(s) de volume net(s). Utilisés seulement en croisement avec la vidéo."))
    return findings, events, duration
