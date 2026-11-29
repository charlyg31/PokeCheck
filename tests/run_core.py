import sys, time
sys.path.insert(0, ".")
from pokecheck.core.video import VideoAnalyzer, auto_detect_regions
from pokecheck.core.models import Regions, fmt_time
from pokecheck.core.compare import fingerprint, find_reuse, reuse_findings
from pokecheck.core.checkpoints import Checkpoint, analyze_checkpoints
from pokecheck.core.report import build_html, suspicion_score
p = sys.argv[1] if len(sys.argv)>1 else "tests/fake_run.mp4"
auto = auto_detect_regions(p)
print("AUTO:", auto)
reg = Regions(game=(40,40,640,576), webcam=(920,40,320,240), timer=(920,320,320,80), overlays=[(30,622,380,72)])
t0=time.time()
res = VideoAnalyzer(p, reg).run()
print("analyse", round(time.time()-t0,1), "s", res.frame_count, res.fps, fmt_time(res.duration))
for f in res.findings: print(f.severity, f.kind, fmt_time(f.time_s), fmt_time(f.end_s), f.title, "|", f.detail[:110])
fp = fingerprint(p, reg.game)
segs = find_reuse(fp, fp, same=True, min_seconds=5)
reuse = reuse_findings(segs, "", True)
for f in reuse: print(f.severity, f.kind, fmt_time(f.time_s), f.detail[:120])
cps=[Checkpoint(20,"timer",20),Checkpoint(35,"timer",40)]
cpf = analyze_checkpoints(cps)
for f in cpf: print(f.severity, f.kind, f.detail)
open("tests/report.html","w").write(build_html(res.findings, {"Vidéo": p}, p))
print(suspicion_score(res.findings))
kinds = {(f.kind) for f in res.findings + reuse + cpf if f.severity >= 2}
for need in ("splice", "reuse", "timer_drift"):
    assert need in kinds, f"triche non détectée : {need} (trouvé : {sorted(kinds)})"
print("ok")
