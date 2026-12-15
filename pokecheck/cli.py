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

from .core import gbscreen, gen1 as g, timer_ocr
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


def save_framing_preview(path, regions, dest):
    """Image de contrôle : 4 images de la vidéo avec les zones dessinées (pour vérifier le cadrage)."""
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    tiles = []
    for frac in (0.02, 0.1, 0.4, 0.8):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * frac))
        ok, f = cap.read()
        if not ok:
            continue
        cols = {"game": (0, 200, 0), "webcam": (255, 150, 0), "timer": (0, 200, 255)}
        for k, c in cols.items():
            r = regions.get(k)
            if r:
                x, y, w, h = map(int, r)
                cv2.rectangle(f, (x, y), (x + w, y + h), c, 3)
        for r in regions.get("overlays") or []:
            x, y, w, h = map(int, r)
            cv2.rectangle(f, (x, y), (x + w, y + h), (200, 60, 255), 3)
        f = cv2.resize(f, (960, int(f.shape[0] * 960 / f.shape[1])))
        g = regions.get("game")
        if g:
            x, y, w, h = map(int, g)
            cap_g = cap.get(cv2.CAP_PROP_POS_FRAMES)
            cap.set(cv2.CAP_PROP_POS_FRAMES, cap_g - 1)
            ok2, f2 = cap.read()
            if ok2:
                crop = cv2.resize(f2[max(0, y):y + h, max(0, x):x + w], (480, 432), interpolation=cv2.INTER_NEAREST)
                pad = np.zeros((f.shape[0], 480, 3), np.uint8)
                pad[:min(432, f.shape[0])] = crop[:min(432, f.shape[0])]
                f = np.hstack([f, pad])
        tiles.append(f)
    cap.release()
    if tiles:
        w = max(t.shape[1] for t in tiles)
        tiles = [np.pad(t, ((0, 0), (0, w - t.shape[1]), (0, 0))) for t in tiles]
        cv2.imwrite(dest, np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 85])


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
    ap.add_argument("--cookies", help="cookies YouTube (fichier cookies.txt ou nom du navigateur) contre « not a bot »")
    ap.add_argument("--surnom", action="append", default=[],
                    help="espèce d'un Pokémon renommé si elle n'est pas trouvée seule, ex. --surnom A=NIDORAN_M")
    ap.add_argument("--runner", help="pseudo speedrun.com pour analyser l'historique")
    ap.add_argument("--other", help="autre run (fichier) à comparer pour trouver des passages copiés")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--no-screen", action="store_true", help="ne pas lire l'écran du jeu")
    ap.add_argument("--no-reuse", action="store_true", help="ne pas chercher de passages copiés-collés")
    ap.add_argument("--keep-video", action="store_true", help="garder la vidéo téléchargée")
    ap.add_argument("--reference", help="dossier des résultats du batch (pokecheck_resultats/resultats) : compare les "
                                        "stats du Pokémon principal avec celles de toutes les autres runs")
    a = ap.parse_args(argv)

    os.makedirs(a.out, exist_ok=True)
    temp = None
    path = a.source
    if a.source.startswith("http"):
        from .core.download import download_video
        from .core.tempdirs import make
        temp = make()
        print("Téléchargement de la vidéo…")
        from .core.download import YouTubeBlocked, BOT_HELP
        try:
            path = download_video(a.source, temp, _progress("téléchargement"), cookies=a.cookies)
        except YouTubeBlocked as e:
            print(f"\n{e}\n{BOT_HELP}")
            return 3
        from .core.download import video_height, LOW_RES_HELP
        hgt = video_height(path)
        print(f"  vidéo obtenue en {hgt}p")
        if hgt and hgt < 720:
            print("  ATTENTION :", LOW_RES_HELP)
    t_start = time.time()
    try:
        from .core.download import ensure_readable
        path = ensure_readable(path, _progress("conversion"))
        from .core.pipeline import analyze_full
        claimed = parse_time(a.claimed) if a.claimed else 0.0
        regions = Regions(game=a.game, webcam=a.webcam, timer=a.timer, overlays=list(a.overlay))
        cp = None
        if a.timer_cp:
            vt, val = a.timer_cp[0].split("=", 1)
            cp = (parse_time(vt), parse_time(val))
        versions = ("yellow",) if a.version == "y" else ("red", "blue")
        nicks = {}
        for item in a.surnom:
            if "=" in item:
                n, spn = item.split("=", 1)
                from .core.screen_analysis import match_species
                key = spn.strip().upper() if spn.strip().upper() in g.data()["species"] else match_species(spn)
                if key:
                    nicks[n.strip()] = key
                else:
                    print(f"Espèce inconnue dans --surnom {item}")
        out = analyze_full(path, versions, regions, cp, claimed, not a.no_audio, not a.no_screen,
                           not a.no_reuse, _progress("analyse"), nicks)
        print("Zones :", json.dumps(out["regions"]), "| confiance du cadrage :", out.get("framing_confidence"))
        ss = out.get("screen_status") or {}
        if ss:
            print(f"Écran de jeu : x{ss.get('scale')} pixel vidéo par pixel Game Boy, texte lu dans "
                  f"{ss.get('text_frames', 0) * 100:.0f} % des images" + ("" if ss.get("ok") else f" -> {ss.get('reason')}"))
        if a.reference:
            from .batch import add_stat_check
            add_stat_check(out, a.reference, {"version": "yellow" if a.version == "y" else "redblue",
                                              "time": claimed or 0})
        from .core.models import Finding
        findings = [Finding(**{k: v for k, v in f.items() if k != "severity_label"}) for f in out["findings"]]
        meta = {"Vidéo": a.source, "Durée de la vidéo": fmt_time(out["duration"]),
                "Images analysées": f"{out['frames']} à {out['fps']:.2f} img/s",
                "Zones": json.dumps(out["regions"]), "Version": "Jaune" if a.version == "y" else "Rouge/Bleu"}
        if claimed:
            meta["Temps annoncé"] = a.claimed
        journal = out.get("timeline") or []
        charts = []
        if out.get("charts", {}).get("crits"):
            import base64
            png = base64.b64decode(out["charts"]["crits"])
            charts.append(("Courbe des coups critiques", png))
            with open(os.path.join(a.out, "critiques.png"), "wb") as f:
                f.write(png)
        if a.other:
            from .core.compare import fingerprint, find_reuse, reuse_findings
            g = tuple(out["regions"]["game"]) if out["regions"].get("game") else None
            fa = fingerprint(path, g)
            fb = fingerprint(a.other, auto_detect_regions(a.other).game)
            from .core.compare import classify_reuse
            ob = auto_detect_regions(a.other).game
            segs = classify_reuse(find_reuse(fa, fb), path, g, a.other, ob)
            findings += reuse_findings(segs, os.path.basename(a.other), False)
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
        with open(os.path.join(a.out, "analyse_complete.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
        save_framing_preview(path, out["regions"], os.path.join(a.out, "cadrage.jpg"))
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
        elif temp:
            from .core.tempdirs import keep
            keep(temp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
