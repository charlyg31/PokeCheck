"""Lecture d'écran sur les cas difficiles : grand écran coupé en haut, petit écran flou (x1,47)."""
import sys, time
sys.path.insert(0, ".")
from pokecheck.core.framing import find_game_rect
from pokecheck.core.gbscreen import readability, scan_video
for p, truth in (("tests/cut_layout.mp4", (515.3, -18.0, 626.0, 563.4)), ("tests/hard_small.mp4", (807.4, 266.3, 236.0, 211.6))):
    t = time.time()
    r, c = find_game_rect(p)
    print(p, "cadrage", r, "vrai", truth, "confiance", round(c, 2), f"{time.time() - t:.0f} s")
    print("  lisibilité", readability(p, r))
    ev = scan_video(p, r)
    kinds = {}
    for e in ev:
        kinds.setdefault(e.kind, []).append(e.data)
    for k, v in kinds.items():
        print("  ", k, v[:3])
