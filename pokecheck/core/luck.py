"""Calculs de probabilité pour Pokémon Gen 1 (Rouge / Bleu / Jaune).

Formules du moteur Gen 1 :
  - coup critique : seuil = vitesse de base / 2 ; attaques à taux critique élevé
    (Tranche, Pince-Masse, Poing-Karaté, Tranch'herbe) x8, plafonné à 255 ;
    Puissance divise par 4 au lieu de multiplier (bug) ; proba = seuil / 256.
  - rencontres sauvages : 10 emplacements, probabilités fixes /256.
  - DV : chacun tiré uniformément entre 0 et 15.
  - « raté 1/256 » : une attaque à 100 % de précision rate 1 fois sur 256.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .models import Finding

ENCOUNTER_SLOTS = [51, 51, 39, 25, 25, 25, 13, 13, 11, 3]   # sur 256


def crit_chance(base_speed: int, high_crit: bool = False, focus_energy: bool = False) -> float:
    """Reproduit CriticalHitTest (bug de Puissance compris)."""
    from .gen1 import crit_chance as _c
    return _c(base_speed, high_crit, focus_energy)


def encounter_slot_chance(slots: list) -> float:
    """slots : numéros d'emplacement (1 à 10) qui donnent le Pokémon voulu."""
    return sum(ENCOUNTER_SLOTS[s - 1] for s in set(slots) if 1 <= s <= 10) / 256.0


def dv_chance(min_atk=0, min_def=0, min_spd=0, min_spc=0) -> float:
    p = 1.0
    for m in (min_atk, min_def, min_spd, min_spc):
        p *= (16 - max(0, min(15, m))) / 16
    return p


def miss_1_256() -> float:
    return 1 / 256


def damage_roll_chance(min_roll: int) -> float:
    """Jet de dégâts Gen 1 : facteur aléatoire 217..255 (39 valeurs)."""
    m = max(217, min(255, min_roll))
    return (255 - m + 1) / 39


@dataclass
class LuckEvent:
    name: str
    p: float
    count: int = 1      # nombre de fois que ça arrive dans la run

    @property
    def total(self) -> float:
        return self.p ** self.count


def combined(events: list) -> float:
    if not events:
        return 1.0
    lp = sum(e.count * math.log(max(e.p, 1e-300)) for e in events)
    return math.exp(lp)


def describe(p: float) -> str:
    if p <= 0:
        return "impossible"
    n = 1 / p
    if n < 1000:
        return f"1 run sur {n:,.0f}".replace(",", " ")
    return f"1 run sur {n:.3g}"


def luck_findings(events: list, attempts: int = 0) -> list:
    if not events:
        return []
    p = combined(events)
    f = []
    detail = (f"Probabilité d'avoir toute cette chance dans une même run : {p:.3g} ({describe(p)}). ")
    sev = 0
    if attempts > 0:
        at_least = 1 - (1 - p) ** attempts
        detail += (f"Avec {attempts} tentatives, la chance d'obtenir ça au moins une fois est de "
                   f"{at_least * 100:.2f} %. ")
        if at_least < 0.001:
            sev = 3
        elif at_least < 0.01:
            sev = 2
        elif at_least < 0.1:
            sev = 1
    else:
        detail += "Indique le nombre de tentatives du runner (compteur LiveSplit) pour juger."
        sev = 1 if p < 1e-6 else 0
    detail += (" Attention : les meilleures runs sont par définition les plus chanceuses parmi des milliers "
               "d'essais, ce n'est pas une preuve à lui seul.")
    f.append(Finding("chance", "luck", sev, "Chance de la run", detail))
    return f
