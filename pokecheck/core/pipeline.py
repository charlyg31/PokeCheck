"""Analyse complète d'une run en un seul appel (utilisé par la ligne de commande et le mode « toutes les runs »)."""
from __future__ import annotations

import base64
import time
from typing import Optional

from .. import __version__
from . import gbscreen, timer_ocr
from .compare import classify_reuse, fingerprint, find_reuse, reuse_findings
from .framing import find_game_rect
from .models import Finding, Regions, fmt_time
from .report import suspicion_score
from .screen_analysis import analyze_events
from .video import VideoAnalyzer, auto_detect_regions


def analyze_full(path: str, versions=("red", "blue"), regions: Optional[Regions] = None, timer_cp=None,
                 claimed: float = 0.0, audio: bool = True, screen: bool = True, reuse: bool = True,
                 progress=None, nicknames: Optional[dict] = None, auto_timer_on: bool = True) -> dict:
    """Retourne un dictionnaire JSON-sérialisable avec tout le résultat."""
    progress = progress or (lambda p, m: None)
    t0 = time.time()
    from .download import ensure_readable
    path = ensure_readable(path, progress)
    regions = regions or Regions()
    framing_conf = None
    user_zone = tuple(regions.game) if regions.game else None
    if user_zone:
        # zone donnée à la main : approximative, recalée au pixel près sur la grille des tuiles
        try:
            regions.game = gbscreen.refine_rect(path, user_zone)
        except Exception:
            regions.game = user_zone
    if not regions.game:
        rect, conf = find_game_rect(path, progress=lambda p, m: progress(0.05 * p, m))
        framing_conf = conf
        if rect:
            regions.game = rect
    auto = None
    if not regions.webcam or not regions.overlays:
        auto = auto_detect_regions(path)
        if not regions.game and auto.game:
            regions.game = gbscreen.refine_rect(path, auto.game)     # repère non trouvé : zone détectée puis recalée
        if not regions.webcam and auto.webcam and not _overlap(auto.webcam, regions.game):
            regions.webcam = auto.webcam
        if not regions.overlays:
            regions.overlays = [o for o in auto.overlays if not _overlap(o, regions.game)]
    # timer LiveSplit : trouvé seul s'il n'est pas donné, calibré là où il s'arrête (temps annoncé), puis lu
    timer_auto, timer_reads, timer_note = None, [], ""
    if not regions.timer and claimed and auto_timer_on:
        try:
            progress(0.05, "Recherche du timer…")
            timer_auto = timer_ocr.find_timer(path, [r for r in (regions.game, regions.webcam) if r])
            if timer_auto:
                dur0 = timer_ocr._duration(path)
                a = timer_ocr.stop_anchor(path, timer_auto, dur0, claimed)
                if a:
                    timer_reads, timer_note = timer_ocr.read_with_anchors(
                        path, timer_auto, [a], progress=lambda p, m: progress(0.05, m))
                if timer_reads:
                    regions.timer = timer_auto          # sert aussi aux gels d'image (timer figé ou non)
        except Exception as e:
            timer_note = str(e)
    res = VideoAnalyzer(path, regions, audio).run(lambda p, m: progress(0.05 + 0.45 * p, m))
    if res.duration < 5 or len(res.times) < 50:
        raise RuntimeError(f"Vidéo illisible : seulement {len(res.times)} image(s) lue(s) "
                           f"({fmt_time(res.duration)}), l'analyse n'aurait aucune valeur")
    findings = list(res.findings)
    if claimed and res.duration + 2 < claimed:
        findings.append(Finding("vidéo", "shorter_than_claimed", 2, "Vidéo plus courte que le temps annoncé",
                                f"La vidéo dure {fmt_time(res.duration)} pour un temps annoncé de {fmt_time(claimed)} "
                                f"({fmt_time(claimed - res.duration)} de moins). Souvent une vidéo raccourcie ou montée après "
                                "coup (version YouTube d'une diffusion), mais à vérifier : sur une vidéo continue de la run, "
                                "c'est impossible."))
    out = {"pokecheck_version": __version__, "duration": res.duration, "fps": res.fps,
           "fades": res.metrics.get("fades") or [],
           "frames": res.frame_count, "regions": regions.to_dict(), "framing_confidence": framing_conf,
           "timeline": [], "charts": {}, "crits": [], "rng": {}}
    if regions.timer and timer_cp:
        try:
            model = timer_ocr.calibrate(path, regions.timer, timer_cp[0], timer_cp[1])
            reads = timer_ocr.read_timer(path, regions.timer, model, progress=lambda p, m: progress(0.5 + 0.1 * p, m))
            findings += timer_ocr.analyze_readings(reads, claimed=claimed)
        except Exception as e:
            out["timer_error"] = str(e)
    if timer_reads:
        # timer trouvé seul : ses arrêts (avant le départ, après la fin) sont normaux ; c'est la lecture qui juge
        findings = [f for f in findings if f.kind != "timer_still"]
        findings += timer_ocr.analyze_readings(timer_reads, claimed=claimed)
        out["timer"] = {"auto": True, "rect": list(timer_auto)}
    screen_ok = True
    if screen and regions.game:
        # plusieurs cadrages possibles : on garde celui où l'on lit vraiment du texte
        cands = [tuple(regions.game)] + ([user_zone] if user_zone and tuple(user_zone) != tuple(regions.game) else [])
        if auto is None:
            auto = auto_detect_regions(path)
        if auto.game:
            alt = gbscreen.refine_rect(path, auto.game)
            if alt and tuple(alt) != tuple(regions.game):
                cands.append(tuple(alt))
        if len(cands) > 1:
            scored = [((gbscreen.box_alignment(path, c),) + gbscreen.readability(path, c), c) for c in cands]
        else:
            scored = [((1.0,) + gbscreen.readability(path, cands[0]), cands[0])]
        # boîte de texte à sa place exacte d'abord (évite un cadre décalé d'une tuile), puis texte lu
        (_box, chars, frac, scale), best = max(scored, key=lambda x: (round(x[0][0] * 20), round(x[0][2] * 20),
                                                                        x[0][1]))
        regions.game = best
        out["regions"] = regions.to_dict()
        out["screen_status"] = {"ok": frac >= 0.02, "text_frames": round(frac, 3), "scale": round(scale, 2)}
        if frac < 0.02:
            screen_ok = False
            if scale < 2.2:
                why = (f"l'écran de jeu ne fait que {best[2]} x {best[3]} pixels dans la vidéo (x{scale:.1f}) : avec la "
                       "compression, le texte du jeu est trop flou pour être lu")
            else:
                why = ("aucun texte du jeu reconnu : cadrage incertain, palette de couleurs inhabituelle ou jeu "
                       "différent (ROM hack, autre version)")
            out["screen_status"]["reason"] = why
            findings.append(Finding("écran", "screen_unreadable", 0, "Lecture de l'écran impossible",
                                    f"Analyse partielle : {why}. Rencontres, combats, DV et RNG n'ont pas pu être "
                                    "vérifiés pour cette run."))
        elif scale < 2.5:
            findings.append(Finding("écran", "screen_small", 0, "Écran de jeu petit dans la vidéo",
                                    f"x{scale:.1f} pixel vidéo par pixel Game Boy : une partie du texte peut ne pas "
                                    "être lue."))
    win = None
    if screen and regions.game and screen_ok:
        smp = []
        ev = gbscreen.scan_video(path, regions.game, progress=lambda p, m: progress(0.6 + 0.25 * p, m), samples=smp)
        n_scan = len(smp)
        # essais avant la run, resets, suite de la diffusion : seule la run est vérifiée à l'écran
        from .run_window import find_run_window, window_finding
        win = find_run_window(smp, res.duration, claimed)
        if win and timer_auto and not timer_reads:
            # pas d'arrêt du timer dans la vidéo : repère au début de la run (NOUVELLE PARTIE, discours du Prof. Chen)
            from .run_window import BEFORE
            intro = win.start + BEFORE
            try:
                timer_reads, timer_note = timer_ocr.read_with_anchors(
                    path, timer_auto, [(intro + 30, 30 + BEFORE / 2, int(BEFORE / 2) + 3)])
            except Exception as e:
                timer_note = str(e)
            if timer_reads:
                findings += timer_ocr.analyze_readings(timer_reads, claimed=claimed)
                out["timer"] = {"auto": True, "rect": list(timer_auto)}
        if win:
            smp = [x for x in smp if win.contains(x.t)]
            ev = [e for e in ev if win.contains(e.t)]
            findings.append(window_finding(win, res.duration))
            out["run_window"] = {"start": win.start, "end": win.end, "new_games": win.new_games}
        rep = analyze_events(ev, versions, res.duration, smp, path, regions.game, nicknames)
        findings += rep.findings
        out["timeline"] = [[t, txt] for t, txt in rep.timeline]
        out["screen_quality"] = rep.quality
        q = rep.quality or {}
        if q.get("score", 100) < 40 or q.get("readings", 0) < max(20, 0.01 * n_scan):
            # presque rien de lu, ou des valeurs qui changent sans arrêt : le cadre n'est pas sur le jeu (ou le
            # texte n'est pas celui d'une version prise en charge) ; rien de ce qui vient de l'écran ne compte
            why = (f"lecture de l'écran presque nulle ou incohérente (qualité {q.get('score', 0)}/100, "
                   f"{q.get('readings', 0)} lectures utiles) : cadrage probablement faux")
            out["screen_status"] = dict(out.get("screen_status") or {}, ok=False, reason=why)
            for f in rep.findings:
                if f.severity > 0:
                    f.severity = 0
            findings.append(Finding("écran", "screen_unreliable", 0, "Lecture de l'écran pas fiable",
                                    f"Analyse partielle : {why}. Les points tirés de l'écran sont seulement indiqués. "
                                    "Corrige la zone de jeu dans zones.json, ou lance --diagnostic sur cette run."))
        if rep.rng is not None and rep.rng.crits:
            from .rng_track import crit_chart_png, crit_stats
            out["charts"]["crits"] = base64.b64encode(crit_chart_png(rep.rng.crits)).decode()
            out["crits"] = [[c.t, c.side, c.p, c.crit, c.label] for c in rep.rng.crits]
            out["rng"]["crit_player"] = crit_stats(rep.rng.crits, "player")
            out["rng"]["crit_enemy"] = crit_stats(rep.rng.crits, "enemy")
        out["dv"] = {nick: {"species": sp, "per_stat": {k: [int(x) for x in v] for k, v in r.per_stat.items()},
                            "n": int(len(r.candidates)), "possible": bool(r.possible)}
                     for nick, (sp, r, _o) in rep.dv.items()}
        if rep.rng is not None:
            out["rng"]["luck_z"] = rep.rng.z_total
            out["rng"]["windows"] = rep.rng.windows
    if reuse and regions.game:
        progress(0.86, "Recherche de passages copiés…")
        fa = fingerprint(path, regions.game, lambda p, m: progress(0.86 + 0.13 * p, m))
        segs = find_reuse(fa, fa, same=True)
        progress(0.99, "Vérification des passages identiques…")
        segs = classify_reuse(segs, path, regions.game, path, regions.game, same=True)
        if win:
            segs = [tuple(f[:5]) + ("outside",) if not (win.contains(f[0]) and win.contains(f[2])) else f
                    for f in segs]
        from .compare import early_route
        from .run_window import BEFORE
        segs = early_route(segs, (win.start + BEFORE) if win else 0.0)
        findings += reuse_findings(segs, "", True)
    from .run_window import RunWindow, outside_run, video_edges
    # fin de la run = arrêt du timer sur le temps final (Panthéon, générique, fin de stream ensuite)
    t_stop = next((f.time_s for f in findings if f.kind == "ocr_summary" and f.time_s is not None), None)
    if t_stop is not None:
        if win:
            win.end = min(win.end, t_stop + 3)
            out["run_window"]["end"] = win.end
        else:
            win = RunWindow(0.0, t_stop + 3)
    if win:
        outside_run(findings, win)
    video_edges(findings, res.duration)
    if timer_note and not timer_reads and "timer" not in out:
        out["timer"] = {"auto": False, "note": timer_note, "rect": list(timer_auto) if timer_auto else None}
    out["findings"] = [f.to_dict() for f in findings]
    out["score"], out["label"] = suspicion_score(findings)
    try:
        out["evidence"] = evidence_images(path, regions.game, findings)
    except Exception:
        out["evidence"] = []
    try:
        out["framing_preview"] = framing_preview(path, regions.game)
    except Exception:
        out["framing_preview"] = ""
    out["analysis_seconds"] = round(time.time() - t0, 1)
    progress(1.0, f"Analyse terminée en {fmt_time(out['analysis_seconds'])}")
    return out


def _overlap(a, b):
    if not a or not b:
        return False
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)


def _jpeg_b64(img, width: int) -> str:
    import cv2
    h, w = img.shape[:2]
    if w > width:
        img = cv2.resize(img, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
    elif w < width // 2:                       # petit écran : agrandi sans flou
        k = max(1, width // (2 * w))
        img = cv2.resize(img, (w * k, h * k), interpolation=cv2.INTER_NEAREST)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    return base64.b64encode(buf.tobytes()).decode() if ok else ""


def evidence_images(path: str, game_rect, findings: list, limit: int = 10) -> list:
    """Captures avant / après pour les moments à voir, à mettre à côté de chaque point (site, rapport).
    Écran du jeu seul pour ce qui vient de l'écran ; image entière pour une coupure ou une webcam."""
    import cv2
    pts = [f for f in findings if f.severity >= 1 and f.time_s is not None]
    pts.sort(key=lambda f: (-f.severity, f.time_s))
    pts = pts[:limit]
    if not pts:
        return []
    cap = cv2.VideoCapture(path)
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    out = []
    for f in pts:
        on_screen = f.source in ("écran", "rng") and game_rect
        after = 1.6 if f.kind.startswith("auto_damage") else (
            (f.end_s - f.time_s + 0.2) if f.end_s and 0 < f.end_s - f.time_s < 3 else 0.3)
        imgs = []
        for dt in (-0.3, after):
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, f.time_s + dt) * 1000)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            if on_screen:
                x, y, w, h = [float(v) for v in game_rect]
                x0, y0 = max(0, int(x)), max(0, int(y))
                x1, y1 = min(W, int(x + w)), min(H, int(y + h))
                if x1 - x0 < 16 or y1 - y0 < 16:
                    continue
                imgs.append(_jpeg_b64(fr[y0:y1, x0:x1], 360))
            else:
                imgs.append(_jpeg_b64(fr, 480))
        if imgs:
            out.append({"t": round(f.time_s, 2), "kind": f.kind, "title": f.title, "after_s": round(after, 2),
                        "images": [i for i in imgs if i]})
    cap.release()
    return out


def framing_preview(path: str, game_rect, tiles: int = 4) -> str:
    """Image de contrôle du cadrage : quelques images de la vidéo, zone de jeu en vert, graduations en pixels de
    la vidéo (pour donner une zone à la main si besoin). JPEG en base64."""
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    tw = 480
    k = tw / max(1, W)
    ims = []
    for frac in np.linspace(0.08, 0.9, tiles):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * frac))
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        im = cv2.resize(fr, (tw, int(H * k)), interpolation=cv2.INTER_AREA)
        step = 100 if W <= 1400 else 200
        for x in range(0, W, step):
            cv2.line(im, (int(x * k), 0), (int(x * k), 5), (255, 255, 255), 1)
            cv2.putText(im, str(x), (int(x * k) + 2, 14), cv2.FONT_HERSHEY_PLAIN, 0.8, (255, 255, 255), 1)
        for y in range(step, H, step):
            cv2.line(im, (0, int(y * k)), (5, int(y * k)), (255, 255, 255), 1)
            cv2.putText(im, str(y), (7, int(y * k) + 4), cv2.FONT_HERSHEY_PLAIN, 0.8, (255, 255, 255), 1)
        if game_rect:
            x, y, w, h = [float(v) * k for v in game_rect]
            cv2.rectangle(im, (int(x), int(y)), (int(x + w), int(y + h)), (40, 220, 40), 2)
        ims.append(im)
    cap.release()
    if not ims:
        return ""
    while len(ims) % 2:
        ims.append(np.zeros_like(ims[0]))
    grid = np.vstack([np.hstack(ims[i:i + 2]) for i in range(0, len(ims), 2)])
    ok, buf = cv2.imencode(".jpg", grid, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
    return base64.b64encode(buf.tobytes()).decode() if ok else ""
