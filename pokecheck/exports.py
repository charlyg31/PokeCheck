"""Comptes rendus téléchargeables depuis le site : un fichier texte par run, les données brutes,
un tableau récapitulatif et une archive de toutes les runs."""
from __future__ import annotations

import csv
import io
import json
import os
import zipfile

from .core.download import is_blocked
from .core.models import fmt_time

LEVEL_TXT = {3: "À regarder de près", 2: "À vérifier", 1: "Remarque", 0: "Info"}
STAT_TXT = {"hp": "PV", "atk": "Attaque", "def": "Défense", "spd": "Vitesse", "spc": "Spécial"}
DIR = "telechargements"
ZIP_NAME = "pokecheck_comptes_rendus.zip"
CSV_NAME = "pokecheck_recapitulatif.csv"


def video_at(video: str, t) -> str:
    t = int(max(0, t or 0))
    sep = "&" if "?" in (video or "") else "?"
    if "twitch.tv" in (video or ""):
        h, rem = divmod(t, 3600)
        m, s = divmod(rem, 60)
        return f"{video}{sep}t={h}h{m}m{s}s"
    return f"{video}{sep}t={t}s"


def status_of(res) -> str:
    if res is None:
        return "En attente"
    if is_blocked(res):
        return "Bloqué par YouTube"
    if res.get("status") != "ok":
        err = (res.get("error") or "").lower()
        if any(k in err for k in ("does not exist", "unavailable", "private", "removed", "404")):
            return "Vidéo supprimée"
        return "Vidéo illisible"
    a = res.get("analysis") or {}
    n2 = sum(1 for f in a.get("findings", []) if f.get("severity", 0) >= 2)
    if n2:
        return f"{n2} moment{'s' if n2 > 1 else ''} à voir"
    if (a.get("screen_status") or {}).get("ok") is False:
        return "Analyse partielle"
    return "Rien à signaler"


def _ranges(values) -> str:
    if not values:
        return "?"
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else f"{lo}-{hi}"


def report_text(res: dict, disclaimer: str) -> str:
    """Compte rendu lisible d'une run (texte simple, s'ouvre partout, se colle dans un message)."""
    r = res["run"]
    a = res.get("analysis") or {}
    video = r.get("video") or ""
    L = []
    add = L.append
    add("COMPTE RENDU POKECHECK")
    add("=" * 22)
    add("")
    add(f"Runner      : {', '.join(r.get('players') or [])}")
    add(f"Classement  : {r.get('board', '?')}")
    add(f"Rang        : {r.get('rank', '?')}")
    add(f"Temps       : {fmt_time(r.get('time') or 0)[:-3]}")
    add(f"Date        : {r.get('date') or '?'}")
    add(f"Run SRC     : {r.get('weblink') or '?'}")
    add(f"Vidéo       : {video or '?'}")
    add(f"Analysé le  : {(res.get('analyzed_at') or '?')[:10]} avec PokeCheck {res.get('pokecheck_version', '?')}")
    add(f"Résultat    : {status_of(res)}")
    add("")
    from . import __version__
    v = res.get("pokecheck_version")
    if v and v != __version__:
        add(f"ATTENTION : analyse faite avec PokeCheck {v}, la version actuelle est {__version__}. Les versions "
            "récentes corrigent des fausses alertes : refais l'analyse avant de tirer des conclusions.")
        add("")
    add(disclaimer)
    add("")
    if is_blocked(res):
        add("YouTube a refusé le téléchargement depuis le serveur (« not a bot »). La vidéo n'y est pour rien ; "
            "elle sera analysée à un prochain lancement.")
        return "\n".join(L) + "\n"
    if res.get("status") != "ok":
        add("La vidéo n'a pas pu être analysée :")
        add("  " + (res.get("error") or "raison inconnue").strip().splitlines()[-1])
        return "\n".join(L) + "\n"
    ss = a.get("screen_status") or {}
    if ss.get("ok") is False:
        add("ANALYSE PARTIELLE : l'écran du jeu n'a pas pu être lu (" + (ss.get("reason") or "") + ").")
        add("Seules la vidéo et l'historique du runner ont été analysés.")
        add("")
    add(f"Vidéo : {fmt_time(a.get('duration') or 0)[:-3]} à {a.get('fps', 0):.0f} images/s.")
    q = a.get("screen_quality") or {}
    if q.get("score") is not None:
        from .core.reliability import describe
        add("Fiabilité de la lecture de l'écran : " + describe(q) + ".")
    add("")

    findings = a.get("findings", [])
    pts = sorted((f for f in findings if f.get("severity", 0) >= 1),
                 key=lambda f: (f.get("time_s") is None, f.get("time_s") or 0))
    add(f"MOMENTS À REGARDER ({len(pts)})")
    add("-" * 24)
    if not pts:
        add("Aucun : l'analyse automatique n'a rien relevé.")
    for f in pts:
        when = fmt_time(f["time_s"])[:-3] if f.get("time_s") is not None else "toute la run"
        add(f"[{LEVEL_TXT.get(f['severity'], '?')}] {when} : {f['title']}")
        add(f"    {f['detail']}")
        if f.get("time_s") is not None and video:
            add(f"    Vidéo à ce moment : {video_at(video, f['time_s'])}")
        add("")
    add("")

    rng = a.get("rng") or {}
    add("CE QUI A ÉTÉ VÉRIFIÉ")
    add("-" * 20)
    for f in findings:
        if f.get("severity", 0) == 0 and f.get("kind") not in ("freeze",):
            add(f"- {f['title']} : {f['detail']}")
    if rng.get("luck_z") is not None:
        add(f"- Indice de chance : {rng['luck_z']:+.2f} écart-type (0 = chance moyenne, + = chanceux).")
    add("")

    dvs = [(n, d) for n, d in (a.get("dv") or {}).items() if d.get("possible")]
    if dvs:
        add("DV POSSIBLES (d'après les stats lues à l'écran)")
        add("-" * 46)
        for nick, d in dvs:
            ps = d.get("per_stat") or {}
            add(f"- {nick} ({d.get('species', '?')}) : " + ", ".join(
                f"{STAT_TXT[k]} {_ranges(ps.get(k))}" for k in ("hp", "atk", "def", "spd", "spc")) +
                f" ({d.get('n', '?')} combinaison(s))")
        add("")

    hist = [(name, f) for name, fs in (res.get("history") or {}).items() for f in fs]
    if hist:
        add("HISTORIQUE SUR SPEEDRUN.COM")
        add("-" * 27)
        for name, f in hist:
            add(f"- [{LEVEL_TXT.get(f.get('severity', 0), '?')}] {name} : {f['title']}. {f['detail']}")
        add("")

    tl = a.get("timeline") or []
    if tl:
        add(f"JOURNAL DE LECTURE ({len(tl)} éléments lus à l'écran)")
        add("-" * 30)
        for t, txt in tl:
            add(f"{fmt_time(t)[:-3]}  {txt}")
    return "\n".join(L) + "\n"


def summary_rows(runs: list, results: dict) -> list:
    rows = []
    for r in sorted(runs, key=lambda x: (x.get("board", ""), x.get("time") or 0)):
        res = results.get(r["id"])
        a = (res or {}).get("analysis") or {}
        f = a.get("findings", [])
        rows.append({
            "id": r["id"], "runner": ", ".join(r.get("players") or []), "classement": r.get("board", ""),
            "rang": r.get("rank", ""), "temps": fmt_time(r.get("time") or 0)[:-3], "date": r.get("date") or "",
            "resultat": status_of(res),
            "a_regarder_de_pres": sum(1 for x in f if x.get("severity") == 3),
            "a_verifier": sum(1 for x in f if x.get("severity") == 2),
            "remarques": sum(1 for x in f if x.get("severity") == 1),
            "indice_chance": (f"{a['rng']['luck_z']:+.2f}" if (a.get("rng") or {}).get("luck_z") is not None else ""),
            "version_pokecheck": (res or {}).get("pokecheck_version", ""),
            "analyse_le": ((res or {}).get("analyzed_at") or "")[:10],
            "run_src": r.get("weblink") or "", "video": r.get("video") or "",
            "compte_rendu": f"{r['id']}.txt" if res else ""})
    return rows


def _csv_bytes(rows: list) -> bytes:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]), delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")          # BOM : Excel lit les accents


def write_exports(site_dir: str, runs: list, results: dict, disclaimer: str) -> dict:
    """Écrit site/telechargements/ : <id>.txt, <id>.json, le CSV et l'archive. Retourne les tailles."""
    d = os.path.join(site_dir, DIR)
    os.makedirs(d, exist_ok=True)
    texts = {}
    for rid, res in results.items():
        txt = report_text(res, disclaimer)
        texts[rid] = txt
        with open(os.path.join(d, f"{rid}.txt"), "w", encoding="utf-8") as f:
            f.write(txt)
        with open(os.path.join(d, f"{rid}.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    csv_data = _csv_bytes(summary_rows(runs, results))
    with open(os.path.join(d, CSV_NAME), "wb") as f:
        f.write(csv_data)
    tmp = os.path.join(d, ZIP_NAME + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("LISEZ-MOI.txt", "Comptes rendus PokeCheck\n\n" + disclaimer + "\n\n"
                   f"{CSV_NAME} : une ligne par run (Excel, séparateur « ; »).\n"
                   "comptes_rendus/<id>.txt : le compte rendu de chaque run.\n"
                   "donnees/<id>.json : toutes les données de l'analyse.\n")
        z.writestr(CSV_NAME, csv_data)
        for rid, txt in texts.items():
            z.writestr(f"comptes_rendus/{rid}.txt", txt)
            z.write(os.path.join(d, f"{rid}.json"), f"donnees/{rid}.json")
    os.replace(tmp, os.path.join(d, ZIP_NAME))
    return {"zip": os.path.getsize(os.path.join(d, ZIP_NAME)), "n": len(results)}


def human_size(n: int) -> str:
    for unit in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unit == "Go":
            return f"{n:.0f} {unit}" if unit == "o" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return str(n)
