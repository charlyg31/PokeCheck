"""Recherche de séquences de jeu identiques (vidéo réutilisée).

Deux vraies tentatives n'ont jamais exactement le même RNG ni le même timing
image par image : si plusieurs secondes de jeu en mouvement sont identiques entre
deux runs (ou à deux endroits de la même run), le passage a été copié-collé.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

from .models import Finding, fmt_time

SAMPLE_FPS = 10.0


@dataclass
class Fingerprint:
    path: str
    times: np.ndarray
    feats: np.ndarray      # (n, 240) float32 normalisées
    hashes: np.ndarray     # (n,) uint64
    moving: np.ndarray     # (n,) bool


def _dhash(small9x8: np.ndarray) -> int:
    bits = (small9x8[:, 1:] > small9x8[:, :-1]).flatten()
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    return v


def fingerprint(path: str, game_rect, progress=None) -> Fingerprint:
    progress = progress or (lambda p, m: None)
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError("Impossible d'ouvrir " + path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    x, y, w, h = [int(round(v)) for v in game_rect] if game_rect else (0, 0, W, H)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    step = max(1, int(round(fps / SAMPLE_FPS)))
    times, feats, hashes = [], [], []
    i = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, f = cap.retrieve()
            if not ok:
                break
            g = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
            s = cv2.resize(g, (16, 15), interpolation=cv2.INTER_AREA).astype(np.float32)
            s = (s - s.mean()) / (s.std() + 1.0)
            feats.append(s.flatten())
            hashes.append(_dhash(cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)))
            times.append(i / fps)
        i += 1
        if i % 1500 == 0:
            progress(i / n if n else 0, f"Empreinte {fmt_time(i / fps)}")
    cap.release()
    feats = np.array(feats, dtype=np.float32).reshape(-1, 240)
    moving = np.zeros(len(feats), dtype=bool)
    if len(feats) > 1:
        moving[1:] = np.abs(np.diff(feats, axis=0)).mean(axis=1) > 0.08
    return Fingerprint(path, np.array(times), feats, np.array(hashes, dtype=np.uint64), moving)


def find_reuse(a: Fingerprint, b: Fingerprint, same: bool = False, min_seconds: float = 10.0) -> list:
    """Segments communs (a_debut, a_fin, b_debut, b_fin, secondes en mouvement)."""
    # index par bandes de 16 bits : tolère quelques bits différents (compression)
    index = defaultdict(list)
    for j, hv in enumerate(b.hashes):
        if b.moving[j]:
            hv = int(hv)
            for band in range(4):
                index[(band, (hv >> (16 * band)) & 0xFFFF)].append(j)
    votes = Counter()
    for i, hv in enumerate(a.hashes):
        if not a.moving[i]:
            continue
        hv = int(hv)
        cands = set()
        for band in range(4):
            lst = index.get((band, (hv >> (16 * band)) & 0xFFFF), ())
            if len(lst) <= 300:
                cands.update(lst)
        for j in cands:
            off = j - i
            if same and abs(off) < SAMPLE_FPS * 20:
                continue
            votes[off] += 1
    min_len = int(min_seconds * SAMPLE_FPS)
    found = []
    tried = set()
    for off, cnt in votes.most_common(40):
        if cnt < min_len * 0.3 or any(abs(off - o) <= 2 for o in tried):
            continue
        tried.add(off)
        best_off_segments = []
        for o in (off - 1, off, off + 1):
            i0 = max(0, -o)
            i1 = min(len(a.feats), len(b.feats) - o)
            if i1 - i0 < min_len:
                continue
            d = np.abs(a.feats[i0:i1] - b.feats[i0 + o:i1 + o]).mean(axis=1)
            match = d < 0.12
            k = 0
            idx = np.arange(i0, i1)
            while k < len(match):
                if match[k]:
                    e = k
                    gaps = 0
                    while e < len(match) and (match[e] or gaps < 3):
                        gaps = 0 if match[e] else gaps + 1
                        e += 1
                    e -= gaps
                    seg = idx[k:e]
                    mov = a.moving[seg].sum() / SAMPLE_FPS
                    if len(seg) >= min_len and mov >= min_seconds * 0.6:
                        best_off_segments.append((int(seg[0]), int(seg[-1]), o, float(mov)))
                    k = e + 1
                else:
                    k += 1
        for s, e, o, mov in best_off_segments:
            found.append((float(a.times[s]), float(a.times[e]),
                          float(b.times[s + o]), float(b.times[e + o]), mov))
    if same:
        found = [f for f in found if f[0] < f[2]]
    # dédoublonnage
    found.sort(key=lambda x: -(x[1] - x[0]))
    out = []
    for f in found:
        if not any(abs(f[0] - g[0]) < 2 and abs(f[2] - g[2]) < 2 for g in out):
            out.append(f)
    return sorted(out)


def reuse_findings(segs: list, other_name: str, same: bool) -> list:
    F = []
    for a0, a1, b0, b1, mov in segs:
        dur = a1 - a0
        sev = 3 if dur >= 30 else 2
        where = (f"plus loin dans la même vidéo ({fmt_time(b0)} → {fmt_time(b1)})" if same
                 else f"dans « {other_name} » ({fmt_time(b0)} → {fmt_time(b1)})")
        F.append(Finding("vidéo", "reuse", sev, "Séquence de jeu identique à une autre",
                         f"{dur:.0f} s de jeu ({mov:.0f} s en mouvement) identiques image par image {where}. "
                         "Deux vraies tentatives n'ont pas le même RNG ni le même timing : vérifie les "
                         "rencontres, les PV et les dégâts à ces deux endroits.", a0, a1))
    return F
