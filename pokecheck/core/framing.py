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


def _template_search(frames, f, box, mask, progress, aspects=(1.0,)):
    """Recherche de la boîte de texte par corrélation, à toutes les échelles (et étirements demandés)."""
    if not frames:
        return None, -1.0
    H, W = frames[0].shape
    best = (-1.0, None)

    def match(frame, s, a):
        tw, th = int(round(160 * s * a)), int(round(48 * s))
        if tw >= W or th * 3 >= H or tw < 40:
            return -1.0, None
        t = cv2.resize(box, (tw, th), interpolation=cv2.INTER_AREA)
        m = cv2.resize(mask, (tw, th), interpolation=cv2.INTER_NEAREST)
        res = cv2.matchTemplate(frame, t, cv2.TM_CCOEFF_NORMED, mask=m)
        res = np.nan_to_num(res, nan=-1, posinf=-1, neginf=-1)
        _, mx, _, loc = cv2.minMaxLoc(res)
        return mx, loc

    for a in aspects:
        scales = []
        s = 60 / 160
        while 160 * s * a <= W:
            scales.append(s)
            s *= 1.03
        for k, fr in enumerate(frames):
            for s in scales:
                sc, loc = match(fr, s, a)
                if sc > best[0]:
                    best = (sc, (k, s, a, loc))
        progress(0.1 + 0.3 * (aspects.index(a) + 1) / len(aspects), "Cadrage : recherche de la boîte de texte…")
    if best[1] is None:
        return None, -1.0
    _, s0, a0, _ = best[1]
    for fr in frames:
        for s in [s0 * (1 + d / 400) for d in range(-10, 11)]:
            for a in [a0 * (1 + d / 200) for d in range(-3, 4)]:
                sc, loc = match(fr, s, a)
                if sc > best[0]:
                    best = (sc, (0, s, a, loc))
    sc, (_, s, a, (x, y)) = best
    rect = (x / f, (y - 96 * s) / f, 160 * s * a / f, 144 * s / f)
    return rect, float(sc)


def _hlines(edges, min_len):
    """Segments horizontaux longs (x0, x1, y), segments voisins fusionnés."""
    L = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=max(30, min_len // 2), minLineLength=min_len, maxLineGap=3)
    segs = []
    for x0, y0, x1, y1 in (L.reshape(-1, 4) if L is not None else []):
        if abs(int(y1) - int(y0)) <= 1:
            segs.append([min(x0, x1), max(x0, x1), (y0 + y1) / 2])
    segs.sort(key=lambda v: (v[2], v[0]))
    merged = []
    for sgt in segs:
        for m in merged:
            if abs(m[2] - sgt[2]) <= 1.0 and sgt[0] <= m[1] + 4 and sgt[1] >= m[0] - 4:
                m[0], m[1] = min(m[0], sgt[0]), max(m[1], sgt[1])
                break
        else:
            merged.append(list(sgt))
    return merged


def _vline_support(edges, x, y0, y1, tol):
    """Part des lignes entre y0 et y1 qui ont un bord vertical près de la colonne x."""
    H, W = edges.shape
    xa, xb = int(max(0, x - tol)), int(min(W, x + tol + 1))
    ya, yb = int(max(0, y0)), int(min(H, y1))
    if xb <= xa or yb - ya < 4:
        return 0.0
    return float((edges[ya:yb, xa:xb].max(axis=1) > 0).mean())


def textbox_boxes(gray):
    """Boîtes de texte Gen 1 trouvées par leur bordure, sans supposer ni palette ni proportions.

    Bordure (pret/pokered, TextBoxBorder) : en haut et en bas, plusieurs traits horizontaux sur presque toute la
    largeur ; sur les côtés, deux traits verticaux. La boîte fait toute la largeur de l'écran (160) et ses
    48 dernières lignes. Renvoie des zones d'écran complet approximatives (x, y, l, h) en pixels de l'image
    donnée ; fit_textbox les ajuste ensuite au pixel près avec les vraies tuiles.
    """
    H, W = gray.shape
    edges = cv2.Canny(gray, 25, 75)
    lines = _hlines(edges, max(24, int(0.06 * W)))
    out = []
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            h = b[2] - a[2]
            wa, wb = a[1] - a[0], b[1] - b[0]
            if h < 8 or min(wa, wb) < 0.85 * max(wa, wb):
                continue
            w = (wa + wb) / 2
            tol = 0.04 * w + 3
            if abs(a[0] - b[0]) > tol or abs(a[1] - b[1]) > tol:
                continue
            ratio = w / h                       # environ 3,4 sans étirement
            if not 2.3 <= ratio <= 8.0:
                continue
            sx = w / 148.0
            xl, xr = min(a[0], b[0]), max(a[1], b[1])
            ya, yb = a[2] + 0.2 * h, b[2] - 0.2 * h
            # côtés : un trait vertical près de chaque extrémité, sur la hauteur intérieure
            left = max(_vline_support(edges, x, ya, yb, 0) for x in np.arange(xl - 8 * sx, xl + 3 * sx, 1))
            right = max(_vline_support(edges, x, ya, yb, 0) for x in np.arange(xr - 3 * sx, xr + 8 * sx, 1))
            if left < 0.6 or right < 0.6:
                continue
            sx = (xr - xl) / 152.0
            sy = h / 42.0
            x0 = xl - 4 * sx
            top = a[2] - 2.5 * sy
            out.append((x0, top + 48 * sy - 144 * sy, 160 * sx, 144 * sy))
    # doublons (plusieurs traits par bord) : on garde une zone par endroit
    uniq = []
    for r in out:
        if not any(all(abs(r[k] - u[k]) <= 0.04 * r[2] + 2 for k in range(4)) for u in uniq):
            uniq.append(r)
    return uniq


def fit_textbox(gray, approx, box, mask):
    """Ajuste une zone d'écran approximative avec la vraie boîte de texte : position, largeur et hauteur
    cherchées séparément (écran étiré). Renvoie (zone, score de corrélation 0-1)."""
    H, W = gray.shape
    x, y, w, h = approx
    sx0, sy0 = w / 160, h / 144
    by = y + 96 * sy0                          # haut de la boîte de texte
    best = (-1.0, None)

    def try_scale(sx, sy):
        tw, th = int(round(160 * sx)), int(round(48 * sy))
        if tw < 30 or th < 10:
            return
        mx_, my_ = int(14 * sx) + 4, int(14 * sy) + 4
        x0, y0 = int(max(0, x - mx_)), int(max(0, by - my_))
        x1, y1 = int(min(W, x + tw + mx_)), int(min(H, by + th + my_))
        roi = gray[y0:y1, x0:x1]
        if roi.shape[0] <= th or roi.shape[1] <= tw:
            return
        t = cv2.resize(box, (tw, th), interpolation=cv2.INTER_AREA)
        m = cv2.resize(mask, (tw, th), interpolation=cv2.INTER_NEAREST)
        res = np.nan_to_num(cv2.matchTemplate(roi, t, cv2.TM_CCOEFF_NORMED, mask=m), nan=-1, posinf=-1, neginf=-1)
        _, mx, _, loc = cv2.minMaxLoc(res)
        nonlocal best
        if mx > best[0]:
            bx, byy = x0 + loc[0], y0 + loc[1]
            best = (float(mx), (float(bx), float(byy - 96 * th / 48), float(tw), float(144 * th / 48)), sx, sy)

    for dx in np.linspace(-0.12, 0.12, 9):
        for dy in np.linspace(-0.12, 0.12, 9):
            try_scale(sx0 * (1 + dx), sy0 * (1 + dy))
    if best[1] is None:
        return None, -1.0
    _, _, sxb, syb = best
    for dx in np.linspace(-0.03, 0.03, 7):
        for dy in np.linspace(-0.03, 0.03, 7):
            try_scale(sxb * (1 + dx), syb * (1 + dy))
    rect = _profile_fit(gray, best[1]) or best[1]
    return rect, best[0]


# traits de la bordure de la boîte de texte (tuiles ┌─┐│└┘, gen1_font_extra.png), en pixels Game Boy
_V_DARK, _V_LIGHT = (2, 4, 154, 156), (1, 3, 5, 6, 153, 155, 157, 158)
_H_DARK, _H_LIGHT = (98, 100, 101, 138, 140, 141), (97, 99, 102, 103, 136, 137, 139, 142)


def _best_line_fit(prof, base, dark, light, s0, lo, hi):
    """Cherche (origine, échelle) qui place les traits de la bordure sur les creux du profil `prof` et les
    intervalles entre eux sur les bosses (ou l'inverse pour une palette inversée). Le score est le pire écart :
    TOUS les traits doivent tomber juste. Renvoie (écart, origine, échelle) en pixels du profil."""
    n = len(prof)
    xs = np.arange(n, dtype=np.float32)
    dark = np.array(dark, np.float32) + 0.5
    light = np.array(light, np.float32) + 0.5
    best = (0.0, None, None)
    for s in np.linspace(s0 * lo, s0 * hi, 121):
        o = np.arange(base - 12 * s0, base + 12 * s0, 0.25, dtype=np.float32)
        pd = o[:, None] + dark[None, :] * s
        pl = o[:, None] + light[None, :] * s
        ok = (pd.min(1) >= 0) & (pl.min(1) >= 0) & (pd.max(1) <= n - 1) & (pl.max(1) <= n - 1)
        if not ok.any():
            continue
        o, pd, pl = o[ok], pd[ok], pl[ok]
        vd, vl = np.interp(pd, xs, prof), np.interp(pl, xs, prof)
        c = np.maximum(vl.min(1) - vd.max(1), vd.min(1) - vl.max(1))
        k = int(np.argmax(c))
        if c[k] > best[0]:
            best = (float(c[k]), float(o[k]), float(s))
    return best


def _profile_fit(gray, rect):
    """Recale la zone sur les traits de la bordure de la boîte de texte, vus dans des profils médians : en
    largeur sur les lignes intérieures de la boîte (le texte disparaît dans la médiane, les deux traits
    verticaux de chaque côté restent), en hauteur sur toute sa largeur. La corrélation du gabarit entier,
    dominée par les longs traits horizontaux, peut accepter une boîte trop étroite d'une tuile ; pas ceci."""
    H, W = gray.shape
    x, y, w, h = rect
    sx, sy = w / 160.0, h / 144.0
    if sx < 1.5 or sy < 1.5:
        return None                                   # petit écran : la corrélation suffit
    g = gray.astype(np.float32)
    r0, r1 = int(round(y + 106 * sy)), int(round(y + 134 * sy))
    c0, c1 = int(max(0, round(x - 14 * sx))), int(min(W, round(x + 174 * sx)))
    if r0 < 0 or r1 > H or r1 - r0 < 6 or c1 - c0 < 100:
        return None
    px = np.median(g[r0:r1, c0:c1], axis=0)
    cx, ox, ssx = _best_line_fit(px, x - c0, _V_DARK, _V_LIGHT, sx, 0.88, 1.12)
    if ox is None:
        return None
    x2 = c0 + ox
    a0, a1 = int(max(0, round(x2 + 10 * ssx))), int(min(W, round(x2 + 150 * ssx)))
    t0, t1 = int(max(0, round(y + 80 * sy))), int(min(H, round(y + 158 * sy)))
    if a1 - a0 < 40 or t1 - t0 < 40:
        return None
    py = np.median(g[t0:t1, a0:a1], axis=1)
    cy, oy, ssy = _best_line_fit(py, y - t0, _H_DARK, _H_LIGHT, sy, 0.9, 1.1)
    if oy is None:
        return None
    contrast = float(np.percentile(g[t0:t1, a0:a1], 95) - np.percentile(g[t0:t1, a0:a1], 5))
    if contrast <= 0 or cx < 0.25 * contrast or cy < 0.25 * contrast:
        return None                                   # bordure pas nette : on garde la corrélation
    return (float(x2), float(t0 + oy), 160.0 * ssx, 144.0 * ssy)


def _sample_spread(path, dense_minutes=8.0, dense_step=1.0, spread=160, width=960):
    """Images en gris : toutes les `dense_step` s au début, puis `spread` réparties sur toute la vidéo."""
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    Wv = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or width
    f = min(1.0, width / Wv)
    want = set()
    last = min(n, int(dense_minutes * 60 * fps)) if n else int(dense_minutes * 60 * fps)
    step = max(1, int(dense_step * fps))
    want.update(range(0, last, step))
    if n:
        want.update(int(i) for i in np.linspace(0, n - 2, spread))
    for i in sorted(want):
        if i >= last:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        elif i == 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        if i < last:
            # lecture continue au début : plus rapide que de sauter
            while int(cap.get(cv2.CAP_PROP_POS_FRAMES)) < i:
                if not cap.grab():
                    break
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        if f < 1:
            g = cv2.resize(g, (int(round(g.shape[1] * f)), int(round(g.shape[0] * f))), interpolation=cv2.INTER_AREA)
        yield i / fps, g, f
    cap.release()


def find_game_rect(path: str, minutes: float = 8.0, progress=None, refine: bool = True):
    """Retourne (rect x,y,l,h en pixels de la vidéo, confiance 0-1) ou (None, 0).

    Deux repères indépendants, cherchés au début ET dans toute la vidéo :
      1. la boîte de texte reconnue par la géométrie de sa bordure (toutes palettes, écran étiré ou non) ;
      2. la boîte de texte reconnue par corrélation avec les vraies tuiles (écrans petits ou flous).
    Chaque zone candidate est recalée au pixel près ; on garde celle où l'on lit le plus de texte du jeu.
    """
    from .gbscreen import readability, box_alignment
    progress = progress or (lambda p, m: None)
    box, mask = textbox_template()
    progress(0.0, "Cadrage : lecture de la vidéo…")
    votes = []                      # [nombre, somme des zones] (pixels vidéo)
    keep = []                       # (score « boîte probable », image 640 px de large)
    Wv = None
    for k, (t, g, f) in enumerate(_sample_spread(path, minutes, width=1280)):
        H, W = g.shape
        Wv = W / f
        for r in textbox_boxes(g):
            r = np.array(r) / f
            for v in votes:
                if np.all(np.abs(v[1] / v[0] - r) <= 0.04 * r[2] + 3):
                    v[0] += 1
                    v[1] += r
                    if len(v[2]) < 3:
                        v[2].append((g, f, r))
                    break
            else:
                votes.append([1, r.copy(), [(g, f, r)]])
        # boîte de texte probable : grande zone claire par rapport à l'image elle-même (toutes palettes)
        lo, hi = np.percentile(g, 5), np.percentile(g, 95)
        light = float((g > lo + 0.7 * (hi - lo)).mean()) if hi - lo > 20 else 0.0
        small = cv2.resize(g, (640, int(round(H * 640 / W))), interpolation=cv2.INTER_AREA)
        keep.append((light, small))
        if len(keep) > 60:
            keep.sort(key=lambda x: -x[0])
            del keep[40:]
        if k % 40 == 0:
            progress(min(0.35, 0.35 * k / 640), "Cadrage : recherche de l'écran du jeu…")
    if Wv is None:
        return None, 0.0
    cands = []
    votes.sort(key=lambda v: -v[0])
    # un panneau fixe (splits, cadres du layout) vote à chaque image, la vraie boîte de texte seulement quand elle
    # est affichée : on regarde plus de zones, et c'est la ressemblance avec la vraie bordure qui tranche
    for n, acc, ims in votes[:12]:
        if n < 2:
            continue
        fits = []
        for g, f, r in ims:
            rr, sc_ = fit_textbox(g, tuple(np.array(r) * f), box, mask)
            if rr is not None:
                fits.append((sc_, tuple(v / f for v in rr)))
        if fits:
            sc_, rr = max(fits)
            if sc_ >= 0.45:
                cands.append((rr, sc_))
    # corrélation avec les tuiles (sans étirement, puis avec si rien de net) : inutile si la bordure a déjà
    # donné une zone sûre
    keep.sort(key=lambda x: -x[0])
    frames = [fr for _, fr in keep[:24]]
    ft = 640.0 / Wv
    sure = any(c >= 0.75 for _, c in cands)
    rect_t, sc = (None, max([c for _, c in cands] + [0.0])) if sure else _template_search(frames, ft, box, mask, progress)
    if not sure and sc < 0.6:
        r2, sc2 = _template_search(frames[:12], ft, box, mask, progress, aspects=(1.111, 1.333, 1.6, 1.778, 2.0, 0.9))
        if sc2 > sc:
            rect_t, sc = r2, sc2
    if rect_t is not None and sc >= 0.45:
        cands.append((tuple(float(x) for x in rect_t), sc))
    if not cands:
        return None, max(0.0, sc)
    # recalage et choix : la zone où l'on lit le plus de texte du jeu
    cands.sort(key=lambda x: -x[1])
    uniq = []
    for r, c in cands:
        if not any(all(abs(r[i] - u[0][i]) <= 0.01 * r[2] + 1 for i in range(4)) for u in uniq):
            uniq.append((r, c))
    best = None
    for k, (r, c) in enumerate(uniq[:4]):
        progress(0.4 + 0.55 * k / max(1, len(uniq[:4])), "Cadrage : recalage et vérification…")
        rr = refine_rect(path, r) if refine else tuple(r)
        try:
            chars, frac, _scale = readability(path, rr, samples=100)
            boxf = box_alignment(path, rr, samples=60)
        except Exception:
            chars, frac, boxf = 0.0, 0.0, 0.0
        # d'abord la boîte de texte à sa place exacte (arrondi : quelques images de plus ou de moins ne comptent
        # pas), puis la part d'images où l'on lit du texte, puis le nombre de lettres
        # sans boîte alignée nulle part, une bordure de boîte de texte nettement reconnue vaut mieux que quelques
        # « lettres » lues dans un décor (une zone minuscule sur un mur de briques se lit parfois en texte)
        key = (round(boxf * 20), c >= 0.75, round(frac * 20), chars)
        if os.environ.get("POKECHECK_DEBUG"):
            print("  candidat", tuple(round(v, 1) for v in r), "score", round(c, 2), "→ recalé",
                  tuple(round(v, 1) for v in rr), "boîte", round(boxf, 2), "lisibilité", round(chars, 2), round(frac, 2))
        if best is None or key > best[0]:
            best = (key, rr, c)
    (_b, _strong, _f, chars), rect, c = best
    frac = _f / 20
    conf = max(c, min(1.0, 0.5 + 2.5 * frac)) if frac > 0 else c * 0.5
    progress(1.0, "Cadrage terminé")
    return rect, float(conf)
