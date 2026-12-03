"""Diagnostic du cadrage : quand l'écran du jeu est mal trouvé sur une run (lecture « faible », cadre vert à côté
du jeu sur le site), rassemble de quoi comprendre pourquoi dans un zip : des images de la vidéo en pleine
résolution, le journal détaillé du cadrage et les caractéristiques de la vidéo. La vidéo elle-même n'est pas
gardée.

    python run.py --batch --diagnostic mr5x75gy ydo5qpvz [--cookies cookies.txt]
    (un fichier vidéo déjà téléchargé ou l'adresse d'une vidéo marchent aussi)
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import zipfile

import cv2
import numpy as np

from . import __version__


def _find_run(key: str, dossier: str) -> dict:
    if os.path.isfile(key):
        return {"id": os.path.splitext(os.path.basename(key))[0], "video": key, "local": True}
    if key.startswith("http"):
        return {"id": "video", "video": key, "version": "red"}
    p = os.path.join(dossier, "resultats", f"{key}.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))["run"]
    p = os.path.join(dossier, "runs.json")
    if os.path.exists(p):
        for r in json.load(open(p, encoding="utf-8")):
            if r.get("id") == key:
                return r
    raise KeyError(f"run {key} introuvable dans {dossier} (lance d'abord le batch, ou donne l'adresse de la vidéo)")


def _frames(path: str, n_spread: int = 24, n_early: int = 8):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    dur = n / fps if n else 0
    times = list(np.linspace(0.02 * dur, 0.98 * dur, n_spread)) + list(np.linspace(20, min(dur, 480), n_early))
    for t in sorted(set(round(x, 1) for x in times if 0 <= x < dur)):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        if ok and fr is not None:
            yield t, fr
    cap.release()


def diagnose(key: str, dossier: str, max_height: int = 1080, log=print) -> str:
    from .core.download import download_video
    from .core.framing import find_game_rect
    from .core.gbscreen import box_alignment, readability
    run = _find_run(key, dossier)
    from .core.tempdirs import make
    temp = make("pokecheck_diag_")
    out = os.path.join(dossier, f"diagnostic_{run['id']}.zip")
    try:
        if run.get("local"):
            path = run["video"]
        else:
            log(f"Diagnostic {run['id']} : téléchargement de {run['video']}")
            path = download_video(run["video"], temp, max_height=max_height)
        cap = cv2.VideoCapture(path)
        info = {"pokecheck": __version__, "run": run,
                "largeur": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), "hauteur": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                "fps": cap.get(cv2.CAP_PROP_FPS), "images": int(cap.get(cv2.CAP_PROP_FRAME_COUNT))}
        cap.release()
        log("  cadrage (journal détaillé)…")
        buf = io.StringIO()
        old = os.environ.get("POKECHECK_DEBUG")
        os.environ["POKECHECK_DEBUG"] = "1"
        try:
            with contextlib.redirect_stdout(buf):
                rect, conf = find_game_rect(path)
                if rect:
                    chars, frac, scale = readability(path, rect, samples=100)
                    print("lisibilité du cadre choisi :", round(chars, 2), round(frac, 3), "échelle", round(scale, 2))
                    print("boîte de texte alignée :", round(box_alignment(path, rect, samples=80), 3))
        except Exception as e:                       # le journal reste utile même si le cadrage plante
            rect, conf = None, 0.0
            print("ERREUR :", repr(e))
        finally:
            if old is None:
                os.environ.pop("POKECHECK_DEBUG", None)
            else:
                os.environ["POKECHECK_DEBUG"] = old
        info["cadre_trouve"] = list(rect) if rect else None
        info["confiance"] = conf
        if run.get("zone"):
            info["zone_donnee"] = run["zone"]
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("infos.json", json.dumps(info, ensure_ascii=False, indent=1))
            z.writestr("cadrage.txt", buf.getvalue())
            k = 0
            for t, fr in _frames(path):
                ok, jpg = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 92])
                if ok:
                    z.writestr(f"images/{k:02d}_{int(t)}s.jpg", jpg.tobytes())
                    k += 1
        log(f"  → {out} ({os.path.getsize(out) / 1e6:.1f} Mo, {k} images) : envoie ce fichier.")
        return out
    finally:
        shutil.rmtree(temp, ignore_errors=True)
