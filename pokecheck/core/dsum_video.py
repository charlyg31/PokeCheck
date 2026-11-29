"""Suivi du DSum sur une vraie vidéo : états exploration / combat lus à l'écran, rencontres datées à la frame."""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import gen1 as g
from .dsum import GB_FPS, DEFAULT_RATES, slot_likelihood, fit_rates, break_scores, replay
from .models import Finding, fix_frame, fmt_time, safe_crop


def _is_battle(s) -> bool:
    return s.p_hp is not None or s.e_bar is not None or s.e_lv is not None


def _encounter_likelihood(species: str, level: int, versions):
    """Mélange des zones où ce Pokémon à ce niveau peut apparaître (taux + emplacements)."""
    parts = []
    for v in versions:
        for area, a in g.data()["wild"][v].items():
            for kind in ("grass", "water"):
                tab = a.get(kind)
                if not tab:
                    continue
                slots = [i for i, (lv, sp) in enumerate(tab["slots"]) if sp == species and lv == level]
                if slots:
                    parts.append(slot_likelihood(tab["rate"], slots))
    if not parts:
        return None
    return np.mean(parts, axis=0)


def flash_time(path: str, rect, t_text: float, fps_video: float) -> float | None:
    """Moment exact du début de la rencontre : le flash d'écran avant la transition de combat."""
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t_text - 7) * 1000)
    x, y, w, h = [int(round(v)) for v in rect]
    lum, ts = [], []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t > t_text:
            break
        crop = safe_crop(f, x, y, w, h) if fix_frame(f) is not None else None
        if crop is None:
            continue
        g_ = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        lum.append(float(cv2.resize(g_, (40, 36), interpolation=cv2.INTER_AREA).mean()))
        ts.append(t)
    cap.release()
    if len(lum) < 30:
        return None
    lum = np.array(lum)
    # première frame où la luminosité saute nettement par rapport à la seconde précédente
    for i in range(30, len(lum)):
        base = np.median(lum[i - 30:i])
        if abs(lum[i] - base) > 40 and np.ptp(lum[i - 30:i]) < 30:
            return ts[i]
    return None


def analyze_dsum(path: str, rect, samples: list, wild_events: list, versions=("red", "blue")):
    """wild_events : [(t_texte, espèce, niveau)]. Retourne (findings, lignes de journal)."""
    F, journal = [], []
    if len(samples) < 50 or len(wild_events) < 3:
        return F, journal
    cap = cv2.VideoCapture(path)
    fps_video = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.release()
    fr = lambda t: int(round(t * GB_FPS))

    # 1) états par tranche entre deux échantillons, regroupés
    states = []
    for a, b in zip(samples, samples[1:]):
        if b.t - a.t > 1.5:
            st = "unknown"
        else:
            ba, bb = _is_battle(a), _is_battle(b)
            st = "battle" if (ba and bb) else ("overworld" if not ba and not bb else "unknown")
        states.append([a.t, b.t, st])
    # 2) rencontres datées à la frame : de leur flash au premier écran de combat, on est en « combat »
    encs = []
    for t_text, sp, lv in wild_events:
        L = _encounter_likelihood(sp, lv, versions)
        if L is None:
            continue
        tf = flash_time(path, rect, t_text, fps_video)
        if tf is None:
            continue
        encs.append((tf, sp, lv, L))
        for s in states:
            if s[0] >= tf and s[1] <= t_text + 0.5:
                s[2] = "battle"
    if len(encs) < 3:
        return F, journal
    merged = []
    for a, b, st in states:
        if merged and merged[-1][2] == st and abs(merged[-1][1] - a) < 1e-6:
            merged[-1][1] = b
        else:
            merged.append([a, b, st])
    events = [(fr(a), "seg", (fr(a), fr(b), st)) for a, b, st in merged]
    events += [(fr(tf), "enc", (tf, sp, lv, L)) for tf, sp, lv, L in encs]
    events.sort(key=lambda e: (e[0], e[1] == "seg"))
    lik = lambda d: d[3]

    rates = DEFAULT_RATES
    if len(encs) >= 8:
        rates, _ = fit_rates(events, lik)
    total, checks, logs = replay(events, lik, rates)
    base = sum(math.log(float(d[3].mean())) for _, k, d in events if k == "enc")
    for c, (_, k, d) in zip(checks, [e for e in events if e[1] == "enc"]):
        journal.append((d[0], f"RNG : rencontre {g.sp_name(d[1])} niv. {d[2]} — DSum estimé {c.estimate} "
                              f"(80 % entre {c.spread} valeurs), cohérence x{c.ratio:.2f}"))
    breaks = [(t, r) for t, r in break_scores(events, lik, rates) if r > 30]
    for t, r in breaks:
        F.append(Finding("rng", "dsum_break", 2, "Rupture dans la continuité du RNG",
                         f"Le DSum observé à partir de {fmt_time(t)} ne prolonge pas celui d'avant (rapport {r:.0f} "
                         "en faveur d'une rupture). Ça arrive quand deux tentatives sont recollées, mais aussi si la "
                         "lecture de l'écran s'est trompée de rencontre : vérifie ce passage.", t))
    gain = total - base
    F.append(Finding("rng", "dsum_summary", 0, "Suivi du DSum (état du RNG)",
                     f"{len(encs)} rencontres datées à la frame. Dérives estimées : {rates[0]:+.2f} / frame en "
                     f"exploration, {rates[1]:+.2f} / frame en combat (théorie : -0,5 / +0,5). Cohérence globale : "
                     f"{'meilleure' if gain >= 0 else 'moins bonne'} que le hasard (log-rapport {gain:+.1f}). "
                     f"{len(breaks)} rupture(s) détectée(s). Ce test ne signale presque jamais à tort, mais il ne "
                     "repère qu'une partie des raccords (environ 1 sur 4 au simulateur)."))
    return F, journal
