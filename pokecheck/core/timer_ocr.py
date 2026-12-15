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


def calibrate(path: str, rect, cp_time: float, cp_value: float, seconds: float = 12.0, progress=None,
              offsets=(0,)) -> TimerModel:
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
        for off in offsets:           # valeur seulement approchée : décalages d'une seconde essayés
            r = _fit(sub, cp_time, cp_value + off, fps)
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


PLACES = (10.0, 60.0, 600.0, 3600.0)          # valeur d'un chiffre du timer : dizaines de s, minutes, dizaines de min, heures


def digit_jump(jump: float, tol: float = 0.15) -> bool:
    """Saut d'exactement k fois la valeur d'un chiffre (300.00 s = 5 minutes, 600 s…) : un chiffre mal lu, une coupure
    réelle ne tombe pas pile sur ces valeurs."""
    a = abs(jump)
    return any(p - tol <= a <= 9 * p + tol and abs(a - round(a / p) * p) < tol for p in PLACES)


def split_misreads(events: list, off=None):
    """Sépare les vrais sauts du timer des chiffres mal lus : saut d'une valeur de chiffre exacte, saut annulé par
    le saut suivant (aller-retour), ou petits sauts (< 1 s) alors que le décalage timer - vidéo revient à sa valeur de
    départ à la fin (rien n'a été retiré au total). Renvoie (vrais, mal lus)."""
    bad = set()
    for k, (_, _, j) in enumerate(events):
        if digit_jump(j):
            bad.add(k)
    for k in range(len(events) - 1):
        (_, a1, j1), (b0, _, j2) = events[k], events[k + 1]
        if k in bad or k + 1 in bad:
            continue
        if abs(j1 + j2) < 0.15 and b0 - a1 < 600:
            bad.update((k, k + 1))
    if off is not None and len(off) >= 20:
        n = max(5, len(off) // 10)
        net = float(np.median(off[-n:]) - np.median(off[:n]))
        kept = [e for k, e in enumerate(events) if k not in bad]
        if kept and abs(net) < 0.2 and all(abs(j) < 1 for _, _, j in kept):
            bad.update(range(len(events)))
        # les vrais sauts s'additionnent : leur somme vaut l'écart total timer - vidéo entre le début et la fin.
        # De grands sauts (31 min, 85 min…) qui dépassent cet écart sont des lectures fausses restées un moment.
        kept = sorted((k for k in range(len(events)) if k not in bad), key=lambda k: -abs(events[k][2]))
        total = sum(events[k][2] for k in kept)
        for k in kept:
            if total - net <= 30:
                break
            if events[k][2] > 60:
                bad.add(k)
                total -= events[k][2]
    return [e for k, e in enumerate(events) if k not in bad], [e for k, e in enumerate(events) if k in bad]


def final_time(t, v, claimed: float = 0.0) -> float:
    """Temps final affiché : fin de chaque passage où le timer tourne avec un décalage régulier par rapport à la
    vidéo (20 lectures ou plus), et valeurs figées longtemps (timer arrêté). Le plus proche du temps annoncé est gardé
    (le maximum sans temps annoncé) : une seule lecture fausse (« 20:02:27 » pour « 2:00:22 ») ne compte plus."""
    v = np.asarray(v, float)
    t = np.asarray(t, float)
    off = v - t
    cands = []
    start = 0
    for i in range(1, len(v) + 1):
        if i == len(v) or abs(off[i] - np.median(off[max(start, i - 9):i])) > 1.0:
            if i - start >= 20:
                cands.append(float(np.median(v[max(start, i - 5):i])))
            start = i
    vals, counts = np.unique(np.round(v, 2), return_counts=True)
    cands += [float(x) for x in vals[counts >= 20]]
    if not cands:
        return float(np.max(v))
    if claimed:
        return min(cands, key=lambda x: abs(x - claimed))
    return max(cands)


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
    events = []                                  # (t0, t1, saut)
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
            events.append((float(t[max(0, j - 1)]), float(t[j]), jump))
            i = j + W
            continue
        i += 1
    events, misread = split_misreads(events, off)
    for t0, t1, jump in events:
        if jump > 0:
            F.append(Finding("timer", "ocr_jump", 3 if jump > 0.6 else 2, "Le timer saute en avant",
                             f"Entre {fmt_time(t0)} et {fmt_time(t1)}, le timer avance de {jump:.2f} s de "
                             "plus que la vidéo (lecture automatique) : un morceau de vidéo a été retiré "
                             "à cet endroit.", t0, t1))
        else:
            F.append(Finding("timer", "ocr_back", 2, "Le timer prend du retard",
                             f"Entre {fmt_time(t0)} et {fmt_time(t1)}, le timer avance de {-jump:.2f} s de "
                             "moins que la vidéo : passage dupliqué, ralenti, ou timer en pause.", t0, t1))
    if misread:
        sizes = sorted({f"{abs(j):.2f}".rstrip("0").rstrip(".") for _, _, j in misread})
        F.append(Finding("timer", "ocr_misread", 0, "Sauts du timer dus à un chiffre mal lu",
                         f"{len(misread)} saut(s) du timer ignoré(s) ({', '.join(sizes[:6])} s) : un chiffre mal lu "
                         "(minutes, dizaines de minutes, dixièmes…) et non une coupure. Les sauts d'une valeur de "
                         "chiffre exacte ou qui reviennent en arrière juste après ne sont pas comptés.",
                         misread[0][0]))
    final = final_time(t, v, claimed)
    # instant où le timer s'arrête sur le temps final (seulement s'il colle au temps annoncé) : la run finit là
    t_stop = None
    if not claimed or abs(final - claimed) <= 10:
        hit = np.where(np.abs(v - final) < 0.06)[0]
        if len(hit):
            t_stop = float(t[hit[0]])
    F.append(Finding("timer", "ocr_summary", 0, "Lecture automatique du timer",
                     f"{len(readings)} lectures fiables. Temps final lu : {fmt_time(final)}."
                     + (" Le chiffre des heures n'était pas dans la zone lue : il a été déduit de la durée "
                        "de la vidéo." if hours_added else ""), t_stop))
    if claimed and abs(final - claimed) > 1.0:
        diff = abs(final - claimed)
        if diff <= 10:
            F.append(Finding("timer", "ocr_claimed", 1, "Petit écart avec le temps annoncé",
                             f"Le timer affiche {fmt_time(final)} à la fin, le temps annoncé est {fmt_time(claimed)} "
                             f"({diff:.2f} s d'écart) : souvent un retiming par les modérateurs."))
        elif misread:
            F.append(Finding("timer", "ocr_claimed", 1, "Temps final différent du temps annoncé (lecture douteuse)",
                             f"Le timer affiche {fmt_time(final)} à la fin, le temps annoncé est {fmt_time(claimed)}, "
                             "mais des chiffres du timer ont été mal lus sur cette vidéo : à vérifier à l'œil."))
        else:
            F.append(Finding("timer", "ocr_claimed", 2, "Temps final différent du temps annoncé",
                             f"Le timer affiche {fmt_time(final)} à la fin, le temps annoncé est {fmt_time(claimed)}."))
    return F


# --------------------------------------------------------------------------
# Timer trouvé et calibré sans aide (batch)
# --------------------------------------------------------------------------
def _overlaps(a, b, margin=0):
    return not (a[0] + a[2] + margin <= b[0] or b[0] + b[2] + margin <= a[0] or
                a[1] + a[3] + margin <= b[1] or b[1] + b[3] + margin <= a[1])


def _probe(cap, t: float, seconds: float, scale: float):
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    frames = []
    while len(frames) < seconds * fps:
        ok, f = cap.read()
        if not ok:
            break
        f = fix_frame(f)
        if f is None:
            continue
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        frames.append(cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
    return frames, fps


def _candidates(frames, fps, exclude):
    """Timers possibles dans un morceau de vidéo : chiffres qui changent à chaque image (centièmes, dixièmes)
    avec, juste à gauche, un chiffre qui change une fois par seconde. Retourne [(x, y, w, h, hauteur_chiffres)]."""
    st = np.stack(frames).astype(np.int16)
    d = np.abs(np.diff(st, axis=0)) > 22
    n, H, W = d.shape
    rate = d.mean(0)
    events = d.sum(0)
    keep = np.ones((H, W), bool)
    for (x, y, w, h) in exclude:
        keep[max(0, y - 4):y + h + 4, max(0, x - 4):x + w + 4] = False
    fast = ((rate > 0.15) & keep).astype(np.uint8)
    fast = cv2.dilate(fast, np.ones((3, 3), np.uint8))
    num, lab, stats, _ = cv2.connectedComponentsWithStats(fast, connectivity=8)
    secs = n / fps
    med = np.median(st, axis=0)
    out = []
    for k in range(1, num):
        x, y, w, h, a = stats[k]
        if not (0.008 * H <= h <= 0.15 * H) or w > 0.3 * W or a < 6:
            continue
        # bande des chiffres : les décimales sont souvent plus petites, en bas du chiffre principal
        b0, b1 = max(0, int(y + h - 2.2 * h)), min(H, int(y + h + 0.4 * h))
        l0 = max(0, int(x - 6 * h))
        band_ev = events[b0:b1, l0:x]
        band_keep = keep[b0:b1, l0:x]
        tick = (band_ev >= 1) & (band_ev <= secs + 2) & (rate[b0:b1, l0:x] < 0.15) & band_keep
        if tick.sum() < 4:
            continue
        cols = np.where(tick.any(axis=0))[0]
        # le chiffre des secondes change à intervalle d'une seconde
        sub = d[:, b0:b1, l0:x][:, tick]
        series = sub.sum(axis=1)
        if series.max() <= 0:
            continue
        ev_frames = np.where(series > 0.3 * series.max())[0]
        starts = [f for i, f in enumerate(ev_frames) if i == 0 or f - ev_frames[i - 1] > 3]
        gaps = np.diff(starts) / fps
        if len(gaps) == 0 or not np.all(np.abs(gaps - np.round(gaps)) < 0.15) or np.any(np.round(gaps) < 1):
            continue
        tx0 = l0 + int(cols.min())
        # chiffres fixes plus à gauche (minutes, heures) : on suit l'encre tant que les trous restent courts
        band = med[b0:b1]
        kcols = keep[b0:b1].all(axis=0)
        bg = np.median(band[:, kcols]) if kcols.any() else np.median(band)
        ink = (np.abs(band - bg) > 40) & keep[b0:b1]
        colink = ink.sum(axis=0) >= 2
        trows = np.where(ink[:, tx0:x + w].any(axis=1))[0]
        dh = (trows.max() - trows.min() + 1) if len(trows) else h
        x0 = tx0
        gap = 0
        c = tx0 - 1
        while c >= max(0, tx0 - int(6 * dh)) and keep[b0:b1, c].all():
            if colink[c]:
                x0, gap = c, 0
            else:
                gap += 1
                if gap > 0.9 * dh:
                    break
            c -= 1
        x1 = x + w
        # hauteur : la ligne d'encre qui contient les chiffres qui défilent, sans la ligne du dessus ou du dessous
        # (timer du segment, « PB », « Best ») séparée par une rangée vide
        rowink = ink[:, tx0:x1].sum(axis=1) >= 1
        r0, r1 = y - b0, y + h - 1 - b0
        while r0 > 0 and (rowink[r0 - 1] or (r0 > 1 and rowink[r0 - 2])):
            r0 -= 1
        while r1 < len(rowink) - 1 and (rowink[r1 + 1] or (r1 < len(rowink) - 2 and rowink[r1 + 2])):
            r1 += 1
        y0, y1 = b0 + r0, b0 + r1 + 1
        hd = y1 - y0
        m = max(2, int(0.25 * hd))
        out.append((max(0, x0 - m), max(0, y0 - m), min(W, x1 + m) - max(0, x0 - m),
                    min(H, y1 + m) - max(0, y0 - m), hd))
    # les centièmes et les dixièmes donnent chacun une zone : réunies quand elles se recouvrent
    merged = []
    for c in sorted(out, key=lambda c: -c[2] * c[3]):
        for i, m_ in enumerate(merged):
            vo = min(c[1] + c[3], m_[1] + m_[3]) - max(c[1], m_[1])
            if _overlaps(c, m_) and vo >= 0.6 * min(c[3], m_[3]):        # même ligne de chiffres
                x0_, y0_ = min(c[0], m_[0]), min(c[1], m_[1])
                x1_, y1_ = max(c[0] + c[2], m_[0] + m_[2]), max(c[1] + c[3], m_[1] + m_[3])
                merged[i] = (x0_, y0_, x1_ - x0_, y1_ - y0_, max(c[4], m_[4]))
                break
        else:
            merged.append(c)
    return merged


def find_timer(path: str, exclude=(), duration: float = 0.0, probe_s: float = 4.0):
    """Zone du timer LiveSplit, trouvée seule : là où des chiffres défilent au rythme de la vidéo, hors de l'écran
    du jeu et de la webcam. Le plus grand des timers trouvés (le timer principal, pas celui du segment)."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return None
    Wf = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    duration = duration or (cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps)
    scale = min(1.0, 960 / max(Wf, 1))
    excl = [tuple(int(round(v * scale)) for v in r) for r in exclude if r]
    found = []
    for frac in (0.3, 0.5, 0.7):
        frames, fps = _probe(cap, duration * frac, probe_s, scale)
        if len(frames) > fps * 2:
            found.append(_candidates(frames, fps, excl))
    cap.release()
    # zone vue au même endroit dans au moins deux morceaux de la vidéo
    best = None
    for i, cands in enumerate(found):
        for c in cands:
            votes = 1 + sum(any(_iou(c, o) > 0.4 for o in other) for j, other in enumerate(found) if j != i)
            key = (votes >= 2, c[4], votes)
            if votes >= 2 and (best is None or key > best[0]):
                best = (key, c)
    if best is None:
        return None
    x, y, w, h, _hd = best[1]
    return tuple(int(round(v / scale)) for v in (x, y, w, h))


def _iou(a, b):
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / float(a[2] * a[3] + b[2] * b[3] - inter or 1)


def _changes(cap, rect, t: float, gap: float = 1.1) -> Optional[bool]:
    """Le contenu de la zone change-t-il entre t et t + gap ? (un timer qui tourne change toujours)"""
    x, y, w, h = rect
    crops = []
    for tt in (t, t + gap):
        cap.set(cv2.CAP_PROP_POS_MSEC, tt * 1000)
        ok, f = cap.read()
        f = fix_frame(f) if ok else None
        c = safe_crop(f, x, y, w, h) if f is not None else None
        if c is None:
            return None
        crops.append(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).astype(np.int16))
    return float((np.abs(crops[0] - crops[1]) > 40).mean()) > 0.004


def _scan_stop(cap, rect, start, end, step):
    t, last_run, still = start, None, 0
    while t < end:
        c = _changes(cap, rect, t)
        if c:
            last_run, still = t, 0
        elif c is False and last_run is not None:
            still += 1
            if still * step >= 8 and still >= 3:
                break
        t += step
    stopped = last_run is not None and (still * step >= 8 or end - last_run > 8)
    return last_run if stopped else None


def find_stop(path: str, rect, start: float, end: float) -> Optional[float]:
    """Dernier instant (à 1 s près) où le timer tourne avant de s'arrêter pour de bon (fin de la run). Recherche
    grossière sur les longues fins de vidéo, puis seconde par seconde autour de l'arrêt trouvé."""
    cap = cv2.VideoCapture(path)
    step = max(1.0, (end - start) / 400)
    last = _scan_stop(cap, rect, start, end, step)
    if last is not None and step > 1.0:
        last = _scan_stop(cap, rect, last, min(end, last + step + 10), 1.0) or last
    cap.release()
    return last


def readings_consistent(readings: list, every_s: float = 0.5) -> bool:
    """Lecture plausible : la plupart des valeurs avancent au rythme de la vidéo (décalage presque constant)."""
    if len(readings) < 20:
        return False
    t = np.array([r[0] for r in readings])
    v = np.array([r[1] for r in readings])
    dt, dv = np.diff(t), np.diff(v)
    running = np.abs(dv - dt) < 0.3                  # le timer avance comme la vidéo
    stopped = np.abs(dv) < 0.02                      # timer arrêté (avant le départ, après la fin)
    # (un morceau coupé ne casse qu'une paire de lectures : c'est ce qu'on cherche ensuite)
    return int(running.sum()) >= 20 and float((running | stopped).mean()) >= 0.8


def _duration(path):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    d = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    cap.release()
    return d


def stop_anchor(path, rect, duration: float, claimed: float):
    """Point de repère : là où le timer s'arrête, il affiche le temps annoncé (à quelques secondes près)."""
    if not claimed or duration <= claimed:
        return None
    stop = find_stop(path, rect, max(0.0, claimed - 30), duration - 1.5)
    return (stop, claimed - 1.0, 3) if stop is not None else None


def read_with_anchors(path, rect, anchors, progress=None):
    """Calibre le timer sur le premier repère qui marche et le lit. Retourne (lectures, note)."""
    last_err = "pas de point de repère pour le timer"
    for cp_t, approx, spread in anchors:
        try:
            model = calibrate(path, rect, cp_t, approx, offsets=range(-int(spread), int(spread) + 1))
        except Exception as e:
            last_err = str(e)
            continue
        reads = read_timer(path, rect, model, progress=progress)
        if readings_consistent(reads):
            return reads, ""
        last_err = "lecture du timer incohérente"
    return [], last_err


def auto_timer(path: str, exclude=(), duration: float = 0.0, claimed: float = 0.0, anchors=(), progress=None):
    """Trouve le timer, le calibre et le lit sans aide. anchors : [(instant, valeur approchée, écart en s)] ;
    la fin du timer (arrêté au temps annoncé) est essayée d'abord. Retourne (zone, lectures, note) ; zone None
    si rien de fiable."""
    duration = duration or _duration(path)
    rect = find_timer(path, exclude, duration)
    if rect is None:
        return None, [], "aucun timer trouvé"
    a = stop_anchor(path, rect, duration, claimed)
    reads, note = read_with_anchors(path, rect, ([a] if a else []) + list(anchors), progress)
    return (rect, reads, "") if reads else (None, [], note)
