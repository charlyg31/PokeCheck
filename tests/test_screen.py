import os, subprocess, sys, time; sys.path.insert(0, ".")
from pokecheck.core.gbscreen import scan_video, refine_rect
from pokecheck.core.screen_analysis import analyze_events
from pokecheck.core.models import fmt_time
p = sys.argv[1] if len(sys.argv) > 1 else "tests/gb_run.mp4"
if not os.path.exists(p):
    subprocess.run([sys.executable, "tests/make_gb_run.py", p] + (["--fr"] if "_fr" in p else []), check=True)
t0 = time.time(); r = refine_rect(p, (96, 64, 488, 426)); print("rect affiné", r, round(time.time()-t0, 1), "s")
smp = []
t0 = time.time(); ev = scan_video(p, r, samples=smp); print("scan", round(time.time()-t0, 1), "s,", len(ev), "événements")
rep = analyze_events(ev, ("red", "blue"), 60, smp, p, r)
for t, txt in rep.timeline: print(" ", fmt_time(t), txt)
for f in rep.findings: print(f.severity, f.kind, f.title, "|", f.detail[:140])
kinds = {f.kind for f in rep.findings if f.severity >= 2}
for need in ("igt_drift", "auto_encounter_impossible", "auto_damage_impossible"):
    assert need in kinds, f"triche plantée non détectée : {need} (trouvé : {sorted(kinds)})"
assert rep.quality.get("score", 0) >= 85, rep.quality
# l'espèce du Pokémon du joueur est reconnue à son sprite de dos
seen = [x.p_species for x in smp if x.p_lv is not None and x.p_bar is not None]
known = [x for x in seen if x]
assert known and set(known) == {"NIDORAN_M"} and len(known) >= 0.8 * len(seen), (len(seen), set(known), len(known))
print("sprite de dos :", len(known), "/", len(seen), "échantillons de combat → NIDORAN_M")
print("ok")
