"""Vérification automatique des dégâts à partir de ce qui est lu à l'écran pendant les combats.

Textes Gen 1 (pret/pokered) :
  « Enemy PIDGEY / used TACKLE! », « NIDORINO / used HORN ATTACK! », « Critical hit! »,
  « X's / attack missed! », « Enemy X's / ATTACK fell! » (ou « greatly fell! »),
  « Wild X / appeared! », « <dresseur> sent / out X! », « Go! X! »

- Attaque adverse : les PV du joueur sont affichés en chiffres -> dégâts exacts.
- Attaque du joueur : seule la barre de PV adverse (48 pixels) est visible -> on ne vérifie
  que le premier coup porté à un Pokémon adverse encore à 100 %, à ±1 pixel près.
Ce qu'on ne voit pas à l'écran (badges obtenus) est testé dans toutes ses valeurs possibles,
pour ne jamais signaler à tort un coup légitime.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from . import gen1 as g
from .models import Finding, fmt_time

SKIP_EFFECTS = {"TWO_TO_FIVE_ATTACKS_EFFECT", "ATTACK_TWICE_EFFECT", "TWINEEDLE_EFFECT", "TRAPPING_EFFECT",
                "OHKO_EFFECT", "SPECIAL_DAMAGE_EFFECT", "SUPER_FANG_EFFECT", "BIDE_EFFECT"}
STAT_WORDS = {"ATTACK": "atk", "DEFENSE": "def", "SPEED": "spd", "SPECIAL": "spc",
              "FOR": "atk", "DEF": "def", "VIT": "spd", "SPE": "spc"}     # anglais / français


def match_move(text: str) -> Optional[str]:
    t = "".join(c for c in text.upper() if c.isalnum())
    if not t:
        return None
    for key, mv in g.data()["moves"].items():
        for name in (mv["name"], mv.get("fr", "")):
            n = "".join(c for c in name.upper() if c.isalnum())
            if n and n == t:
                return key
    # caractères illisibles
    best = None
    tt = "".join(c for c in text.upper() if c.isalnum() or c == "?")
    for key, mv in g.data()["moves"].items():
        for name in (mv["name"], mv.get("fr", "")):
            n = "".join(c for c in name.upper() if c.isalnum())
            if n and len(n) == len(tt) and all(a == b or b == "?" for a, b in zip(n, tt)):
                best = key
    return best


@dataclass
class Hit:
    t: float
    attacker: str              # "enemy" ou "player"
    move: str
    enemy_species: Optional[str]
    enemy_level: Optional[int]
    trainer: bool
    player_nick: str
    player_level: Optional[int]
    p_stages: dict
    e_stages: dict
    p_screens: dict
    e_screens: dict
    crit: bool = False
    missed: bool = False
    hp_before: Optional[int] = None
    hp_after: Optional[int] = None
    bar_before: Optional[int] = None
    bar_after: Optional[int] = None
    enemy_fresh: bool = False
    acc_tainted: bool = False    # précision / esquive modifiée pendant ce combat


def _same_name(a: str, b: str) -> bool:
    a, b = a.strip().rstrip("!?"), b.strip().rstrip("!?")
    return len(a) == len(b) and all(x == y or "?" in (x, y) for x, y in zip(a, b))


def _letters(text: str) -> int:
    return sum(c.isalpha() for c in text)


def parse_battles(samples: list) -> list:
    from .screen_analysis import match_species
    hits = []
    st = {"trainer": False, "enemy": None, "e_lv": None, "nick": "", "p_lv": None,
          "p_stages": {"atk": 0, "def": 0, "spc": 0}, "e_stages": {"atk": 0, "def": 0, "spc": 0},
          "p_scr": {"reflect": False, "ls": False}, "e_scr": {"reflect": False, "ls": False},
          "fresh": True, "owner": None, "stat": None, "acc": False}
    pending: Optional[Hit] = None
    last_hp, prev_hp, last_bar, prev_bar = None, None, None, None
    stable_hp, stable_bar = None, None
    prev_text = None
    last_used = None          # (attaquant, nom, attaque) de la dernière attaque comptée
    other_since = True        # un autre texte de combat est apparu depuis

    def reset_enemy():
        st["e_stages"] = {"atk": 0, "def": 0, "spc": 0}
        st["e_scr"] = {"reflect": False, "ls": False}
        st["fresh"] = True

    def finish():
        nonlocal pending
        if pending is not None:
            hits.append(pending)
        pending = None

    for s in samples:
        # PV stables (même valeur deux fois de suite)
        if s.p_hp is not None:
            if s.p_hp == last_hp:
                stable_hp = s.p_hp
            last_hp = s.p_hp
        if s.e_bar is not None:
            if s.e_bar == last_bar:
                stable_bar = s.e_bar
            last_bar = s.e_bar
        if s.e_lv:
            st["e_lv"] = s.e_lv
        if s.p_lv:
            st["p_lv"] = s.p_lv
        if s.hud:
            st["nick"] = s.hud
        if pending is not None:
            if pending.attacker == "enemy" and stable_hp is not None and s.t - pending.t > 0.3:
                pending.hp_after = stable_hp
            if pending.attacker == "player" and stable_bar is not None and s.t - pending.t > 0.3:
                pending.bar_after = stable_bar
            if s.t - pending.t > 8:
                finish()
        text = (s.l1, s.l2)
        if text == prev_text:
            continue
        prev_text = text
        l1, l2 = s.l1, s.l2
        is_used = l2.startswith("used ") or l2.startswith("lance ")
        same_attack = re.search(r"Critical|critique|effective|efficace|missed|échoué|affect", l1 + " " + l2)
        if not is_used and not same_attack and _letters(l1 + l2) >= 4:
            # vrai nouveau texte (pas l'écran vide d'une animation, ni une lecture brouillée)
            if not (last_used and _same_name(l1, last_used[1]) and not l2.strip()):
                other_since = True
        wild_en = l1.startswith("Wild") and "appeared" in l2
        wild_fr = l1.startswith("Un ") and l2.startswith("sauvage")
        fight = "to fight" in l2 or "se battre" in l2
        if wild_en or wild_fr or fight:
            finish()
            st["trainer"] = fight
            st["enemy"] = match_species((l1.split(" ", 1) + [""])[1].rstrip("!")) if (wild_en or wild_fr) else None
            st["p_stages"] = {"atk": 0, "def": 0, "spc": 0}
            st["p_scr"] = {"reflect": False, "ls": False}
            st["acc"] = False
            reset_enemy()
        elif (l2.startswith("out ") and l1.endswith("sent")) or l1.startswith("fait appel"):
            finish()
            st["enemy"] = match_species((l2[4:] if l2.startswith("out ") else l2).rstrip("!"))
            reset_enemy()
        elif re.match(r"^(Go!|Do it!|Get'm!)\s", l1) or l1 in ("En avant!", "Attaque,", "A toi,", "À toi,"):
            finish()
            st["nick"] = (l1.split("!", 1)[1] if "!" in l1 and not l1.startswith("En avant") else l2).strip().rstrip("!")
            st["p_stages"] = {"atk": 0, "def": 0, "spc": 0}
        elif is_used:
            mv = match_move(l2.split(" ", 1)[1].rstrip("!."))
            enemy = l1.startswith("Enemy") or l1.endswith(" ennemi")
            if mv:
                key = ("enemy" if enemy else "player", l1, mv)
                if last_used and not other_since and last_used[0] == key[0] and last_used[2] == mv \
                        and _same_name(l1, last_used[1]):
                    continue      # même texte relu (écriture lettre par lettre, flash, lettre mal lue)
                last_used, other_since = key, False
            finish()
            if enemy:
                sp = match_species(l1[6:] if l1.startswith("Enemy") else l1[:-7])
                if sp:
                    st["enemy"] = sp
            if mv:
                pending = Hit(s.t, "enemy" if enemy else "player", mv, st["enemy"], st["e_lv"], st["trainer"],
                              st["nick"], st["p_lv"], dict(st["p_stages"]), dict(st["e_stages"]),
                              dict(st["p_scr"]), dict(st["e_scr"]), hp_before=stable_hp, bar_before=stable_bar,
                              enemy_fresh=st["fresh"], acc_tainted=st["acc"])
                if not enemy:
                    st["fresh"] = False
        both = l1 + " " + l2
        if ("Critical hit" in both or "Coup critique" in both) and pending:
            pending.crit = True
        if ("missed" in l2 or "échoué" in both or "chou" in l2) and pending:
            pending.missed = True
        if l1.endswith("'s"):
            st["owner"] = "enemy" if l1.startswith("Enemy") else "player"
        if l2.startswith("gagne ") or l2.startswith("perd "):          # français : « X / gagne FOR! »
            st["owner"] = "enemy" if l1.endswith("ennemi") else "player"
        for w, k in STAT_WORDS.items():
            if re.search(r"\b" + w + r"\b", both):
                st["stat"] = k
        if re.search(r"\b(ACCURACY|EVADE|PRE|ESQ)\b", both):
            st["acc"] = True
        up = "rose" in l2 or l2.startswith("gagne")
        down = "fell" in l2 or l2.startswith("perd")
        if (up or down) and st["owner"] and st["stat"] in ("atk", "def", "spc"):
            n = 2 if ("greatly" in both or "fond" in both) else 1
            sign = 1 if up else -1
            stages = st["e_stages"] if st["owner"] == "enemy" else st["p_stages"]
            stages[st["stat"]] = max(-6, min(6, stages[st["stat"]] + sign * n))
        if "armor" in l1 + " " + l2 and pending:
            (st["p_scr"] if pending.attacker == "player" else st["e_scr"])["reflect"] = True
        if "special attacks" in l1 + " " + l2 and pending:
            (st["p_scr"] if pending.attacker == "player" else st["e_scr"])["ls"] = True
    finish()
    return hits


def _player_stats(nick, t, observations):
    best = None
    for (tt, lvl, stats, sp) in observations.get(nick, []):
        if tt <= t + 1:
            best = (lvl, stats, sp)
    return best


def check_hits(hits: list, observations: dict) -> list:
    """observations : surnom -> [(t, niveau, stats, espèce)]."""
    F = []
    checked = impossible = 0
    for h in hits:
        mv = g.data()["moves"].get(h.move)
        if not mv or mv["power"] <= 1 or mv["effect"] in SKIP_EFFECTS or h.missed or not h.enemy_species \
                or not h.enemy_level:
            continue
        ps = _player_stats(h.player_nick, h.t, observations)
        if not ps:
            continue
        p_lvl, p_stats, p_sp = ps
        if not all(k in p_stats for k in ("atk", "def", "spc")):
            continue
        dv_list = [g.TRAINER_DVS] if h.trainer else [(a, d, 0, c) for a in range(16) for d in range(16)
                                                    for c in range(16)]
        if h.attacker == "enemy" and h.hp_before is not None and h.hp_after is not None:
            obs = h.hp_before - h.hp_after
            if obs <= 0:
                continue
            ko = h.hp_after == 0
            ok, rng = False, None
            seen = set()
            for dvs in dv_list:
                es = g.calc_stats(h.enemy_species, h.enemy_level, dvs)
                key = (es["atk"], es["spc"])
                if key in seen:
                    continue
                seen.add(key)
                att = g.Side(h.enemy_species, h.enemy_level, es["atk"], es["def"], es["spc"],
                             h.e_stages["atk"], h.e_stages["def"], h.e_stages["spc"])
                for bd in range(0, 3):
                    dfn = g.Side(p_sp, h.player_level or p_lvl, p_stats["atk"], p_stats["def"], p_stats["spc"],
                                 h.p_stages["atk"], h.p_stages["def"], h.p_stages["spc"], 0, bd, bd,
                                 h.p_screens["reflect"], h.p_screens["ls"])
                    tab = g.damage_table(att, dfn, h.move)
                    vals = [d for (c, r), d in tab.items() if c == h.crit]
                    if not vals:
                        continue
                    rng = (min(vals), max(vals)) if rng is None else (min(rng[0], min(vals)), max(rng[1], max(vals)))
                    if (ko and obs <= max(vals)) or obs in vals:
                        ok = True
                        break
                if ok:
                    break
            if rng is None:
                continue
            checked += 1
            if not ok:
                impossible += 1
                F.append(Finding("écran", "auto_damage_impossible", 2,
                                 f"Dégâts impossibles : {mv['name']} de {g.sp_name(h.enemy_species)}",
                                 f"Lu à l'écran à {fmt_time(h.t)} : {obs} PV perdus "
                                 f"({h.hp_before} → {h.hp_after}){' sur un coup critique' if h.crit else ''}, "
                                 f"mais le jeu ne peut infliger que {rng[0]}-{rng[1]} dans cette situation "
                                 "(tous les DV adverses et boosts de badge testés). À vérifier image par image.",
                                 h.t))
        elif h.attacker == "player" and h.enemy_fresh and h.bar_before == 48 and h.bar_after is not None:
            drop_ok, any_calc = False, False
            seen = set()
            for dvs in ([g.TRAINER_DVS] if h.trainer else
                        [(a, d, s, c) for a in (0, 1) for s in (0, 1) for d in range(16) for c in range(16)]):
                es = g.calc_stats(h.enemy_species, h.enemy_level, dvs)
                key = (es["hp"], es["def"], es["spc"])
                if key in seen:
                    continue
                seen.add(key)
                dfn = g.Side(h.enemy_species, h.enemy_level, es["atk"], es["def"], es["spc"],
                             h.e_stages["atk"], h.e_stages["def"], h.e_stages["spc"], 0, 0, 0,
                             h.e_screens["reflect"], h.e_screens["ls"])
                for bd in range(0, 3):
                    att = g.Side(p_sp, h.player_level or p_lvl, p_stats["atk"], p_stats["def"], p_stats["spc"],
                                 h.p_stages["atk"], h.p_stages["def"], h.p_stages["spc"], bd, 0, bd)
                    tab = g.damage_table(att, dfn, h.move)
                    for (c, r), d in tab.items():
                        if c != h.crit:
                            continue
                        any_calc = True
                        hp = max(0, es["hp"] - d)
                        px = hp * 48 // es["hp"]
                        if hp > 0 and px == 0:
                            px = 1
                        if abs(px - h.bar_after) <= 1:
                            drop_ok = True
                            break
                    if drop_ok:
                        break
                if drop_ok:
                    break
            if not any_calc:
                continue
            checked += 1
            if not drop_ok:
                impossible += 1
                F.append(Finding("écran", "auto_damage_impossible", 2,
                                 f"Dégâts impossibles : {mv['name']} sur {g.sp_name(h.enemy_species)}",
                                 f"Lu à l'écran à {fmt_time(h.t)} : la barre de PV adverse passe de 48 à "
                                 f"{h.bar_after} pixels{' sur un coup critique' if h.crit else ''}, ce qu'aucun DV "
                                 "adverse ni jet de dégâts ne permet. À vérifier image par image.", h.t))
    if checked:
        F.append(Finding("écran", "auto_damage_summary", 0, "Dégâts vérifiés automatiquement",
                         f"{checked} coup(s) vérifié(s) à partir de l'écran, {impossible} impossible(s)."))
    return F
