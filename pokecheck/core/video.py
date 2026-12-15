"""Analyse image par image d'une vidéo de speedrun.

Signaux mesurés à chaque image :
  - jeu     : différence avec l'image précédente dans la zone de jeu
  - webcam  : idem dans la zone webcam (une coupure fait sauter la webcam)
  - timer   : idem dans la zone du timer LiveSplit
  - overlay : décalage sub-pixel (corrélation de phase) des zones fixes de
              l'overlay par rapport au début -> signature de l'affaire Jadiwi
  - netteté : netteté des zones fixes (une portion ré-encodée change de netteté)
  - image entière : images dupliquées / gelées
  - horodatage : trous dans les timestamps (images manquantes)
Les événements de plusieurs signaux qui tombent au même instant sont
regroupés : c'est la meilleure piste pour trouver un splice.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional

import cv2
import numpy as np

from .models import Finding, Regions, fix_frame, fmt_time

ProgressCb = Callable[[float, str], None]


# --------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------
def _clip_rect(rect, w, h):
    if not rect:
        return None
    x, y, rw, rh = [int(round(v)) for v in rect]
    x = max(0, min(x, w - 1))
    y = max(0, min(y, h - 1))
    rw = max(1, min(rw, w - x))
    rh = max(1, min(rh, h - y))
    if rw < 4 or rh < 4:
        return None
    return (x, y, rw, rh)


def _crop(img, rect):
    x, y, w, h = rect
    return img[y:y + h, x:x + w]


def robust_z(x: np.ndarray, block: int, floor: float = 0.5) -> np.ndarray:
    """z-score robuste (médiane / MAD) calculé par blocs glissants."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    z = np.zeros(n)
    if n == 0:
        return z
    block = max(16, int(block))
    for start in range(0, n, block):
        lo = max(0, start - block)
        hi = min(n, start + 2 * block)
        win = x[lo:hi]
        med = np.median(win)
        mad = np.median(np.abs(win - med)) * 1.4826
        mad = max(mad, floor)
        z[start:start + block] = (x[start:start + block] - med) / mad
    return z


def median_filter_1d(x: np.ndarray, k: int) -> np.ndarray:
    if len(x) < k or k < 3:
        return np.asarray(x, dtype=np.float64)
    k = k | 1
    pad = k // 2
    xp = np.pad(np.asarray(x, dtype=np.float64), pad, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(xp, k)
    return np.median(win, axis=1)


def segments(mask: np.ndarray, min_len: int = 1, max_gap: int = 0):
    """Indices (début, fin_exclue) des segments True."""
    out = []
    n = len(mask)
    i = 0
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            out.append([i, j])
            i = j
        else:
            i += 1
    if max_gap > 0 and out:
        merged = [out[0]]
        for s, e in out[1:]:
            if s - merged[-1][1] <= max_gap:
                merged[-1][1] = e
            else:
                merged.append([s, e])
        out = merged
    return [(s, e) for s, e in out if e - s >= min_len]


# --------------------------------------------------------------------------
# Détection automatique des zones
# --------------------------------------------------------------------------
def auto_detect_regions(path: str, samples: int = 80) -> Regions:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError("Impossible d'ouvrir la vidéo")
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    sw = 320
    scale = sw / W
    sh = int(round(H * scale))
    frames = []
    idxs = np.linspace(n * 0.03, max(n * 0.97 - 1, 1), samples).astype(int) if n > samples else range(n)
    for i in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        f = fix_frame(f) if ok else None
        if f is None:
            continue
        g = cv2.cvtColor(cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        frames.append(g.astype(np.float32))
    cap.release()
    regions = Regions()
    if len(frames) < 5:
        return regions
    stack = np.stack(frames)
    std = stack.std(axis=0)
    mean = stack.mean(axis=0)
    gx = cv2.Sobel(mean, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(mean, cv2.CV_32F, 0, 1)
    grad = np.sqrt(gx * gx + gy * gy)
    kernel = np.ones((5, 5), np.uint8)

    def comps(mask):
        mask = cv2.morphologyEx(mask.astype(np.uint8) * 255, cv2.MORPH_CLOSE, kernel)
        num, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        res = []
        for k in range(1, num):
            x, y, w, h, area = stats[k]
            if area >= 0.003 * sw * sh:
                res.append((x, y, w, h, area))
        return sorted(res, key=lambda c: -c[4])

    def to_orig(c):
        x, y, w, h = c[:4]
        return (int(x / scale), int(y / scale), int(w / scale), int(h / scale))

    active = comps(std > 22)
    best, best_score = None, -1
    for c in active:
        x, y, w, h, area = c
        ar = w / max(h, 1)
        fit = min(abs(ar - r) for r in (10 / 9, 3 / 2, 4 / 3))
        fill = area / max(w * h, 1)
        score = area * fill * (1.0 if fit < 0.15 else 0.4)
        if score > best_score:
            best, best_score = c, score
    if best:
        regions.game = to_orig(best)
        # une webcam a une forme d'image (4:3, 16:9, carré) : une colonne étroite, ce sont des splits
        rest = [c for c in active if c is not best and c[4] > 0.01 * sw * sh and 0.9 <= c[2] / max(c[3], 1) <= 2.0]
        if rest:
            regions.webcam = to_orig(rest[0])

    static = comps((std < 3.0) & (grad > 25))
    used = [regions.game, regions.webcam]

    def overlaps(a, b):
        if not b:
            return False
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)

    for c in static:
        r = to_orig(c)
        x, y, w, h = r
        w, h = min(w, 480), min(h, 240)
        r = (x, y, w, h)
        if w < 24 or h < 16 or any(overlaps(r, u) for u in used):
            continue
        cx, cy, cw, ch = c[:4]
        if (std[cy:cy + ch, cx:cx + cw] > 8).mean() > 0.01:
            continue  # contient des éléments qui bougent (timer, splits…)
        regions.overlays.append(r)
        used.append(r)
        if len(regions.overlays) >= 2:
            break
    return regions


# --------------------------------------------------------------------------
# Analyse
# --------------------------------------------------------------------------
@dataclass
class VideoResult:
    path: str
    fps: float
    frame_count: int
    duration: float
    width: int
    height: int
    times: np.ndarray = field(repr=False, default=None)
    metrics: dict = field(repr=False, default_factory=dict)
    findings: list = field(default_factory=list)
    events: list = field(default_factory=list)   # (t, signal, force)
    cancelled: bool = False


def limit_flood(findings: list, duration: float) -> list:
    """Si un même type d'indice revient sans arrêt, c'est un problème de réglage, pas de la run."""
    from collections import defaultdict
    by = defaultdict(list)
    for f in findings:
        by[f.kind].append(f)
    hours = max(duration / 3600, 1e-6)
    out = []
    for kind, lst in by.items():
        # une run truquée a quelques coupures, pas des dizaines : seuil plus bas pour les coupures
        limit = max(4, int(hours * 2)) if kind == "splice" else max(8, int(hours * 12))
        strong = [f for f in lst if f.severity >= 1]
        if len(strong) > limit:
            for f in lst:
                f.severity = 0
            out.extend(lst[:10])
            out.append(Finding("vidéo", "flood", 0, f"Indice « {lst[0].title} » beaucoup trop fréquent",
                               f"{len(lst)} occurrences ({len(lst) / hours:.0f} par heure). Une "
                               "vraie run truquée n'en a que quelques-unes : c'est presque sûrement une zone mal "
                               "réglée ou une vidéo très compressée. Ces indices ont été mis en « Info » ; corrige "
                               "les zones et relance l'analyse."))
        else:
            out.extend(lst)
    return out


def uniform_screens(times, flat, mean) -> list:
    """Passages où l'écran du jeu est uni (noir ou blanc) : [début, durée, « noir »/« blanc »/« gris »].
    Dans le jeu, ces écrans (portes, escaliers, Vol, entrée en combat, flash du menu) durent toujours à peu près
    le même temps : on les garde pour comparer, d'une run à l'autre, les durées de chaque sorte de transition
    (un raccord caché dans un écran noir le rallonge ou le raccourcit)."""
    times, flat, mean = list(times), list(flat), list(mean)
    if not times or not mean:
        return []
    lv = [m for m in mean if m >= 0]
    if not lv:
        return []
    dark, light = float(np.percentile(lv, 1)), float(np.percentile(lv, 99))
    out, i, n = [], 0, min(len(times), len(flat), len(mean))
    while i < n:
        if not flat[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and flat[j + 1] and abs(mean[j + 1] - mean[i]) < 12:
            j += 1
        m = mean[i]
        color = "noir" if abs(m - dark) < 25 else ("blanc" if abs(m - light) < 25 else "gris")
        dur = times[j] - times[i] + (times[1] - times[0] if n > 1 else 0)
        if dur >= 0.05:
            out.append([round(times[i], 3), round(dur, 3), color])
        i = j + 1
    return out


class VideoAnalyzer:
    def __init__(self, path: str, regions: Regions, analyze_audio: bool = True):
        self.path = path
        self.regions = regions
        self.analyze_audio = analyze_audio
        self._cancel = False

    def cancel(self):
        self._cancel = True

    # ------------------------------------------------------------------
    def run(self, progress: Optional[ProgressCb] = None) -> VideoResult:
        progress = progress or (lambda p, m: None)
        cap = cv2.VideoCapture(self.path)
        if not cap.isOpened():
            raise RuntimeError("Impossible d'ouvrir la vidéo : " + self.path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        if fps <= 1 or fps > 240:
            fps = 30.0
        n_est = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        reg = self.regions
        game = _clip_rect(reg.game, W, H)
        cam = _clip_rect(reg.webcam, W, H)
        timer = _clip_rect(reg.timer, W, H)
        overlays = [r for r in (_clip_rect(o, W, H) for o in reg.overlays) if r]

        # préparation corrélation de phase
        ov_state = []
        for r in overlays:
            x, y, w, h = r
            s = min(1.0, 384.0 / max(w, h))
            size = (max(16, int(w * s)), max(16, int(h * s)))
            ov_state.append({"rect": r, "scale": s, "size": size,
                             "win": cv2.createHanningWindow(size, cv2.CV_32F), "ref": None})

        times, d_game, d_cam, d_timer, d_full = [], [], [], [], []
        g_flat = []          # écran du jeu uni (noir ou blanc : fondu, porte, flash de menu)
        g_mean = []          # luminosité moyenne de l'écran du jeu
        ov_dx = [[] for _ in overlays]
        ov_dy = [[] for _ in overlays]
        ov_resp = [[] for _ in overlays]
        ov_sharp = [[] for _ in overlays]
        ov_diff = [[] for _ in overlays]
        prev = {}
        i = 0
        while True:
            if self._cancel:
                break
            ok, frame = cap.read()
            if not ok:
                break
            frame = fix_frame(frame, (W, H))
            if frame is None:            # image vide : on l'ignore au lieu de planter
                i += 1
                continue
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            times.append(t)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            def diff_of(name, rect, size):
                if rect is None:
                    return 0.0
                c = cv2.resize(_crop(gray, rect), size, interpolation=cv2.INTER_AREA).astype(np.float32)
                p = prev.get(name)
                prev[name] = c
                if p is None:
                    return 0.0
                return float(cv2.absdiff(c, p).mean())

            d_game.append(diff_of("game", game, (160, 144)))
            g_flat.append(bool(game is not None and prev.get("game") is not None and prev["game"].std() < 6.0))
            g_mean.append(float(prev["game"].mean()) if game is not None and prev.get("game") is not None else -1.0)
            d_cam.append(diff_of("cam", cam, (96, 72)))
            d_timer.append(diff_of("timer", timer, (128, 40)))
            d_full.append(diff_of("full", (0, 0, W, H), (64, 36)))

            for k, st in enumerate(ov_state):
                c = _crop(gray, st["rect"])
                if st["scale"] < 1.0:
                    c = cv2.resize(c, st["size"], interpolation=cv2.INTER_AREA)
                else:
                    c = cv2.resize(c, st["size"])
                c = c.astype(np.float32)
                ov_sharp[k].append(float(cv2.Laplacian(c, cv2.CV_32F).var()))
                if st["ref"] is None:
                    st["ref"] = c
                    gx = cv2.Sobel(c, cv2.CV_32F, 1, 0)
                    gy = cv2.Sobel(c, cv2.CV_32F, 0, 1)
                    st["texture"] = float(np.mean(np.hypot(gx, gy)))
                    ov_dx[k].append(0.0); ov_dy[k].append(0.0); ov_resp[k].append(1.0)
                    ov_diff[k].append(0.0)
                    continue
                (dx, dy), resp = cv2.phaseCorrelate(st["ref"], c, st["win"])
                ov_dx[k].append(dx / st["scale"])
                ov_dy[k].append(dy / st["scale"])
                ov_resp[k].append(resp)
                ov_diff[k].append(float(cv2.absdiff(st["ref"], c).mean()))

            i += 1
            if i % 300 == 0:
                frac = i / n_est if n_est else 0
                progress(min(frac, 1.0) * (0.85 if self.analyze_audio else 0.97),
                         f"Image {i}/{n_est or '?'} ({fmt_time(t)})")
        cap.release()

        n = len(times)
        res = VideoResult(self.path, fps, n, (times[-1] if times else 0) + 1 / fps, W, H)
        res.cancelled = self._cancel
        times = np.array(times, dtype=np.float64)
        # horodatage fiable ?
        if n > 2 and (np.any(np.diff(times) < -1e-6) or times[-1] <= 0):
            times = np.arange(n) / fps
            res.metrics["pts_reliable"] = False
        else:
            res.metrics["pts_reliable"] = True
        res.times = times
        res.duration = float(times[-1] + 1 / fps) if n else 0.0
        res.metrics.update({
            "fades": uniform_screens(times, g_flat, g_mean),
            "game": np.array(d_game), "game_flat": np.array(g_flat, bool), "webcam": np.array(d_cam),
            "timer": np.array(d_timer),
            "full": np.array(d_full),
            "overlay_dx": [np.array(a) for a in ov_dx], "overlay_dy": [np.array(a) for a in ov_dy],
            "overlay_resp": [np.array(a) for a in ov_resp], "overlay_sharp": [np.array(a) for a in ov_sharp],
            "overlay_diff": [np.array(a) for a in ov_diff],
            "overlay_texture": [st.get("texture", 0.0) for st in ov_state],
        })
        if n < 10:
            res.findings.append(Finding("vidéo", "too_short", 0, "Vidéo trop courte ou illisible"))
            return res

        progress(0.86 if self.analyze_audio else 0.97, "Analyse des signaux…")
        has = {"game": game is not None, "webcam": cam is not None, "timer": timer is not None}
        self._post_process(res, has)

        if self.analyze_audio and not self._cancel:
            from .audio import analyze_audio
            try:
                env = []
                a_find, a_events, a_dur = analyze_audio(
                    self.path, lambda p, m: progress(0.86 + 0.12 * p, m), onsets=env)
                res.findings.extend(a_find)
                res.events.extend(a_events)
                if env and has["game"]:
                    # le son du jeu et l'image du jeu restent-ils calés de la même façon tout du long ?
                    from .avsync import av_findings
                    res.findings.extend(av_findings(res.times, res.metrics["game"], env[0], res.fps))
                if a_dur and abs(a_dur - res.duration) > 1.0:
                    res.findings.append(Finding(
                        "audio", "av_length", 1,
                        "Durées audio et vidéo différentes",
                        f"Audio : {fmt_time(a_dur)} / vidéo : {fmt_time(res.duration)}. "
                        "Ça arrive avec certains enregistrements, mais aussi quand une vidéo a été montée."))
            except Exception as e:  # audio absent ou ffmpeg introuvable
                res.findings.append(Finding("audio", "audio_error", 0, "Analyse audio impossible", str(e)))

        self._coincidences(res, has)
        res.findings = limit_flood(res.findings, res.duration)
        res.findings.sort(key=lambda f: (-f.severity, f.time_s if f.time_s is not None else -1))
        progress(1.0, "Terminé")
        return res

    # ------------------------------------------------------------------
    def _post_process(self, res: VideoResult, has: dict):
        fps, t, m = res.fps, res.times, res.metrics
        n = len(t)
        block = int(fps * 10)
        F = res.findings
        ev = res.events

        # --- trous dans l'horodatage -------------------------------------
        if m.get("pts_reliable"):
            dt = np.diff(t)
            exp = 1.0 / fps
            gaps = np.where(dt > 1.8 * exp)[0]
            small_missing = 0
            for g in gaps:
                missing = int(round(dt[g] / exp)) - 1
                if missing <= 0:
                    continue
                ev.append((float(t[g + 1]), "pts", float(missing)))
                if dt[g] >= 1.0:
                    # quelques secondes perdues sont courantes sur une diffusion (le temps est passé : le chrono à
                    # l'écran a avancé d'autant) ; un long trou peut cacher une partie retirée
                    sev = 3 if dt[g] >= 10 else 2 if dt[g] >= 3 else 1
                    F.append(Finding("vidéo", "pts_gap", sev, "Trou dans la vidéo",
                                     f"{missing} images manquantes ({dt[g]:.2f} s sautées). Souvent le stream qui "
                                     "perd des images : vérifie que le chrono à l'écran a avancé du même temps. "
                                     "Sinon, une partie a pu être retirée.",
                                     float(t[g]), float(t[g + 1])))
                else:
                    small_missing += missing
            if small_missing:
                sev = 1 if small_missing > fps * 2 else 0
                F.append(Finding("vidéo", "pts_small", sev, "Petites pertes d'images",
                                 f"{small_missing} images perdues au total en petits morceaux "
                                 "(souvent dû au stream/encodage)."))

        # --- images dupliquées / gelées ------------------------------------
        # une « webcam » qui ne bouge presque jamais quand le jeu bouge est une image fixe du layout (dessin,
        # photo) : elle ne prouve pas que la diffusion tourne, un écran de jeu fixe n'est alors pas un gel
        cam_live = has["webcam"]
        if cam_live:
            moving = m["full"] >= 0.15
            if moving.sum() >= 50 and float((m["webcam"][moving] >= 0.3).mean()) < 0.05:
                cam_live = False
                F.append(Finding("vidéo", "webcam_static", 0, "La zone webcam est une image fixe",
                                 "La zone prise pour la webcam ne bouge presque jamais, même quand le jeu bouge : "
                                 "c'est une image du layout. Elle ne sert pas à vérifier les gels."))
        live = cam_live or has["timer"]        # sans webcam ni timer, un écran fixe est normal
        dup = m["full"] < 0.15
        if has["timer"]:
            dup &= m["timer"] < 0.05           # un timer qui tourne n'est pas figé
        if cam_live:
            dup &= m["webcam"] < 0.3
        dup[0] = False
        dup_rate = float(dup.mean())
        m["dup_rate"] = dup_rate
        # source à faible nombre d'images par seconde : des images dupliquées partout, ce n'est pas un gel
        min_freeze = 1.5 if dup_rate < 0.2 else 3.0
        frozen = [(a, b) for a, b in segments(dup, min_len=int(fps * min_freeze))
                  if t[a] > 5 and t[min(b, n - 1)] < res.duration - 5]
        if dup_rate >= 0.2:
            F.append(Finding("vidéo", "low_fps_source", 0, "Beaucoup d'images dupliquées",
                             f"{dup_rate * 100:.0f} % des images sont identiques à la précédente : la source tournait à "
                             "un nombre d'images par seconde plus faible que la vidéo. Seuls les gels de plus de 3 s "
                             "sont retenus."))
        if live:
            for s_, e in frozen:
                dur = (e - s_) / fps
                F.append(Finding("vidéo", "freeze", 1, "Image totalement figée",
                                 f"L'image entière, timer et webcam compris, ne bouge plus pendant {dur:.1f} s "
                                 "alors que le timer devrait tourner. Sur une diffusion, c'est presque toujours le "
                                 "stream qui a perdu des images ; un gel peut aussi masquer un raccord : regarde si "
                                 "le jeu reprend exactement là où il s'était arrêté.",
                                 float(t[s_]), float(t[min(e, n - 1)])))
                ev.append((float(t[s_]), "freeze", dur))
        elif frozen:
            F.append(Finding("vidéo", "freeze_info", 0, "Passages où l'image entière est fixe",
                             f"{len(frozen)} passage(s). Sans zone webcam ni timer, c'est normal (menus, textes) ; "
                             "définis ces zones pour que les gels soient vérifiés."))

        # --- pics webcam / jeu / timer ---------------------------------------
        # le timer n'est plus utilisé ici : ses chiffres qui défilent créent des « sauts » à chaque seconde ;
        # les vrais sauts du timer sont trouvés par la lecture automatique (timer_ocr)
        for name in ("webcam", "game"):
            if not has[name]:
                continue
            x = m[name]
            z = robust_z(x, block, floor=0.4)
            thr_abs = {"webcam": 5.0, "game": 8.0}[name]
            idx = np.where((z > 9) & (x > thr_abs))[0]
            if name == "game" and len(m.get("game_flat", [])) == len(x):
                # passage d'un écran uni (noir, blanc) au jeu : fondu, porte, Vol, flash — normal, et c'est
                # souvent là que le runner appuie sur « split », ce qui fait bouger le panneau des splits
                fl = m["game_flat"]
                idx = np.array([k for k in idx if not (fl[k] or (k > 0 and fl[k - 1]))], int)
            for k in idx:
                ev.append((float(t[k]), name, float(z[k])))
            m[name + "_spikes"] = len(idx)
        if has["webcam"]:
            nsp = m.get("webcam_spikes", 0)
            if nsp > max(30, res.duration / 60):
                F.append(Finding("vidéo", "webcam_noisy", 0, "Webcam très agitée",
                                 f"{nsp} sauts brusques dans la webcam : cet indice sera moins fiable "
                                 "(lumière qui change, mouvements rapides…)."))

        # --- timer arrêté ----------------------------------------------------
        if has["timer"]:
            still = median_filter_1d(m["timer"], 5) < 0.2
            segs = segments(still, min_len=int(fps * 3))
            mid = [(s, e) for s, e in segs if t[s] > 5 and t[min(e, n - 1)] < res.duration - 5]
            if mid:
                txt = ", ".join(f"{fmt_time(t[s])} ({(e - s) / fps:.0f} s)" for s, e in mid[:6])
                F.append(Finding("timer", "timer_still", 1, "Le timer s'arrête pendant la run",
                                 f"Zone du timer immobile à : {txt}. Normal si le timer a été mis en pause, "
                                 "sinon à vérifier.", float(t[mid[0][0]])))

        # --- overlay -----------------------------------------------------------
        for k in range(len(m["overlay_dx"])):
            dx, dy, resp = m["overlay_dx"][k], m["overlay_dy"][k], m["overlay_resp"][k]
            if len(dx) < 10:
                continue
            tex = m.get("overlay_texture", [0] * (k + 1))[k]
            if tex < 6.0:
                F.append(Finding("vidéo", "overlay_lowtex", 0, f"Zone overlay {k + 1} trop peu contrastée",
                                 f"Contraste mesuré {tex:.1f} (il faut au moins 6) : impossible de mesurer un décalage "
                                 "au pixel près. Choisis un logo, un texte ou un cadre bien net."))
                continue
            good = resp > 0.15
            if good.mean() < 0.5:
                F.append(Finding("vidéo", "overlay_unstable", 0, f"Zone overlay {k + 1} pas assez fixe",
                                 "Le contenu de cette zone change trop pour mesurer un décalage. "
                                 "Choisis une partie vraiment fixe (logo, cadre, image de fond)."))
                continue
            fdx = median_filter_1d(np.where(good, dx, np.nan_to_num(np.median(dx[good]))), 15)
            fdy = median_filter_1d(np.where(good, dy, np.nan_to_num(np.median(dy[good]))), 15)
            bx, by = np.median(fdx), np.median(fdy)
            dev = np.hypot(fdx - bx, fdy - by)
            noise = 1.4826 * np.median(np.abs(dev - np.median(dev)))
            thr = max(0.8, 5 * noise, float(np.percentile(dev, 99)) * 0.5)
            med_resp = float(np.median(resp[good]))
            for s_, e in segments(dev > thr, min_len=max(5, int(fps * 0.5)), max_gap=int(fps * 0.2)):
                seg_resp = float(np.median(resp[s_:e]))
                sx, sy = fdx[s_:e] - bx, fdy[s_:e] - by
                steady = np.std(sx) < 0.35 and np.std(sy) < 0.35
                if seg_resp < max(0.3, 0.7 * med_resp) or not steady:
                    continue   # mesure trop bruitée (compression, contenu qui bouge)
                mdx, mdy = float(np.median(sx)), float(np.median(sy))
                F.append(Finding("vidéo", "overlay_shift", 3, f"Overlay décalé (zone {k + 1})",
                                 f"Pendant {(e - s_) / fps:.1f} s, l'overlay est décalé de "
                                 f"{mdx:+.1f} px horizontalement et {mdy:+.1f} px verticalement par rapport "
                                 "au reste de la vidéo (mesure stable, bruit de fond ±{:.2f} px). Sur un vrai live, "
                                 "l'overlay ne bouge pas : c'est ce qui a trahi Jadiwi (portion de vidéo recollée "
                                 "dans la scène).".format(noise),
                                 float(t[s_]), float(t[min(e, n - 1)])))
                ev.append((float(t[s_]), "overlay", float(np.hypot(mdx, mdy))))
                ev.append((float(t[min(e, n - 1)]), "overlay", float(np.hypot(mdx, mdy))))

            # netteté
            sharp = m["overlay_sharp"][k]
            bs = max(1, int(fps))
            nb = len(sharp) // bs
            if nb >= 8:
                med = np.array([np.median(sharp[b * bs:(b + 1) * bs]) for b in range(nb)])
                for b in range(3, nb - 3):
                    before = np.median(med[b - 3:b])
                    after = np.median(med[b:b + 3])
                    if before <= 1e-6:
                        continue
                    ratio = after / before
                    if (ratio > 1.4 or ratio < 1 / 1.4) and \
                            np.std(med[b - 3:b]) < 0.12 * before and np.std(med[b:b + 3]) < 0.12 * after:
                        ev.append((float(t[b * bs]), "sharp", float(ratio)))
            m[f"overlay{k}_baseline"] = (float(bx), float(by))

    # ------------------------------------------------------------------
    def _coincidences(self, res: VideoResult, has: dict):
        evs = sorted(res.events, key=lambda e: e[0])
        if not evs:
            return
        clusters, cur = [], [evs[0]]
        for e in evs[1:]:
            if e[0] - cur[-1][0] <= 0.25:
                cur.append(e)
            else:
                clusters.append(cur)
                cur = [e]
        clusters.append(cur)

        names = {"webcam": "saut de webcam", "game": "changement brusque du jeu",
                 "overlay": "déplacement de l'overlay", "audio": "coupure audio", "pts": "images manquantes",
                 "sharp": "changement de netteté/encodage", "freeze": "image figée",
                 "audio_level": "saut de volume"}
        strong_sig = {"webcam", "overlay", "audio", "pts", "freeze"}
        sharp_alone = 0
        for c in clusters:
            sig = {e[1] for e in c}
            strong = sig & strong_sig
            if not strong:
                continue      # changements du jeu / netteté seuls : normal (transitions, débit du stream)
            main = [e[0] for e in c if e[1] in strong_sig]
            t0 = min(main) if main else c[0][0]
            if len(sig) == 1:
                only = next(iter(sig))
                if only == "sharp":
                    sharp_alone += 1
                continue
            sev = 3 if (len(strong) >= 2 or "overlay" in sig) else 2
            if sig <= {"freeze", "game", "sharp", "audio"}:
                # image figée, son coupé puis changement d'écran : c'est aussi ce que donne chaque porte, chaque
                # entrée en combat et chaque reset (logo GAME BOY), ou un stream qui perd des images. Sans
                # saut de webcam, d'overlay ou d'images manquantes, ce n'est qu'un indice faible.
                sev = 1
            res.findings.append(Finding(
                "vidéo", "splice", sev, "Coupure probable (plusieurs indices au même instant)",
                "Au même moment : " + ", ".join(names.get(s, s) for s in sorted(sig)) +
                ". Regarde image par image autour de cet instant.", t0, c[-1][0]))
        if sharp_alone:
            res.findings.append(Finding("vidéo", "sharp_steps", 1 if sharp_alone < 5 else 0,
                                        "Changements de netteté isolés",
                                        f"{sharp_alone} changement(s) de qualité d'image des zones fixes sans "
                                        "autre indice. Souvent dû au débit du stream, parfois à un ré-encodage."))
