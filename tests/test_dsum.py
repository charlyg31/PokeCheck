"""Valide le suivi du DSum avec la routine Random_ exacte du jeu (adc / sbc + retenues).

Les runs simulées alternent exploration, rencontres (si hRandomAdd < taux), combats et fondus.
Une run « recollée » = début d'une tentative + suite d'une autre (RNG différent).
"""
import sys
sys.path.insert(0, ".")
import numpy as np
from pokecheck.core.dsum import Gen1RngSim, slot_likelihood, _SLOT_OF_SUB, fit_rates, break_scores, replay

RATE = 25


def simulate(seed, seconds=900, div_change=0.02):
    sim = Gen1RngSim(seed, div_change)
    r = np.random.default_rng(seed + 100)
    f, timeline, encounters = 0, [], []
    state, seg_start = "overworld", 0
    while f < seconds * 60:
        if state == "overworld":
            sim.frame("overworld"); f += 1
            if f % 16 == 0 and r.random() < 0.7 and sim.add < RATE:
                encounters.append((f, int(_SLOT_OF_SUB[sim.sub]), sim.dsum))
                timeline.append((seg_start, f, "overworld")); seg_start = f
                state, bend = "battle", f + int(r.integers(600, 2400))
        elif state == "battle":
            sim.frame("battle"); f += 1
            if f >= bend:
                timeline.append((seg_start, f, "battle")); seg_start = f
                state, fend = "fade", f + int(r.integers(20, 60))
        else:
            sim.frame("overworld" if r.random() < 0.5 else "battle"); f += 1
            if f >= fend:
                timeline.append((seg_start, f, "unknown")); seg_start = f
                state = "overworld"
    return timeline, encounters


def events_of(tl, enc):
    return sorted([(a, "seg", (a, b, st)) for a, b, st in tl] + [(e[0], "enc", e) for e in enc],
                  key=lambda x: (x[0], x[1] == "seg"))


lik = lambda d: slot_likelihood(RATE, [d[1]])


def spliced(seed, div_change):
    tlA, encA = simulate(seed, div_change=div_change)
    tlB, encB = simulate(seed + 500, div_change=div_change)
    cut = 450 * 60
    tl = [s for s in tlA if s[1] <= cut] + [s for s in tlB if s[0] >= cut]
    enc = [e for e in encA if e[0] < cut] + [e for e in encB if e[0] >= cut]
    return events_of(tl, enc), cut / 60


THR = 30
for div_change in (0.005, 0.17):
    fp = tp = 0
    rates_seen = []
    for seed in range(10):
        ev = events_of(*simulate(seed, div_change=div_change))
        rates, _ = fit_rates(ev, lik, fps=60)
        rates_seen.append(rates)
        fp += any(s > THR for _, s in break_scores(ev, lik, rates, fps=60))
        ev2, cut = spliced(seed, div_change)
        rates2, _ = fit_rates(ev2, lik, fps=60)
        tp += any(s > THR and abs(t - cut) < 150 for t, s in break_scores(ev2, lik, rates2, fps=60))
    ro = np.mean([r[0] for r in rates_seen]); rb = np.mean([r[1] for r in rates_seen])
    print(f"DIV qui change entre 2 lectures : {div_change * 100:.1f} % -> dérives estimées ({ro:+.2f}, {rb:+.2f}) ; "
          f"faux positifs {fp}/10 runs honnêtes ; raccords trouvés {tp}/10")
