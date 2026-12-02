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
    hp_after_n: int = 0          # nombre de lectures consécutives identiques des PV après le coup
    bar_after_n: int = 0         # idem pour la barre adverse
    hp_verified: bool = False    # PV chiffrés confirmés par la barre de PV du joueur (avant et après)
    hp_verified_before: bool = False
    trap_cont: bool = False      # tour suivant de Ligotage / Danse Flamme… : mêmes dégâts, ni critique ni précision
    focus: bool = False          # l'attaquant a utilisé Puissance (Focus Energy) : critiques 4 fois plus rares (bug)
    no_effect: bool = False      # « It doesn't affect X! » (immunité, Dévorêve sur un Pokémon éveillé) : ni dégâts
                                 # ni message de critique


def _same_name(a: str, b: str) -> bool:
    a, b = a.strip().rstrip("!?"), b.strip().rstrip("!?")
    return len(a) == len(b) and all(x == y or "?" in (x, y) for x, y in zip(a, b))


def _letters(text: str) -> int:
    return sum(c.isalpha() for c in text)


def _alnum(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def _like_used(l1: str, l2: str, last_used) -> bool:
    """Lecture brouillée du dernier « X used Y! » (écran qui tremble, boîte décalée) ?"""
    import difflib
    ref = _alnum(last_used[1] + "USED" + g.data()["moves"][last_used[2]]["name"]) if last_used[2] else _alnum(last_used[1])
    got = _alnum(l1 + l2)
    return bool(got) and difflib.SequenceMatcher(None, got, ref).ratio() >= 0.6


_KNOWN = re.compile(r"^(Go!|Do it!|Get'm!|En avant!|Attaque,|A toi,|À toi,|Wild |Enemy .* fainted|.* fainted!)|"
                    r"(come back|sent|appeared|fainted|Got away|gained|grew to|K\.O\.|revient|sauvage|"
                    r"rose|fell|poisoned|paralyzed|asleep|frozen|burned|confused|empoisonn|endormi|"
                    r"gagne |perd )")


def _known_text(l1: str, l2: str) -> bool:
    """Texte de combat reconnu (il ne peut pas venir d'une lecture brouillée)."""
    both = l1 + " " + l2
    return bool(_KNOWN.search(both)) or any(c in both for c in CONTINUE + INTERRUPT)


# textes du jeu (pret/pokered, einstein95/pokered-fr) où un Pokémon agit sans « X used Y! »
CONTINUE = ("thrashing about", "attack continues", "cogne à fond", "attaque encore")
TRAP_CONT = ("attack continues", "attaque encore")
INTERRUPT = ("must recharge", "fast asleep", "can't move", "hurt itself", "its confusion", "fully paralyzed",
             "flinched", "unleashed energy", "is confused", "folie lui", "envoie la sauce", "dort", "paralysé",
             "a peur", "doit se reposer", "est confus")


def parse_battles(samples: list) -> list:
    from .screen_analysis import match_species
    hits = []
    st = {"trainer": False, "enemy": None, "e_lv": None, "nick": "", "p_lv": None,
          "p_stages": {"atk": 0, "def": 0, "spc": 0}, "e_stages": {"atk": 0, "def": 0, "spc": 0},
          "p_scr": {"reflect": False, "ls": False}, "e_scr": {"reflect": False, "ls": False},
          "fresh": True, "owner": None, "stat": None, "acc": False, "last_mv": {"player": None, "enemy": None},
          "focus": {"player": False, "enemy": False}}
    pending: Optional[Hit] = None
    last_hp, prev_hp, last_bar, prev_bar = None, None, None, None
    stable_hp, stable_bar = None, None
    bar_t = -1e9              # instant de la dernière lecture stable de la barre adverse
    prev_text = None
    last_used = None          # (attaquant, nom, attaque) de la dernière attaque comptée
    other_since = True        # un autre texte de combat est apparu depuis
    cand_text = None          # texte inconnu vu une fois, à confirmer

    def reset_enemy():
        nonlocal stable_bar, last_bar
        stable_bar, last_bar = None, None     # jamais la barre d'un combat précédent
        st["e_stages"] = {"atk": 0, "def": 0, "spc": 0}
        st["e_scr"] = {"reflect": False, "ls": False}
        st["fresh"] = True
        st["focus"]["enemy"] = False

    def finish():
        nonlocal pending
        if pending is not None:
            hits.append(pending)
        pending = None

    stable_ok = False
    for s in samples:
        # PV chiffrés : rejetés s'ils dépassent le maximum ou ne collent pas à la barre de PV du joueur
        # (le jeu affiche hp * 48 // max pixels) ; gardés s'ils sont stables deux lectures de suite
        php, verified = s.p_hp, False
        pmax, pbar = getattr(s, "p_max", None), getattr(s, "p_bar", None)
        if php is not None and pmax:
            if php > pmax:
                php = None
            elif pbar is not None:
                from .gbscreen import hp_to_pixels
                if abs(hp_to_pixels(php, pmax) - pbar) <= 1:
                    verified = True
                else:
                    php = None
        if php is not None:
            if php == last_hp:
                stable_hp, stable_ok = php, verified
            last_hp = php
        if s.e_bar is not None:
            if s.e_bar == last_bar:
                stable_bar = s.e_bar
                bar_t = s.t
            last_bar = s.e_bar
        if s.e_lv:
            st["e_lv"] = s.e_lv
        if s.p_lv:
            st["p_lv"] = s.p_lv
        if s.hud:
            from .nicknames import norm
            st["nick"] = norm(s.hud) or s.hud
        if pending is not None:
            # on garde le premier palier atteint après les dégâts : si les PV (ou la barre) rebougent ensuite, c'est
            # un autre coup dont le texte n'a pas été lu (le même texte relu d'un tour à l'autre est fusionné)
            if pending.attacker == "enemy" and stable_hp is not None and s.t - pending.t > 0.3 and \
                    not (pending.hp_after_n >= 3 and pending.hp_after != pending.hp_before and
                         stable_hp != pending.hp_after):
                if php is not None and php == stable_hp:
                    pending.hp_after_n = pending.hp_after_n + 1 if pending.hp_after == stable_hp else 1
                    pending.hp_verified = pending.hp_verified_before and stable_ok
                pending.hp_after = stable_hp
            if pending.attacker == "player" and stable_bar is not None and bar_t > pending.t + 0.3 and \
                    not (pending.bar_after_n >= 3 and pending.bar_after != pending.bar_before and
                         stable_bar != pending.bar_after):
                if s.e_bar is not None and s.e_bar == stable_bar:
                    pending.bar_after_n = pending.bar_after_n + 1 if pending.bar_after == stable_bar else 1
                pending.bar_after = stable_bar     # seulement une barre relue après le coup
            if s.t - pending.t > 8:
                finish()
        text = (s.l1, s.l2)
        if text == prev_text:
            if cand_text is not None and text == cand_text:
                other_since, cand_text = True, None      # texte inconnu relu à l'identique : il existe vraiment
            continue
        prev_text = text
        l1, l2 = s.l1, s.l2
        is_used = l2.startswith("used ") or l2.startswith("lance ")
        same_attack = re.search(r"Critical|critique|effective|efficace|missed|échoué|affect|Hit the enemy|times!|"
                                r"touché|fois!", l1 + " " + l2)
        if not is_used and not same_attack and _letters(l1 + l2) >= 4:
            # vrai nouveau texte (pas l'écran vide d'une animation, ni une lecture brouillée) ?
            if last_used and _same_name(l1, last_used[1]) and not l2.strip():
                pass
            elif _known_text(l1, l2):
                other_since, cand_text = True, None
            elif not (last_used and _like_used(l1, l2, last_used)):
                # Quand l'adversaire frappe, tout l'écran tremble : la boîte de texte bouge et se lit de travers
                # pendant une demi-seconde. Un texte qu'on ne reconnaît pas ne compte qu'une fois relu à
                # l'identique, sinon la même attaque serait comptée deux fois (et ses critiques une seule).
                cand_text = text
        elif is_used and not match_move(l2.split(" ", 1)[1].rstrip("!.") if " " in l2 else "") \
                and _letters(l1) >= 3 and l2.rstrip().endswith("!"):
            other_since = True                    # objet utilisé (« RED used POTION! ») : un vrai tour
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
            st["focus"]["player"] = False
            reset_enemy()
        elif (l2.startswith("out ") and l1.endswith("sent")) or l1.startswith("fait appel"):
            finish()
            st["enemy"] = match_species((l2[4:] if l2.startswith("out ") else l2).rstrip("!"))
            reset_enemy()
        elif re.match(r"^(Go!|Do it!|Get'm!)\s", l1) or l1 in ("En avant!", "Attaque,", "A toi,", "À toi,"):
            finish()
            st["nick"] = (l1.split("!", 1)[1] if "!" in l1 and not l1.startswith("En avant") else l2).strip().rstrip("!")
            st["p_stages"] = {"atk": 0, "def": 0, "spc": 0}
            st["focus"]["player"] = False
        elif any(c in l2 for c in CONTINUE):
            # Thrash / Petal Dance, attaques qui continuent (Wrap, Fire Spin…) : nouvelle attaque, même coup
            enemy = l1.startswith("Enemy") or l1.endswith(" ennemi") or l1.endswith(" ennemi's")
            side = "enemy" if enemy else "player"
            mv = st["last_mv"][side]
            user = l1[:-2] if l1.endswith("'s") else l1
            key = (side, user + "#suite", mv)
            if last_used and not other_since and last_used[:3] == key:
                continue
            finish()
            last_used, other_since = key, False
            if mv:
                pending = Hit(s.t, side, mv, st["enemy"], st["e_lv"], st["trainer"], st["nick"], st["p_lv"],
                              dict(st["p_stages"]), dict(st["e_stages"]), dict(st["p_scr"]), dict(st["e_scr"]),
                              hp_before=stable_hp, bar_before=(stable_bar if s.t - bar_t < 2.0 else None),
                              enemy_fresh=st["fresh"] and not enemy, acc_tainted=st["acc"])
                pending.hp_verified_before = stable_ok
                pending.focus = st["focus"][pending.attacker]
                # « attack continues » : le jeu reprend les dégâts du premier tour sans nouveau tirage
                # (pokered, CheckPlayerStatusConditions : USING_TRAPPING_MOVE -> getPlayerAnimationType)
                pending.trap_cont = any(c in l2 for c in TRAP_CONT)
                if not enemy:
                    st["fresh"] = False
        elif any(c in l1 + " " + l2 for c in INTERRUPT):
            # le Pokémon n'attaque pas (sommeil, recharge, paralysie, confusion) : rien à coller au coup précédent
            finish()
        elif is_used:
            mv = match_move(l2.split(" ", 1)[1].rstrip("!."))
            enemy = l1.startswith("Enemy") or l1.endswith(" ennemi")
            if mv and not l2.rstrip().endswith("!"):
                # texte encore en train de s'écrire : « used THUNDER » peut devenir « used THUNDERBOLT! »
                name = g.data()["moves"][mv]["name"].upper()
                if any(m_["name"].upper().startswith(name) and m_["name"].upper() != name
                       for m_ in g.data()["moves"].values()):
                    continue
            if mv and pending is not None and not other_since and last_used and \
                    last_used[0] == ("enemy" if enemy else "player") and _same_name(l1, last_used[1]) and \
                    pending.move != mv and g.data()["moves"][mv]["name"].upper().startswith(
                        g.data()["moves"][pending.move]["name"].upper()):
                pending.move = mv          # même attaque, nom lu en entier cette fois
                last_used = (last_used[0], last_used[1], mv)
                continue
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
                st["last_mv"]["enemy" if enemy else "player"] = mv
                pending = Hit(s.t, "enemy" if enemy else "player", mv, st["enemy"], st["e_lv"], st["trainer"],
                              st["nick"], st["p_lv"], dict(st["p_stages"]), dict(st["e_stages"]),
                              dict(st["p_scr"]), dict(st["e_scr"]), hp_before=stable_hp, bar_before=(stable_bar if s.t - bar_t < 2.0 else None),
                              enemy_fresh=st["fresh"], acc_tainted=st["acc"])
                pending.hp_verified_before = stable_ok
                pending.focus = st["focus"][pending.attacker]
                if not enemy:
                    st["fresh"] = False
        both = l1 + " " + l2
        if ("Critical hit" in both or "Coup critique" in both) and pending:
            pending.crit = True
        if ("missed" in l2 or "échoué" in both or "chou" in l2) and pending:
            pending.missed = True
        if pending and (re.search(r"(doesn't|didn't|does not) affect", both) or "n'affecte" in both
                        or "affecte pas" in both):
            pending.no_effect = True
        if "getting pumped" in l2 or "accroît sa force" in l2 or "accroit sa force" in l2:
            # Puissance (pokered, FocusEnergyEffect) : à cause d'un bug, divise par 4 le taux de critiques
            st["focus"]["enemy" if (l1.startswith("Enemy") or "ennemi" in l1) else "player"] = True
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


def _player_stats(nick, t, observations, sp_now=None):
    """Dernières stats lues du Pokémon « nick » avant t (de l'espèce sp_now si on la connaît). Si plusieurs
    espèces portent ce surnom et qu'on ne sait pas laquelle est sur le terrain : rien."""
    rows = [r for r in observations.get(nick, []) if r[0] <= t + 1]
    if sp_now:
        rows = [r for r in rows if r[3] == sp_now]
    elif len({r[3] for r in observations.get(nick, [])}) > 1:
        return None
    return (rows[-1][1], rows[-1][2], rows[-1][3]) if rows else None


def _adj(st, key, delta):
    return max(-6, min(6, st[key] + delta))


def check_hits(hits: list, observations: dict, species_at=None, require_verified: bool = False) -> list:
    """observations : surnom -> [(t, niveau, stats, espèce)] ; species_at(surnom, t) : espèce à ce moment.

    Un coup n'est déclaré impossible que s'il l'est aussi avec une marge pour ce que la lecture de l'écran a pu
    rater : baisse ou hausse de stat non lue (Leer, Growl…), barre de PV à 2 pixels près.
    Les stats du joueur ne servent que si elles ont été lues au même niveau et à la même espèce que pendant le coup.
    """
    F = []
    checked = impossible = 0
    for h in hits:
        mv = g.data()["moves"].get(h.move)
        if not mv or mv["power"] <= 1 or mv["effect"] in SKIP_EFFECTS or h.missed or not h.enemy_species \
                or not h.enemy_level or h.trap_cont or h.no_effect:
            continue
        now = species_at(h.player_nick, h.t) if species_at is not None else None
        ps = _player_stats(h.player_nick, h.t, observations, now)
        if not ps:
            continue
        p_lvl, p_stats, p_sp = ps
        if not all(k in p_stats for k in ("atk", "def", "spc")):
            continue
        if h.player_level and h.player_level != p_lvl:
            continue        # niveau pris depuis le dernier relevé : stats inconnues
        if now and now != p_sp:
            continue        # évolution depuis le dernier relevé : stats recalculées par le jeu
        lvl = h.player_level or p_lvl

        def enemy_hit_ok(relaxed):
            obs = h.hp_before - h.hp_after
            ko = h.hp_after == 0
            rng = None
            crits = (h.crit,)
            # une seule baisse de stat non lue : Défense du joueur (Leer, Tail Whip) ou Attaque adverse (Growl)
            pairs = ((0, 0), (-1, 0), (0, -1)) if relaxed else ((0, 0),)
            dv_list = [g.TRAINER_DVS] if h.trainer else [(a, d, 0, c) for a in range(16) for d in range(16)
                                                        for c in range(16)]
            seen = set()
            for dvs in dv_list:
                es = g.calc_stats(h.enemy_species, h.enemy_level, dvs)
                key = (es["atk"], es["spc"])
                if key in seen:
                    continue
                seen.add(key)
                for da, dd in pairs:
                    att = g.Side(h.enemy_species, h.enemy_level, es["atk"], es["def"], es["spc"],
                                 _adj(h.e_stages, "atk", da), h.e_stages["def"], _adj(h.e_stages, "spc", da))
                    for bd in range(0, 3):
                        dfn = g.Side(p_sp, lvl, p_stats["atk"], p_stats["def"], p_stats["spc"],
                                     h.p_stages["atk"], _adj(h.p_stages, "def", dd), _adj(h.p_stages, "spc", dd),
                                     0, bd, bd, h.p_screens["reflect"], h.p_screens["ls"])
                        tab = g.damage_table(att, dfn, h.move)
                        vals = [d for (c, r), d in tab.items() if c in crits]
                        if not vals:
                            continue
                        if not relaxed:
                            rng = (min(vals), max(vals)) if rng is None else \
                                (min(rng[0], min(vals)), max(rng[1], max(vals)))
                        if (ko and obs <= max(vals)) or obs in vals:
                            return True, rng
            return False, rng

        def player_hit_ok(relaxed):
            crits = (h.crit,)
            # une seule baisse ou hausse non lue : Défense adverse (Leer, Tail Whip / Harden, Defense Curl)
            # ou Attaque du joueur (Growl)
            pairs = ((0, 0), (0, -1), (0, 1), (-1, 0)) if relaxed else ((0, 0),)
            tol = 2 if relaxed else 1
            any_calc = False
            seen = set()
            for dvs in ([g.TRAINER_DVS] if h.trainer else
                        [(a, d, s_, c) for a in (0, 1) for s_ in (0, 1) for d in range(16) for c in range(16)]):
                es = g.calc_stats(h.enemy_species, h.enemy_level, dvs)
                key = (es["hp"], es["def"], es["spc"])
                if key in seen:
                    continue
                seen.add(key)
                for da, dd in pairs:
                    dfn = g.Side(h.enemy_species, h.enemy_level, es["atk"], es["def"], es["spc"],
                                 h.e_stages["atk"], _adj(h.e_stages, "def", dd), _adj(h.e_stages, "spc", dd),
                                 0, 0, 0, h.e_screens["reflect"], h.e_screens["ls"])
                    for bd in range(0, 3):
                        att = g.Side(p_sp, lvl, p_stats["atk"], p_stats["def"], p_stats["spc"],
                                     _adj(h.p_stages, "atk", da), h.p_stages["def"], _adj(h.p_stages, "spc", da),
                                     bd, 0, bd)
                        tab = g.damage_table(att, dfn, h.move)
                        for (c, r), d in tab.items():
                            if c not in crits:
                                continue
                            any_calc = True
                            hp = max(0, es["hp"] - d)
                            px = hp * 48 // es["hp"]
                            if hp > 0 and px == 0:
                                px = 1
                            if abs(px - h.bar_after) <= tol:
                                return True, True
            return False, any_calc

        if h.attacker == "enemy" and h.hp_before is not None and h.hp_after is not None:
            obs = h.hp_before - h.hp_after
            if obs <= 0:
                continue
            # PV après le coup lus au moins 3 fois de suite (2 si K.O., l'écran change vite), et confirmés par
            # la barre de PV du joueur quand la vidéo permet de la lire
            if h.hp_after_n < (2 if h.hp_after == 0 else 3) or (require_verified and not h.hp_verified):
                continue
            ok, rng = enemy_hit_ok(False)
            if rng is None:
                continue
            checked += 1
            if not ok and not enemy_hit_ok(True)[0]:
                # PV non confirmés par la barre : un chiffre des dizaines (ou centaines) pâle peut être pris pour une
                # case vide (« 33 » lu « 3 ») ; si le nombre complet donne des dégâts normaux, la lecture est en cause
                lost = next((a for k in range(1, 10) for a in [h.hp_after + k * 10 ** len(str(h.hp_after))]
                             if a < h.hp_before and rng[0] <= h.hp_before - a <= rng[1]), None)
                if lost is not None and not h.hp_verified:
                    F.append(Finding("écran", "auto_damage_impossible", 0,
                                     f"Dégâts incohérents (lecture douteuse) : {mv['name']} de {g.sp_name(h.enemy_species)}",
                                     f"Lu à l'écran à {fmt_time(h.t)} : {obs} PV perdus "
                                     f"({h.hp_before} → {h.hp_after}){' sur un coup critique' if h.crit else ''}, "
                                     f"mais le jeu ne peut infliger que {rng[0]}-{rng[1]} dans cette situation. "
                                     f"La barre de PV n'a pas confirmé la lecture, et {lost} PV (un chiffre manqué) "
                                     "donnerait des dégâts normaux.", h.t))
                    continue
                impossible += 1
                F.append(Finding("écran", "auto_damage_impossible", 2,
                                 f"Dégâts impossibles : {mv['name']} de {g.sp_name(h.enemy_species)}",
                                 f"Lu à l'écran à {fmt_time(h.t)} : {obs} PV perdus "
                                 f"({h.hp_before} → {h.hp_after}){' sur un coup critique' if h.crit else ''}, "
                                 f"mais le jeu ne peut infliger que {rng[0]}-{rng[1]} dans cette situation. Tous les DV "
                                 "adverses, les boosts de badge et une baisse de stat non lue ont été testés. À vérifier image par image.", h.t))
        elif h.attacker == "player" and h.enemy_fresh and h.bar_before == 48 and h.bar_after is not None \
                and h.bar_after < 48:
            # un coup qui touche enlève toujours au moins 1 pixel : une barre restée pleine n'a pas été relue
            if h.bar_after_n < (2 if h.bar_after == 0 else 3):
                continue
            ok, any_calc = player_hit_ok(False)
            if not any_calc:
                continue
            checked += 1
            if not ok and not player_hit_ok(True)[0]:
                impossible += 1
                F.append(Finding("écran", "auto_damage_impossible", 2,
                                 f"Dégâts impossibles : {mv['name']} sur {g.sp_name(h.enemy_species)}",
                                 f"Lu à l'écran à {fmt_time(h.t)} : la barre de PV adverse passe de 48 à "
                                 f"{h.bar_after} pixels{' sur un coup critique' if h.crit else ''}, ce qu'aucun DV "
                                 "adverse ni jet de dégâts ne permet, même avec une baisse de stat non lue. À vérifier image par image.", h.t))
    if impossible >= 3 and impossible > 0.15 * checked:
        # une vraie triche donne quelques coups impossibles, pas une bonne partie d'entre eux : c'est la lecture
        # de l'écran (cadrage, palette, résolution) qui est en cause
        for f in F:
            if f.kind == "auto_damage_impossible":
                f.severity = 0
                f.title = f.title.replace("Dégâts impossibles", "Dégâts incohérents (lecture douteuse)")
        F.append(Finding("écran", "auto_damage_unreliable", 1, "Vérification des dégâts non concluante",
                         f"{impossible} coups sur {checked} ne collent pas aux formules du jeu : bien trop pour une "
                         "triche, c'est la lecture de l'écran qui se trompe sur cette vidéo (cadrage, palette, "
                         "résolution). Ces coups sont gardés en info, sans valeur de preuve."))
    if checked:
        F.append(Finding("écran", "auto_damage_summary", 0, "Dégâts vérifiés automatiquement",
                         f"{checked} coup(s) vérifié(s) à partir de l'écran, {impossible} impossible(s)."))
    return F
