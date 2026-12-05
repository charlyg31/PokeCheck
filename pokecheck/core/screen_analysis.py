"""Exploite les événements lus à l'écran : rencontres, K.O., level up, résumé, IGT."""
from __future__ import annotations

import unicodedata
from functools import lru_cache
from dataclasses import dataclass, field
from typing import Optional

from . import gen1 as g
from .checkpoints import Checkpoint, analyze_checkpoints
from .models import Finding, fmt_time


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", s.upper())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return "".join(c for c in s if c.isalnum() or c in "?♀♂")


_NAMES = None


def match_species(text: str) -> Optional[str]:
    """Nom lu à l'écran (anglais ou français, '?' = caractère illisible) -> clé d'espèce."""
    global _NAMES
    if _NAMES is None:
        _NAMES = []
        for key, v in g.data()["species"].items():
            for n in (v["en"], v["fr"], key.replace("_", "")):
                _NAMES.append((_plain(n).replace("♀", "F").replace("♂", "M"), key))
    t = _plain(text).replace("♀", "F").replace("♂", "M")
    if not t:
        return None
    best, bscore = None, 0.0
    for n, key in _NAMES:
        if len(n) != len(t):
            continue
        ok = sum(1 for a, b in zip(n, t) if a == b)
        unk = t.count("?")
        if ok + unk == len(n):
            score = ok / len(n)
            if score > bscore:
                best, bscore = key, score
    return best if bscore >= 0.6 else None


# combats « sauvages » scénarisés, affichés comme une rencontre : la démonstration du vieil homme de Jadielle
# (Aspicot niv. 5 en Rouge/Bleu, Rattata niv. 5 en Jaune) et le Pikachu attrapé par le Prof. Chen en Jaune
SCRIPTED = {
    "red": {("WEEDLE", 5): "démonstration du vieil homme (Jadielle)"},
    "blue": {("WEEDLE", 5): "démonstration du vieil homme (Jadielle)"},
    "yellow": {("RATTATA", 5): "démonstration du vieil homme (Jadielle)",
               ("PIKACHU", 5): "Pikachu du Prof. Chen (Bourg Palette)"},
}


def all_wild_levels(versions) -> dict:
    """{(espèce, niveau): [lieux]} pour les versions données (herbes, eau, pêche, fixes)."""
    d = g.data()
    out = {}
    for v in versions:
        for area, a in d["wild"][v].items():
            for kind in ("grass", "water"):
                for lv, s in (a.get(kind) or {}).get("slots", []):
                    out.setdefault((s, lv), set()).add(area + (" (eau)" if kind == "water" else ""))
        for lv, s in d["fishing"][v]:
            out.setdefault((s, lv), set()).add("pêche")
    for lv, s in d["static"]:
        out.setdefault((s, lv), set()).add("combat fixe")
    for v in versions:
        for (s, lv), place in SCRIPTED.get(v, {}).items():
            out.setdefault((s, lv), set()).add(place)
    return out


@dataclass
class ScreenReport:
    findings: list = field(default_factory=list)
    timeline: list = field(default_factory=list)     # (t, texte)
    igt_points: list = field(default_factory=list)
    dv: dict = field(default_factory=dict)            # surnom -> (espèce, DVResult, observations)
    rng: object = None                                 # rng_track.RngReport
    quality: dict = field(default_factory=dict)        # fiabilité de la lecture (reliability.reading_quality)


def _sprite_lookup(samples):
    """Fonction (surnom, t, avant, après, niveaux) -> espèce vue sur le sprite de dos du Pokémon « surnom » juste
    avant t (au moins deux échantillons d'accord, et au niveau affiché parmi `niveaux` si on le donne), ou None."""
    import bisect
    from .nicknames import norm
    pts = [(s.t, norm(s.hud), s.p_species, getattr(s, "p_lv", None)) for s in samples or []
           if getattr(s, "p_species", None) and getattr(s, "hud", None)]
    ts = [p[0] for p in pts]

    def look(nick, t, before=30.0, after=1.0, levels=None):
        nick = norm(nick or "")
        if not nick or not pts:
            return None
        hi = bisect.bisect_right(ts, t + after)
        lo = bisect.bisect_left(ts, t - before)
        votes = {}
        for k in range(hi - 1, lo - 1, -1):
            if pts[k][1] != nick or (levels and pts[k][3] is not None and pts[k][3] not in levels):
                continue
            sp = pts[k][2]
            votes[sp] = votes.get(sp, 0) + 1
            if votes[sp] >= 2:
                return sp        # le plus récent confirmé
        return None

    return look


@lru_cache(maxsize=128)
def _stat_bounds(level: int) -> dict:
    """Plus petite et plus grande valeur possible de chaque stat à ce niveau, toutes espèces confondues."""
    bases = [v["base"] for v in g.data()["species"].values()]
    out = {}
    for i, k in enumerate(g.STATS):
        lo = min(g.calc_stat(b[i], 0, level, 0, i == 0) for b in bases)
        hi = max(g.calc_stat(b[i], 15, level, 65535, i == 0) for b in bases)
        out[k] = (lo, hi)
    return out


def stats_plausible(level, stats: dict) -> bool:
    """Faux si une stat lue est impossible pour n'importe quel Pokémon à ce niveau. Sert pour la boîte du level
    up, qui peut être lue à moitié dessinée par-dessus l'interface de combat (niveau et PV pris pour la Vitesse et
    le Spécial) ; une vraie anomalie de stats se voit aussi dans l'écran de résumé et dans les dégâts."""
    if not level or not 1 <= level <= 100:
        return True
    b = _stat_bounds(int(level))
    return all(b[k][0] <= v <= b[k][1] for k, v in stats.items() if k in b and v is not None)


def analyze_events(events: list, versions=("red", "blue"), video_duration: float = 0.0, samples=None,
                   path: str = None, rect=None, nicknames: dict = None) -> ScreenReport:
    from .nicknames import track_samples, norm
    from .sprites import family
    rep = ScreenReport()
    nicks = track_samples(samples, nicknames)
    seen_sprite = _sprite_lookup(samples)

    def species_at(nick, t):
        """Espèce du Pokémon « nick » sur le terrain à t : son sprite de dos d'abord, le suivi des surnoms sinon."""
        return seen_sprite(nick, t, 20, 1) or nicks.at(nick, t)
    F = rep.findings
    wild = all_wild_levels(versions)
    nick_species = {}
    nick_species_at = {}
    kos_by_nick = {}
    obs_by_nick = {}
    pending_level = {}
    last_hud = None

    for e in events:
        d = e.data
        if e.kind in ("wild", "ko", "level") and d.get("hud"):
            last_hud = d["hud"]
        if e.kind == "wild":
            sp = match_species(d["name"])
            lv = d.get("level")
            txt = f"Rencontre : {d['name']}" + (f" niv. {lv}" if lv else "")
            rep.timeline.append((e.t, txt))
            if sp and lv:
                places = wild.get((sp, lv))
                if not places:
                    F.append(Finding("écran", "auto_encounter_impossible", 3,
                                     f"Rencontre impossible : {g.sp_name(sp)} niv. {lv}",
                                     f"Lu à l'écran à {fmt_time(e.t)} : ce Pokémon à ce niveau n'existe dans aucune "
                                     "zone sauvage, pêche ou combat fixe de la version choisie. Vérifie la version ; "
                                     "sinon ROM modifiée ou vidéo montée.", e.t))
        elif e.kind == "ko":
            sp = match_species(d["name"])
            rep.timeline.append((e.t, f"K.O. : {d['name']}" + (f" (par {d['hud']})" if d.get("hud") else "")))
            if sp:
                who = d.get("hud") or last_hud or "?"
                kos_by_nick.setdefault(who, []).append((e.t, sp, family(seen_sprite(who, e.t, 30, 1))))
        elif e.kind == "level":
            rep.timeline.append((e.t, f"{d['name']} monte au niveau {d['num']}"))
            pending_level = {"name": d["name"], "level": d["num"], "t": e.t}
            sp = match_species(d["name"])
            if sp:
                nick_species.setdefault(d["name"], sp)
        elif e.kind == "levelup_box":
            st = d["stats"]
            txt = "Stats au level up : " + ", ".join(f"{g.STAT_FR[k]} {v}" for k, v in st.items())
            lv_box = pending_level.get("level") if pending_level and e.t - pending_level["t"] < 8 else None
            if lv_box and not stats_plausible(lv_box, st):
                rep.timeline.append((e.t, txt + " (lecture incomplète, ignorée)"))
                continue
            rep.timeline.append((e.t, txt))
            if pending_level and e.t - pending_level["t"] < 8:
                # sprite vu juste avant, au niveau d'avant (combat) ou quelques niveaux plus bas (Super Bonbons
                # donnés depuis le menu, où le sprite n'est pas affiché)
                lv_ = pending_level["level"]
                obs_by_nick.setdefault(pending_level["name"], []).append(
                    (e.t, lv_, st, seen_sprite(pending_level["name"], e.t, 90, 1, set(range(lv_ - 5, lv_ + 1)))))
        elif e.kind == "status":
            key = next((k for k, v in g.data()["species"].items() if v["dex"] == d["dex"]), None)
            # (pas de garde ici : l'écran de résumé s'affiche en entier, une stat hors de portée y est une vraie
            # anomalie)
            rep.timeline.append((e.t, f"Résumé : {d['name']} (n° {d['dex']:03d}) niv. {d['level']} — " +
                                 ", ".join(f"{g.STAT_FR[k]} {v}" for k, v in d["stats"].items())))
            if key:
                nick_species[d["name"]] = key
                nick_species_at[(d["name"], e.t)] = key
                nicks.set(d["name"], key, e.t, d["level"])
                obs_by_nick.setdefault(d["name"], []).append((e.t, d["level"], d["stats"], key))
        elif e.kind == "igt":
            rep.timeline.append((e.t, f"IGT affiché : {int(d['value'] // 3600)}:{int(d['value'] % 3600 // 60):02d}"))
            rep.igt_points.append(Checkpoint(e.t, "igt", d["value"]))

    # IGT
    if len(rep.igt_points) >= 2:
        for f in analyze_checkpoints(rep.igt_points, video_duration):
            f.source = "écran"
            F.append(f)

    # plusieurs Pokémon peuvent porter le même surnom (« A », « J »…) : on sépare les individus.
    # Un Pokémon ne perd jamais de niveau et ses stats ne baissent jamais.
    def compatible(prev, cur):
        if cur[1] < prev[1]:
            return False
        for k, v in cur[2].items():
            if k in prev[2] and v < prev[2][k]:
                return False
        if cur[1] == prev[1] and any(k in prev[2] and v != prev[2][k] for k, v in cur[2].items()):
            return False      # même niveau, stats différentes : un autre Pokémon
        return True

    # vitamines données (stat exp) et autres comptes qui ne reviennent jamais en arrière
    from .ledger import read_ledger, check_ledger, statexp_bonus
    vit = read_ledger(samples) if samples else None
    if vit:
        rep.timeline.extend(vit.timeline)
    individuals = {}           # clé affichée -> (surnom, observations, sûr)
    shared = set()
    by_sprite = {}             # surnom -> espèces distinguées par leur sprite
    for nick, obs in obs_by_nick.items():
        # d'abord par famille d'évolution (espèce vue sur le sprite ou au résumé), puis par niveau et stats
        fams = {}
        for o in sorted(obs, key=lambda o: o[0]):
            fam = family(o[3] or seen_sprite(nick, o[0], 120, 1) or nicks.at(nick, o[0]))
            fams.setdefault(fam, []).append(o)
        if len([f for f in fams if f]) > 1:
            by_sprite[nick] = sorted(f for f in fams if f)
        n = 0
        for fam, fobs in fams.items():
            groups = []
            for o in fobs:
                for gr in reversed(groups):
                    if compatible(gr[-1], o):
                        gr.append(o)
                        break
                else:
                    groups.append([o])
            sure = len(groups) == 1 and (fam is not None or len(fams) == 1)
            for gr in groups:
                n += 1
                individuals[nick if n == 1 else f"{nick} ({n})"] = (nick, gr, sure, fam)
            if not sure:
                shared.add(nick)
    if shared or by_sprite:
        parts = []
        if by_sprite:
            parts.append("Surnom(s) " + ", ".join(f"« {n} » ({', '.join(g.sp_name(f) for f in fams)})"
                                                 for n, fams in sorted(by_sprite.items())) +
                         " porté(s) par des Pokémon d'espèces différentes, reconnues à leur sprite de dos : "
                         "chacun est vérifié avec sa propre espèce.")
        if shared:
            parts.append("Surnom(s) " + ", ".join(f"« {n} »" for n in sorted(shared)) + " porté(s) par plusieurs "
                         "Pokémon impossibles à distinguer (niveau qui baisse ou stats différentes au même niveau) : "
                         "ils sont vérifiés séparément, sans compter les K.O., qu'on ne peut pas attribuer au bon "
                         "Pokémon.")
        F.append(Finding("écran", "nick_shared", 0, "Plusieurs Pokémon avec le même surnom", " ".join(parts)))

    # DV par Pokémon suivi
    for key, (nick, obs, sure, fam) in individuals.items():
        last_t = max(o[0] for o in obs)

        def sp_of(o):
            if o[3]:
                return o[3]
            sp_ = species_at(nick, o[0]) if sure else None
            return sp_ if sp_ and family(sp_) == fam else (None if fam else sp_)

        sp = next((sp_of(o) for o in sorted(obs, key=lambda o: -o[0]) if sp_of(o)), None) or \
            (nick_species.get(nick) if sure and not by_sprite.get(nick) else None) or match_species(nick)
        if not sp:
            F.append(Finding("écran", "auto_dv_unknown", 0, f"Stats de « {key} » lues mais espèce inconnue",
                             "Ouvre le résumé de ce Pokémon une fois dans la run (ou renseigne-le avec --surnom) "
                             "pour que ses stats soient vérifiées."))
            continue
        if not sure:
            kos = []
        else:
            kos = sorted((t_, s_) for t_, s_, f_ in kos_by_nick.get(nick, [])
                         if f_ == fam or (f_ is None and not by_sprite.get(nick)))

        def build(open_high):
            observations = []
            for o in sorted(obs, key=lambda o: o[0]):
                t, lvl, stats = o[0], o[1], o[2]
                before = [(s_, 1) for tk, s_ in kos if tk <= t]
                se = g.statexp_from_kos(before)
                if vit:
                    se = tuple(min(65535, a + b) for a, b in zip(se, statexp_bonus(vit, norm(nick), t)))
                # marge : partages d'expérience et K.O. hors champ ne sont pas visibles à l'écran
                margin = max(64, int(max(se) * 0.15))
                if not sure:
                    se, margin = (0, 0, 0, 0, 0), 0
                observations.append(g.StatObservation(
                    lvl, stats, se, margin, f"niveau {lvl} à {fmt_time(t)}",
                    sp_of(o) or sp, open_high or not sure))
            return observations

        observations = build(False)
        res = g.solve_dvs(sp, observations)
        relaxed = False
        if not res.possible:
            # vitamines (PV Plus, Protéine, Fer, Carbone, Calcium) et K.O. hors champ ne se voient pas :
            # on ne conclut « impossible » que si aucune stat exp, même très haute, ne convient
            obs2 = build(True)
            res2 = g.solve_dvs(sp, obs2)
            if res2.possible:
                res, observations, relaxed = res2, obs2, True
        rep.dv[key] = (sp, res, observations)
        if relaxed:
            # presque toutes les runs : K.O. mal lus, vitamines du routage… une information, pas un indice
            F.append(Finding("écran", "dv_needs_statexp", 0,
                             f"Stats de « {key} » plus hautes que prévu ({g.sp_name(sp)})",
                             "Les stats lues sont possibles, mais demandent plus d'expérience de stats que les K.O. "
                             "vus dans la vidéo : vitamines, K.O. hors champ ou partage d'expérience. À vérifier "
                             "seulement si le runner n'a utilisé aucune vitamine.",
                             sorted(obs, key=lambda o: o[0])[-1][0]))
        for f in g.dv_findings(sp, res, observations):
            f.source = "écran"
            f.title += f" (« {key} », lu à l'écran)"
            if res.impossible_at is not None:
                f.time_s = sorted(obs, key=lambda o: o[0])[res.impossible_at][0]
            F.append(f)
        # capturé à l'état sauvage ? (rencontre de la même espèce lue plus tôt dans la run)
        first_t = min(o[0] for o in obs)
        sp0 = sp_of(min(obs, key=lambda o: o[0])) or sp
        wild_lv = [e.data.get("level") for e in events if e.kind == "wild" and e.t < first_t
                   and match_species(e.data["name"]) == sp0]
        if wild_lv and res.possible and not relaxed:
            f, keep = g.wild_dv_finding(sp0, res, versions, wild_lv[-1], f" (« {key} »)")
            if f is not None:
                F.append(f)

    # dégâts lus en combat
    if samples:
        from .battle_check import parse_battles, check_hits
        stats_obs = {}
        for key, (nick, obs, sure, fam) in individuals.items():
            if not sure:
                continue          # plusieurs Pokémon sous ce nom, indiscernables : on ne sait pas lequel encaisse
            rows = []
            for o in sorted(obs, key=lambda o: o[0]):
                sp_ = o[3] or species_at(nick, o[0]) or nick_species.get(nick) or match_species(nick)
                if sp_ and (fam is None or family(sp_) == fam):
                    rows.append((o[0], o[1], o[2], sp_))
            if rows:
                stats_obs.setdefault(nick, []).extend(rows)
        for nick in stats_obs:
            stats_obs[nick].sort(key=lambda r: r[0])
        hits = parse_battles(samples)
        for h in hits:
            who = (f"{g.sp_name(h.enemy_species)} adverse" if h.attacker == "enemy" and h.enemy_species
                   else h.player_nick or "joueur")
            dmg = ""
            if h.attacker == "enemy" and h.hp_before is not None and h.hp_after is not None:
                dmg = f" ({h.hp_before} → {h.hp_after} PV)"
            elif h.attacker == "player" and h.bar_before is not None and h.bar_after is not None:
                dmg = f" (barre {h.bar_before} → {h.bar_after} px)"
            rep.timeline.append((h.t, f"Attaque : {who} utilise {g.data()['moves'][h.move]['name']}"
                                 + (" — critique" if h.crit else "") + (" — raté" if h.missed else "") + dmg))
        # la barre de PV du joueur est-elle lisible sur cette vidéo ? Si oui, chaque PV lu doit la confirmer
        with_hp = [x for x in (samples or []) if x.p_hp is not None]
        bar_ok = sum(1 for x in with_hp if getattr(x, "p_bar", None) is not None) >= 0.3 * max(1, len(with_hp))
        F.extend(check_hits(hits, stats_obs, species_at, require_verified=bar_ok and len(with_hp) >= 20))
        # expérience et niveaux : ils ne reviennent jamais en arrière (sauvegarde rechargée, essais montés)
        led = read_ledger(samples, hits)
        shared_fam = {(norm(n_), f_) for (n_, _o, sure_, f_) in individuals.values() if not sure_}
        cnt = {}
        for m_ in nicks.mons:
            sp_ = m_.timeline[-1][1] if m_.timeline else None
            if sp_:
                k_ = (m_.nick, family(sp_))
                cnt[k_] = cnt.get(k_, 0) + 1
        shared_fam |= {k_ for k_, c_ in cnt.items() if c_ > 1}
        F.extend(check_ledger(led, shared_fam))
        from .ledger import hp_findings, money_findings
        F.extend(hp_findings(samples))
        F.extend(money_findings(samples))
        for t_, n_, pts_, ok_, _f in led.gains:
            rep.timeline.append((t_, f"EXP : {n_} +{pts_}" + ("" if ok_ else " (nombre lu non vérifié)")))
        if led.exp_all:
            rep.timeline.append((0.0, "Multi Exp utilisé : pas de comptabilité de l'expérience"))
        rep.timeline.sort(key=lambda x: x[0])
        from .rng_track import track
        rep.rng = track(hits, species_at, stats_obs, rep.dv)
        named = {n: tl for n, tl in nicks.timeline.items() if not match_species(n)}
        for n, tl in sorted(named.items()):
            rep.timeline.append((max(0.0, tl[0][0]), f"Surnom « {n} » = " +
                                 " → ".join(g.sp_name(sp) for _, sp in tl)))
        unknown = sorted({norm(h.player_nick) for h in hits if h.attacker == "player"
                          and norm(h.player_nick) and not species_at(h.player_nick, h.t)})
        if unknown:
            F.append(Finding("écran", "nick_unknown", 0, "Espèce inconnue pour " +
                             ", ".join(f"« {n} »" for n in unknown),
                             "Ces surnoms n'ont pas pu être reliés à une espèce (capture ou évolution hors champ), "
                             "leurs coups critiques ne sont pas comptés. Indique-la avec l'option --surnom, "
                             "par exemple --surnom A=NIDORAN_M."))
        rep.timeline.sort(key=lambda x: x[0])
        F.extend(rep.rng.findings)
        if path and rect:
            from .dsum_video import analyze_dsum
            wild = []
            for e in events:
                if e.kind == "wild" and e.data.get("level"):
                    sp = match_species(e.data["name"])
                    if sp:
                        wild.append((e.t, sp, e.data["level"]))
            try:
                fd, jr = analyze_dsum(path, rect, samples, wild, versions)
                F.extend(fd)
                rep.timeline.extend(jr)
                rep.timeline.sort(key=lambda x: x[0])
            except Exception as ex:
                F.append(Finding("rng", "dsum_error", 0, "Suivi du DSum impossible", str(ex)))

    # fiabilité de la lecture : plafonne la gravité de ce qui vient de l'écran
    if samples:
        from .reliability import reading_quality, max_severity, describe
        q = reading_quality(samples)
        rep.quality = q
        cap = max_severity(q["score"])
        capped = 0
        for f in F:
            if f.source in ("écran", "rng") and f.severity > cap:
                f.severity = cap
                capped += 1
        F.append(Finding("écran", "screen_quality", 1 if q["score"] < 65 else 0, "Fiabilité de la lecture de l'écran",
                         describe(q) + "." + (f" {capped} point(s) ramené(s) au niveau {cap} : la lecture n'est pas "
                                              "assez sûre pour en tirer une alerte plus forte." if capped else "")))
    n_enc = sum(1 for _, t in rep.timeline if t.startswith("Rencontre"))
    n_ko = sum(1 for _, t in rep.timeline if t.startswith("K.O."))
    F.append(Finding("écran", "screen_summary", 0, "Lecture de l'écran du jeu",
                     f"{len(rep.timeline)} éléments lus : {n_enc} rencontre(s), {n_ko} K.O., "
                     f"{sum(len(o) for o in obs_by_nick.values())} relevé(s) de stats, {len(rep.igt_points)} IGT."))
    return rep
