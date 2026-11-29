"""Lecture automatique du timer LiveSplit, quelle que soit la police.

Principe : à partir d'UN point de contrôle (valeur du timer lue à la main à un
instant donné), on sait ce que le timer affiche pendant les secondes qui suivent
(valeur + temps écoulé). On découpe les chiffres de ces images et on apprend la
forme de chaque chiffre (0 à 9) directement dans la vidéo. Ensuite on lit le
timer sur toute la run et on compare à la durée réelle de la vidéo : un saut du
timer par rapport à la vidéo = un morceau coupé.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from .models import Finding, fix_frame, fmt_time, safe_crop

GW, GH = 20, 28


@dataclass
class Glyph:
    x: int
    h: int
    img: np.ndarray
    small: bool = False


def _prep(gray_crop: np.ndarray) -> np.ndarray:
    h = gray_crop.shape[0]
    if h < 48:
        s = 48 / h
        gray_crop = cv2.resize(gray_crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    _, b = cv2.threshold(gray_crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if (b > 0).mean() > 0.5:
        b = 255 - b
    return b


def _norm(mask: np.ndarray) -> np.ndarray:
    h, w = mask.shape
    s = (GH - 2) / max(h, 1)
    nw = max(1, min(GW, int(round(w * s))))
    r = cv2.resize(mask, (nw, GH - 2), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    out = np.zeros((GH, GW), np.float32)
    x0 = (GW - nw) // 2
    out[1:GH - 1, x0:x0 + nw] = r
    v = out - out.mean()
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def segment(gray_crop: np.ndarray) -> list:
    """Chiffres du timer, de gauche à droite (séparateurs « : » et « . » ignorés)."""
    b = _prep(gray_crop)
    H, W = b.shape
    num, lab, stats, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    comps = []
    for k in range(1, num):
        x, y, w, h, a = stats[k]
        if a < 6 or h >= H - 1 or w >= W * 0.5:
            continue  # bruit ou cadre
        comps.append((x, y, w, h, k))
    if not comps:
        return []
    maxh = max(c[3] for c in comps)
    digits = [c for c in comps if c[3] >= 0.45 * maxh]
    # fusionne les morceaux d'un même chiffre (chevauchement horizontal)
    digits.sort(key=lambda c: c[0])
    merged = []
    for c in digits:
        if merged and c[0] < merged[-1][0] + merged[-1][2] * 0.6:
            x0, y0, w0, h0, ks = merged[-1]
            x1, y1 = min(x0, c[0]), min(y0, c[1])
            x2, y2 = max(x0 + w0, c[0] + c[2]), max(y0 + h0, c[1] + c[3])
            merged[-1] = (x1, y1, x2 - x1, y2 - y1, ks + [c[4]])
        else:
            merged.append((c[0], c[1], c[2], c[3], [c[4]]))
    out = []
    for x, y, w, h, ks in merged:
        m = np.isin(lab[y:y + h, x:x + w], ks).astype(np.uint8) * 255
        out.append(Glyph(x, h, _norm(m)))
    big = max(g.h for g in out)
    for g in out:
        g.small = g.h < 0.82 * big
    return out


def digits_for(value: float, decimals: int, minfmt: int = 0) -> str:
    """Chiffres affichés par LiveSplit pour une valeur (tronquée).
    minfmt (sous 1 h) : 0 = « 5.23 », 1 = « 0:05.23 », 2 = « 00:05.23 »."""
    v = max(0.0, value)
    cs = int(v * 100 + 1e-6)
    sec_total = cs // 100
    frac = f"{cs % 100:02d}"[:decimals] if decimals else ""
    h, rem = divmod(sec_total, 3600)
    m, s = divmod(rem, 60)
    if h:
        base = f"{h}{m:02d}{s:02d}"
    elif minfmt == 2:
        base = f"{m:02d}{s:02d}"
    elif m or minfmt == 1:
        base = f"{m}{s:02d}"
    else:
        base = f"{s}"
    return base + frac


def parse_digits(d: str, decimals: int) -> Optional[float]:
    if not d or len(d) <= decimals:
        return None
    frac = d[len(d) - decimals:] if decimals else ""
    ip = d[:len(d) - decimals] if decimals else d
    s = int(ip[-2:])
    m = int(ip[-4:-2]) if len(ip) > 2 else 0
    h = int(ip[:-4]) if len(ip) > 4 else 0
    if s >= 60 or m >= 60:
        return None
    return h * 3600 + m * 60 + s + (int(frac) / 10 ** decimals if frac else 0)


@dataclass
class TimerModel:
    templates: dict = field(default_factory=dict)   # (chiffre, petit) -> image moyenne normalisée
    samples: dict = field(default_factory=dict)     # (chiffre, petit) -> échantillons (k, GH*GW)
    decimals: int = 2
    minfmt: int = 0         # affichage des minutes sous 1 h (voir digits_for)
    quality: float = 0.0

    def classify(self, g: Glyph):
        """Plus proche voisin parmi tous les échantillons appris."""
        best, bc = None, -2.0
        v = g.img.ravel()
        src = self.samples or {k: t.ravel()[None, :] for k, t in self.templates.items()}
        for (d, small), arr in src.items():
            if small != g.small and (d, g.small) in src:
                continue
            c = float((arr @ v).max())
            if c > bc:
                best, bc = d, c
        return best, bc


def calibrate(path: str, rect, cp_time: float, cp_value: float, seconds: float = 12.0, progress=None) -> TimerModel:
    """Apprend les chiffres autour d'un point de contrôle.

    On essaie une fenêtre après, une avant et une centrée sur le point de contrôle, et on garde
    la plus cohérente : si une coupure tombe dans une fenêtre, ses étiquettes deviennent fausses
    et elle est écartée automatiquement.
    """
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    x, y, w, h = rect
    start = max(0.0, cp_time - seconds - 1)
    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t > cp_time + seconds + 1:
            break
        crop = safe_crop(f, x, y, w, h) if fix_frame(f) is not None else None
        g = segment(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)) if crop is not None else None
        if g:
            frames.append((t, g))
    cap.release()
    if len(frames) < fps * 3:
        raise RuntimeError("Pas assez d'images lisibles autour du point de contrôle du timer")

    windows = [(cp_time - 0.5, cp_time + seconds), (cp_time - seconds, cp_time + 0.5),
               (cp_time - seconds / 2, cp_time + seconds / 2)]
    best = None
    for lo, hi in windows:
        sub = [fr for fr in frames if lo <= fr[0] <= hi][::2]
        if len(sub) < fps:
            continue
        r = _fit(sub, cp_time, cp_value, fps)
        if r and (best is None or r[0] > best[0]):
            best = r
    if best is None:
        raise RuntimeError("Impossible de faire correspondre les chiffres du timer avec la valeur donnée. "
                           "Vérifie la zone du timer et la valeur du point de contrôle.")
    smp = {}
    for key, imgs in best[4].items():
        mean = best[3][key]
        imgs = [im for im in imgs if float((im * mean).sum()) > 0.8] or imgs   # écarte les étiquettes douteuses
        idx = np.linspace(0, len(imgs) - 1, min(len(imgs), 60)).astype(int)
        smp[key] = np.stack([imgs[i].ravel() for i in idx])
    model = TimerModel(best[3], smp, best[1], best[2], best[0])
    present = {d for d, _ in model.templates}
    if len(present) < 10:
        missing = sorted(set("0123456789") - present)
        raise RuntimeError(f"Chiffres pas encore vus pendant la calibration : {', '.join(missing)}. "
                           "Choisis un point de contrôle où le timer tourne pendant au moins 12 s.")
    return model


def _fit(frames, cp_time, cp_value, fps):
    best = None
    step = 1 / fps
    for decimals in (2, 1, 0):
        for lead in (0, 1, 2):
            for k in range(-int(0.6 * fps), int(0.6 * fps) + 1):
                delta = k * step
                samples = {}
                used = 0
                for t, glyphs in frames:
                    s = digits_for(cp_value + (t - cp_time) + delta, decimals, lead)
                    if len(s) != len(glyphs):
                        continue
                    used += 1
                    for ch, gl in zip(s, glyphs):
                        samples.setdefault((ch, gl.small), []).append(gl.img)
                if used < len(frames) * 0.6:
                    continue
                score, n, tmpl = 0.0, 0, {}
                for key, imgs in samples.items():
                    m = np.mean(imgs, axis=0)
                    nn = np.linalg.norm(m)
                    m = m / nn if nn else m
                    tmpl[key] = m
                    score += float(np.sum([(m * im).sum() for im in imgs]))
                    n += len(imgs)
                score = score / max(n, 1) * (used / len(frames))
                if best is None or score > best[0]:
                    best = (score, decimals, lead, tmpl, samples)
    return best


def read_timer(path: str, rect, model: TimerModel, every_s: float = 0.5, progress=None, cancel=lambda: False):
    """Lit le timer toutes les `every_s` secondes. Retourne [(t_vidéo, valeur, confiance)]."""
    progress = progress or (lambda p, m: None)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    x, y, w, h = rect
    step = max(1, int(round(every_s * fps)))
    size0 = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    out = []
    i = 0
    while True:
        if cancel():
            break
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, f = cap.retrieve()
            f = fix_frame(f, size0) if ok else None
            crop = safe_crop(f, x, y, w, h) if f is not None else None
            if crop is not None:
                t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                glyphs = segment(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY))
                if glyphs:
                    s, conf = "", 1.0
                    for gl in glyphs:
                        d, c = model.classify(gl)
                        s += d or "?"
                        conf = min(conf, c)
                    if "?" not in s and conf > 0.7:
                        v = parse_digits(s, model.decimals)
                        if v is not None:
                            out.append((t, v, conf))
        i += 1
        if i % 3000 == 0:
            progress(i / n if n else 0, f"Lecture du timer {fmt_time(i / fps)}")
    cap.release()
    return out


def analyze_readings(readings: list, every_s: float = 0.5, claimed: float = 0.0) -> list:
    F = []
    if len(readings) < 10:
        return [Finding("timer", "ocr_few", 0, "Timer illisible sur la majorité de la vidéo",
                        f"Seulement {len(readings)} lecture(s) fiables.")]
    t = np.array([r[0] for r in readings])
    v = np.array([r[1] for r in readings])
    # chiffre des heures hors de la zone lue (« 57:06 » au lieu de « 1:57:06 ») : le décalage timer - vidéo
    # est presque constant, on rajoute les heures manquantes quand la lecture a une heure de retard
    hours_added = 0
    if v.max() < 3600 and t.max() > 3300:
        d = v - t
        base = float(np.median(((d[t < 3000] if (t < 3000).sum() >= 5 else d) + 1800) % 3600 - 1800))
        k = np.round((t + base - v) / 3600).clip(0, 20)
        v = v + 3600 * k
        hours_added = int(k.max())
    off = v - t
    k = 5
    pad = np.pad(v, k // 2, mode="edge")
    v_f = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1)
    running = np.zeros(len(v), bool)
    running[1:] = np.diff(v_f) > 0.05

    def stable(win):
        m = np.median(win)
        return (np.abs(win - m) < 0.15).sum() >= len(win) - 1, m

    W = 5
    i = W
    while i <= len(off) - W:
        ok_b, mb = stable(off[i - W:i])
        ok_a, ma = stable(off[i:i + W])
        jump = float(ma - mb)
        if ok_b and ok_a and abs(jump) > 0.3 and running[i - W + 1:i + W].mean() > 0.7:
            # instant exact : première lecture qui colle au nouveau décalage
            j = i
            for jj in range(i - W + 1, i + W):
                if abs(off[jj] - ma) < 0.15:
                    j = jj
                    break
            t0, t1 = float(t[max(0, j - 1)]), float(t[j])
            if jump > 0:
                F.append(Finding("timer", "ocr_jump", 3 if jump > 0.6 else 2, "Le timer saute en avant",
                                 f"Entre {fmt_time(t0)} et {fmt_time(t1)}, le timer avance de {jump:.2f} s de "
                                 "plus que la vidéo (lecture automatique) : un morceau de vidéo a été retiré "
                                 "à cet endroit.", t0, t1))
            else:
                F.append(Finding("timer", "ocr_back", 2, "Le timer prend du retard",
                                 f"Entre {fmt_time(t0)} et {fmt_time(t1)}, le timer avance de {-jump:.2f} s de "
                                 "moins que la vidéo : passage dupliqué, ralenti, ou timer en pause.", t0, t1))
            i = j + W
            continue
        i += 1
    final = float(np.max(v_f))
    F.append(Finding("timer", "ocr_summary", 0, "Lecture automatique du timer",
                     f"{len(readings)} lectures fiables. Temps final lu : {fmt_time(final)}."
                     + (" Le chiffre des heures n'était pas dans la zone lue : il a été déduit de la durée "
                        "de la vidéo." if hours_added else "")))
    if claimed and abs(final - claimed) > 1.0:
        diff = abs(final - claimed)
        if diff <= 10:
            F.append(Finding("timer", "ocr_claimed", 1, "Petit écart avec le temps annoncé",
                             f"Le timer affiche {fmt_time(final)} à la fin, le temps annoncé est {fmt_time(claimed)} "
                             f"({diff:.2f} s d'écart) : souvent un retiming par les modérateurs."))
        else:
            F.append(Finding("timer", "ocr_claimed", 2, "Temps final différent du temps annoncé",
                             f"Le timer affiche {fmt_time(final)} à la fin, le temps annoncé est {fmt_time(claimed)}."))
    return F
