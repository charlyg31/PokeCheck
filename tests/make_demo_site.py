"""Jeu de données de démonstration (réaliste) pour voir le rendu du site."""
import json, math, os, random, sys, shutil
sys.path.insert(0, ".")
from pokecheck.site import build_site
from pokecheck.core import gen1 as g
random.seed(4)
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/pc_demo"
shutil.rmtree(out, ignore_errors=True); os.makedirs(out + "/resultats")
names = ["SlNNED", "pokeguy", "Shenanagans", "Werster", "Exarion", "Gunnermaniac", "Tropical", "Bobbylonius",
         "Starly", "Lackattack", "Zenbu", "Kaizo", "Pikawin", "Nidoking_fan", "Red_runner", "Kangoo", "Mewnstr",
         "Slashdash", "Bulbo", "Psyduck42"]
boards = [("Pokémon Red/Blue — Any% Glitchless", 6220, "redblue"), ("Pokémon Yellow — Any% Glitchless", 6440, "yellow"),
          ("Pokémon Red/Blue — Catch 'Em All", 11800, "redblue")]
runs = []
for b, base, ver in boards:
    for i, n in enumerate(random.sample(names, 16)):
        t = base + i * random.uniform(8, 40) + (0 if i else 0)
        runs.append({"id": f"{_s}" if (_s := f"{b[:3]}{i}{n}".replace(" ", "")) else "", "game": b.split(" — ")[0],
                     "category": b.split(" — ")[1], "subcategory": "", "board": b, "players": [n], "time": round(t, 2),
                     "date": f"20{random.randint(22, 26)}-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}",
                     "weblink": "https://www.speedrun.com/", "video": "https://youtu.be/hgDN7ZvQqos", "version": ver})
for b in {r["board"] for r in runs}:
    for k, r in enumerate(sorted([r for r in runs if r["board"] == b], key=lambda r: r["time"]), 1):
        r["rank"] = k
json.dump(runs, open(out + "/runs.json", "w"))
species = ["PIDGEY", "RATTATA", "NIDORAN_M", "SPEAROW", "GEODUDE", "ZUBAT", "PARAS", "ODDISH"]
for idx, r in enumerate(runs):
    if idx % 7 == 6:
        continue                                   # pas encore analysée
    dur = r["time"] + 140
    tl, crits = [], []
    t = 30.0
    while t < dur - 60:
        sp = random.choice(species); lv = random.randint(3, 30)
        tl.append([t, f"Rencontre : {g.sp(sp)['en'].upper()} niv. {lv}"])
        for k in range(random.randint(1, 4)):
            tt = t + 8 + k * 6
            side = random.choice(["player", "player", "enemy"])
            p = random.choice([0.08, 0.2, 0.39, 0.99]) if side == "player" else random.choice([0.05, 0.1, 0.18])
            crits.append([tt, side, p, random.random() < p, "x"])
            tl.append([tt, f"Attaque : {'NIDOKING' if side == 'player' else g.sp(sp)['en']} utilise Tackle"])
        tl.append([t + 35, f"K.O. : {g.sp(sp)['en'].upper()} (par NIDOKING)"])
        if random.random() < .3:
            tl.append([t + 38, f"NIDOKING monte au niveau {random.randint(10, 50)}"])
        if random.random() < .05:
            tl.append([t + 40, "IGT affiché : 0:42"])
        t += random.uniform(40, 160)
    tl.sort()
    windows = []
    for k in range(int(dur // 300)):
        windows.append([k * 300, k * 300 + 300, random.gauss(0.3, 1.0), random.randint(5, 25)])
    findings = [{"source": "écran", "kind": "auto_damage_summary", "severity": 0, "severity_label": "Info",
                 "title": "Dégâts vérifiés automatiquement", "detail": f"{len(crits)} coup(s) vérifié(s) à partir de l'écran, 0 impossible(s).",
                 "time_s": None, "end_s": None}]
    if idx % 5 == 2:
        findings.append({"source": "vidéo", "kind": "splice", "severity": 2, "severity_label": "Moyen",
                         "title": "Coupure probable (plusieurs indices au même instant)",
                         "detail": "Au même moment : coupure audio, saut de webcam. Regarde image par image autour de cet instant.",
                         "time_s": dur * .41, "end_s": dur * .41 + .4})
        findings.append({"source": "rng", "kind": "crit_player", "severity": 1, "severity_label": "Faible",
                         "title": "Run très chanceuse", "detail": "Indice de chance +3.2 écart-type sur 140 tirages.",
                         "time_s": None, "end_s": None})
    pbs = sorted([[f"20{y}-0{m}-15", r["time"] + (26 - y) * 60 + random.uniform(0, 50)] for y, m in ((23, 3), (24, 6), (25, 2))],
                 key=lambda x: x[0]) + [[r["date"], r["time"]]]
    pbs = [p for i, p in enumerate(pbs) if i == 0 or p[1] < min(q[1] for q in pbs[:i])]
    runs_hist = [[f"20{random.randint(23, 25)}-0{random.randint(1, 9)}-1{random.randint(0, 9)}", r["time"] + random.uniform(0, 400), "verified"]
                 for _ in range(8)]
    res = {"run": r, "status": "ok", "analyzed_at": "2026-11-28T21:00:00", "pokecheck_version": "1.0.0",
           "analysis": {"duration": dur, "fps": 60, "timeline": tl, "crits": crits, "findings": findings,
                        "rng": {"luck_z": sum(w[2] for w in windows) / math.sqrt(len(windows)), "windows": windows},
                        "dv": {"NIDOKING": {"species": "NIDOKING", "possible": True, "n": 12,
                                            "per_stat": {"hp": [10, 11, 14, 15], "atk": [14, 15], "def": [12, 13, 14],
                                                         "spd": [15], "spc": [13, 14, 15]}}}},
           "history": {r["players"][0]: []},
           "history_groups": {r["players"][0]: [{"label": r["board"], "rank": r["rank"], "wr": min(x["time"] for x in runs if x["board"] == r["board"]),
                                                 "pbs": pbs, "runs": runs_hist}]}}
    json.dump(res, open(f"{out}/resultats/{r['id']}.json", "w"))
build_site(out)
print(sorted(os.listdir(out + "/site/runs"))[:3])
