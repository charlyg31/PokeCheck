"""Ce qui ne peut pas revenir en arrière : expérience, niveau, vitamines.

Une sauvegarde rechargée (savestate) ou un montage de plusieurs essais remet le jeu dans un état passé. Le RNG ne
se suit pas depuis une vidéo, mais l'état du jeu, lui, a une comptabilité stricte :
  - le niveau d'un Pokémon ne baisse jamais ;
  - son expérience ne baisse jamais : chaque « X gained N EXP. Points! » s'ajoute, et le niveau affiché doit
    toujours correspondre à l'expérience accumulée (courbes de pret/pokered, engine/pokemon/experience.asm) ;
  - les gains d'expérience suivent une formule exacte (engine/battle/experience.asm) : on ne garde que les
    nombres lus qui la respectent, pour qu'une lettre mal lue ne crée jamais une fausse alerte ;
  - les vitamines (PV Plus, Protéine, Fer, Carbone, Calcium) ajoutent 2560 points de stat exp à une stat : on
    les relève pour que la vérification des DV en tienne compte.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

from .models import Finding, fmt_time

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
STATS = ("hp", "atk", "def", "spd", "spc")
# noms des stats affichés par le jeu (pret/pokered et pokered-fr, data/battle/stat_names.asm)
VITAMIN_STAT = {"HEALTH": "hp", "ATTACK": "atk", "DEFENSE": "def", "SPEED": "spd", "SPECIAL": "spc",
                "VIE": "hp", "FOR": "atk", "DEF": "def", "VIT": "spd", "SPE": "spc"}


@lru_cache(maxsize=1)
def _exp_data():
    return json.load(open(os.path.join(DATA, "gen1_exp.json"), encoding="utf-8"))


def exp_for_level(species: str, n: int) -> Optional[int]:
    """Expérience minimale du niveau n (CalcExperience)."""
    d = _exp_data()
    if species not in d["species"] or n < 2:
        return 0 if n <= 1 else None
    a, b, c, dd, e = d["growth"][d["species"][species][1]]
    return a * n ** 3 // b + c * n * n + dd * n - e


def possible_gains(enemy: str, level: int, trainer: bool, boosted: Optional[bool] = None) -> set:
    """Gains d'expérience possibles pour un K.O. (1 à 6 participants, Pokémon échangé ou non)."""
    d = _exp_data()["species"]
    if enemy not in d or not level:
        return set()
    base = d[enemy][0]
    out = set()
    for n in range(1, 7):
        x = (base // n) * level // 7
        for traded in ((False, True) if boosted is None else (boosted,)):
            y = x + x // 2 if traded else x
            if trainer:
                y = y + y // 2
            out.add(y)
    return out


@dataclass
class Ledger:
    gains: list = field(default_factory=list)      # (t, surnom, points, accepté par la formule, famille)
    vitamins: list = field(default_factory=list)   # (t, surnom, stat)
    levels: list = field(default_factory=list)     # (t0, t1, surnom, espèce, niveau, PV max) lectures stables
    grew: list = field(default_factory=list)       # (t, surnom, niveau) « X grew to level N! »
    exp_all: bool = False
    timeline: list = field(default_factory=list)
    findings: list = field(default_factory=list)


_GAINED = re.compile(r"^(.+?) (gained|gagne)$")
_GREW1 = re.compile(r"^(.+?) (grew|monte)$")
_GREW2 = re.compile(r"^(to level|au niveau) (\d{1,3})!$")
_POINTS = re.compile(r"^(\d{1,4}) (EXP\. ?Points!|points d'EXP!)$")
_BOOST = re.compile(r"^(a boosted|un bonus de)$")
_VIT_EN = re.compile(r"^(.+?)'s$")
_VIT_EN2 = re.compile(r"^(HEALTH|ATTACK|DEFENSE|SPEED|SPECIAL) rose\.$")
_VIT_FR = re.compile(r"^(VIE|FOR|DEF|VIT|SPE) de$")          # « FOR de / A / augmente. »


def read_ledger(samples, hits=None, species_of=None, norm=None) -> Ledger:
    """Relève gains d'expérience, vitamines et niveaux stables dans les échantillons de scan_video."""
    from .nicknames import norm as _norm
    from .sprites import family
    norm = norm or _norm
    L = Ledger()
    hits = sorted(hits or [], key=lambda h: h.t)

    def enemy_at(t):
        best = None
        for h in hits:
            if h.t > t:
                break
            if h.enemy_species and h.enemy_level:
                best = h
        return best if best is not None and t - best.t < 30 else None

    prev = None
    gainer, boosted, gainer_t = None, False, -1e9
    vit_nick, vit_t = None, -1e9
    fr_vit = None
    seen_points = {}

    def add_vit(t, nick, st):
        if any(abs(t - x[0]) < 3 and x[1] == nick and x[2] == st for x in L.vitamins):
            return
        L.vitamins.append((t, nick, st))
        L.timeline.append((t, f"Vitamine : {nick} +{_STAT_FR[st]} (2560 points de stat exp)"))
    battle_fams = {}                     # surnom -> familles vues sur le terrain depuis le début du combat
    for s in samples or []:
        l1, l2 = (s.l1 or "").strip(), (s.l2 or "").strip()
        hud, sp_ = getattr(s, "hud", None), getattr(s, "p_species", None)
        if hud and sp_:
            battle_fams.setdefault(norm(hud), set()).add(family(sp_))
        if (l1, l2) == prev:
            continue
        prev = (l1, l2)
        if (l1.startswith("Wild ") and "appeared" in l2) or "to fight" in l2 or l2.startswith("sauvage") \
                or "se battre" in l2:
            battle_fams = {}
        m1, m2 = _GREW1.match(l1), _GREW2.match(l2)
        if m1 and m2 and "?" not in m1.group(1):
            g_ = (s.t, norm(m1.group(1)), int(m2.group(2)))
            if not any(x[1:] == g_[1:] and g_[0] - x[0] < 5 for x in L.grew):
                L.grew.append(g_)
        for line in (l1, l2):
            if "EXP.ALL" in line or "MULTI EXP" in line:
                L.exp_all = True
            m = _GAINED.match(line)
            if m and "?" not in m.group(1):
                gainer, boosted, gainer_t = norm(m.group(1)), False, s.t
                continue
            if _BOOST.match(line) and s.t - gainer_t < 4:
                boosted = True
                continue
            m = _POINTS.match(line)
            if m and gainer and s.t - gainer_t < 5:
                pts = int(m.group(1))
                key = (gainer, round(gainer_t, 1))
                if key in seen_points:
                    continue
                seen_points[key] = pts
                h = enemy_at(s.t)
                ok = bool(h) and pts in possible_gains(h.enemy_species, h.enemy_level, h.trainer, boosted)
                # à quel Pokémon va ce gain ? Seulement s'il n'y a eu qu'une espèce de ce nom sur le terrain
                fams = battle_fams.get(gainer, set())
                L.gains.append((s.t, gainer, pts, ok, next(iter(fams)) if len(fams) == 1 else None))
                continue
            m = _VIT_EN.match(line)
            if m and "?" not in m.group(1):
                vit_nick, vit_t = norm(m.group(1)), s.t
            m = _VIT_EN2.match(line)
            if m and vit_nick and s.t - vit_t < 4:
                add_vit(s.t, vit_nick, VITAMIN_STAT[m.group(1)])
                vit_nick = None
        # français : « FOR de » / « A » puis « A » / « augmente. »
        m = _VIT_FR.match(l1)
        if m and l2 and "?" not in l2:
            fr_vit = (VITAMIN_STAT[m.group(1)], norm(l2), s.t)
        if l2 == "augmente." and fr_vit and s.t - fr_vit[2] < 4 and norm(l1) == fr_vit[1]:
            add_vit(s.t, fr_vit[1], fr_vit[0])
            fr_vit = None
    # niveaux lus dans la barre du joueur, avec l'espèce vue sur le sprite : stables sur 3 lectures
    run = None

    def close(r):
        if r and r[3] >= 3:
            pm = max(set(r[5]), key=r[5].count) if r[5] else None
            L.levels.append((r[1], r[2], r[0][0], r[4], r[0][2], pm))

    for s in samples or []:
        lv, hud, sp = getattr(s, "p_lv", None), getattr(s, "hud", None), getattr(s, "p_species", None)
        key = (norm(hud), family(sp), lv) if (lv and hud and sp) else None
        pmax = getattr(s, "p_max", None)
        if run and key == run[0] and s.t - run[2] < 2.0:
            run[2], run[3] = s.t, run[3] + 1
            if pmax:
                run[5].append(pmax)
            continue
        close(run)
        run = [key, s.t, s.t, 1, sp, [pmax] if pmax else []] if key else None
    close(run)
    return L


_STAT_FR = {"hp": "PV", "atk": "Attaque", "def": "Défense", "spd": "Vitesse", "spc": "Spécial"}


def check_ledger(L: Ledger, shared: set = frozenset()) -> list:
    """Niveaux qui redescendent et expérience perdue. `shared` : (surnom, famille) portés par plusieurs Pokémon
    (on ne sait pas lequel gagne l'expérience : pas de comptabilité pour eux)."""
    from .sprites import family
    F = []
    by = {}
    for t0, t1, nick, sp, lv, pm in L.levels:
        by.setdefault((nick, family(sp)), []).append((t0, t1, sp, lv, pm))
    tracks_of = {}
    for (nick, fam), seq in by.items():
        if (nick, fam) in shared:
            continue
        seq.sort()
        # 1) un niveau ne redescend jamais. Les lectures sont réparties en « pistes » (un Pokémon chacune) : une
        #    lecture va à la piste dont le dernier niveau est juste en dessous ; si aucune ne convient et que ce
        #    niveau a déjà été vu sur une piste (avec les mêmes PV max), c'est cette piste qui est revenue en
        #    arrière ; sinon c'est un autre Pokémon du même nom.
        tracks = []           # [{"last": niveau, "seen": {niveau: (t, pv max)}, "hi_t": t, "pm": pv max, "n": lectures}]
        for t0, t1, sp, lv, pm in seq:
            ok = [tr for tr in tracks if tr["last"] <= lv]
            if ok:
                tr = max(ok, key=lambda x: x["last"])
            else:
                back = [tr for tr in tracks if lv in tr["seen"] and
                        (pm is None or tr["seen"][lv][1] is None or tr["seen"][lv][1] == pm)]
                tr = max(back, key=lambda x: x["last"]) if back else None
                # le niveau d'avant doit être sûr : PV max plus hauts qu'au niveau d'aujourd'hui (une lecture
                # fausse du niveau garde les mêmes PV max), ou lu sur au moins deux passages
                if tr is not None:
                    sure = (tr["pm"] > pm) if (tr["pm"] and pm) else tr["n"] >= 2
                    if not sure:
                        tr["last"], tr["n"] = lv, 0
                        tr["seen"].setdefault(lv, (t0, pm))
                        continue
                if tr is not None:
                    F.append(Finding("écran", "level_rollback", 3, "Niveau qui redescend",
                                     f"« {nick} » était niveau {tr['last']} à {fmt_time(tr['hi_t'])}, puis de nouveau "
                                     f"niveau {lv} à {fmt_time(t0)} (déjà vu à ce niveau à "
                                     f"{fmt_time(tr['seen'][lv][0])}). Un niveau ne baisse jamais dans le jeu : une "
                                     "sauvegarde a été rechargée (savestate) ou des essais différents ont été montés "
                                     "ensemble. À vérifier image par image autour de ces instants.",
                                     tr["hi_t"], t0))
                else:
                    tr = {"last": lv, "seen": {}, "hi_t": t1, "pm": pm, "n": 0}
                    tracks.append(tr)
            tr["n"] = tr["n"] + 1 if tr["last"] == lv else 1
            tr["last"] = lv
            tr["hi_t"] = t1
            tr["pm"] = pm or (tr["pm"] if tr["last"] == lv else None)
            tr["seen"].setdefault(lv, (t0, pm))
        tracks_of[(nick, fam)] = len(tracks)
    # 2) comptabilité de l'expérience
    if L.exp_all:
        return F
    for (nick, fam), seq in by.items():
        if (nick, fam) in shared or not fam or tracks_of.get((nick, fam), 1) > 1:
            continue                      # plusieurs Pokémon sous ce nom : on ne sait pas lequel gagne l'EXP
        sp0 = seq[0][2]
        gains = [(t, pts) for t, n, pts, ok, gf in L.gains if ok and n == nick and gf == fam]
        # le niveau affiché ne suit qu'après « X grew to level N! » : une lecture qui commence juste après un
        # gain ne dit rien
        events = [(t0, "lv", lv, sp) for t0, _t1, sp, lv, _pm in seq
                  if not any(0 <= t0 - tg < 6 for tg, _p in gains)]
        events += [(t, "gain", pts, None) for t, pts in gains]
        events.sort(key=lambda e: (e[0], e[1] == "gain"))
        lb, start, gained, flagged = None, None, 0, False
        for t, kind, v, sp in events:
            if kind == "lv":
                need = exp_for_level(sp or sp0, v + 1) if v < 100 else None
                # seulement au niveau de départ (un niveau plus bas relève de la vérification des niveaux), et
                # si aucun « grew to level » plus haut n'a été lu entre-temps (le niveau serait alors mal lu)
                contradicted = start is not None and any(
                    n == nick and start[0] <= tg <= t and lvl > v for tg, n, lvl in L.grew)
                if lb is not None and need is not None and lb >= need and gained >= 2 and not flagged \
                        and v == start[1] and not contradicted:
                    won = f"{lb - exp_for_level(sp or sp0, start[1]):,}".replace(",", " ")
                    F.append(Finding("écran", "exp_rollback", 3, "Expérience perdue",
                                     f"« {nick} » a gagné au moins {won} points "
                                     f"d'EXP depuis le niveau {start[1]} ({fmt_time(start[0])}) : assez pour le "
                                     f"niveau {v + 1}, mais il est encore niveau {v} à {fmt_time(t)}. L'expérience ne "
                                     "redescend jamais : une sauvegarde a été rechargée ou des essais différents ont "
                                     "été montés ensemble.", start[0], t))
                    flagged = True
                base = exp_for_level(sp or sp0, v)
                if base is not None and (lb is None or base > lb):
                    lb, start, gained = base, (t, v), 0
            elif lb is not None:
                lb += v
                gained += 1
    return F


def statexp_bonus(L: Ledger, nick: str, t: float) -> tuple:
    """Stat exp ajoutée par les vitamines données à « nick » avant t."""
    se = [0, 0, 0, 0, 0]
    for tv, n, st in L.vitamins:
        if n == nick and tv <= t + 1:
            i = STATS.index(st)
            if se[i] < 25600:
                se[i] += 2560
    return tuple(se)


# ---------------------------------------------------------------- PV du joueur en combat
_HEAL_EFFECTS = {"HEAL_EFFECT", "DRAIN_HP_EFFECT", "DREAM_EATER_EFFECT", "LEECH_SEED_EFFECT"}
# textes de combat qui ne rendent jamais de PV au joueur (pret/pokered et pokered-fr, data/text)
_NEUTRAL = re.compile(r"Critical|critique|effective|efficace|missed|échoué|affect|rose|fell|sharply|greatly|"
                      r"fainted|K\.O\.|paralyzed|paralysé|poisoned|empoisonn|burned|brûl|confused|confus|"
                      r"hurt itself|fast asleep|can't move|flinched|recharge|continues|thrashing|frozen|gel|"
                      r"Hit the enemy|times!|fois!|touché|wore off|disabled|tightened|Enemy|ennemi")
_HEALING = re.compile(r"recover|regain|restor|health|healthy|Sucked|sucked|dream|sap|seed|POTION|"
                      r"récupère|regagne|soign|santé|rêve|VAMPI|repos|reposer", re.I)


def _verified_hp(s):
    from .gbscreen import hp_to_pixels
    php, pmax, pbar = getattr(s, "p_hp", None), getattr(s, "p_max", None), getattr(s, "p_bar", None)
    if php is None or not pmax or pbar is None or php > pmax:
        return None
    return php if abs(hp_to_pixels(php, pmax) - pbar) <= 1 else None


def hp_findings(samples) -> list:
    """PV du Pokémon du joueur qui remontent pendant un combat sans rien qui puisse les rendre (objet, Repos,
    Soin, Vol-Vie, Vampigraine…) : le jeu ne fait jamais ça. Comparé seulement entre deux lectures sûres (deux
    fois le même nombre, d'accord avec la barre de PV), pour le même Pokémon (surnom, espèce, PV max), à moins de
    10 s d'écart, et seulement si chaque texte lu entre les deux est connu et sans soin."""
    from . import gen1 as g
    from .nicknames import norm
    F = []
    last = {}            # (surnom, espèce, PV max) -> (t, PV)
    prev_hp, prev_key = None, None
    texts_since = {}     # clé -> "neutre" / "soin" / "inconnu"
    prev_text = None
    for s in samples or []:
        l1, l2 = (s.l1 or "").strip(), (s.l2 or "").strip()
        both = f"{l1} {l2}"
        if (l1, l2) != prev_text and sum(c.isalpha() for c in both) >= 4:
            prev_text = (l1, l2)
            if l1.startswith("Wild ") or "to fight" in l2 or "sauvage" in l2 or "se battre" in l2:
                last.clear()
                texts_since.clear()
            if l2.startswith("used ") or l2.startswith("lance "):
                from .battle_check import match_move
                mv = match_move(l2.split(" ", 1)[1].rstrip("!."))
                enemy = l1.startswith("Enemy") or l1.endswith(" ennemi")
                kind = "soin" if (not mv or (not enemy and g.data()["moves"][mv]["effect"] in _HEAL_EFFECTS)) \
                    else "neutre"
                if not mv and not enemy:
                    kind = "soin"                      # objet utilisé (« RED used POTION! »)
            elif _HEALING.search(both):
                kind = "soin"
            elif _NEUTRAL.search(both):
                kind = "neutre"
            else:
                kind = "inconnu"
            if kind != "neutre":
                for k in texts_since:
                    texts_since[k] = kind
        hp = _verified_hp(s)
        sp = getattr(s, "p_species", None)
        hud = getattr(s, "hud", None)
        if hp is None or not sp or not hud:
            prev_hp = None
            continue
        key = (norm(hud), sp, s.p_max)
        stable = prev_hp == hp and prev_key == key
        prev_hp, prev_key = hp, key
        if not stable:
            continue
        if key in last:
            t0, h0 = last[key]
            if hp > h0 and s.t - t0 < 10 and texts_since.get(key) == "neutre":
                F.append(Finding("écran", "hp_rollback", 2, "PV qui remontent sans soin",
                                 f"« {key[0]} » ({g.sp_name(sp)}) passe de {h0} à {hp} PV sur {key[2]} entre "
                                 f"{fmt_time(t0)} et {fmt_time(s.t)}, en plein combat, sans objet, ni Repos, ni "
                                 "attaque qui soigne lus entre les deux. Le jeu ne rend jamais de PV ainsi : une "
                                 "sauvegarde a pu être rechargée (savestate) à cet endroit, ou deux essais montés.",
                                 t0, s.t))
        if key not in last or last[key][1] != hp:
            last[key] = (s.t, hp)
            texts_since[key] = "neutre"
    return F


# ---------------------------------------------------------------- argent
_PRIZE_EN = re.compile(r"got ¥\s*(\d{1,6})")                      # « RED got ¥1234 » / « for winning! »
_PRIZE_FR = re.compile(r"^(\d{1,6})\s*¥!$")                        # « RED gagne » / « 1234¥! »
_SELL_EN = re.compile(r"¥\s*(\d{1,6}) for that")                   # « I can pay you » / « ¥1234 for that. »
_SELL_FR = re.compile(r"^(\d{1,6})\s*¥\.$")                        # « J'en donne » / « 1234¥. »
_PAYDAY = re.compile(r"^¥\s*(\d{1,6})!$")                          # « RED picked up » / « ¥123! »


def money_findings(samples) -> list:
    """L'argent affiché (magasin, carte dresseur) ne peut jamais dépasser l'argent d'avant + ce qui a été gagné
    entre-temps (gains de fin de combat, ventes, Jackpot). Les achats ne font que baisser : ils n'ont pas besoin
    d'être lus. Une paire de lectures n'est comparée que si chaque combat de dresseur entre les deux a son gain lu
    et qu'aucun K.O. complet (argent divisé par deux) n'a eu lieu."""
    F = []
    last = None               # (t, argent)
    gained, unsure = 0, False
    pending_fight = False
    prev_m, prev_text = None, None
    flagged = 0
    for s in samples or []:
        l1, l2 = (s.l1 or "").strip(), (s.l2 or "").strip()
        if (l1, l2) != prev_text:
            prev_text = (l1, l2)
            if "to fight" in l2 or "se battre" in l2:
                if pending_fight:
                    unsure = True         # le combat d'avant n'a pas de gain lu (perdu, ou texte raté)
                pending_fight = True
            m = _PRIZE_EN.search(l1) or (_PRIZE_FR.match(l2) if l1.endswith(" gagne") else None)
            if m:
                gained += int(m.group(1))
                pending_fight = False
            m = (_SELL_EN.search(l2) if l1.startswith("I can pay") else None) or \
                (_SELL_FR.match(l2) if l1.startswith("J'en donne") else None)
            if m:
                gained += int(m.group(1))
            m = _PAYDAY.match(l2) if ("picked up" in l1 or "ramasse" in l1) else None
            if m:
                gained += int(m.group(1))
            if "blacked" in l1 + l2 or "hors-jeu" in l1 + l2 or "useable" in l2 or "n'a plus" in l1:
                unsure = True
        mo = getattr(s, "money", None)
        stable = mo is not None and mo == prev_m
        prev_m = mo
        if not stable:
            continue
        if last is not None and last[1] != mo:
            t0, m0 = last
            # somme lue avant d'être écrite en entier (le jeu écrit les chiffres un par un) : ¥214 puis ¥21481
            partial = s.t - t0 < 3 and mo > m0 and str(mo).startswith(str(m0))
            # chiffre de trop lu en fin de somme (vu en Jaune : ¥111671 pour ¥11167, toujours le même dernier chiffre) :
            # sans ce chiffre, la somme colle avec les gains lus
            shifted = m0 >= 10 and m0 % 10 == mo % 10 != 0 and 0 <= mo // 10 - m0 // 10 <= gained
            if not partial and not shifted and not unsure and not pending_fight and mo > m0 + gained and flagged < 3:
                F.append(Finding("écran", "money_rollback", 2, "Argent sorti de nulle part",
                                 f"¥{m0} à {fmt_time(t0)}, puis ¥{mo} à {fmt_time(s.t)} : ¥{mo - m0 - gained} de plus que "
                                 f"ce qui a été gagné entre les deux (¥{gained} de combats, ventes et Jackpot lus). "
                                 "Les achats ne font que baisser l'argent : une sauvegarde a pu être rechargée, ou "
                                 "deux essais montés ensemble.", t0, s.t))
                flagged += 1
        if last is None or last[1] != mo:
            last = (s.t, mo)
            gained, unsure = 0, False
            pending_fight = False
    return F
