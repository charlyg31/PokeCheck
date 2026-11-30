"""Cas relevés sur de vraies runs : même surnom pour plusieurs Pokémon, vitamines."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck.core import gen1 as g
from pokecheck.core.gbscreen import ScreenEvent
from pokecheck.core.screen_analysis import analyze_events


def status(t, nick, species, level, dvs, se=(0, 0, 0, 0, 0)):
    st = g.calc_stats(species, level, dvs, se)
    return ScreenEvent(t, "status", {"dex": g.sp(species)["dex"], "level": level, "stats": st, "name": nick})


# 1) trois Pokémon différents nommés « J » (niveau qui baisse, PV différents au même niveau)
ev = [status(100, "J", "DRAGONAIR", 25, (12, 9, 10, 8)),
      status(160, "J", "PIDGEOTTO", 25, (3, 4, 5, 6)),
      status(220, "J", "RATICATE", 24, (7, 7, 7, 7)),
      status(280, "J", "DRAGONAIR", 25, (12, 9, 10, 8))]
rep = analyze_events(ev, ("red", "blue"), 400)
bad = [f for f in rep.findings if f.severity >= 2]
assert not bad, [(f.kind, f.title) for f in bad]
assert any(f.kind == "nick_shared" for f in rep.findings)
assert len(rep.dv) == 3, list(rep.dv)
print("surnom partagé ok :", {k: v[0] for k, v in rep.dv.items()})

# 2) Mewtwo niveau 71 avec du Calcium : stat exp Spécial bien au-delà des K.O. vus
ev = [ScreenEvent(10, "wild", {"name": "MEWTWO", "level": 70}),
      status(50, "MEWTWO", "MEWTWO", 71, (9, 3, 14, 15), (0, 0, 10, 25600 + 800, 0))]
rep = analyze_events(ev, ("red", "blue"), 100)
kinds = [(f.severity, f.kind) for f in rep.findings]
assert (0, "dv_needs_statexp") in kinds and not any(s >= 1 for s, k in kinds if k != "screen_quality"), kinds
print("vitamines ok :", kinds)

# 3) vraiment impossible (stat au-delà du maximum) : toujours signalé
st = g.calc_stats("MEWTWO", 71, (15, 15, 15, 15), (65535,) * 5)
st["spc"] += 3
ev = [ScreenEvent(50, "status", {"dex": 150, "level": 71, "stats": st, "name": "MEWTWO"})]
rep = analyze_events(ev, ("red", "blue"), 100)
assert any(f.kind == "dv_impossible" and f.severity == 3 for f in rep.findings), \
    [(f.kind, f.severity) for f in rep.findings]
print("impossible ok")


# 4) « A » niveau 13 après un autre « A » devenu Nidoking : son sprite de dos montre un Nidoran♂ — cas réel
#    (run y4l3vqdz) qui donnait « stats impossibles »
from types import SimpleNamespace


def smp(t, l1="", l2="", hud=None, p_lv=None, sp=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud=hud, p_hp=None, p_max=None, e_bar=None, e_lv=None, p_lv=p_lv,
                           p_species=sp, p_bar=None, luma=100.0)


st = g.calc_stats("NIDORAN_M", 13, (11, 6, 9, 13), (40, 40, 40, 40, 40))
box = {k: v for k, v in st.items() if k != "hp"}
ev = [ScreenEvent(100, "level", {"name": "A", "num": 13, "hud": "A"}),
      ScreenEvent(101, "levelup_box", {"stats": box})]


def samples(with_sprite):
    out = [smp(10, "Go! A!", hud="A"), smp(11, hud="A", p_lv=30),
           smp(12, "A evolved", "into NIDOKING!", hud="A", p_lv=30),
           smp(80, "Go! A!", hud="A")]
    out += [smp(81 + k, "A", "used LEER!", hud="A", p_lv=12, sp="NIDORAN_M" if with_sprite else None)
            for k in range(10)]
    return out


rep = analyze_events(ev, ("red", "blue"), 400, samples(True))
assert rep.dv["A"][0] == "NIDORAN_M", {k: v[0] for k, v in rep.dv.items()}
bad = [f for f in rep.findings if f.severity >= 2]
assert not bad, [(f.kind, f.title) for f in bad]
rep0 = analyze_events(ev, ("red", "blue"), 400, samples(False))
assert "A" not in rep0.dv                   # sans sprite : espèce inconnue
print("espèce par le sprite ok :", rep.dv["A"][0])


# 5) Super Bonbon depuis le menu (pas de sprite à l'écran) : « A » niveau 16 est le Nidoran vu en combat au
#    niveau 15, pas le Carapuce « A » niveau 10 vu plus récemment — cas réels (y8939owm, zx29j9em, zx3on78z)
st = g.calc_stats("NIDORAN_M", 16, (12, 8, 10, 9), (300, 300, 300, 300, 300))
box = {k: v for k, v in st.items() if k != "hp"}
ev = [ScreenEvent(200, "level", {"name": "A", "num": 16, "hud": "A"}),
      ScreenEvent(201, "levelup_box", {"stats": box})]
smp5 = ([smp(150 + k, "A", "used HORN ATTACK!", hud="A", p_lv=15, sp="NIDORAN_M") for k in range(6)] +
        [smp(175 + k, "A", "used TACKLE!", hud="A", p_lv=10, sp="SQUIRTLE") for k in range(6)] +
        [smp(200, "A grew", "to level 16!")])
rep = analyze_events(ev, ("red", "blue"), 400, smp5)
assert rep.dv["A"][0] == "NIDORAN_M", {k: v[0] for k, v in rep.dv.items()}
assert not [f for f in rep.findings if f.severity >= 2], [(f.kind, f.title) for f in rep.findings]
print("Super Bonbon hors combat ok :", rep.dv["A"][0])
