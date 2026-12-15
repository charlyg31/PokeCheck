"""Analyse de toutes les runs Gen 1 de speedrun.com, en un seul lancement.

  python -m pokecheck --batch --nouvelles          # n'analyse que les runs sans résultat
  python -m pokecheck --batch --tout               # recalcule toutes les runs
Options : --dossier DOSSIER (défaut pokecheck_resultats), --portee classement|toutes, --top N,
          --jeu TEXTE, --categorie TEXTE, --limite N, --reessayer (refait les runs en erreur), --site,
          --instances N (analyse N vidéos en même temps, chacune dans son propre processus),
          --zones FICHIER (zone de jeu donnée à la main pour certaines runs ; par défaut <dossier>/zones.json)
Chaque run donne resultats/<id>.json ; la vidéo est téléchargée dans un dossier temporaire puis supprimée.
On peut arrêter (Ctrl+C) et relancer : avec --nouvelles, il reprend où il s'était arrêté.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from datetime import datetime

from . import __version__, stale_alert, stale_partial
from .core.history import analyze_runner, is_gen1
from .core.models import fmt_time
from .core.src_api import SrcClient, player_name
from .core.download import BOT_HELP, YouTubeBlocked, is_blocked


_TAG = ""          # préfixe des lignes de journal d'une instance (« [2] »)


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}]{_TAG} {msg}", flush=True)


def video_url(run: dict):
    for l in ((run.get("videos") or {}).get("links") or []):
        u = l.get("uri", "")
        if any(d in u for d in ("youtube.com", "youtu.be", "twitch.tv")):
            return u
    return None


def discover_runs(client: SrcClient, scope: str = "classement", game_filter: str = "", cat_filter: str = "",
                  include_hacks: bool = False):
    """Liste les runs Gen 1 vérifiées (complètes, avec vidéo) de speedrun.com."""
    games, url, params = [], "/games", {"name": "pokemon", "max": 200}
    while url:
        d = client._get(url, params)
        games += [g for g in d.get("data", [])
                  if is_gen1((g.get("names") or {}).get("international", ""), include_hacks)]
        nxt = [l["uri"] for l in (d.get("pagination") or {}).get("links", []) if l.get("rel") == "next"]
        url, params = (nxt[0], None) if nxt else (None, None)
    if game_filter:
        games = [g for g in games if game_filter.lower() in g["names"]["international"].lower()]
    log(f"{len(games)} jeu(x) Gen 1 : " + ", ".join(g["names"]["international"] for g in games))
    subvars, out = {}, []
    for g in games:
        gname = g["names"]["international"]
        url = "/runs"
        params = {"game": g["id"], "status": "verified", "max": 200, "embed": "category,players",
                  "orderby": "date", "direction": "desc"}
        runs = []
        while url:
            d = client._get(url, params)
            runs += d.get("data", [])
            nxt = [l["uri"] for l in (d.get("pagination") or {}).get("links", []) if l.get("rel") == "next"]
            url, params = (nxt[0], None) if nxt else (None, None)
        for r in runs:
            if r.get("level"):
                continue
            cat = (r.get("category") or {}).get("data") or {}
            if cat_filter and cat_filter.lower() not in cat.get("name", "").lower():
                continue
            cid = cat.get("id")
            if cid not in subvars:
                try:
                    subvars[cid] = {v["id"]: v for v in client.category_variables(cid) if v.get("is-subcategory")}
                except Exception:
                    subvars[cid] = {}
            sv = subvars[cid]
            values = {k: v for k, v in (r.get("values") or {}).items() if k in sv}
            sub = " / ".join(((sv[k].get("values") or {}).get("values", {}).get(v, {}) or {}).get("label", v)
                             for k, v in sorted(values.items()))
            players = [player_name(p) for p in ((r.get("players") or {}).get("data") or [])]
            out.append({"id": r["id"], "game": gname, "game_id": g["id"], "category": cat.get("name", "?"),
                        "subcategory": sub, "board": f"{gname} — {cat.get('name', '?')}" + (f" ({sub})" if sub else ""),
                        "players": players, "time": float((r.get("times") or {}).get("primary_t") or 0),
                        "date": r.get("date"), "weblink": r.get("weblink"), "video": video_url(r),
                        "version": "yellow" if "yellow" in gname.lower() or "jaune" in gname.lower() else "redblue"})
    # rangs (meilleur temps de chaque joueur par classement)
    boards = {}
    for r in out:
        boards.setdefault(r["board"], {}).setdefault(tuple(r["players"]), []).append(r)
    selected = []
    for board, by_player in boards.items():
        pbs = sorted((min(rs, key=lambda x: x["time"]) for rs in by_player.values()), key=lambda x: x["time"])
        for rank, r in enumerate(pbs, 1):
            r["rank"] = rank
        selected += pbs if scope == "classement" else [r for rs in by_player.values() for r in rs]
    return selected


def add_stat_check(analysis: dict, res_dir: str, run: dict):
    """Stats du Pokémon principal comparées à celles de toutes les autres runs de la même version (core/stat_ref)."""
    try:
        from .core.models import Finding
        from .core.report import suspicion_score
        from .core.stat_ref import stat_findings
        extra = stat_findings(analysis.get("timeline"), res_dir, run.get("version") or "", run.get("id") or "",
                              float(run.get("time") or 0))
        if not extra:
            return
        analysis["findings"] += [f.to_dict() for f in extra]
        F = [Finding(**{k: v for k, v in f.items() if k != "severity_label"}) for f in analysis["findings"]]
        analysis["score"], analysis["label"] = suspicion_score(F)
    except Exception as e:
        log(f"  comparaison des stats avec les autres runs impossible : {e}")


STAT_CHECK = 1        # version de la comparaison des stats : les résultats plus anciens sont revus au lancement


def recheck_stats(res_dir: str):
    """Comparaison des stats avec les autres runs appliquée aux résultats déjà enregistrés (sans retélécharger)."""
    n = 0
    for p in sorted(glob.glob(os.path.join(res_dir, "*.json"))):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        an = d.get("analysis")
        if d.get("status") != "ok" or not an or an.get("stat_check", 0) >= STAT_CHECK:
            continue
        before = len(an.get("findings", []))
        an["findings"] = [f for f in an.get("findings", []) if f.get("kind") != "stats_vs_runs"]
        add_stat_check(an, res_dir, d.get("run") or {})
        an["stat_check"] = STAT_CHECK
        n += len(an["findings"]) > before
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, p)
    if n:
        log(f"Stats comparées aux autres runs : {n} run(s) avec un Pokémon principal différent.")


def analyze_one(run: dict, out_dir: str, history_cache: dict, max_height: int = 1080) -> dict:
    from .core.download import download_video
    from .core.pipeline import analyze_full
    result = {"run": run, "status": "ok", "analyzed_at": datetime.now().isoformat(timespec="seconds"),
              "pokecheck_version": __version__}
    from .core.tempdirs import make
    temp = make()
    try:
        log(f"  téléchargement : {run['video']}")
        path = download_video(run["video"], temp, max_height=max_height)
        versions = ("yellow",) if run["version"] == "yellow" else ("red", "blue")
        last = [0]

        def prog(p, m):
            if time.time() - last[0] > 30:
                last[0] = time.time()
                log(f"  {p * 100:5.1f} %  {m}")
        from .core.download import video_height, LOW_RES_HELP
        h = video_height(path)
        result["downloaded_height"] = h
        if h and h < max_height * 0.7:
            log(f"  ATTENTION : vidéo obtenue en {h}p seulement. {LOW_RES_HELP}")
        regions = None
        if run.get("zone"):
            from .core.models import Regions
            regions = Regions(game=tuple(float(v) for v in run["zone"]))
            log(f"  zone de jeu donnée à la main : {run['zone']}")
        jpn = "(JPN)" in (run.get("category") or "") or "Japanese" in (run.get("subcategory") or "")
        result["analysis"] = analyze_full(path, versions, regions=regions, claimed=run["time"], progress=prog,
                                          screen=not jpn)
        if jpn:
            why = ("version japonaise : le texte japonais n'est pas encore lu ; seuls les contrôles de la vidéo, "
                   "du son et du temps sont faits")
            result["analysis"]["screen_status"] = {"ok": False, "reason": why}
            result["analysis"]["findings"].insert(0, {
                "source": "écran", "kind": "screen_language", "severity": 0, "severity_label": "Info",
                "title": "Écran non lu (version japonaise)", "detail": "Analyse partielle : " + why + ".",
                "time_s": None, "end_s": None})
        if h and h < max_height * 0.7:
            result["analysis"]["findings"].insert(0, {
                "source": "vidéo", "kind": "low_res", "severity": 0, "severity_label": "Info",
                "title": f"Vidéo analysée en {h}p seulement",
                "detail": LOW_RES_HELP if any(k in (run.get("video") or "") for k in ("youtube.", "youtu.be")) else
                ("La vidéo n'existe pas en meilleure qualité sur " + ("Twitch" if "twitch." in (run.get("video") or "") else "ce site") +
                 " (souvent le cas des anciennes VOD) : le texte du jeu peut être plus difficile à lire."),
                "time_s": None, "end_s": None})
        add_stat_check(result["analysis"], os.path.join(out_dir, "resultats"), run)
        result["analysis"]["stat_check"] = STAT_CHECK
    except YouTubeBlocked as e:
        # pas la faute de la vidéo : YouTube bloque le serveur ; la run sera refaite au prochain lancement
        result["status"] = "bloqué"
        result["error"] = f"{e}"
        result["help"] = BOT_HELP
    except Exception as e:
        result["status"] = "erreur"
        result["error"] = f"{e}"
        result["trace"] = traceback.format_exc(limit=4)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    for name in run["players"]:
        if name not in history_cache:
            try:
                h = analyze_runner(name, True)
                history_cache[name] = [f.to_dict() for f in h.findings]
                history_cache[name + "#groups"] = [
                    {"label": gr.label, "rank": gr.rank, "wr": gr.wr_time,
                     "pbs": [[p.date.isoformat() if p.date else None, p.time_s] for p in gr.pbs],
                     "runs": [[x.date.isoformat() if x.date else None, x.time_s, x.status] for x in gr.runs]}
                    for gr in h.groups]
            except Exception as e:
                history_cache[name] = [{"source": "historique", "kind": "error", "severity": 0,
                                        "severity_label": "Info", "title": "Historique indisponible",
                                        "detail": str(e), "time_s": None, "end_s": None}]
        result.setdefault("history", {})[name] = history_cache[name]
        result.setdefault("history_groups", {})[name] = history_cache.get(name + "#groups", [])
    return result


def save_result(res_dir: str, result: dict):
    rid = result["run"]["id"]
    if result.get("status") == "bloqué":
        # un blocage YouTube n'efface jamais une analyse déjà faite
        try:
            prev = json.load(open(os.path.join(res_dir, f"{rid}.json"), encoding="utf-8"))
            if prev.get("status") == "ok":
                return
        except Exception:
            pass
    tmp = os.path.join(res_dir, f"{rid}.json.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(res_dir, f"{rid}.json"))


# ---------------------------------------------------------------- plusieurs instances
_W = {}            # état propre à chaque processus de travail


def _worker_init(threads: int, counter, lock):
    """Chaque instance : son numéro, son cache d'historique, et sa part des cœurs du processeur."""
    global _TAG
    with lock:
        counter.value += 1
        n = counter.value
    _TAG = f" [{n}]"
    _W["history"] = {}
    try:
        import cv2
        cv2.setNumThreads(threads)
    except Exception:
        pass


def _worker_run(job):
    run, out_dir, res_dir, max_height, label = job
    log(label)
    t = time.time()
    try:
        result = analyze_one(run, out_dir, _W["history"], max_height)
    except BaseException as e:            # ne jamais perdre une instance sur une run qui plante
        result = {"run": run, "status": "erreur", "error": str(e), "pokecheck_version": __version__,
                  "analyzed_at": datetime.now().isoformat(timespec="seconds")}
    save_result(res_dir, result)
    return run["id"], result["status"], time.time() - t


def run_parallel(jobs: list, instances: int):
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, as_completed
    ctx = mp.get_context("spawn")         # pas de fork : OpenCV et ffmpeg n'aiment pas être dupliqués
    counter, lock = ctx.Value("i", 0), ctx.Lock()
    threads = max(1, (os.cpu_count() or 2) // instances)
    t0, done = time.time(), 0
    ex = ProcessPoolExecutor(max_workers=instances, mp_context=ctx, initializer=_worker_init,
                             initargs=(threads, counter, lock))
    try:
        futs = [ex.submit(_worker_run, j) for j in jobs]
        blocked = 0
        for fu in as_completed(futs):
            done += 1
            try:
                rid, status, dt = fu.result()
                msg = f"{rid} {status} en {fmt_time(dt)}"
            except Exception as e:
                status, msg = "erreur", f"instance arrêtée : {e}"
            from .core.tempdirs import cleanup
            cleanup(log=log, before=_W.get("debut"))   # à la fin de chaque analyse : rien ne doit rester
            el = time.time() - t0
            log(f"[{done}/{len(jobs)}] {msg} — reste environ {fmt_time(el / done * (len(jobs) - done))}")
            blocked = blocked + 1 if status == "bloqué" else 0
            if blocked >= 3:
                log("YouTube bloque les téléchargements : arrêt pour ne pas aggraver le blocage. " + BOT_HELP)
                ex.shutdown(wait=True, cancel_futures=True)
                return
    except KeyboardInterrupt:
        log("Arrêt demandé : les analyses en cours sont abandonnées (relance avec --nouvelles pour reprendre).")
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    ex.shutdown(wait=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pokecheck --batch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--tout", action="store_true", help="recalcule toutes les runs")
    mode.add_argument("--nouvelles", action="store_true", help="n'analyse que les runs sans résultat")
    ap.add_argument("--dossier", default="pokecheck_resultats")
    ap.add_argument("--portee", choices=["classement", "toutes"], default="classement",
                    help="classement = record personnel actuel de chaque joueur ; toutes = toutes les runs vérifiées")
    ap.add_argument("--top", type=int, default=100, help="seulement les N premiers de chaque classement (défaut 100, 0 = tous)")
    ap.add_argument("--jeu", default="", help="filtre sur le nom du jeu (ex. Yellow)")
    ap.add_argument("--categorie", default="", help="filtre sur la catégorie (ex. Glitchless)")
    ap.add_argument("--limite", type=int, default=0, help="nombre maximum de runs analysées ce lancement")
    ap.add_argument("--reessayer", action="store_true", help="refait aussi les runs en erreur")
    ap.add_argument("--refaire-alertes", action="store_true",
                    help="refait aussi les runs qui ont des moments à voir et qui ont été analysées avant la "
                         "dernière correction de l'analyse (fausses alertes corrigées depuis)")
    ap.add_argument("--zones", help="fichier JSON { \"id de la run\": [x, y, largeur, hauteur] } pour les runs dont "
                                    "l'écran n'est pas trouvé (approximatif suffit, recalé automatiquement)")
    ap.add_argument("--hauteur", type=int, default=1080, help="résolution de téléchargement (défaut 1080)")
    ap.add_argument("--cookies", help="cookies YouTube : fichier cookies.txt exporté d'un navigateur connecté, ou nom "
                                      "du navigateur sur cette machine (firefox, chrome) ; contourne « not a bot »")
    ap.add_argument("--compte", help="compte YouTube connecté : fichier de cookies d'un compte secondaire (défaut : "
                                     "compte_youtube.txt dans --dossier), utilisé seulement quand YouTube bloque")
    ap.add_argument("--pause-telechargements", type=float, default=20, metavar="S",
                    help="pause entre deux téléchargements YouTube, en secondes (défaut 20) ; un seul téléchargement "
                         "à la fois quel que soit le nombre d'instances")
    ap.add_argument("--hacks", action="store_true", help="inclure les ROM hacks (Red ++…) : leurs données de jeu "
                                                       "diffèrent, la lecture des règles du jeu y est peu fiable")
    ap.add_argument("--site", action="store_true", help="génère le site à la fin")
    ap.add_argument("--instances", "--parallele", type=int, default=1,
                    help="nombre de vidéos analysées en même temps (défaut 1). Compte environ 2 Go de mémoire "
                         "et un cœur de processeur par instance, plus l'espace disque des vidéos téléchargées")
    ap.add_argument("--diagnostic", nargs="+", metavar="ID",
                    help="cadrage raté sur ces runs (id speedrun.com ou adresse de la vidéo) : crée "
                         "diagnostic_<id>.zip avec des images et le journal du cadrage, à envoyer")
    a = ap.parse_args(argv)
    if not (a.tout or a.nouvelles or a.diagnostic):
        ap.error("choisis --tout, --nouvelles ou --diagnostic")

    os.environ["POKECHECK_DL_GAP"] = str(max(0.0, a.pause_telechargements))
    from .core.tempdirs import cleanup
    _W["debut"] = time.time()
    cleanup(log=log, before=_W["debut"])   # restes d'analyses plantées ou arrêtées de force
    acc = a.compte or os.path.join(a.dossier, "compte_youtube.txt")
    if os.path.isfile(acc):
        os.environ["POKECHECK_ACCOUNT"] = os.path.abspath(acc)
        log("Compte YouTube connecté (utilisé seulement si YouTube bloque sans compte).")
    if a.cookies:
        os.environ["POKECHECK_COOKIES"] = os.path.abspath(a.cookies) if os.path.isfile(a.cookies) else a.cookies
    if a.diagnostic:
        from .diagnostic import diagnose
        code = 0
        for key in a.diagnostic:
            try:
                diagnose(key, a.dossier, a.hauteur, log)
            except YouTubeBlocked:
                log(f"{key} : bloqué par YouTube. {BOT_HELP}")
                code = 3
            except Exception as e:
                log(f"{key} : {e}")
                code = 1
        return code
    res_dir = os.path.join(a.dossier, "resultats")
    os.makedirs(res_dir, exist_ok=True)
    recheck_stats(res_dir)
    client = SrcClient()
    log("Récupération des runs sur speedrun.com…")
    runs = discover_runs(client, a.portee, a.jeu, a.categorie, a.hacks)
    runs = [r for r in runs if r.get("video")]
    if a.top:
        runs = [r for r in runs if r.get("rank", 99999) <= a.top]
    with open(os.path.join(a.dossier, "runs.json"), "w", encoding="utf-8") as f:
        json.dump(runs, f, ensure_ascii=False, indent=1)
    zones = {}
    zpath = a.zones or os.path.join(a.dossier, "zones.json")
    if os.path.exists(zpath):
        try:
            zones = {k: [float(v) for v in z] for k, z in json.load(open(zpath, encoding="utf-8")).items()
                     if isinstance(z, list) and len(z) == 4}
            log(f"{len(zones)} zone(s) de jeu donnée(s) à la main ({zpath}).")
        except Exception as e:
            log(f"Fichier de zones illisible ({zpath}) : {e}")
    todo = []
    for r in sorted(runs, key=lambda r: (r["board"], r.get("rank", 0))):
        path = os.path.join(res_dir, f"{r['id']}.json")
        z = zones.get(r["id"]) or zones.get(r.get("video") or "")
        if z:
            r["zone"] = z
            # zone ajoutée ou changée depuis la dernière analyse : on refait cette run
            try:
                prev = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
            except Exception:
                prev = {}
            if prev.get("run", {}).get("zone") != z:
                todo.append(r)
                continue
        if a.nouvelles and os.path.exists(path):
            try:
                prev = json.load(open(path, encoding="utf-8"))
            except Exception:
                prev = {}
            if a.refaire_alertes and (stale_alert(prev) or stale_partial(prev)):
                todo.append(r)
                continue
            if not a.reessayer or prev.get("status") == "ok":
                continue
        todo.append(r)
    # runs bloquées par YouTube la dernière fois : toujours refaites (ce n'était pas la vidéo)
    for r in runs:
        path = os.path.join(res_dir, f"{r['id']}.json")
        if r not in todo and os.path.exists(path):
            try:
                if is_blocked(json.load(open(path, encoding="utf-8"))):
                    todo.append(r)
            except Exception:
                pass
    if a.limite:
        todo = todo[:a.limite]
    log(f"{len(runs)} run(s) avec vidéo, {len(todo)} à analyser ({'tout recalculer' if a.tout else 'nouvelles'}).")
    history_cache = {}
    t0 = time.time()
    n_inst = max(1, min(a.instances, len(todo) or 1))
    if n_inst > 1:
        log(f"{n_inst} instances en parallèle.")
        jobs = [(r, a.dossier, res_dir, a.hauteur,
                 f"{r['board']} — #{r.get('rank', '?')} {', '.join(r['players'])} {fmt_time(r['time'])}")
                for r in todo]
        run_parallel(jobs, n_inst)
    blocked_seq = 0
    for k, r in enumerate(todo if n_inst == 1 else [], 1):
        log(f"[{k}/{len(todo)}] {r['board']} — #{r.get('rank', '?')} {', '.join(r['players'])} "
            f"{fmt_time(r['time'])}")
        result = analyze_one(r, a.dossier, history_cache, a.hauteur)
        save_result(res_dir, result)
        blocked_seq = blocked_seq + 1 if result["status"] == "bloqué" else 0
        if blocked_seq >= 3:
            log("YouTube bloque les téléchargements : arrêt pour ne pas aggraver le blocage. " + BOT_HELP)
            break
        el = time.time() - t0
        log(f"  {result['status']} — moyenne {fmt_time(el / k)} par run, reste environ {fmt_time(el / k * (len(todo) - k))}")
    if a.site:
        from .site import build_site
        build_site(a.dossier)
    log("Terminé.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
