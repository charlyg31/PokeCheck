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
                 progress=None, nicknames: Optional[dict] = None) -> dict:
    """Retourne un dictionnaire JSON-sérialisable avec tout le résultat."""
    progress = progress or (lambda p, m: None)
    t0 = time.time()
    from .download import ensure_readable
    path = ensure_readable(path, progress)
    regions = regions or Regions()
    framing_conf = None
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
           "frames": res.frame_count, "regions": regions.to_dict(), "framing_confidence": framing_conf,
           "timeline": [], "charts": {}, "crits": [], "rng": {}}
    if regions.timer and timer_cp:
        try:
            model = timer_ocr.calibrate(path, regions.timer, timer_cp[0], timer_cp[1])
            reads = timer_ocr.read_timer(path, regions.timer, model, progress=lambda p, m: progress(0.5 + 0.1 * p, m))
            findings += timer_ocr.analyze_readings(reads, claimed=claimed)
        except Exception as e:
            out["timer_error"] = str(e)
    screen_ok = True
    if screen and regions.game:
        # plusieurs cadrages possibles : on garde celui où l'on lit vraiment du texte
        cands = [tuple(regions.game)]
        if auto is None:
            auto = auto_detect_regions(path)
        if auto.game:
            alt = gbscreen.refine_rect(path, auto.game)
            if alt and tuple(alt) != tuple(regions.game):
                cands.append(tuple(alt))
        scored = [(gbscreen.readability(path, c), c) for c in cands]
        (chars, frac, scale), best = max(scored, key=lambda x: (x[0][1], x[0][0]))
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
    if screen and regions.game and screen_ok:
        smp = []
        ev = gbscreen.scan_video(path, regions.game, progress=lambda p, m: progress(0.6 + 0.25 * p, m), samples=smp)
        rep = analyze_events(ev, versions, res.duration, smp, path, regions.game, nicknames)
        findings += rep.findings
        out["timeline"] = [[t, txt] for t, txt in rep.timeline]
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
        findings += reuse_findings(segs, "", True)
    out["findings"] = [f.to_dict() for f in findings]
    out["score"], out["label"] = suspicion_score(findings)
    out["analysis_seconds"] = round(time.time() - t0, 1)
    progress(1.0, f"Analyse terminée en {fmt_time(out['analysis_seconds'])}")
    return out


def _overlap(a, b):
    if not a or not b:
        return False
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)
