"""Comptes rendus téléchargeables depuis le site : un fichier texte par run, les données brutes,
un tableau récapitulatif et une archive de toutes les runs. En français dans telechargements/, en anglais dans
en/downloads/ (les données brutes .json ne sont écrites qu'une fois, côté français)."""
from __future__ import annotations

import csv
import io
import json
import os
import zipfile

from .core.download import is_blocked
from .core.models import fmt_time
from . import stale_alert
from .i18n import lang, t, tx

DIR = "telechargements"
ZIP_NAME = "pokecheck_comptes_rendus.zip"
CSV_NAME = "pokecheck_recapitulatif.csv"


def dl_dir():
    return t(DIR, "downloads")


def zip_name():
    return t(ZIP_NAME, "pokecheck_reports.zip")


def csv_name():
    return t(CSV_NAME, "pokecheck_summary.csv")


def _level_txt(sev):
    return {3: t("À regarder de près", "Look closely"), 2: t("À vérifier", "To check"), 1: t("Remarque", "Note"),
            0: "Info"}.get(sev, "?")


def _stat_txt(k):
    return {"hp": t("PV", "HP"), "atk": t("Attaque", "Attack"), "def": t("Défense", "Defense"),
            "spd": t("Vitesse", "Speed"), "spc": t("Spécial", "Special")}[k]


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
        return t("En attente", "Waiting")
    if is_blocked(res):
        return t("Bloqué par YouTube", "Blocked by YouTube")
    if res.get("status") != "ok":
        err = (res.get("error") or "").lower()
        if any(k in err for k in ("does not exist", "unavailable", "private", "removed", "404")):
            return t("Vidéo supprimée", "Video removed")
        return t("Vidéo illisible", "Unreadable video")
    a = res.get("analysis") or {}
    n2 = sum(1 for f in a.get("findings", []) if f.get("severity", 0) >= 2)
    if stale_alert(res):
        return t("Analyse à refaire", "Analysis to redo")
    if n2:
        return f"{n2} moment{'s' if n2 > 1 else ''} " + t("à voir", "to watch")
    if (a.get("screen_status") or {}).get("ok") is False:
        return t("Analyse partielle", "Partial analysis")
    return t("Rien à signaler", "Nothing to report")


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
    head = t("COMPTE RENDU POKECHECK", "POKECHECK REPORT")
    add(head)
    add("=" * len(head))
    add("")
    rows = [(t("Runner", "Runner"), ", ".join(r.get("players") or [])), (t("Classement", "Leaderboard"), r.get("board", "?")),
            (t("Rang", "Rank"), r.get("rank", "?")), (t("Temps", "Time"), fmt_time(r.get("time") or 0)[:-3]),
            ("Date", r.get("date") or "?"), (t("Run SRC", "SRC run"), r.get("weblink") or "?"),
            (t("Vidéo", "Video"), video or "?"),
            (t("Analysé le", "Analyzed on"), f"{(res.get('analyzed_at') or '?')[:10]} "
                                            f"{t('avec', 'with')} PokeCheck {res.get('pokecheck_version', '?')}"),
            (t("Résultat", "Result"), status_of(res))]
    w = max(len(k) for k, _ in rows) + 1
    for k, v in rows:
        add(f"{k.ljust(w)}: {v}")
    add("")
    from . import __version__
    v = res.get("pokecheck_version")
    if stale_alert(res):
        add(t(f"ATTENTION : analyse faite avec PokeCheck {v}, la version actuelle est {__version__}. Des fausses "
              "alertes ont été corrigées depuis : les moments à voir ci-dessous seront revus à la prochaine analyse "
              "(--nouvelles --refaire-alertes). N'en tire pas de conclusion avant.",
              f"WARNING: analysis made with PokeCheck {v}, the current version is {__version__}. False alerts have "
              "been fixed since: the moments to watch below will be reviewed at the next analysis "
              "(--nouvelles --refaire-alertes). Don't draw conclusions from them before."))
        add("")
    add(disclaimer)
    add("")
    if is_blocked(res):
        add(t("YouTube a refusé le téléchargement depuis le serveur (« not a bot »). La vidéo n'y est pour rien ; "
              "elle sera analysée à un prochain lancement.",
              "YouTube refused the download from the server (\"not a bot\"). The video isn't at fault; it will be "
              "analyzed on a later launch."))
        return "\n".join(L) + "\n"
    if res.get("status") != "ok":
        add(t("La vidéo n'a pas pu être analysée :", "The video could not be analyzed:"))
        add("  " + tx((res.get("error") or t("raison inconnue", "unknown reason")).strip().splitlines()[-1]))
        return "\n".join(L) + "\n"
    ss = a.get("screen_status") or {}
    if ss.get("ok") is False:
        add(t("ANALYSE PARTIELLE : l'écran du jeu n'a pas pu être lu (", "PARTIAL ANALYSIS: the game screen could not be read (")
            + tx(ss.get("reason") or "") + ").")
        add(t("Seules la vidéo et l'historique du runner ont été analysés.",
              "Only the video and the runner's history were analyzed."))
        add("")
    add(t(f"Vidéo : {fmt_time(a.get('duration') or 0)[:-3]} à {a.get('fps', 0):.0f} images/s.",
          f"Video: {fmt_time(a.get('duration') or 0)[:-3]} at {a.get('fps', 0):.0f} fps."))
    q = a.get("screen_quality") or {}
    if q.get("score") is not None:
        from .core.reliability import describe
        add(t("Fiabilité de la lecture de l'écran : ", "Reliability of the screen reading: ")
            + tx(describe(q) + ".").rstrip("."))
    add("")

    findings = a.get("findings", [])
    pts = sorted((f for f in findings if f.get("severity", 0) >= 1),
                 key=lambda f: (f.get("time_s") is None, f.get("time_s") or 0))
    h = t(f"MOMENTS À REGARDER ({len(pts)})", f"MOMENTS TO WATCH ({len(pts)})")
    add(h)
    add("-" * len(h))
    if not pts:
        add(t("Aucun : l'analyse automatique n'a rien relevé.", "None: the automatic analysis found nothing."))
    for f in pts:
        when = fmt_time(f["time_s"])[:-3] if f.get("time_s") is not None else t("toute la run", "whole run")
        add(f"[{_level_txt(f['severity'])}] {when}{t(' :', ':')} {tx(f['title'])}")
        add(f"    {tx(f['detail'])}")
        if f.get("time_s") is not None and video:
            add(f"    {t('Vidéo à ce moment :', 'Video at this moment:')} {video_at(video, f['time_s'])}")
        add("")
    add("")

    rng = a.get("rng") or {}
    h = t("CE QUI A ÉTÉ VÉRIFIÉ", "WHAT WAS CHECKED")
    add(h)
    add("-" * len(h))
    for f in findings:
        if f.get("severity", 0) == 0 and f.get("kind") not in ("freeze",):
            add(f"- {tx(f['title'])}{t(' :', ':')} {tx(f['detail'])}")
    if rng.get("luck_z") is not None:
        add(t(f"- Indice de chance : {rng['luck_z']:+.2f} écart-type (0 = chance moyenne, + = chanceux).",
              f"- Luck index: {rng['luck_z']:+.2f} standard deviations (0 = average luck, + = lucky)."))
    add("")

    dvs = [(n, d) for n, d in (a.get("dv") or {}).items() if d.get("possible")]
    if dvs:
        h = t("DV POSSIBLES (d'après les stats lues à l'écran)", "POSSIBLE DVs (from the stats read on screen)")
        add(h)
        add("-" * len(h))
        for nick, d in dvs:
            ps = d.get("per_stat") or {}
            add(f"- {nick} ({d.get('species', '?')}){t(' :', ':')} " + ", ".join(
                f"{_stat_txt(k)} {_ranges(ps.get(k))}" for k in ("hp", "atk", "def", "spd", "spc")) +
                f" ({d.get('n', '?')} {t('combinaison(s)', 'combination(s)')})")
        add("")

    hist = [(name, f) for name, fs in (res.get("history") or {}).items() for f in fs]
    if hist:
        h = t("HISTORIQUE SUR SPEEDRUN.COM", "HISTORY ON SPEEDRUN.COM")
        add(h)
        add("-" * len(h))
        for name, f in hist:
            add(f"- [{_level_txt(f.get('severity', 0))}] {name}{t(' :', ':')} {tx(f['title'])}. {tx(f['detail'])}")
        add("")

    tl = a.get("timeline") or []
    if tl:
        h = t(f"JOURNAL DE LECTURE ({len(tl)} éléments lus à l'écran)", f"READING LOG ({len(tl)} items read on screen)")
        add(h)
        add("-" * 30)
        for tt, txt in tl:
            add(f"{fmt_time(tt)[:-3]}  {tx(txt)}")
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
    if lang() == "en":
        names = {"classement": "leaderboard", "rang": "rank", "temps": "time", "resultat": "result",
                 "a_regarder_de_pres": "look_closely", "a_verifier": "to_check", "remarques": "notes",
                 "indice_chance": "luck_index", "analyse_le": "analyzed_on", "run_src": "src_run",
                 "compte_rendu": "report"}
        rows = [{names.get(k, k): v for k, v in row.items()} for row in rows]
    return rows


def _csv_bytes(rows: list) -> bytes:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]), delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")          # BOM : Excel lit les accents


def write_exports(site_dir: str, runs: list, results: dict, disclaimer: str) -> dict:
    """Écrit <site>/telechargements/ (ou en/downloads/ en anglais) : <id>.txt, le CSV et l'archive, plus <id>.json
    côté français. Retourne les tailles."""
    d = os.path.join(site_dir, dl_dir())
    os.makedirs(d, exist_ok=True)
    texts = {}
    for rid, res in results.items():
        txt = report_text(res, disclaimer)
        texts[rid] = txt
        with open(os.path.join(d, f"{rid}.txt"), "w", encoding="utf-8") as f:
            f.write(txt)
        if lang() == "fr":
            with open(os.path.join(d, f"{rid}.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
    csv_data = _csv_bytes(summary_rows(runs, results))
    with open(os.path.join(d, csv_name()), "wb") as f:
        f.write(csv_data)
    tmp = os.path.join(d, zip_name() + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if lang() == "fr":
            z.writestr("LISEZ-MOI.txt", "Comptes rendus PokeCheck\n\n" + disclaimer + "\n\n"
                       f"{CSV_NAME} : une ligne par run (Excel, séparateur « ; »).\n"
                       "comptes_rendus/<id>.txt : le compte rendu de chaque run.\n"
                       "donnees/<id>.json : toutes les données de l'analyse.\n")
        else:
            z.writestr("README.txt", "PokeCheck reports\n\n" + disclaimer + "\n\n"
                       f"{csv_name()}: one row per run (Excel, \";\" separator).\n"
                       "reports/<id>.txt: the report of each run.\n"
                       "The full analysis data (.json) is linked on each run page.\n")
        z.writestr(csv_name(), csv_data)
        for rid, txt in texts.items():
            z.writestr(f"{t('comptes_rendus', 'reports')}/{rid}.txt", txt)
            if lang() == "fr":                  # données brutes : une seule archive (elles sont lourdes)
                z.write(os.path.join(d, f"{rid}.json"), f"donnees/{rid}.json")
    os.replace(tmp, os.path.join(d, zip_name()))
    return {"zip": os.path.getsize(os.path.join(d, zip_name())), "n": len(results)}


def human_size(n: int) -> str:
    units = ("o", "Ko", "Mo", "Go") if lang() == "fr" else ("B", "KB", "MB", "GB")
    for unit in units:
        if n < 1024 or unit == units[-1]:
            if unit == units[0]:
                return f"{n:.0f} {unit}"
            return f"{n:.1f} {unit}".replace(".", ",") if lang() == "fr" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)
