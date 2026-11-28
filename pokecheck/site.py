"""Génère un site statique à partir des résultats du mode « toutes les runs ».

  python -m pokecheck --site [DOSSIER]      (défaut : pokecheck_resultats) -> DOSSIER/site/index.html

Présentation volontairement neutre : pas de note de suspicion ni de classement par suspicion, seulement
des « points à vérifier » horodatés, avec la méthode et les limites expliquées.
"""
from __future__ import annotations

import base64
import glob
import html
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

from . import __version__
from .core.models import fmt_time

LEVELS = {3: ("À regarder de près", "l3"), 2: ("À vérifier", "l2"), 1: ("Remarque", "l1"), 0: ("Info", "l0")}

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--txt:#1d1f23;--mut:#6b7280;--line:#e5e7eb;--acc:#2563eb}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--txt)}
header{background:#111827;color:#fff;padding:18px 24px}header a{color:#fff;text-decoration:none}
header h1{margin:0;font-size:22px}header p{margin:4px 0 0;color:#cbd5e1;font-size:14px}
main{max-width:1150px;margin:0 auto;padding:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:16px}
.warn{background:#fffbeb;border:1px solid #fcd34d;border-radius:10px;padding:12px 16px;margin-bottom:16px;font-size:14px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600;font-size:12px;text-transform:uppercase}
a{color:var(--acc)}h2{font-size:18px;margin:0 0 10px}h3{font-size:15px;margin:14px 0 6px}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.l3{background:#fee2e2;color:#991b1b}.l2{background:#ffedd5;color:#9a3412}.l1{background:#fef9c3;color:#854d0e}.l0{background:#eef2f7;color:#475569}
.ok{background:#dcfce7;color:#166534}.err{background:#f3f4f6;color:#6b7280}
.mut{color:var(--mut)}input[type=search]{width:100%;padding:9px 12px;border:1px solid var(--line);border-radius:8px;font-size:14px;margin-bottom:12px}
details summary{cursor:pointer;color:var(--acc)}img{max-width:100%}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.kv b{display:block;font-size:12px;color:var(--mut);font-weight:600}
footer{color:var(--mut);font-size:12px;text-align:center;padding:20px}
"""


def _page(title, body, depth=0):
    up = "../" * depth
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} — PokeCheck</title><link rel="stylesheet" href="{up}style.css"></head><body>
<header><h1><a href="{up}index.html">PokeCheck</a></h1><p>Analyse automatique des speedruns Pokémon Gen 1 de speedrun.com —
<a href="{up}methode.html">méthode et limites</a></p></header><main>{body}</main>
<footer>Généré le {datetime.now():%d/%m/%Y à %H:%M} — PokeCheck {__version__}</footer></body></html>"""


DISCLAIMER = ("Ces analyses sont automatiques et peuvent se tromper (lecture d'écran, vidéo compressée, réglages). "
              "Un « point à vérifier » n'est pas une accusation : c'est un moment de la vidéo à regarder. "
              "Les runs listées ont été vérifiées par les modérateurs de speedrun.com, qui restent seuls juges.")


def _ts_link(video: str, t) -> str:
    if t is None or not video:
        return ""
    t = int(max(0, t))
    if "twitch.tv" in video:
        h, rem = divmod(t, 3600)
        m, s = divmod(rem, 60)
        sep = "&" if "?" in video else "?"
        url = f"{video}{sep}t={h}h{m}m{s}s"
    else:
        sep = "&" if "?" in video else "?"
        url = f"{video}{sep}t={t}s"
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{fmt_time(t)}</a>'


def _points(res):
    a = res.get("analysis") or {}
    return [f for f in a.get("findings", []) if f.get("severity", 0) >= 1]


def build_site(folder: str = "pokecheck_resultats"):
    out = os.path.join(folder, "site")
    os.makedirs(os.path.join(out, "runs"), exist_ok=True)
    with open(os.path.join(out, "style.css"), "w", encoding="utf-8") as f:
        f.write(CSS)
    runs = []
    rj = os.path.join(folder, "runs.json")
    if os.path.exists(rj):
        runs = json.load(open(rj, encoding="utf-8"))
    results = {}
    for p in glob.glob(os.path.join(folder, "resultats", "*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
            results[d["run"]["id"]] = d
        except Exception:
            continue
    known = {r["id"] for r in runs}
    runs += [d["run"] for rid, d in results.items() if rid not in known]

    # pages individuelles
    for rid, res in results.items():
        with open(os.path.join(out, "runs", f"{rid}.html"), "w", encoding="utf-8") as f:
            f.write(_run_page(res))

    # index
    boards = defaultdict(list)
    for r in runs:
        boards[r["board"]].append(r)
    parts = [f'<div class="warn">{DISCLAIMER}</div>',
             '<input type="search" id="q" placeholder="Rechercher un runner, une catégorie…" oninput="filt()">']
    n_ok = sum(1 for d in results.values() if d.get("status") == "ok")
    parts.append(f'<p class="mut">{len(runs)} run(s) recensée(s), {n_ok} analysée(s).</p>')
    for board in sorted(boards):
        rows = []
        for r in sorted(boards[board], key=lambda x: (x.get("rank", 9999), x["time"])):
            res = results.get(r["id"])
            if res is None:
                st, pts = '<span class="pill err">Pas encore analysée</span>', ""
            elif res.get("status") != "ok":
                st, pts = '<span class="pill err">Analyse impossible</span>', ""
            else:
                p = _points(res)
                n2 = sum(1 for x in p if x["severity"] >= 2)
                st = '<span class="pill ok">Analysée</span>'
                pts = (f'<span class="pill l2">{n2} à vérifier</span>' if n2 else '<span class="mut">aucun</span>')
            link = f'<a href="runs/{r["id"]}.html">Détails</a>' if res else ""
            rows.append(f'<tr data-q="{html.escape((board + " " + " ".join(r["players"])).lower())}">'
                        f'<td>{r.get("rank", "")}</td><td>{html.escape(", ".join(r["players"]))}</td>'
                        f'<td>{fmt_time(r["time"])}</td><td>{html.escape(r.get("date") or "")}</td>'
                        f'<td>{st}</td><td>{pts}</td><td>{link}</td></tr>')
        parts.append(f'<div class="card board"><h2>{html.escape(board)}</h2><table><tr><th>Rang</th><th>Runner</th>'
                     f'<th>Temps</th><th>Date</th><th>Analyse</th><th>Points à vérifier</th><th></th></tr>'
                     f'{"".join(rows)}</table></div>')
    parts.append("""<script>function filt(){var q=document.getElementById('q').value.toLowerCase();
document.querySelectorAll('tr[data-q]').forEach(function(tr){tr.style.display=tr.dataset.q.indexOf(q)>=0?'':'none'});}</script>""")
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(_page("Toutes les runs", "".join(parts)))
    with open(os.path.join(out, "methode.html"), "w", encoding="utf-8") as f:
        f.write(_page("Méthode et limites", METHOD))
    print(f"Site généré : {os.path.abspath(os.path.join(out, 'index.html'))}")
    return out


def _run_page(res):
    r = res["run"]
    a = res.get("analysis") or {}
    video = r.get("video")
    head = (f'<div class="card"><h2>{html.escape(r["board"])}</h2><div class="grid kv">'
            f'<div><b>Runner</b>{html.escape(", ".join(r["players"]))}</div>'
            f'<div><b>Rang</b>{r.get("rank", "—")}</div><div><b>Temps</b>{fmt_time(r["time"])}</div>'
            f'<div><b>Date</b>{html.escape(r.get("date") or "—")}</div>'
            f'<div><b>Liens</b><a href="{html.escape(r.get("weblink") or "#")}" target="_blank">speedrun.com</a> · '
            f'<a href="{html.escape(video or "#")}" target="_blank">vidéo</a></div></div></div>'
            f'<div class="warn">{DISCLAIMER}</div>')
    if res.get("status") != "ok":
        return _page(r["board"], head + f'<div class="card"><h2>Analyse impossible</h2><p class="mut">'
                     f'{html.escape(res.get("error", ""))}</p></div>', 1)
    body = [head]
    pts = sorted(_points(res), key=lambda x: (-x["severity"], x.get("time_s") or 0))
    rows = "".join(
        f'<tr><td><span class="pill {LEVELS[p["severity"]][1]}">{LEVELS[p["severity"]][0]}</span></td>'
        f'<td>{_ts_link(video, p.get("time_s"))}</td><td><b>{html.escape(p["title"])}</b><br>'
        f'<span class="mut">{html.escape(p["detail"])}</span></td></tr>' for p in pts)
    body.append(f'<div class="card"><h2>Points à vérifier ({len(pts)})</h2>'
                + (f'<table>{rows}</table>' if pts else '<p class="mut">Aucun point relevé par l\'analyse automatique.</p>')
                + '</div>')
    infos = [f for f in a.get("findings", []) if f.get("severity", 0) == 0]
    if infos:
        irows = "".join(f'<tr><td>{_ts_link(video, f.get("time_s"))}</td><td><b>{html.escape(f["title"])}</b><br>'
                        f'<span class="mut">{html.escape(f["detail"])}</span></td></tr>' for f in infos)
        body.append(f'<div class="card"><h2>Vérifications sans problème et informations</h2><details><summary>'
                    f'{len(infos)} élément(s)</summary><table>{irows}</table></details></div>')
    if a.get("charts", {}).get("crits"):
        body.append(f'<div class="card"><h2>Coups critiques</h2><img src="data:image/png;base64,{a["charts"]["crits"]}">'
                    '<p class="mut">Critiques obtenus (trait plein) et attendus (pointillés), zone grise = marge '
                    'normale (± 2 écarts-types).</p></div>')
    tl = a.get("timeline") or []
    if tl:
        trows = "".join(f'<tr><td>{_ts_link(video, t)}</td><td>{html.escape(txt)}</td></tr>' for t, txt in tl)
        body.append(f'<div class="card"><h2>Lu à l\'écran</h2><details><summary>{len(tl)} élément(s) : rencontres, '
                    f'K.O., level up, attaques, RNG…</summary><table>{trows}</table></details></div>')
    hist = res.get("history") or {}
    for name, fs in hist.items():
        hp = [f for f in fs if f.get("severity", 0) >= 1]
        hrows = "".join(f'<tr><td><span class="pill {LEVELS[f["severity"]][1]}">{LEVELS[f["severity"]][0]}</span></td>'
                        f'<td><b>{html.escape(f["title"])}</b><br><span class="mut">{html.escape(f["detail"])}</span></td></tr>'
                        for f in hp)
        body.append(f'<div class="card"><h2>Historique de {html.escape(name)} sur speedrun.com</h2>'
                    + (f'<table>{hrows}</table>' if hp else '<p class="mut">Rien de particulier.</p>') + '</div>')
    body.append(f'<div class="card"><h3>Détails techniques</h3><p class="mut">Vidéo {fmt_time(a.get("duration"))} '
                f'à {a.get("fps", 0):.0f} i/s, zones {html.escape(json.dumps(a.get("regions")))}, confiance du cadrage '
                f'{a.get("framing_confidence")}, analysée le {html.escape(res.get("analyzed_at", ""))} avec PokeCheck '
                f'{html.escape(res.get("pokecheck_version", ""))} en {fmt_time(a.get("analysis_seconds"))}.</p></div>')
    return _page(r["board"], "".join(body), 1)


METHOD = """<div class="card"><h2>Ce que PokeCheck vérifie</h2>
<h3>Vidéo</h3><p>Coupures (plusieurs signaux qui cassent au même instant : webcam, overlay, audio, images manquantes),
décalage de l'overlay au pixel près, images figées, passages de jeu copiés-collés.</p>
<h3>Écran du jeu</h3><p>L'écran Game Boy est lu avec la police du jeu (désassemblages pret/pokered et pokered-fr). Le cadrage
est trouvé automatiquement grâce à la boîte de texte du début de la run, puis recalé au pixel près. Sont relevés :
rencontres, K.O., level up, résumés, IGT, attaques, critiques, PV.</p>
<h3>Règles du jeu</h3><p>Rencontres possibles dans la version, stats compatibles avec des DV, dégâts possibles parmi les 39 jets,
IGT cohérent avec la durée de la vidéo.</p>
<h3>RNG</h3><p>DV d'un Pokémon sauvage compatibles avec le RNG du jeu (corrélation entre le test de rencontre et les DV) ;
suivi du DSum d'une rencontre à l'autre ; courbe des coups critiques et indice de chance.</p>
<h3>Historique</h3><p>Progression des records personnels du runner sur speedrun.com.</p></div>
<div class="card"><h2>Limites</h2><ul>
<li>Les vidéos YouTube/Twitch sont recompressées : certaines mesures (overlay, netteté) y sont moins fiables.</li>
<li>La lecture d'écran peut se tromper sur une palette de couleurs inhabituelle ou une vidéo floue.</li>
<li>Le suivi du DSum ne repère qu'une partie des raccords ; il est réglé pour ne presque jamais signaler à tort.</li>
<li>Une run record est chanceuse par nature : la chance seule ne prouve rien.</li>
<li>Seuls les modérateurs de speedrun.com décident de la validité d'une run.</li></ul></div>"""


def main(argv=None):
    folder = (argv or sys.argv[1:] or ["pokecheck_resultats"])[0]
    build_site(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
