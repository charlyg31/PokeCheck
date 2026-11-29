"""Moteur Gen 1 : stats, solveur de DV, dégâts, rencontres.

Toutes les formules sont reprises du désassemblage pret/pokered :
  - CalcStat (home/move_mon.asm)
  - CalculateDamage / AdjustDamageForMoveType / RandomizeDamage / CriticalHitTest
    (engine/battle/core.asm)
  - GainExperience / DivideExpDataByNumMonsGainingExp (engine/battle/experience.asm)
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

import numpy as np

from .models import Finding

STATS = ("hp", "atk", "def", "spd", "spc")
STAT_FR = {"hp": "PV", "atk": "Attaque", "def": "Défense", "spd": "Vitesse", "spc": "Spécial"}
TRAINER_DVS = (9, 8, 8, 8)        # ATKDEFDV_TRAINER $98, SPDSPCDV_TRAINER $88
STAGE_RATIOS = [(25, 100), (28, 100), (33, 100), (40, 100), (50, 100), (66, 100), (1, 1),
                (15, 10), (2, 1), (25, 10), (3, 1), (35, 10), (4, 1)]
VERSIONS = {"red": "Rouge", "blue": "Bleu", "yellow": "Jaune"}


@lru_cache(maxsize=1)
def data() -> dict:
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "gen1.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def species_list() -> list:
    """[(clé, « Nom FR (Nom EN) »)] dans l'ordre du Pokédex."""
    sp = data()["species"]
    return [(k, f"{v['fr']} ({v['en']})" if v["fr"] != v["en"] else v["fr"])
            for k, v in sorted(sp.items(), key=lambda kv: kv[1]["dex"])]


def move_list() -> list:
    mv = data()["moves"]
    return [(k, v["name"]) for k, v in sorted(mv.items(), key=lambda kv: kv[1]["name"])]


def sp(key: str) -> dict:
    return data()["species"][key]


def sp_name(key: str) -> str:
    v = sp(key)
    return v["fr"]


# --------------------------------------------------------------------------
# Stats
# --------------------------------------------------------------------------
def statexp_bonus(se: int) -> int:
    """⌊ min(255, max(1, ⌈√se⌉)) / 4 ⌋ — boucle de CalcStat."""
    if se <= 0:
        return 0
    b = 1
    while b < 255 and b * b < se:
        b += 1
    return b // 4


def hp_dv(atk, dfn, spd, spc) -> int:
    return ((atk & 1) << 3) | ((dfn & 1) << 2) | ((spd & 1) << 1) | (spc & 1)


def calc_stat(base: int, dv: int, level: int, se: int = 0, is_hp: bool = False) -> int:
    v = ((base + dv) * 2 + statexp_bonus(se)) * level // 100
    v += (level + 10) if is_hp else 5
    return min(v, 999)


def calc_stats(species: str, level: int, dvs=(0, 0, 0, 0), statexp=(0, 0, 0, 0, 0)) -> dict:
    base = sp(species)["base"]
    a, d, s, c = dvs
    full = (hp_dv(a, d, s, c), a, d, s, c)
    return {st: calc_stat(base[i], full[i], level, statexp[i], i == 0) for i, st in enumerate(STATS)}


# --------------------------------------------------------------------------
# Solveur de DV
# --------------------------------------------------------------------------
@dataclass
class StatObservation:
    level: int
    stats: dict                    # {"hp": 39, "atk": ...} ; valeurs absentes = inconnues
    statexp: tuple                 # 5 stat exp (calculées depuis le journal)
    uncertainty: int = 0           # marge +/- sur la stat exp (KO oubliés, etc.)
    label: str = ""
    species: Optional[str] = None  # espèce à ce moment-là (après évolution), sinon celle du solveur
    open_high: bool = False        # stat exp peut être bien plus haute (vitamines, K.O. hors champ)


@dataclass
class DVResult:
    candidates: np.ndarray         # (n, 4) combinaisons Att/Déf/Vit/Spé possibles
    per_stat: dict = field(default_factory=dict)
    impossible_at: Optional[int] = None   # index de la 1re observation incompatible

    @property
    def possible(self) -> bool:
        return len(self.candidates) > 0


def _stat_values(base, dv, level, se_lo, se_hi, is_hp):
    b_lo, b_hi = statexp_bonus(se_lo), statexp_bonus(se_hi)
    return {min(999, ((base + dv) * 2 + b) * level // 100 + ((level + 10) if is_hp else 5))
            for b in range(b_lo, b_hi + 1)}


def solve_dvs(species: str, observations: list) -> DVResult:
    base = sp(species)["base"]
    combos = np.array(np.meshgrid(*[np.arange(16)] * 4, indexing="ij")).reshape(4, -1).T  # (65536, 4)
    alive = np.ones(len(combos), bool)
    first_bad = None
    for k, ob in enumerate(observations):
        base = sp(ob.species or species)["base"]      # les DV restent les mêmes après une évolution
        mask = np.ones(len(combos), bool)
        for i, st in enumerate(STATS):
            val = ob.stats.get(st)
            if val is None:
                continue
            se = ob.statexp[i]
            lo, hi = max(0, se - ob.uncertainty), (65535 if ob.open_high else min(65535, se + ob.uncertainty))
            ok_dv = np.array([val in _stat_values(base[i], dv, ob.level, lo, hi, i == 0) for dv in range(16)])
            if i == 0:
                hpd = ((combos[:, 0] & 1) << 3) | ((combos[:, 1] & 1) << 2) | ((combos[:, 2] & 1) << 1) | (combos[:, 3] & 1)
                mask &= ok_dv[hpd]
            else:
                mask &= ok_dv[combos[:, i - 1]]
        new_alive = alive & mask
        if not new_alive.any() and first_bad is None:
            first_bad = k
            break
        alive = new_alive
    cand = combos[alive] if first_bad is None else np.zeros((0, 4), int)
    res = DVResult(cand, impossible_at=first_bad)
    if len(cand):
        hpd = [int(hp_dv(*(int(x) for x in c))) for c in cand]
        res.per_stat = {"hp": sorted(set(hpd))}
        for i, st in enumerate(("atk", "def", "spd", "spc")):
            res.per_stat[st] = sorted(set(int(x) for x in cand[:, i]))
    return res


def dv_findings(species: str, res: DVResult, observations: list, expected: Optional[tuple] = None) -> list:
    F = []
    name = sp_name(species)
    if not res.possible:
        ob = observations[res.impossible_at] if res.impossible_at is not None else None
        F.append(Finding("combat", "dv_impossible", 3, f"Stats impossibles pour {name}",
                         f"Aucune combinaison de DV ne donne les stats relevées"
                         + (f" ({ob.label or 'niv. ' + str(ob.level)})" if ob else "") +
                         ". Causes possibles : stats mal recopiées, KO oubliés dans le journal (augmente la marge "
                         "de stat exp), ROM modifiée, ou morceaux de tentatives différentes recollés."))
        return F
    txt = ", ".join(f"{STAT_FR[s]} {_fmt_set(v)}" for s, v in res.per_stat.items())
    F.append(Finding("combat", "dv_solved", 0, f"DV possibles de {name}",
                     f"{len(res.candidates)} combinaison(s) possible(s) : {txt}."))
    if expected is not None:
        ok = any(tuple(int(x) for x in c) == tuple(expected) for c in res.candidates)
        if not ok:
            F.append(Finding("combat", "dv_mismatch", 3, f"DV de {name} différents de ceux attendus",
                             f"Les DV annoncés/attendus {expected} ne sont pas compatibles avec les stats vues."))
    return F


def _fmt_set(v):
    if len(v) == 1:
        return str(v[0])
    if v == list(range(v[0], v[-1] + 1)):
        return f"{v[0]}-{v[-1]}"
    return "/".join(map(str, v))


def statexp_from_kos(kos: list) -> tuple:
    """kos : [(espèce vaincue, nb de participants)] -> stat exp cumulée (plafond 65535)."""
    se = [0, 0, 0, 0, 0]
    for species, shared in kos:
        base = sp(species)["base"]
        for i in range(5):
            se[i] = min(65535, se[i] + base[i] // max(1, shared))
    return tuple(se)


# --------------------------------------------------------------------------
# Corrélation du RNG : DV possibles d'un Pokémon sauvage
# --------------------------------------------------------------------------
# Une rencontre utilise des valeurs consécutives de hRandomAdd : test de rencontre (< taux de la zone),
# puis octet bas des DV (16 x Vitesse + Spécial), puis octet haut (16 x Attaque + Défense). Le DIV avançant
# d'un nombre fixe de cycles entre ces appels, les trois valeurs sont liées (Glitch City, « RNG correlation
# (Generation I) »). La relation ci-dessous reproduit exactement, entrée par entrée, les 14 listes publiées
# de DV possibles par taux de rencontre (altissimo1, Rouge/Bleu taux 5-30, Jaune taux 3-30).
WILD_DV_RULE = {"red": (202, 6), "blue": (202, 6), "yellow": (200, 7)}


def wild_dv_possible(dvs, rate: int, version: str = "red") -> bool:
    atk, dfn, spd, spc = dvs
    start, extra = WILD_DV_RULE[version]
    low, high = 16 * spd + spc, 16 * atk + dfn
    return (3 * low - 2 * high - start) % 256 < rate + extra


def wild_rates(species: str, level: Optional[int], versions) -> set:
    """Taux de rencontre des zones (herbes / eau) où ce Pokémon (à ce niveau) apparaît."""
    rates = set()
    for v in versions:
        for area, a in data()["wild"][v].items():
            for kind in ("grass", "water"):
                tab = a.get(kind)
                if tab and any(sp == species and (level is None or lv == level) for lv, sp in tab["slots"]):
                    rates.add((v, tab["rate"]))
    return rates


def wild_dv_filter(species: str, candidates, versions, level: Optional[int] = None):
    """Garde les combinaisons de DV compatibles avec une rencontre sauvage de ce Pokémon."""
    rates = wild_rates(species, level, versions)
    if not rates:
        return None, rates
    keep = [c for c in candidates if any(wild_dv_possible(tuple(int(x) for x in c), r, v) for v, r in rates)]
    return keep, rates


def wild_dv_finding(species: str, res, versions, level=None, label=""):
    if res is None or not res.possible:
        return None, None
    keep, rates = wild_dv_filter(species, res.candidates, versions, level)
    if keep is None:
        return None, None
    name = sp_name(species)
    rtxt = ", ".join(f"{r} ({VERSIONS[v]})" for v, r in sorted(rates))
    if not keep:
        return Finding("rng", "wild_dv_impossible", 2, f"DV de {name} impossibles pour un Pokémon sauvage{label}",
                       f"Les DV possibles d'après les stats ({len(res.candidates)} combinaison(s)) ne peuvent pas sortir "
                       f"d'une rencontre sauvage avec un taux de {rtxt} : le RNG du jeu lie le test de rencontre aux "
                       "deux octets de DV. Causes possibles : Pokémon obtenu autrement (échange, cadeau), stats mal "
                       "lues, ROM ou sauvegarde modifiée, ou (rare) une frame de lag en plus pendant la rencontre."), keep
    return Finding("rng", "wild_dv_ok", 0, f"DV de {name} compatibles avec le RNG{label}",
                   f"{len(keep)} combinaison(s) sur {len(res.candidates)} restent possibles pour une rencontre sauvage "
                   f"(taux {rtxt})."), keep


# --------------------------------------------------------------------------
# Rencontres sauvages
# --------------------------------------------------------------------------
def areas(version: str) -> list:
    return list(data()["wild"][version].keys())


def encounter_check(version: str, area: str, species: str, level: int, water: bool = False):
    """Retourne (probabilité de l'emplacement /256, liste des emplacements) ; 0 si impossible."""
    a = data()["wild"][version].get(area, {})
    table = a.get("water" if water else "grass")
    if not table:
        return 0.0, []
    slots = [i for i, (lv, s) in enumerate(table["slots"]) if s == species and lv == level]
    w = data()["encounter_slots"]
    return sum(w[i] for i in slots) / 256.0, [i + 1 for i in slots]


def encounter_finding(version, area, species, level, water=False, when=None):
    p, slots = encounter_check(version, area, species, level, water)
    name = f"{sp_name(species)} niv. {level}"
    if p == 0:
        table = data()["wild"][version].get(area, {}).get("water" if water else "grass")
        possible = sorted({f"{sp_name(s)} {lv}" for lv, s in table["slots"]}) if table else []
        where = "dans l'eau" if water else "dans les herbes"
        return Finding("combat", "encounter_impossible", 3, f"Rencontre impossible : {name}",
                       f"{name} n'existe pas {where} à {area} en version "
                       f"{VERSIONS[version]}. Possibles : {', '.join(possible) or 'aucune rencontre'}. "
                       "Vérifie la version et le lieu ; sinon, ROM modifiée ou vidéo montée.", when), 0.0
    return Finding("combat", "encounter_ok", 0, f"Rencontre possible : {name}",
                   f"Emplacement(s) {', '.join(map(str, slots))} à {area} : {p * 100:.1f} % des rencontres.",
                   when), p


# --------------------------------------------------------------------------
# Coups critiques
# --------------------------------------------------------------------------
def crit_threshold(base_speed: int, high_crit: bool = False, focus_energy: bool = False) -> int:
    b = base_speed // 2
    if focus_energy:
        b >>= 1
    else:
        b = min(255, b * 2)
    if high_crit:
        b = min(255, b * 2)
        b = min(255, b * 2)
    else:
        b >>= 1
    return b


def crit_chance(base_speed: int, high_crit: bool = False, focus_energy: bool = False) -> float:
    return crit_threshold(base_speed, high_crit, focus_energy) / 256.0


# --------------------------------------------------------------------------
# Dégâts
# --------------------------------------------------------------------------
def apply_stage(stat: int, stage: int) -> int:
    num, den = STAGE_RATIOS[max(-6, min(6, stage)) + 6]
    return max(1, min(999, stat * num // den))


def apply_badge(stat: int, times: int = 1) -> int:
    for _ in range(times):
        stat = min(999, stat + (stat >> 3))
    return stat


def type_multipliers(move_type: str, def_types) -> list:
    t1, t2 = def_types
    return [m for a, d, m in data()["type_chart"] if a == move_type and d in (t1, t2)]


def base_damage(level: int, power: int, atk: int, dfn: int, crit: bool, explode: bool = False) -> int:
    if explode:
        dfn = max(1, dfn >> 1)
    if atk > 255 or dfn > 255:
        atk, dfn = max(1, atk >> 2), dfn >> 2
    if dfn == 0:
        return -1   # le jeu plante (division par 0)
    L = level * 2 if crit else level
    d = (L * 2 // 5 + 2) * power * atk // dfn // 50
    return min(d, 997) + 2


def final_damage(base: int, stab: bool, mults: list) -> int:
    d = base
    if stab:
        d = d + (d >> 1)
    for m in mults:
        d = d * m // 10
        if d == 0:
            return 0
    return d


def roll(d: int, r: int) -> int:
    return d if d < 2 else d * r // 255


@dataclass
class Side:
    species: str
    level: int
    stat_atk: int        # stats « hors combat » (celles affichées / recalculées)
    stat_def: int
    stat_spc: int
    stage_atk: int = 0
    stage_def: int = 0
    stage_spc: int = 0
    badge_atk: int = 0   # nombre d'applications du boost de badge (0 = pas de badge)
    badge_def: int = 0
    badge_spc: int = 0
    reflect: bool = False
    light_screen: bool = False

    def battle(self, which: str) -> int:
        s = {"atk": self.stat_atk, "def": self.stat_def, "spc": self.stat_spc}[which]
        stg = {"atk": self.stage_atk, "def": self.stage_def, "spc": self.stage_spc}[which]
        bdg = {"atk": self.badge_atk, "def": self.badge_def, "spc": self.badge_spc}[which]
        return apply_badge(apply_stage(s, stg), bdg)


def damage_table(attacker: Side, defender: Side, move_key: str) -> dict:
    """{(crit, jet): dégâts} pour les 39 jets et crit oui/non."""
    mv = data()["moves"][move_key]
    if mv["power"] <= 1 and mv["effect"] != "OHKO_EFFECT":
        return {}
    special = mv["special"]
    a_types = sp(attacker.species)["types"]
    d_types = sp(defender.species)["types"]
    stab = mv["type"] in a_types
    mults = type_multipliers(mv["type"], d_types)
    explode = mv["effect"] == "EXPLODE_EFFECT"
    out = {}
    for crit in (False, True):
        if crit:
            atk = attacker.stat_spc if special else attacker.stat_atk
            dfn = defender.stat_spc if special else defender.stat_def
        else:
            atk = attacker.battle("spc" if special else "atk")
            dfn = defender.battle("spc" if special else "def")
            if (defender.light_screen if special else defender.reflect):
                dfn *= 2
        b = base_damage(attacker.level, mv["power"], atk, dfn, crit, explode)
        f = final_damage(b, stab, mults) if b >= 0 else 0
        for r in range(217, 256):
            out[(crit, r)] = roll(f, r)
    return out


def damage_check(attacker: Side, defender: Side, move_key: str, observed: int, crit: Optional[bool]):
    """Jets compatibles avec les dégâts observés. crit=None si on ne sait pas."""
    tab = damage_table(attacker, defender, move_key)
    match = [(c, r) for (c, r), d in tab.items() if d == observed and (crit is None or c == crit)]
    rng = {}
    for c in (False, True):
        vals = [d for (cc, r), d in tab.items() if cc == c]
        if vals:
            rng[c] = (min(vals), max(vals))
    return match, rng


def damage_finding(attacker: Side, defender: Side, move_key: str, observed: int, crit: Optional[bool],
                   defender_hp_left: Optional[int] = None, when=None):
    match, rng = damage_check(attacker, defender, move_key, observed, crit)
    mv = data()["moves"][move_key]["name"]
    who = f"{mv} de {sp_name(attacker.species)} sur {sp_name(defender.species)}"
    rtxt = " ; ".join(f"{'critique' if c else 'normal'} {a}-{b}" for c, (a, b) in rng.items())
    if not match:
        # un coup qui met K.O. peut afficher moins de PV perdus que les dégâts réels
        if defender_hp_left is not None and defender_hp_left == 0:
            return Finding("combat", "damage_ko", 0, f"Dégâts au K.O. : {who}",
                           f"{observed} PV perdus (K.O.) ; dégâts possibles : {rtxt}.", when), None
        return Finding("combat", "damage_impossible", 3, f"Dégâts impossibles : {who}",
                       f"{observed} dégâts observés, mais le calcul du jeu donne : {rtxt}. "
                       "Vérifie les stats, les niveaux de stats (+/-), les badges, Protection/Mur Lumière ; "
                       "si tout est juste, la run est modifiée.", when), None
    p = len(match) / 39 if crit is not None else None
    rolls = sorted({r for _, r in match})
    return Finding("combat", "damage_ok", 0, f"Dégâts possibles : {who}",
                   f"{observed} dégâts → jet(s) {rolls[0]}{'-' + str(rolls[-1]) if len(rolls) > 1 else ''} "
                   f"({len(rolls)}/39). Possibles : {rtxt}.", when), p
