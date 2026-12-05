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

from .models import Finding, fix_frame, fmt_time, safe_crop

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
    size0 = (W, H) if W and H else None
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
            f = fix_frame(f, size0)
            crop = safe_crop(f, x0, y0, x1 - x0, y1 - y0) if f is not None else None
            if crop is None:
                i += 1
                continue
            g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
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


def _gb_at(cap, t, rect, size0):
    from .gbscreen import to_gb
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, f = cap.read()
    f = fix_frame(f, size0) if ok else None
    if f is None:
        return None
    return to_gb(f, rect).astype(np.int16) if rect else cv2.resize(
        cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (160, 144), interpolation=cv2.INTER_AREA).astype(np.int16)


def _tiles_diff(x, y) -> int:
    d = np.abs(x - y).reshape(18, 8, 20, 8).mean(axis=(1, 3))
    return int((d > 24).sum())


def content_differs(path_a, rect_a, path_b, rect_b, seg, pairs: int = 10) -> float:
    """Part des instants où l'écran du jeu diffère vraiment entre les deux passages (chiffres d'argent, de
    pièces, texte…). Une vraie copie donne 0 ; une routine répétée (achat de pièces en boucle) donne plus."""
    a0, a1, b0, b1 = seg[:4]
    ca, cb = cv2.VideoCapture(path_a), cv2.VideoCapture(path_b)
    sa = (int(ca.get(cv2.CAP_PROP_FRAME_WIDTH)), int(ca.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    sb = (int(cb.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cb.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    fps = cb.get(cv2.CAP_PROP_FPS) or 30
    diff = tot = 0
    for u in np.linspace(0.05, 0.95, pairs):
        ta, tb = a0 + u * (a1 - a0), b0 + u * (b1 - b0)
        x = _gb_at(ca, ta, rect_a, sa)
        if x is None:
            continue
        best = None
        for k in range(-3, 4):                 # la copie peut être décalée de quelques images
            y = _gb_at(cb, tb + k / fps, rect_b, sb)
            if y is not None:
                n = _tiles_diff(x, y)
                best = n if best is None else min(best, n)
        if best is not None:
            tot += 1
            diff += best >= 1
    ca.release()
    cb.release()
    return diff / tot if tot else 0.0


def _around_at(cap, t, rect, size0, width=192):
    """Image entière en gris réduite, avec la zone de jeu masquée (None si le jeu occupe presque tout)."""
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, f = cap.read()
    f = fix_frame(f, size0) if ok else None
    if f is None:
        return None
    H, W = f.shape[:2]
    k = width / W
    g = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (width, max(8, int(H * k))), interpolation=cv2.INTER_AREA)
    mask = np.ones(g.shape, bool)
    x, y, w, h = rect
    mask[max(0, int(y * k) - 3):int((y + h) * k) + 3, max(0, int(x * k) - 3):int((x + w) * k) + 3] = False
    if mask.mean() < 0.15:
        return None
    return g.astype(np.int16), mask


def surroundings_differ(path, rect, seg, pairs: int = 6):
    """Part des instants où le reste de l'image (timer, webcam, layout) diffère entre les deux passages, alors
    que le jeu est identique. Une vidéo recollée telle quelle donne 0 ; une séquence du jeu rejouée à
    l'identique (démarrage après un reset, cinématique) donne 1, car le timer et la webcam ont changé.
    None si on ne peut pas le savoir (vidéo sans rien autour du jeu)."""
    a0, a1, b0, b1 = seg[:4]
    cap = cv2.VideoCapture(path)
    size0 = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    diff = tot = 0
    for u in np.linspace(0.1, 0.9, pairs):
        x = _around_at(cap, a0 + u * (a1 - a0), rect, size0)
        y = _around_at(cap, b0 + u * (b1 - b0), rect, size0)
        if x is None or y is None or x[0].shape != y[0].shape:
            continue
        d = np.abs(x[0] - y[0])
        d[~x[1]] = 0
        hh, ww = (d.shape[0] // 8) * 8, (d.shape[1] // 8) * 8
        blocks = d[:hh, :ww].reshape(hh // 8, 8, ww // 8, 8).mean(axis=(1, 3))
        tot += 1
        diff += int((blocks > 20).sum()) >= 2
    cap.release()
    return diff / tot if tot else None


def classify_reuse(segs: list, path_a=None, rect_a=None, path_b=None, rect_b=None, same=False) -> list:
    """Ajoute à chaque segment un genre : « copy » (vraie copie possible), « routine » (boucle répétée) ou
    « replay » (même séquence du jeu, mais timer et webcam différents : rejouée, pas recollée)."""
    out = []
    for f in segs:
        kind = "copy"
        if same:
            # boucle : le même passage revient au moins 3 fois (il ressemble à plusieurs autres, avec
            # des écarts différents) ; une copie recollée n'apparaît que 2 fois
            def ov(p, q):
                return min(p[1], q[1]) - max(p[0], q[0]) > 1.0
            off = f[2] - f[0]
            mine = ((f[0], f[1]), (f[2], f[3]))
            for g in segs:
                if g is f or abs((g[2] - g[0]) - off) <= 2:
                    continue
                if any(ov(p, q) for p in mine for q in ((g[0], g[1]), (g[2], g[3]))):
                    kind = "routine"
                    break
        if kind == "copy" and path_a and path_b:
            try:
                if content_differs(path_a, rect_a, path_b, rect_b, f) >= 0.3:
                    kind = "routine"
            except Exception:
                pass
        if kind == "copy" and same and path_a and rect_a:
            try:
                r = surroundings_differ(path_a, rect_a, f)
                if r is not None and r >= 0.6:
                    kind = "replay"
            except Exception:
                pass
        out.append(tuple(f[:5]) + (kind,))
    return out


def early_route(segs: list, run_start: float) -> list:
    """Route 1 parcourue deux fois vers le nord au début de toute run (après le combat contre le rival, puis après le
    colis du Prof. Chen) : même chemin, même vitesse de marche, donc des images identiques sans aucun montage.
    Copie de moins de 40 s, les deux passages dans les 9 premières minutes de la run, 1 à 5 minutes d'écart."""
    out = []
    for f in segs:
        a0, a1, b0 = f[0], f[1], f[2]
        kind = f[5] if len(f) > 5 else "copy"
        if (kind == "copy" and a1 - a0 < 40 and 60 <= b0 - a0 <= 300
                and 0 <= a0 - run_start and b0 - run_start <= 540):
            f = tuple(f[:5]) + ("early_route",)
        out.append(f)
    return out


def reuse_findings(segs: list, other_name: str, same: bool) -> list:
    F = []
    routines = [f for f in segs if len(f) > 5 and f[5] == "routine"]
    segs = [f for f in segs if not (len(f) > 5 and f[5] == "routine")]
    if routines:
        F.append(Finding("vidéo", "reuse_routine", 0, "Passages répétés (routines)",
                         f"{len(routines)} passage(s) se ressemblent image par image mais l'écran change entre eux "
                         "(argent, pièces, texte) ou ils reviennent en boucle : achat en boucle, menus de PC… "
                         "Ce n'est pas une copie. Premier : " + ", ".join(fmt_time(f[0]) for f in routines[:5])
                         + ("…" if len(routines) > 5 else "") + ".", routines[0][0]))
    for f in segs:
        a0, a1, b0, b1, mov = f[:5]
        dur = a1 - a0
        sev = 3 if dur >= 30 else 2
        where = (f"plus loin dans la même vidéo ({fmt_time(b0)} → {fmt_time(b1)})" if same
                 else f"dans « {other_name} » ({fmt_time(b0)} → {fmt_time(b1)})")
        if len(f) > 5 and f[5] == "outside":
            F.append(Finding("vidéo", "reuse_outside", 0, "Séquence identique à un passage hors de la run",
                             f"{dur:.0f} s de jeu identiques image par image {where}, dont l'un est hors de la "
                             "run (essai avant, rediffusion après) : sans effet sur le résultat.", a0, a1))
            continue
        if len(f) > 5 and f[5] == "early_route":
            F.append(Finding("vidéo", "reuse_early_route", 0, "Même chemin parcouru deux fois (Route 1)",
                             f"{dur:.0f} s de jeu identiques image par image {where}, au début de la run : la Route 1 "
                             "est remontée deux fois vers Jadielle (après le rival, puis après le colis du Prof. Chen), "
                             "au même pas, ce qui donne les mêmes images sans montage.", a0, a1))
            continue
        if len(f) > 5 and f[5] == "replay":
            F.append(Finding("vidéo", "reuse_replay", 1, "Séquence fixe du jeu rejouée à l'identique",
                             f"{dur:.0f} s de jeu identiques image par image {where}, mais le timer et la webcam "
                             "ne sont pas les mêmes aux deux endroits : le jeu a rejoué la même séquence (démarrage "
                             "après un reset, même manip, cinématique), la vidéo n'a pas été recollée telle quelle. "
                             "Seul cas à vérifier : un jeu collé seul dans le layout.", a0, a1))
            continue
        F.append(Finding("vidéo", "reuse", sev, "Séquence de jeu identique à une autre",
                         f"{dur:.0f} s de jeu ({mov:.0f} s en mouvement) identiques image par image {where}. "
                         "Deux vraies tentatives n'ont pas le même RNG ni le même timing : vérifie les "
                         "rencontres, les PV et les dégâts à ces deux endroits.", a0, a1))
    return F
