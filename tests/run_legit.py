import sys, time, collections; sys.path.insert(0, ".")
from pokecheck.core.video import VideoAnalyzer
from pokecheck.core.models import Regions, fmt_time
from pokecheck.core.report import suspicion_score
p = sys.argv[1] if len(sys.argv) > 1 else "tests/legit_hard.mp4"
reg = Regions(game=(720, 0, 1200, 1080), timer=(370, 470, 250, 90), overlays=[(0, 740, 95, 180)])
t0 = time.time(); res = VideoAnalyzer(p, reg, analyze_audio=False).run(); print("analyse", round(time.time()-t0), "s")
c = collections.Counter((f.kind, f.severity) for f in res.findings); print(dict(c))
for f in [f for f in res.findings if f.severity >= 1][:8]: print(" ", f.severity, f.kind, fmt_time(f.time_s), f.detail[:120])
print("score", suspicion_score(res.findings))
bad = [f for f in res.findings if f.severity >= 2]
assert not bad, "fausse alerte sur une run propre : " + "; ".join(f.title for f in bad)
print("ok")
