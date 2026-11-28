"""Suivi de la cohérence du RNG au fil de la run.

L'état exact du RNG Gen 1 ne peut pas être suivi depuis une vidéo : la routine Random_ (pokered,
engine/math/random.asm) ajoute à chaque tirage le registre DIV de la Game Boy, qui dépend de chaque
cycle écoulé depuis l'allumage et n'est jamais affiché.

On suit donc ce que le RNG PRODUIT, comparé aux probabilités exactes du jeu :
  - coups critiques   : seuil de CriticalHitTest (vitesse de base, attaque à taux élevé)
  - précision         : MoveHitTest -> touche si aléatoire < précision * 255 / 100 (Météores ne rate jamais)
  - jets de dégâts    : RandomizeDamage -> jet uniforme 217..255 (attaques adverses, dresseurs : DV connus)
  - DV                : tirés uniformément (0..15)
Pour chaque événement on mesure s'il est favorable ou défavorable au joueur. Une run normale alterne
passages chanceux et malchanceux ; une run recollée à partir des meilleures tentatives est chanceuse
presque partout. On calcule un indice de chance global (écart-type) et par tranche de 5 minutes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from . import gen1 as g
from .models import Finding, fmt_time

WINDOW = 300.0   # tranches de 5 minutes


@dataclass
class RngEvent:
    t: float
    label: str
    p: float           # probabilité de l'issue favorable au joueur
    favorable: bool    # l'issue observée est-elle favorable ?
    z: float           # contribution (+ = chanceux)


@dataclass
class RngReport:
    events: list = field(default_factory=list)
    windows: list = field(default_factory=list)      # (début, fin, z, n)
    z_total: float = 0.0
    findings: list = field(default_factory=list)


def _bern(t, label, p_fav, fav):
    p_fav = min(max(p_fav, 1e-6), 1 - 1e-6)
    z = ((1.0 if fav else 0.0) - p_fav) / math.sqrt(p_fav * (1 - p_fav))
    return RngEvent(t, label, p_fav, fav, z)


def track(hits: list, species_of_nick: dict, stats_obs: dict = None, dv_results: dict = None) -> RngReport:
    """hits : sortie de battle_check.parse_battles ; species_of_nick : surnom -> espèce."""
    rep = RngReport()
    ev = rep.events
    data = g.data()
    for h in hits:
        mv = data["moves"].get(h.move)
        if not mv or mv["power"] <= 1:
            continue
        player_turn = h.attacker == "player"
        att_sp = species_of_nick.get(h.player_nick) if player_turn else h.enemy_species
        name = mv["name"]
        who = (h.player_nick or "joueur") if player_turn else (g.sp_name(h.enemy_species) + " adverse"
                                                                 if h.enemy_species else "adversaire")
        # précision (sans modification de précision / esquive observée)
        if mv["effect"] != "SWIFT_EFFECT" and not getattr(h, "acc_tainted", False):
            acc = mv["acc"] * 255 // 100
            p_hit = acc / 256
            hit = not h.missed
            if player_turn:
                ev.append(_bern(h.t, f"{who} : {name} {'touche' if hit else 'rate'}", p_hit, hit))
            else:
                ev.append(_bern(h.t, f"{who} : {name} {'touche' if hit else 'rate'}", 1 - p_hit, not hit))
        if h.missed or not att_sp:
            continue
        # coup critique
        p_crit = g.crit_chance(g.sp(att_sp)["base"][3], mv["high_crit"])
        if 0 < p_crit < 1:
            if player_turn:
                ev.append(_bern(h.t, f"{who} : {name} {'critique' if h.crit else 'pas de critique'}",
                                p_crit, h.crit))
            else:
                ev.append(_bern(h.t, f"{who} : {name} {'critique' if h.crit else 'pas de critique'}",
                                1 - p_crit, not h.crit))
        # jet de dégâts adverse (dresseur : DV connus, PV du joueur lisibles)
        if not player_turn and h.trainer and h.hp_before is not None and h.hp_after is not None \
                and h.hp_after > 0 and stats_obs:
            obs = h.hp_before - h.hp_after
            ps = None
            for (tt, lvl, st, sp) in stats_obs.get(h.player_nick, []):
                if tt <= h.t + 1:
                    ps = (lvl, st, sp)
            if obs > 0 and ps and all(k in ps[1] for k in ("atk", "def", "spc")) and h.enemy_level:
                es = g.calc_stats(h.enemy_species, h.enemy_level, g.TRAINER_DVS)
                att = g.Side(h.enemy_species, h.enemy_level, es["atk"], es["def"], es["spc"],
                             h.e_stages["atk"], h.e_stages["def"], h.e_stages["spc"])
                rolls = set()
                for bd in range(3):
                    dfn = g.Side(ps[2], h.player_level or ps[0], ps[1]["atk"], ps[1]["def"], ps[1]["spc"],
                                 h.p_stages["atk"], h.p_stages["def"], h.p_stages["spc"], 0, bd, bd,
                                 h.p_screens["reflect"], h.p_screens["ls"])
                    for (c, r), d in g.damage_table(att, dfn, h.move).items():
                        if c == h.crit and d == obs:
                            rolls.add(r)
                if rolls and len(rolls) < 39:
                    u = sum((r - 217) / 38 for r in rolls) / len(rolls)   # 0 = jet le plus bas
                    z = (0.5 - u) * math.sqrt(12)                          # jet bas = chanceux
                    ev.append(RngEvent(h.t, f"{who} : jet de dégâts {min(rolls)}-{max(rolls)} sur 255",
                                       0.5, u < 0.5, z))
    # DV des Pokémon du joueur (si trouvés de façon assez précise)
    for nick, (sp, res, observations) in (dv_results or {}).items():
        if res.possible and len(res.candidates) <= 64 and observations:
            mins = [min(res.per_stat[s]) for s in ("atk", "def", "spd", "spc")]
            u = sum((15 - m) / 15 for m in mins) / 4       # 0 = DV parfaits
            ev.append(RngEvent(0.0, f"DV de {nick} ≥ " + "/".join(map(str, mins)), 0.5, u < 0.5,
                               (0.5 - u) * math.sqrt(12) * 2))
    ev.sort(key=lambda e: e.t)
    if not ev:
        return rep
    rep.z_total = sum(e.z for e in ev) / math.sqrt(len(ev))
    end = max(e.t for e in ev)
    t0 = 0.0
    while t0 <= end:
        w = [e for e in ev if t0 <= e.t < t0 + WINDOW]
        if len(w) >= 3:
            rep.windows.append((t0, t0 + WINDOW, sum(e.z for e in w) / math.sqrt(len(w)), len(w)))
        t0 += WINDOW
    _findings(rep)
    return rep


def _findings(rep: RngReport):
    F = rep.findings
    n = len(rep.events)
    z = rep.z_total
    win = rep.windows
    neg = sum(1 for w in win if w[2] < 0)
    F.append(Finding("rng", "rng_summary", 0, "Suivi du RNG",
                     f"{n} tirages observés (précision, critiques, jets de dégâts, DV). Indice de chance global : "
                     f"{z:+.2f} écart-type (0 = chance moyenne, + = chanceux). Tranches de 5 min malchanceuses : "
                     f"{neg}/{len(win)}."))
    if n >= 30 and z > 4.5:
        F.append(Finding("rng", "rng_too_lucky", 2, "Chance très au-dessus de la normale",
                         f"Indice de chance {z:+.2f} écart-type sur {n} tirages : moins d'une chance sur "
                         f"{_one_in(z)} pour une seule run honnête. Les records sont des runs chanceuses par nature, "
                         "mais à ce niveau il faut vérifier les passages les plus chanceux."))
    elif n >= 30 and z > 3:
        F.append(Finding("rng", "rng_lucky", 1, "Run très chanceuse",
                         f"Indice de chance {z:+.2f} écart-type sur {n} tirages (environ 1 run sur {_one_in(z)}). "
                         "Normal pour un record, à croiser avec les autres indices."))
    if len(win) >= 8:
        p_all = 0.5 ** len(win) * sum(math.comb(len(win), k) for k in range(0, neg + 1))
        if p_all < 0.001:
            F.append(Finding("rng", "rng_no_bad_luck", 2, "Presque aucun passage malchanceux",
                             f"Seulement {neg} tranche(s) de 5 min malchanceuse(s) sur {len(win)} (probabilité "
                             f"{p_all:.2g} si le RNG est normal). C'est la signature d'une run recollée à partir des "
                             "meilleures tentatives de chaque passage. À vérifier, pas une preuve."))
    if z < -3 and n >= 30:
        F.append(Finding("rng", "rng_unlucky", 0, "Run plutôt malchanceuse",
                         f"Indice de chance {z:+.2f} écart-type : rien de suspect de ce côté."))


def _one_in(z: float) -> str:
    p = 0.5 * math.erfc(z / math.sqrt(2))
    return f"{1 / p:,.0f}".replace(",", " ") if p > 0 else "∞"
