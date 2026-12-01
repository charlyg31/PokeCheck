"""Décalage son/image au fil de la vidéo.

Les bruits du jeu (menu qui s'ouvre, coups, entrée en combat, PV qui descendent) démarrent à l'image près avec ce
qui change à l'écran. Dans un enregistrement continu, le décalage entre le son et l'image reste le même du début
à la fin (au plus une lente dérive). Deux sessions d'enregistrement différentes n'ont presque jamais exactement le
même : quand des morceaux de sessions différentes sont recollés (run découpée avec des sauvegardes d'émulateur,
meilleurs passages de plusieurs essais), le décalage change d'un coup à l'endroit de la coupure, même si l'image et
le son du jeu y sont parfaitement continus.

On mesure le décalage par tranches de 2 minutes : corrélation entre les attaques du son (flux spectral) et les
changements brusques de l'écran du jeu.
"""
from __future__ import annotations

import numpy as np

from .models import Finding, fmt_time

STEP = 0.01              # grille de 10 ms (enveloppe du son)
A_T0 = 0.016             # centre de la première fenêtre d'analyse du son


def _smooth(x, sigma_bins=2.0):
    k = np.arange(-int(3 * sigma_bins), int(3 * sigma_bins) + 1)
    w = np.exp(-0.5 * (k / sigma_bins) ** 2)
    return np.convolve(x, w / w.sum(), mode="same")


def _video_onsets(times, vdiff):
    """Changements brusques de l'écran (au-dessus de la médiane locale), sur la grille de 10 ms."""
    v = np.asarray(vdiff, dtype=np.float64)
    if len(v) < 20:
        return None
    k = 9
    pad = np.pad(v, k // 2, mode="edge")
    med = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1)
    on = np.maximum(0.0, v - med - 0.5)
    n = int(times[-1] / STEP) + 2
    g = np.zeros(n)
    idx = np.clip(np.round(np.asarray(times) / STEP).astype(int), 0, n - 1)
    np.add.at(g, idx, on)
    return g


def offsets(times, vdiff, env, win=120.0, hop=60.0, maxlag=0.5):
    """[(centre de la tranche, décalage en s (+ : le son est en retard), confiance)]"""
    v = _video_onsets(times, vdiff)
    if v is None or env is None or len(env) < 100:
        return []
    a = np.zeros(len(v))
    ia = np.round((np.arange(len(env)) * STEP + A_T0) / STEP).astype(int)
    ok = ia < len(a)
    np.add.at(a, ia[ok], np.asarray(env, dtype=np.float64)[ok])
    v, a = _smooth(v), _smooth(a)
    L = int(round(maxlag / STEP))
    W, H = int(win / STEP), int(hop / STEP)
    out = []
    for s0 in range(L, len(v) - W - L, H):
        vv = v[s0:s0 + W]
        if vv.std() == 0:
            continue
        vv = (vv - vv.mean()) / vv.std()
        cc = np.empty(2 * L + 1)
        for j, lag in enumerate(range(-L, L + 1)):
            aa = a[s0 + lag:s0 + lag + W]
            sd = aa.std()
            cc[j] = float(np.dot(vv, (aa - aa.mean()) / sd) / W) if sd > 0 else 0.0
        k = int(np.argmax(cc))
        mad = np.median(np.abs(cc - np.median(cc))) * 1.4826 + 1e-9
        z = (cc[k] - np.median(cc)) / mad
        # décalage au sous-pas (parabole autour du maximum)
        frac = 0.0
        if 0 < k < len(cc) - 1:
            den = cc[k - 1] - 2 * cc[k] + cc[k + 1]
            if den < 0:
                frac = 0.5 * (cc[k - 1] - cc[k + 1]) / den
        out.append(((s0 + W / 2) * STEP, (k - L + frac) * STEP, float(z), float(cc[k])))
    return out


def av_findings(times, vdiff, env, fps: float) -> list:
    offs = [(t, d, z) for t, d, z, c in offsets(times, vdiff, env) if z >= 6 and c >= 0.08]
    F = []
    if len(offs) < 4:
        return F
    lags = np.array([d for _t, d, _z in offs])
    F.append(Finding("audio", "av_offset", 0, "Décalage son/image",
                     f"Décalage mesuré sur {len(offs)} tranches de 2 minutes : {np.median(lags) * 1000:+.0f} ms "
                     "(+ : le son arrive après l'image). Il doit rester le même tout au long d'un enregistrement "
                     "continu."))
    # changements nets : 3 tranches stables avant, 3 après, écart d'au moins 1,5 image et 50 ms
    thr = max(0.05, 1.5 / max(fps, 1.0))
    i, last = 3, -10
    while i <= len(offs) - 3:
        b, a_ = lags[i - 3:i], lags[i:i + 3]
        mb, ma = float(np.median(b)), float(np.median(a_))
        spread = max(np.abs(b - mb).max(), np.abs(a_ - ma).max())
        if abs(ma - mb) >= thr and spread <= thr / 2 and i - last >= 3:
            # la coupure est dans la dernière tranche « avant » ou la première « après » (tranches de 2 min)
            t0, t1 = max(0.0, offs[i - 1][0] - 60.0), offs[i][0] + 60.0
            F.append(Finding("audio", "av_offset_jump", 1, "Le décalage son/image change d'un coup",
                             f"{mb * 1000:+.0f} ms avant, {ma * 1000:+.0f} ms après, changement entre {fmt_time(t0)} et "
                             f"{fmt_time(t1)}. "
                             "Un enregistrement continu garde le même décalage : un changement net trahit des "
                             "morceaux de sessions d'enregistrement différentes recollés entre ces deux instants "
                             "(ou un stream qui s'est resynchronisé). À croiser avec les autres indices.",
                             t0, t1))
            last = i
            i += 3
            continue
        i += 1
    return F
