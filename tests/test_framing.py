"""Cadrage automatique sur des cas difficiles (tests/make_framing_cases.py) : écart en pixels Game Boy."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.framing import find_game_rect

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "framing")
if not os.path.exists(os.path.join(D, "cases.json")):
    import subprocess
    subprocess.run([sys.executable, os.path.join(HERE, "make_framing_cases.py")], check=True)
cases = json.load(open(os.path.join(D, "cases.json")))
only = [a for a in sys.argv[1:] if not a.startswith("--")]


def edge_err(r, t):
    """Écart max des 4 bords, en pixels Game Boy."""
    sx, sy = t[2] / 160, t[3] / 144
    e = [abs(r[0] - t[0]) / sx, abs(r[1] - t[1]) / sy, abs(r[0] + r[2] - t[0] - t[2]) / sx,
         abs(r[1] + r[3] - t[1] - t[3]) / sy]
    return max(e)


ok_n = 0
for name, truth in cases.items():
    if only and name not in only:
        continue
    t0 = time.time()
    rect, conf = find_game_rect(os.path.join(D, name + ".mp4"))
    err = edge_err(rect, truth) if rect else 99
    ok = err <= 0.5
    ok_n += ok
    print(f"{'OK   ' if ok else 'RATÉ '} {name:15} écart {err:5.2f} px GB  confiance {conf:.2f}  {time.time() - t0:5.0f} s"
          f"  trouvé {tuple(round(v, 1) for v in rect) if rect else None}  vrai {tuple(truth)}", flush=True)
n = len([c for c in cases if not only or c in only])
print(f"{ok_n}/{n} cadrages exacts")
assert ok_n == n
