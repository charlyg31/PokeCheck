"""Courbe et test des critiques sur des combats simulés."""
import sys, random
sys.path.insert(0, ".")
from pokecheck.core.rng_track import CritEvent, crit_findings, crit_chart_png, crit_stats
random.seed(1)
honest = []
lucky = []
for i in range(120):
    t = i * 50.0
    p = 0.2 if i % 3 else 0.6
    honest.append(CritEvent(t, "player", p, random.random() < p, "x"))
    honest.append(CritEvent(t + 5, "enemy", 0.1, random.random() < 0.1, "y"))
    lucky.append(CritEvent(t, "player", p, random.random() < min(1, p * 2.2), "x"))
    lucky.append(CritEvent(t + 5, "enemy", 0.1, False, "y"))
for name, ev in (("honnête", honest), ("trop chanceux", lucky)):
    print(name, [(f.severity, f.title) for f in crit_findings(ev)])
open("tests/critiques.png", "wb").write(crit_chart_png(lucky))
