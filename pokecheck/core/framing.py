"""Cadrage automatique de l'écran de jeu à partir d'un repère du début de run.

Repère : la boîte de texte Gen 1, toujours au même endroit (lignes 12 à 17 de la grille 20 x 18,
toute la largeur) et présente en continu au début d'une run (intro du Prof. Chen, choix du nom,
menus). Sa bordure est dessinée avec les tuiles ┌ ─ ┐ │ └ ┘ du jeu (pret/pokered, TextBoxBorder).
On la cherche à toutes les échelles dans les premières minutes ; sa position et sa taille donnent
l'écran complet (160 x 144). Le recalage au pixel près est fait ensuite par gbscreen.refine_rect.
"""
from __future__ import annotations

import os
from typing import Optional

import cv2
import numpy as np

from .gbscreen import DATA, refine_rect

_TILES = {"┌": 0x79, "─": 0x7A, "┐": 0x7B, "│": 0x7C, "└": 0x7D, "┘": 0x7E}


def textbox_template():
    """Boîte de texte (160 x 48 pixels Game Boy) et masque de sa bordure."""
    img = cv2.imread(os.path.join(DATA, "gen1_font_extra.png"), cv2.IMREAD_GRAYSCALE)

    def tile(ch):
        k = _TILES[ch] - 0x60
        return img[(k // 16) * 8:(k // 16 + 1) * 8, (k % 16) * 8:(k % 16 + 1) * 8]

    blank = np.full((8, 8), 255, np.uint8)
    rows = [[tile("┌")] + [tile("─")] * 18 + [tile("┐")]]
    for _ in range(4):
        rows.append([tile("│")] + [blank] * 18 + [tile("│")])
    rows.append([tile("└")] + [tile("─")] * 18 + [tile("┘")])
    box = np.vstack([np.hstack(r) for r in rows])
    mask = np.zeros_like(box)
    mask[:8, :] = 255
    mask[-8:, :] = 255
    mask[:, :8] = 255
    mask[:, -8:] = 255
    return box, mask


def _sample(path: str, minutes: float, step_s: float, width: int):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    last = min(n, int(minutes * 60 * fps)) if n else int(minutes * 60 * fps)
    step = max(1, int(step_s * fps))
    f = width / W
    frames = []
    i = 0
    while i < last:
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, fr = cap.retrieve()
            if ok:
                g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
                frames.append(cv2.resize(g, (width, int(round(g.shape[0] * f))), interpolation=cv2.INTER_AREA))
        i += 1
    cap.release()
    return frames, f


def find_game_rect(path: str, minutes: float = 6.0, progress=None, refine: bool = True):
    """Retourne (rect x,y,l,h en pixels de la vidéo, confiance 0-1) ou (None, 0)."""
    progress = progress or (lambda p, m: None)
    box, mask = textbox_template()
    progress(0.0, "Cadrage : lecture du début de la run…")
    frames, f = _sample(path, minutes, 0.5, 640)
    if not frames:
        return None, 0.0
    H, W = frames[0].shape
    scales = []
    s = 100 / 160
    while 160 * s <= W:
        scales.append(s)
        s *= 1.025
    best = (-1.0, None)

    def match(frame, s):
        tw, th = int(round(160 * s)), int(round(48 * s))
        if tw >= W or th * 3 >= H:
            return -1.0, None
        t = cv2.resize(box, (tw, th), interpolation=cv2.INTER_AREA)
        m = cv2.resize(mask, (tw, th), interpolation=cv2.INTER_NEAREST)
        res = cv2.matchTemplate(frame, t, cv2.TM_CCOEFF_NORMED, mask=m)
        res = np.nan_to_num(res, nan=-1, posinf=-1, neginf=-1)
        _, mx, _, loc = cv2.minMaxLoc(res)
        return mx, loc

    # 1) images où une grande zone claire est visible (boîte de texte probable), puis toutes les échelles
    cand = sorted(range(len(frames)), key=lambda i: -float((frames[i] > 170).mean()))[:24]
    for k, i in enumerate(cand):
        for s in scales:
            sc, loc = match(frames[i], s)
            if sc > best[0]:
                best = (sc, (i, s, loc))
        progress(0.1 + 0.6 * (k + 1) / len(cand), "Cadrage : recherche de la boîte de texte…")
    if best[1] is None or best[0] < 0.45:
        return None, max(0.0, best[0])
    # 2) affinage de l'échelle sur toutes les images
    _, s0, _ = best[1]
    fine = [s0 * (1 + d / 400) for d in range(-10, 11)]
    scored = sorted(range(len(frames)), key=lambda i: -match(frames[i], s0)[0])[:30]
    for i in scored:
        for s in fine:
            sc, loc = match(frames[i], s)
            if sc > best[0]:
                best = (sc, (i, s, loc))
    sc, (i, s, (x, y)) = best
    # la boîte occupe les lignes 12 à 17 : l'écran commence 96 pixels Game Boy plus haut
    rect = (x / f, (y - 96 * s) / f, 160 * s / f, 144 * s / f)
    rect = tuple(int(round(v)) for v in rect)
    progress(0.8, "Cadrage : recalage au pixel près…")
    if refine:
        rect = refine_rect(path, rect)
    progress(1.0, "Cadrage terminé")
    return rect, float(sc)
