"""Pokémon renommés : l'espèce est retrouvée (capture, évolution, échange) et ses critiques sont comptés."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck.core import gen1 as g
from pokecheck.core.nicknames import track_samples
from pokecheck.core.screen_analysis import analyze_events


def S(t, l1, l2="", hud=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud=hud, p_hp=None, e_bar=None, e_lv=None, p_lv=None)


def run(fr=False):
    T = (lambda en, f: f) if fr else (lambda en, f: en)
    seq = [
        S(1, T("Wild NIDORAN♂", "Un NIDORAN♂"), T("appeared!", "sauvage apparaît!")),
        S(3, T("All right!", "Et hop!"), T("NIDORAN♂ was", "NIDORAN♂ est")),
        S(5, T("Do you want to", "Voulez-vous"), T("give a nickname", "donner un surnom")),
        S(6, T("give a nickname", "donner un surnom"), T("to NIDORAN♂?", "à NIDORAN♂?")),
        S(30, T("Wild PIDGEY", "Un ROUCOOL"), T("appeared!", "sauvage apparaît!")),
        S(31, T("Go! A!", "En avant!"), T("", "A!"), hud="A"),
    ]
    t = 32
    for k in range(12):                       # 12 attaques, 3 critiques
        seq.append(S(t, "A", T("used TACKLE!", "lance CHARGE!"), hud="A"))
        if k % 4 == 0:
            seq.append(S(t + 1, T("Critical hit!", "Coup critique!"), "", hud="A"))
        seq.append(S(t + 2, T("Enemy PIDGEY", "ROUCOOL ennemi"), T("used GUST!", "lance TORNADE!"), hud="A"))
        t += 4
    seq += [S(200, T("What? A is", "Hein? A"), T("evolving!", "évolue!")),
            S(203, T("A evolved", "A évolue"), T("into NIDORINO!", "en NIDORINO!")),
            S(210, T("Go! A!", "En avant!"), T("", "A!"), hud="A"),
            S(211, "A", T("used HORN ATTACK!", "lance KOUD'KORNE!"), hud="A"),
            S(212, T("Critical hit!", "Coup critique!"), "", hud="A"),
            # échange en jeu : surnom fixe, pas de proposition de surnom
            S(300, T("Go! TERRY!", "En avant!"), T("", "BIBICHE!"), hud=T("TERRY", "BIBICHE")),
            S(301, T("TERRY", "BIBICHE"), T("used SCRATCH!", "lance GRIFFE!"), hud=T("TERRY", "BIBICHE")),
            # surnom sans aucune source : signalé comme inconnu
            S(400, T("Go! ZZ!", "En avant!"), T("", "ZZ!"), hud="ZZ"),
            S(401, "ZZ", T("used TACKLE!", "lance CHARGE!"), hud="ZZ")]
    tr = track_samples(seq)
    assert tr.at("A", 100) == "NIDORAN_M", tr.timeline
    assert tr.at("A", 250) == "NIDORINO", tr.timeline
    assert tr.at("A?", 100) == "NIDORAN_M"          # caractère mal lu
    assert tr.at(T("TERRY", "BIBICHE"), 301) == "NIDORINA"
    rep = analyze_events([], ("red", "blue"), 500, seq)
    pc = [c for c in rep.rng.crits if c.side == "player"]
    assert len(pc) == 14, len(pc)
    p_nido = g.crit_chance(g.sp("NIDORAN_M")["base"][3], False)
    p_rino = g.crit_chance(g.sp("NIDORINO")["base"][3], False)
    assert abs(pc[0].p - p_nido) < 1e-9 and abs(pc[12].p - p_rino) < 1e-9
    assert sum(c.crit for c in pc) == 4
    unk = [f for f in rep.findings if f.kind == "nick_unknown"]
    assert unk and "ZZ" in unk[0].title, [f.title for f in rep.findings]
    print("FR" if fr else "EN", "ok :", len(pc), "coups du joueur comptés,", sum(c.crit for c in pc), "critiques ;",
          {n: [s for _, s in tl] for n, tl in tr.timeline.items()})


run()
run(fr=True)


# --- trois Pokémon nommés « J » : le niveau affiché en combat dit lequel est sur le terrain ---------
def S2(t, l1, l2="", hud=None, p_lv=None, e_lv=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud=hud, p_hp=None, e_bar=None, e_lv=e_lv, p_lv=p_lv)


def catch(t, sp_text, lv):
    return [S2(t, f"Wild {sp_text}", "appeared!", e_lv=lv),
            S2(t + 3, "All right!", f"{sp_text} was", e_lv=lv),
            S2(t + 5, "Do you want to", "give a nickname", e_lv=lv),
            S2(t + 6, "give a nickname", f"to {sp_text}?", e_lv=lv)]


def fight(t, lv, n=3, crit_every=0):
    out = [S2(t, "Wild PIDGEY", "appeared!", e_lv=4), S2(t + 1, "Go! J!", "", hud="J"),
           S2(t + 1.4, "", "", hud="J", p_lv=lv)]
    for k in range(n):
        tt = t + 2 + 3 * k
        out.append(S2(tt, "J", "used TACKLE!", hud="J", p_lv=lv))
        if crit_every and k % crit_every == 0:
            out.append(S2(tt + 1, "Critical hit!", "", hud="J", p_lv=lv))
        out.append(S2(tt + 2, "Enemy PIDGEY", "used GUST!", hud="J", p_lv=lv))
    return out


seq = (catch(0, "RATTATA", 3) + fight(20, 3) +
       [S2(32, "J grew", "to level 4!", hud="J", p_lv=3)] +
       catch(100, "SPEAROW", 5) + fight(120, 5) +            # 2e « J »
       fight(200, 4) +                                        # le Rattata revient (niveau 4)
       catch(300, "DIGLETT", 6) + fight(320, 6) +             # 3e « J »
       fight(400, 5) + fight(500, 4))
tr = track_samples(seq)
want = {25: "RATTATA", 125: "SPEAROW", 205: "RATTATA", 325: "DIGLETT", 405: "SPEAROW", 505: "RATTATA"}
got = {t: tr.at("J", t) for t in want}
assert got == want, (got, tr.timeline)
rep = analyze_events([], ("red", "blue"), 600, seq)
ps = sorted({(round(c.p, 4)) for c in rep.rng.crits if c.side == "player"})
exp = sorted({round(g.crit_chance(g.sp(s)["base"][3], False), 4) for s in ("RATTATA", "SPEAROW", "DIGLETT")})
assert ps == exp, (ps, exp)
print("3 « J » ok :", tr.timeline)


# --- deux « A » au même niveau (le starter et une capture) : seul le sprite de dos les distingue ------
def S3(t, l1, l2="", hud=None, p_lv=None, e_lv=None, sp=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud=hud, p_hp=None, e_bar=None, e_lv=e_lv, p_lv=p_lv, p_species=sp)


def fight3(t, lv, sp, n=3):
    out = [S3(t, "Wild PIDGEY", "appeared!", e_lv=4), S3(t + 1, "Go! A!", "", hud="A")]
    for k in range(n):
        tt = t + 2 + 3 * k
        out += [S3(tt, "A", "used TACKLE!", hud="A", p_lv=lv, sp=sp),
                S3(tt + 0.2, "A", "used TACKLE!", hud="A", p_lv=lv, sp=sp),
                S3(tt + 2, "Enemy PIDGEY", "used GUST!", hud="A", p_lv=lv, sp=sp)]
    return out


seq3 = ([S3(1, "Do you want to", "give a nickname"), S3(2, "give a nickname", "to SQUIRTLE?")] +
        fight3(10, 6, "SQUIRTLE") +
        [S3(50, "Wild NIDORAN♂", "appeared!", e_lv=6), S3(53, "All right!", "NIDORAN♂ was", e_lv=6),
         S3(55, "Do you want to", "give a nickname", e_lv=6), S3(56, "give a nickname", "to NIDORAN♂?", e_lv=6)] +
        fight3(80, 6, "NIDORAN_M") +
        [S3(100, "A evolved", "into NIDORINO!", hud="A")] +
        fight3(110, 16, "NIDORINO") + fight3(150, 8, "SQUIRTLE") + fight3(190, 16, "NIDORINO"))
tr3 = track_samples(seq3)
want3 = {15: "SQUIRTLE", 85: "NIDORAN_M", 115: "NIDORINO", 155: "SQUIRTLE", 195: "NIDORINO"}
got3 = {t: tr3.at("A", t) for t in want3}
assert got3 == want3, (got3, tr3.timeline)
# sans sprite, le même scénario se trompe : c'est bien le sprite qui tranche
for s in seq3:
    s.p_species = None
assert {t: track_samples(seq3).at("A", t) for t in want3} != want3
print("2 « A » au même niveau, séparés par le sprite ok :", tr3.timeline)


# --- évolution vue sans connaître l'espèce d'avant : avant l'évolution, c'est la forme précédente -------
seq4 = ([S3(10, "Go! A!", "", hud="A"), S3(11, "A", "used LEER!", hud="A", p_lv=6)] +
        [S3(100, "A evolved", "into NIDORINO!"), S3(110, "A evolved", "into NIDOKING!")])
tr4 = track_samples(seq4)
got4 = {t: tr4.at("A", t) for t in (20, 105, 120)}
assert got4 == {20: "NIDORAN_M", 105: "NIDORINO", 120: "NIDOKING"}, (got4, tr4.timeline)
print("forme d'avant l'évolution ok :", got4)
