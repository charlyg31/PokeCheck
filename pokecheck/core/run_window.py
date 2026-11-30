"""Où est la run dans la vidéo ?

Beaucoup de vidéos (diffusions, VOD) contiennent des essais ratés avant la run, des resets pour une manip, ou
la suite de la diffusion après. Une nouvelle partie commence toujours par le discours du Prof. Chen
(pret/pokered, data/text/text_2.asm : _OakSpeechText1 / _OakSpeechText2A ; einstein95/pokered-fr ; identique
dans pokeyellow). Chaque discours lu est un départ de partie ; la run est celle qui dure le temps annoncé.
Ce qui est lu à l'écran hors de cette fenêtre n'est pas vérifié, et ce que l'analyse vidéo y trouve n'est
donné qu'à titre d'information.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Optional

from .models import Finding, fmt_time

# (ligne 1, ligne 2) de la boîte de texte, tels qu'affichés pendant le discours d'introduction
INTRO_LINES = (
    ("Hello there!", "Welcome to the"),
    ("Welcome to the", "world of POKéMON!"),
    ("My name is OAK!", "People call me"),
    ("People call me", "the POKéMON PROF!"),
    ("This world is", "inhabited by"),
    ("inhabited by", "creatures called"),
    ("Bien le bonjour!", "Bienvenue dans le"),
    ("Bienvenue dans le", "monde magique des"),
    ("Mon nom est CHEN!", "Les gens souvent"),
    ("Les gens souvent", "m'appellent le"),
)
GAP = 90.0          # deux discours à moins de 90 s : la même partie
BEFORE = 20.0       # du choix de NOUVELLE PARTIE au premier texte du Prof. Chen
AFTER = 180.0       # fin de run (entrée au Panthéon, dernier input) un peu après le temps annoncé


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("é", "e"))


_INTRO = [(_key(a), _key(b)) for a, b in INTRO_LINES]


def is_intro(l1: str, l2: str) -> bool:
    a, b = _key(l1), _key(l2)
    if len(a) < 6 or len(b) < 6:
        return False
    for x, y in _INTRO:
        if difflib.SequenceMatcher(None, a, x).ratio() >= 0.8 and difflib.SequenceMatcher(None, b, y).ratio() >= 0.8:
            return True
    return False


def new_games(samples) -> list:
    """Instants où une nouvelle partie commence (premier texte du Prof. Chen de chaque discours)."""
    out = []
    for s in samples or []:
        if is_intro(getattr(s, "l1", ""), getattr(s, "l2", "")):
            if not out or s.t - out[-1][1] > GAP:
                out.append([s.t, s.t])
            else:
                out[-1][1] = s.t
    return [a for a, _ in out]


@dataclass
class RunWindow:
    start: float
    end: float
    new_games: list = field(default_factory=list)

    def contains(self, t: Optional[float], margin: float = 0.0) -> bool:
        return t is None or self.start - margin <= t <= self.end + margin

    @property
    def others(self) -> int:
        return sum(1 for s in self.new_games if abs(s - (self.start + BEFORE)) > 1)


def find_run_window(samples, duration: float, claimed: float = 0.0) -> Optional[RunWindow]:
    starts = new_games(samples)
    if not starts:
        return None
    segs = [(s, starts[k + 1] if k + 1 < len(starts) else duration) for k, s in enumerate(starts)]
    if claimed:
        fits = [(s, e) for s, e in segs if e - s >= claimed - 90]
        if not fits:
            return None          # aucune partie assez longue : vidéo coupée, discours raté… on ne devine pas
        s, e = fits[-1]
        end = min(e, s + claimed + AFTER)
    else:
        s, e = max(segs, key=lambda x: x[1] - x[0])
        end = e
    if len(starts) == 1 and s - BEFORE <= 60 and end >= duration - 1:
        return None              # toute la vidéo est la run : rien à exclure
    return RunWindow(max(0.0, s - BEFORE), min(duration, end), starts)


def window_finding(w: RunWindow, duration: float) -> Finding:
    parts = [f"Run repérée de {fmt_time(w.start)} à {fmt_time(w.end)} (nouvelle partie à "
             f"{fmt_time(w.start + BEFORE)}, discours du Prof. Chen)."]
    if w.others:
        parts.append(f"{w.others} autre(s) nouvelle(s) partie(s) dans la vidéo, à "
                     + ", ".join(fmt_time(s) for s in w.new_games if abs(s - (w.start + BEFORE)) > 1)
                     + " : essais ou resets.")
    if w.start > 1 or w.end < duration - 1:
        parts.append("Ce qui se passe hors de la run n'est pas vérifié à l'écran, et ce que l'analyse vidéo y trouve "
                     "est seulement indiqué.")
    return Finding("écran", "run_window", 0, "Début et fin de la run", " ".join(parts), w.start)


def outside_run(findings: list, w: RunWindow) -> int:
    """Alertes situées hors de la run : ramenées au niveau information."""
    n = 0
    for f in findings:
        if f.time_s is not None and not w.contains(f.time_s, 5) and f.severity > 0 and f.kind != "run_window":
            where = "avant" if f.time_s < w.start else "après"
            f.severity = 0
            f.title = f"{f.title} ({where} la run)"
            f.detail = (f.detail + " " if f.detail else "") + \
                f"Situé {where} la run ({fmt_time(w.start)} – {fmt_time(w.end)}) : sans effet sur le résultat."
            n += 1
    return n


def video_edges(findings: list, duration: float, margin: float = 15.0) -> int:
    """Indices vidéo dans les toutes premières ou dernières secondes (début ou fin du stream, générique) :
    ils ne peuvent rien cacher de la run, on les garde pour information."""
    n = 0
    for f in findings:
        if f.source in ("vidéo", "audio") and f.time_s is not None and f.severity > 0 and \
                (f.time_s < margin or f.time_s > duration - margin):
            f.severity = 0
            f.title = f"{f.title} ({'début' if f.time_s < margin else 'fin'} de la vidéo)"
            n += 1
    return n
