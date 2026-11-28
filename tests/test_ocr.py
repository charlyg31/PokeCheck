import sys, time; sys.path.insert(0, ".")
from pokecheck.core.timer_ocr import calibrate, read_timer, analyze_readings
from pokecheck.core.models import fmt_time
p = sys.argv[1] if len(sys.argv) > 1 else "tests/fake_run.mp4"
rect = (920, 320, 320, 80)
t0 = time.time()
m = calibrate(p, rect, 2.0, 2.0)
print("calib", round(time.time()-t0,1), "s decimals", m.decimals, "minfmt", m.minfmt, "q", round(m.quality,3), len(m.templates))
r = read_timer(p, rect, m)
print("lectures", len(r), [ (round(a,1), round(b,2)) for a,b,c in r[55:65]])
for f in analyze_readings(r, claimed=65): print(f.severity, f.kind, fmt_time(f.time_s), f.detail)
