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
assert (1, "dv_needs_statexp") in kinds and not any(s >= 2 for s, _ in kinds), kinds
print("vitamines ok :", kinds)

# 3) vraiment impossible (stat au-delà du maximum) : toujours signalé
st = g.calc_stats("MEWTWO", 71, (15, 15, 15, 15), (65535,) * 5)
st["spc"] += 3
ev = [ScreenEvent(50, "status", {"dex": 150, "level": 71, "stats": st, "name": "MEWTWO"})]
rep = analyze_events(ev, ("red", "blue"), 100)
assert any(f.kind == "dv_impossible" and f.severity == 3 for f in rep.findings), \
    [(f.kind, f.severity) for f in rep.findings]
print("impossible ok")
