"""Suivi du RNG Gen 1 par le DSum (somme hRandomAdd + hRandomSub, modulo 256).

Pourquoi ça marche sans connaître le registre DIV :
  Random_ (pokered, engine/math/random.asm) fait  hRandomAdd += DIV + retenue
                                                  hRandomSub -= DIV + retenue
  donc DIV s'annule dans la somme : le DSum ne bouge que par les retenues.
  - en exploration, la retenue d'entrée vaut 0 (PrepareOAMData actif) : DSum baisse d'environ 0,5 / frame
  - en combat, elle vaut 1 : DSum monte d'environ 0,5 / frame
  (documentation Glitch City, « Luck manipulation (Generation I) » / DSum manipulation)

Ce qu'on observe :
  TryDoWildEncounter (engine/battle/wild_encounters.asm) : rencontre si hRandomAdd < taux de la zone,
  puis l'emplacement (donc l'espèce et le niveau) est choisi avec hRandomSub, seuils 50, 101, 140, 165,
  190, 215, 228, 241, 252, 255.
  -> chaque rencontre donne une plage de valeurs possibles du DSum.

On suit une distribution de probabilité sur les 256 valeurs du DSum (filtre bayésien), on la fait évoluer
selon le temps passé en exploration / en combat, et à chaque rencontre on compare ce qui était prédit à ce
qui est observé. Une run d'un seul tenant reste cohérente ; un raccord entre deux tentatives casse la chaîne.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

SLOT_TH = [50, 101, 140, 165, 190, 215, 228, 241, 252, 255]
GB_FPS = 4194304 / 70224
_SLOT_OF_SUB = np.searchsorted(np.array(SLOT_TH), np.arange(256))   # emplacement 0..9 pour chaque hRandomSub
EXTRA_VAR = 0.08      # bruit par frame (autres appels au RNG : PNJ, choix de l'adversaire, timing du V-Blank)


def slot_likelihood(rate: int, slots) -> np.ndarray:
    """P(emplacement ∈ slots | DSum = d, rencontre) pour d = 0..255."""
    slots = set(slots)
    good = np.array([_SLOT_OF_SUB[s] in slots for s in range(256)], dtype=np.float64)
    L = np.zeros(256)
    rate = max(1, min(256, rate))
    for add in range(rate):                  # hRandomAdd uniforme sur 0..rate-1 sachant la rencontre
        L += np.roll(good, add)              # sub = d - add  <=>  d = sub + add
    return L / rate


DEFAULT_RATES = (-0.5, 0.5)    # dérive moyenne par frame : (exploration, combat)


def _kernel(n: int, state: str, rates=DEFAULT_RATES) -> np.ndarray:
    """Distribution circulaire (256) du changement de DSum après n frames."""
    k = np.zeros(256)
    if n <= 0:
        k[0] = 1
        return k
    var_extra = EXTRA_VAR * n
    if state in ("overworld", "battle"):
        mean = rates[0] * n if state == "overworld" else rates[1] * n
        var = n / 4 + var_extra        # prudent : ne crée pas de fausse alerte (testé au simulateur)
    else:   # état inconnu (transitions, fondus) : dérive entre les deux
        mean = (rates[0] + rates[1]) / 2 * n
        var = ((rates[1] - rates[0]) * n) ** 2 / 12 + n / 4 + var_extra
    sd = math.sqrt(var)
    if sd > 200:
        return np.full(256, 1 / 256)
    m = ((mean + 128) % 256) - 128
    xs = np.arange(-1024, 1025)
    pdf = np.exp(-0.5 * ((xs - m) / max(sd, 0.5)) ** 2)
    np.add.at(k, xs % 256, pdf)
    return k / k.sum()


def _circ_conv(a, b):
    return np.real(np.fft.ifft(np.fft.fft(a) * np.fft.fft(b))).clip(min=0)


@dataclass
class DsumCheck:
    t: float
    label: str
    ratio: float          # P(prédit) / P(hasard) ; > 1 = cohérent, << 1 = incohérent
    informative: float    # masse de probabilité dans la meilleure fenêtre de 48 valeurs avant l'observation
    estimate: int         # DSum le plus probable après l'observation
    spread: int           # nombre de valeurs contenant 80 % de la probabilité


class DsumTracker:
    def __init__(self, rates=DEFAULT_RATES):
        self.rates = rates
        self.belief = np.full(256, 1 / 256)
        self.checks = []

    def advance(self, frames: float, state: str):
        n = int(round(frames))
        if n > 0:
            self.belief = _circ_conv(self.belief, _kernel(n, state, self.rates))
            self.belief /= self.belief.sum()

    def reset(self):
        self.belief = np.full(256, 1 / 256)

    def predict(self, L: np.ndarray) -> float:
        return float((self.belief * L).sum())

    def observe(self, t: float, label: str, L: np.ndarray) -> DsumCheck:
        prior = self.belief
        p_pred = float((prior * L).sum())
        p_rand = float(L.mean())
        ratio = p_pred / p_rand if p_rand > 0 else 1.0
        ext = np.concatenate([prior, prior[:47]])
        informative = float(np.max(np.convolve(ext, np.ones(48), mode="valid")[:256]))
        post = prior * L
        if post.sum() <= 1e-12:
            post = L / L.sum()
        self.belief = post / post.sum()
        est = int(np.argmax(self.belief))
        order = np.sort(self.belief)[::-1]
        spread = int(np.searchsorted(np.cumsum(order), 0.8) + 1)
        c = DsumCheck(t, label, ratio, informative, est, spread)
        self.checks.append(c)
        return c


def replay(events, lik, rates=DEFAULT_RATES, fps: float = GB_FPS, reset_at=None):
    """Rejoue le filtre. events : [(frame, "seg", (debut, fin, état)) | (frame, "enc", donnée)] triés.
    Retourne (log-vraisemblance totale, [DsumCheck], [log p par rencontre])."""
    tr = DsumTracker(rates)
    pos = events[0][0] if events else 0
    total, logs = 0.0, []
    for i, (fr, kind, d) in enumerate(events):
        if kind == "seg":
            a, b, st = d
            if b > pos:
                tr.advance(b - max(a, pos), st)
                pos = b
            continue
        tr.advance(fr - pos, "overworld")
        pos = fr
        if reset_at is not None and i == reset_at:
            tr.reset()
        L = lik(d)
        lp = math.log(max(tr.predict(L), 1e-12))
        total += lp
        logs.append(lp)
        tr.observe(fr / fps, "", L)
    return total, tr.checks, logs


def fit_rates(events, lik, fps: float = GB_FPS):
    """Estime les dérives (exploration, combat) qui expliquent le mieux la run (recherche en grille)."""
    best = (-1e18, DEFAULT_RATES)
    grid_o = np.arange(-0.80, -0.35, 0.03)
    grid_b = np.arange(0.25, 0.70, 0.03)
    for ro in grid_o:
        for rb in grid_b:
            ll = replay(events, lik, (ro, rb), fps)[0]
            if ll > best[0]:
                best = (ll, (ro, rb))
    ro0, rb0 = best[1]
    for ro in np.arange(ro0 - 0.03, ro0 + 0.031, 0.01):
        for rb in np.arange(rb0 - 0.03, rb0 + 0.031, 0.01):
            ll = replay(events, lik, (ro, rb), fps)[0]
            if ll > best[0]:
                best = (ll, (float(ro), float(rb)))
    return best[1], best[0]


def break_scores(events, lik, rates=DEFAULT_RATES, horizon: int = 4, fps: float = GB_FPS):
    """Pour chaque rencontre k : rapport de vraisemblance « la chaîne RNG casse juste avant k » contre
    « la chaîne continue », sur les rencontres k .. k+horizon-1. Retourne [(temps_s, rapport)]."""
    encs = [i for i, e in enumerate(events) if e[1] == "enc"]
    _, _, logs_cont = replay(events, lik, rates, fps)
    out = []
    for j, k in enumerate(encs[1:], start=1):
        _, _, logs_reset = replay(events, lik, rates, fps, reset_at=k)
        a = sum(logs_cont[j:j + horizon])
        b = sum(logs_reset[j:j + horizon])
        out.append((events[k][0] / fps, math.exp(min(50.0, b - a))))
    return out


# --------------------------------------------------------------------------
# Simulateur exact de Random_ (pour les tests) : reproduit adc / sbc avec retenues
# --------------------------------------------------------------------------
class Gen1RngSim:
    def __init__(self, seed=0, div_change=0.02):
        self.div_change = div_change
        self.r = np.random.default_rng(seed)
        self.add = int(self.r.integers(256))
        self.sub = int(self.r.integers(256))

    def frame(self, state: str):
        div = int(self.r.integers(256))                    # DIV inconnu, quelconque
        c_in = 0 if state == "overworld" else 1
        s = self.add + div + c_in
        self.add = s & 0xFF
        carry = 1 if s > 0xFF else 0                       # retenue de adc -> utilisée par sbc
        div2 = (div + (1 if self.r.random() < self.div_change else 0)) & 0xFF   # DIV change entre les 2 lectures
        d = self.sub - div2 - carry
        self.sub = d & 0xFF

    @property
    def dsum(self):
        return (self.add + self.sub) & 0xFF
