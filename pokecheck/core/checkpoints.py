"""Points de contrôle relevés dans la vidéo (timer LiveSplit ou IGT du jeu).

Sur une vidéo continue :
  - le timer avance exactement comme la vidéo ;
  - l'IGT Gen 1 compte 60 images par seconde alors que la Game Boy tourne à
    59,7275 images/s : il avance environ 0,46 % moins vite que le temps réel,
    et n'affiche que les heures et minutes (précision 1 min).
Si le timer ou l'IGT avance PLUS que la vidéo, c'est qu'un morceau a été retiré.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Finding, fmt_time

GB_FPS = 4194304 / 70224          # 59.7275
IGT_RATE = GB_FPS / 60.0          # IGT par seconde réelle


@dataclass
class Checkpoint:
    video_t: float
    kind: str       # "timer" ou "igt"
    value: float    # secondes lues à l'écran


def analyze_checkpoints(points: list, video_duration: float = 0.0, claimed_time: float = 0.0) -> list:
    F = []
    for kind in ("timer", "igt"):
        pts = sorted([p for p in points if p.kind == kind], key=lambda p: p.video_t)
        for a, b in zip(pts, pts[1:]):
            dv = b.video_t - a.video_t
            dval = b.value - a.value
            if kind == "timer":
                drift = dval - dv
                if abs(drift) <= 0.3:
                    continue
                if drift > 0:
                    sev = 3 if drift > 1.0 else 2
                    txt = (f"Le timer avance de {fmt_time(dval)} mais la vidéo seulement de {fmt_time(dv)} : "
                           f"il manque {drift:.2f} s de vidéo. Un morceau a été coupé.")
                else:
                    sev = 1
                    txt = (f"Le timer avance de {fmt_time(dval)} pour {fmt_time(dv)} de vidéo "
                           f"({-drift:.2f} s de moins) : timer en pause, ou vidéo ralentie / bouclée.")
                F.append(Finding("timer", "timer_drift", sev, "Timer incohérent avec la vidéo", txt,
                                 a.video_t, b.video_t))
            else:
                expected = dv * IGT_RATE
                # précision d'affichage : 1 min de chaque côté
                excess = dval - expected
                if excess > 60 + 0.01 * expected:
                    F.append(Finding("timer", "igt_drift", 3, "IGT plus avancé que la vidéo",
                                     f"L'IGT a avancé de {fmt_time(dval)} alors que la vidéo ne dure que "
                                     f"{fmt_time(dv)} entre ces deux points (attendu ≈ {fmt_time(expected)}). "
                                     "Impossible sur une vidéo continue : du temps de jeu a été retiré.",
                                     a.video_t, b.video_t))
                elif -excess > 120 + 0.01 * expected and dval == 0:
                    # la même valeur relue : c'est l'écran CONTINUER / SAUVER d'une même sauvegarde (reset puis
                    # reprise, sauvegarde faite tôt dans la run) ; le chrono, lui, continue
                    F.append(Finding("timer", "igt_same_save", 0, "Même IGT relu plus tard",
                                     f"L'IGT affiche toujours {fmt_time(a.value)} {fmt_time(dv)} plus tard : la même "
                                     "sauvegarde a été rechargée (reset puis CONTINUER). Sans effet sur le chrono.",
                                     a.video_t, b.video_t))
                elif -excess > 120 + 0.01 * expected:
                    F.append(Finding("timer", "igt_behind", 1, "IGT en retard sur la vidéo",
                                     f"L'IGT n'a avancé que de {fmt_time(dval)} pour {fmt_time(dv)} de vidéo. "
                                     "Possible avec un reset/rechargement de sauvegarde (catégories glitchées), "
                                     "sinon à vérifier.", a.video_t, b.video_t))
    if claimed_time and video_duration and video_duration + 1 < claimed_time:
        F.append(Finding("timer", "too_short", 3, "Vidéo plus courte que le temps annoncé",
                         f"Temps annoncé {fmt_time(claimed_time)}, vidéo de {fmt_time(video_duration)}."))
    return F
