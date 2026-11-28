"""Test de bout en bout de dsum_video avec des rencontres générées par la routine Random_ exacte (Route 22)."""
import sys
sys.path.insert(0, ".")
import numpy as np
from pokecheck.core import dsum_video, gen1 as g
from pokecheck.core.gbscreen import Sample
from pokecheck.core.dsum import Gen1RngSim, _SLOT_OF_SUB, GB_FPS

table = g.data()["wild"]["red"]["Route 22"]["grass"]
RATE = table["rate"]


def simulate(seed, seconds=900):
    sim = Gen1RngSim(seed, 0.02); r = np.random.default_rng(seed + 100)
    f, states, encs = 0, [], []
    state, end = "overworld", 0
    while f < seconds * GB_FPS:
        st = state if state != "fade" else ("overworld" if r.random() < .5 else "battle")
        sim.frame(st); f += 1
        states.append(state)
        if state == "overworld" and f % 16 == 0 and r.random() < .7 and sim.add < RATE:
            lv, sp = table["slots"][int(_SLOT_OF_SUB[sim.sub])]
            encs.append((f / GB_FPS, sp, lv)); state, end = "battle", f + int(r.integers(600, 2400))
        elif state == "battle" and f >= end:
            state, end = "fade", f + int(r.integers(20, 60))
        elif state == "fade" and f >= end:
            state = "overworld"
    return states, encs


def to_samples(states):
    out = []
    for i in range(0, len(states), int(GB_FPS * 0.2)):
        b = states[i] == "battle"
        out.append(Sample(i / GB_FPS, "", "", "", 20 if b else None, 20 if b else None, None, None, None))
    return out


def run(states, encs):
    # le texte « Wild X appeared! » arrive ~2,5 s après le flash ; on simule le flash exact
    dsum_video.flash_time = lambda path, rect, t_text, fps: t_text - 2.5
    wild = [(t + 2.5, sp, lv) for t, sp, lv in encs]
    dsum_video.cv2.VideoCapture = lambda p: type("C", (), {"get": lambda s, k: 60.0, "release": lambda s: None})()
    return dsum_video.analyze_dsum("x", (0, 0, 160, 144), to_samples(states), wild)


fp = tp = 0
for seed in range(6):
    st, en = simulate(seed)
    F, _ = run(st, en)
    fp += any(f.kind == "dsum_break" for f in F)
    if seed == 0:
        print([f.detail[:160] for f in F if f.kind == "dsum_summary"][0])
    stB, enB = simulate(seed + 500)
    cut = int(450 * GB_FPS)
    st2 = st[:cut] + stB[cut:]
    en2 = [e for e in en if e[0] * GB_FPS < cut] + [e for e in enB if e[0] * GB_FPS >= cut]
    F2, _ = run(st2, en2)
    tp += any(f.kind == "dsum_break" and abs(f.time_s - 450) < 150 for f in F2)
print(f"faux positifs {fp}/6 runs honnêtes ; raccords trouvés {tp}/6")
