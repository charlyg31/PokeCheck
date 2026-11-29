"""Mode ligne de commande (serveur sans écran).

Exemples :
  python -m pokecheck --cli "https://youtu.be/xxxx"
  python -m pokecheck --cli run.mp4 --game 720,0,1200,1080 --timer 370,470,250,90 --timer-cp 20=1:02.35 \\
         --overlay 10,10,200,60 --version rb --claimed 1:43:40 --runner SlNNED --out rapport/
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

from .core import gbscreen, timer_ocr
from .core.compare import fingerprint, find_reuse, reuse_findings
from .core.models import Regions, fmt_time, parse_time
from .core.report import build_html, build_json, suspicion_score
from .core.screen_analysis import analyze_events
from .core.video import VideoAnalyzer, auto_detect_regions


def _rect(s):
    if not s:
        return None
    v = [int(float(x)) for x in s.replace(" ", "").split(",")]
    if len(v) != 4:
        raise argparse.ArgumentTypeError("zone attendue : x,y,largeur,hauteur")
    return tuple(v)


def _progress(prefix):
    last = [0.0]

    def cb(p, m):
        now = time.time()
        if now - last[0] > 5 or p >= 1:
            last[0] = now
            print(f"  [{prefix}] {p * 100:5.1f} %  {m}", flush=True)
    return cb


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pokecheck --cli", description="Analyse d'une run Pokémon Gen 1 sans interface.")
    ap.add_argument("source", help="fichier vidéo ou lien YouTube / Twitch")
    ap.add_argument("--out", default="rapport_pokecheck", help="dossier de sortie (défaut : rapport_pokecheck)")
    ap.add_argument("--game", type=_rect, help="zone de jeu x,y,l,h (sinon détection automatique)")
    ap.add_argument("--webcam", type=_rect)
    ap.add_argument("--timer", type=_rect, help="zone du timer LiveSplit (le plus grand chiffre seulement)")
    ap.add_argument("--timer-cp", action="append", default=[],
                    help="point de contrôle timer « temps_vidéo=valeur_affichée », ex. 95=1:02.35")
    ap.add_argument("--overlay", type=_rect, action="append", default=[],
                    help="partie fixe et bien contrastée de l'overlay (répétable)")
    ap.add_argument("--version", choices=["rb", "y"], default="rb", help="rb = Rouge/Bleu, y = Jaune")
    ap.add_argument("--claimed", help="temps annoncé, ex. 1:43:40")
    ap.add_argument("--runner", help="pseudo speedrun.com pour analyser l'historique")
    ap.add_argument("--other", help="autre run (fichier) à comparer pour trouver des passages copiés")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--no-screen", action="store_true", help="ne pas lire l'écran du jeu")
    ap.add_argument("--no-reuse", action="store_true", help="ne pas chercher de passages copiés-collés")
    ap.add_argument("--keep-video", action="store_true", help="garder la vidéo téléchargée")
    a = ap.parse_args(argv)

    os.makedirs(a.out, exist_ok=True)
    temp = None
    path = a.source
    if a.source.startswith("http"):
        from .core.download import download_video
        temp = tempfile.mkdtemp(prefix="pokecheck_")
        print("Téléchargement de la vidéo…")
        path = download_video(a.source, temp, _progress("téléchargement"))
        from .core.download import video_height, LOW_RES_HELP
        hgt = video_height(path)
        print(f"  vidéo obtenue en {hgt}p")
        if hgt and hgt < 720:
            print("  ATTENTION :", LOW_RES_HELP)
    t_start = time.time()
    try:
        regions = Regions(game=a.game, webcam=a.webcam, timer=a.timer, overlays=list(a.overlay))
        if not regions.game:
            print("Cadrage automatique (boîte de texte du début de run)…")
            from .core.framing import find_game_rect
            rect, conf = find_game_rect(path, progress=_progress("cadrage"))
            if rect:
                regions.game = rect
                print(f"  écran de jeu : {rect} (confiance {conf:.2f})")
        if not regions.game or not regions.overlays:
            print("Détection automatique des autres zones…")
            auto = auto_detect_regions(path)
            if not regions.game:
                regions.game = auto.game
            if not regions.webcam:
                regions.webcam = auto.webcam
            if not regions.overlays:
                regions.overlays = auto.overlays
        print("Zones :", json.dumps(regions.to_dict()))
        claimed = parse_time(a.claimed) if a.claimed else 0.0

        print("Analyse de la vidéo…")
        an = VideoAnalyzer(path, regions, not a.no_audio)
        res = an.run(_progress("vidéo"))
        findings = list(res.findings)
        meta = {"Vidéo": a.source, "Durée de la vidéo": fmt_time(res.duration),
                "Images analysées": f"{res.frame_count} à {res.fps:.2f} img/s",
                "Zones": json.dumps(regions.to_dict()), "Version": "Jaune" if a.version == "y" else "Rouge/Bleu"}
        if claimed:
            meta["Temps annoncé"] = a.claimed

        if regions.timer and a.timer_cp:
            print("Lecture automatique du timer…")
            try:
                vt, val = a.timer_cp[0].split("=", 1)
                model = timer_ocr.calibrate(path, regions.timer, parse_time(vt), parse_time(val))
                reads = timer_ocr.read_timer(path, regions.timer, model, progress=_progress("timer"))
                findings += timer_ocr.analyze_readings(reads, claimed=claimed)
            except Exception as e:
                print("  timer illisible :", e)

        journal = []
        charts = []
        if regions.game and not a.no_screen:
            print("Lecture de l'écran du jeu…")
            rect = regions.game if a.game is None else gbscreen.refine_rect(path, regions.game)
            print("  zone de jeu recalée :", rect)
            smp = []
            ev = gbscreen.scan_video(path, rect, progress=_progress("écran"), samples=smp)
            rep = analyze_events(ev, ("yellow",) if a.version == "y" else ("red", "blue"), res.duration, smp, path, rect)
            findings += rep.findings
            journal = rep.timeline
            if rep.rng is not None and rep.rng.crits:
                from .core.rng_track import crit_chart_png
                png = crit_chart_png(rep.rng.crits)
                charts.append(("Courbe des coups critiques", png))
                with open(os.path.join(a.out, "critiques.png"), "wb") as f:
                    f.write(png)

        if regions.game and (not a.no_reuse or a.other):
            print("Recherche de passages copiés…")
            fa = fingerprint(path, regions.game, _progress("empreinte"))
            if not a.no_reuse:
                findings += reuse_findings(find_reuse(fa, fa, same=True), "", True)
            if a.other:
                fb = fingerprint(a.other, auto_detect_regions(a.other).game)
                findings += reuse_findings(find_reuse(fa, fb), os.path.basename(a.other), False)

        if a.runner:
            print("Historique speedrun.com…")
            try:
                from .core.history import analyze_runner
                h = analyze_runner(a.runner, True)
                findings += h.findings
                meta["Runner"] = h.user
            except Exception as e:
                print("  historique indisponible :", e)

        with open(os.path.join(a.out, "rapport.html"), "w", encoding="utf-8") as f:
            f.write(build_html(findings, meta, path, charts))
        with open(os.path.join(a.out, "rapport.json"), "w", encoding="utf-8") as f:
            f.write(build_json(findings, meta))
        if journal:
            with open(os.path.join(a.out, "lu_a_l_ecran.txt"), "w", encoding="utf-8") as f:
                f.writelines(f"{fmt_time(t)}\t{txt}\n" for t, txt in journal)
        score, label = suspicion_score(findings)
        print()
        print(f"Indice de suspicion : {score}/100 — {label}  (analyse en {fmt_time(time.time() - t_start)})")
        for fd in sorted(findings, key=lambda x: -x.severity)[:15]:
            if fd.severity >= 1:
                print(f"  [{fd.severity_label}] {fmt_time(fd.time_s) if fd.time_s is not None else '':>10}  {fd.title}")
        print(f"Rapport : {os.path.abspath(os.path.join(a.out, 'rapport.html'))}")
        print("Rappel : un indice n'est pas une preuve, vérifie chaque moment à la main.")
    finally:
        if temp and not a.keep_video:
            shutil.rmtree(temp, ignore_errors=True)
            print("Vidéo temporaire supprimée.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
