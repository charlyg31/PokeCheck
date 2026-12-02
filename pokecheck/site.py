"""Site statique façon classement speedrun.com, aux couleurs de la Game Boy.

  python -m pokecheck --site [DOSSIER]      (défaut : pokecheck_resultats) -> DOSSIER/site/index.html

Accueil : un onglet par catégorie, classement trié par temps (top 100), clic sur une run -> sa page.
Page d'une run : écran-titre façon Game Boy, frise de la run, chance, critiques, DV, records du runner,
points à vérifier avec lien vers le moment de la vidéo. Graphiques en SVG (palette de l'écran LCD).
Présentation neutre : pas de note de suspicion, seulement des moments à regarder.

Deux langues : le site français à la racine, le même en anglais dans en/ (bouton de langue sur l'accueil).
Les textes de l'analyse sont traduits par i18n.en().
"""
from __future__ import annotations

import glob
import html
import json
import math
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime

from . import stale_alert
from .core.download import is_blocked
from . import __version__
from .core.models import fmt_time
from .exports import dl_dir, csv_name, zip_name, human_size, write_exports, DIR as DL_DIR_FR
from .i18n import lang, set_lang, t, tx

L0, L1, L2, L3 = "#9bbc0f", "#8bac0f", "#306230", "#0f380f"     # les 4 verts de l'écran
MAG, AMB = "#9b2257", "#b8720f"                                  # bouton A/B, remarque
E = html.escape
LANG_KEY = "pokecheck-lang"


def _level(sev):
    return {3: (t("À regarder de près", "Look closely"), "l3"), 2: (t("À vérifier", "To check"), "l2"),
            1: (t("Remarque", "Note"), "l1"), 0: ("Info", "l0")}[sev]

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&family=Pixelify+Sans:wght@400;600&display=swap');
:root{--shell:#d6d4cc;--shell2:#c5c2b8;--ink:#26282c;--mut:#5f6168;--l0:#9bbc0f;--l1:#8bac0f;--l2:#306230;--l3:#0f380f;
--mag:#9b2257;--amb:#b8720f;--bezel:#5d5f6b;--line:#b3b0a6}
*{box-sizing:border-box}
html{background:var(--shell)}
body{margin:0;color:var(--ink);font:16px/1.55 'Atkinson Hyperlegible',system-ui,sans-serif}
a{color:var(--l2);text-underline-offset:3px}a:hover{color:var(--l3)}
:focus-visible{outline:3px solid var(--mag);outline-offset:2px}
.px{font-family:'Pixelify Sans',monospace;letter-spacing:.02em}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
.top{padding:28px 0 18px}
.top .brand{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.langs{margin-left:auto;display:inline-flex;gap:2px;background:var(--shell2);border-radius:999px;padding:3px;
 box-shadow:inset 0 -3px 0 rgba(0,0,0,.12)}
.langs a{font:600 14px 'Atkinson Hyperlegible',sans-serif;color:var(--ink);text-decoration:none;padding:6px 14px;border-radius:999px}
.langs a[aria-current]{background:var(--bezel);color:#fff}
.langs a:not([aria-current]):hover{background:#e6e4dd}
.langs a:focus-visible{outline:3px solid var(--mag);outline-offset:2px}
.pagebar{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:22px 0 8px}.pagebar .back{margin:0}
.top h1{font:600 40px/1 'Pixelify Sans',monospace;margin:0;color:var(--l3)}
.top p{margin:6px 0 0;color:var(--mut);max-width:62ch}
.stripe{height:6px;background:linear-gradient(var(--mag) 0 2px,transparent 2px 4px,#3b4a8c 4px 6px);margin:0 0 22px;border-radius:3px;opacity:.85}
.games{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px}
.games button{font:600 15px 'Atkinson Hyperlegible',sans-serif;color:var(--ink);background:var(--shell2);border:0;
 padding:9px 18px;border-radius:999px;box-shadow:inset 0 -3px 0 rgba(0,0,0,.16);cursor:pointer}
.games button:active{box-shadow:inset 0 2px 0 rgba(0,0,0,.2)}
.games button[aria-selected=true]{background:var(--bezel);color:#fff}
.games button:focus-visible,.pick select:focus-visible,.search:focus-visible{outline:3px solid var(--mag);outline-offset:2px}
.games small{font-weight:400;opacity:.75;margin-left:6px}
[hidden]{display:none!important}
.pick{display:flex;gap:6px 12px;flex-wrap:wrap;align-items:center;margin:0 0 14px}
.pick label{font-weight:700;font-size:14px;color:var(--mut)}
.pick select{flex:1 1 260px;min-width:0;width:100%;max-width:560px;text-overflow:ellipsis;font:600 16px 'Atkinson Hyperlegible',sans-serif;color:var(--ink);
 background:#e6e4dd;border:2px solid var(--line);border-radius:10px;padding:10px 12px}
.boardtitle{font:600 22px/1.2 'Pixelify Sans',monospace;color:var(--l3);margin:6px 0 4px}
@media (max-width:760px){.boardtitle{font-size:18px}}
.search{width:100%;max-width:420px;padding:10px 14px;border:2px solid var(--line);border-radius:10px;background:#e6e4dd;
 font:inherit;margin:0 0 14px}
.note{font-size:14px;color:var(--mut);max-width:80ch;margin:0 0 18px}
table.lb{width:100%;border-collapse:separate;border-spacing:0 6px}
table.lb th{font-weight:700;font-size:13px;color:var(--mut);text-align:left;padding:0 12px}
table.lb td{background:#e3e1da;padding:10px 12px;vertical-align:middle}
table.lb tr td:first-child{border-radius:10px 0 0 10px}table.lb tr td:last-child{border-radius:0 10px 10px 0}
table.lb tbody tr{cursor:pointer}table.lb tbody tr:hover td{background:#ecebe5}
.rank{width:58px;text-align:center}.rank .px{font-size:20px;color:var(--mut)}
.runner a{font-weight:700;color:var(--ink);text-decoration:none}.runner a:hover{text-decoration:underline}
.time{font:600 22px 'Pixelify Sans',monospace;color:var(--l3);white-space:nowrap}
.date{color:var(--mut);font-size:14px;white-space:nowrap}
.chip{display:inline-block;font-size:13px;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap}
.chip.a{background:var(--mag);color:#fff}.chip.ok{background:var(--l2);color:var(--l0)}.chip.wait{background:var(--shell2);color:var(--mut)}
.bar svg{display:block}
@media (max-width:760px){table.lb thead{display:none}table.lb tr{display:grid;grid-template-columns:48px 1fr auto;margin-bottom:8px}
 table.lb td{border-radius:0!important}.date,.bar{display:none}.status{grid-column:2/4}}

/* page d'une run */
.console{display:grid;grid-template-columns:1fr auto;gap:28px;align-items:center;margin:8px 0 34px}
.bezel{background:var(--bezel);border-radius:14px 14px 48px 14px;padding:18px 26px 24px}
.bezel .hdr{display:flex;align-items:center;gap:10px;color:#c9cbd6;font-size:12px;margin:0 0 10px}
.bezel .led{width:9px;height:9px;border-radius:50%;background:#e02b2b;box-shadow:0 0 8px #ff5050}
.bezel .hdr i{flex:1;height:5px;background:linear-gradient(var(--mag) 0 2px,transparent 2px 3px,#3b4a8c 3px 5px)}
.lcd{background:var(--l0);border-radius:4px;padding:20px 24px;color:var(--l3);box-shadow:inset 0 0 0 3px var(--l1)}
.lcd .who{font:600 26px 'Pixelify Sans',monospace}
.lcd .big{font:600 clamp(48px,9vw,92px)/1 'Pixelify Sans',monospace;margin:8px 0 10px}
.lcd .meta{display:flex;gap:22px;flex-wrap:wrap;font-size:15px;color:var(--l2)}
.lcd .meta b{color:var(--l3)}
.ab{display:flex;gap:18px;transform:rotate(-24deg);margin-right:8px}
.ab div{width:96px;height:96px;border-radius:50%;background:var(--mag);color:#fff;display:flex;flex-direction:column;
 align-items:center;justify-content:center;box-shadow:inset 0 -5px 0 rgba(0,0,0,.25)}
.ab div:nth-child(2){background:#7f7c74;margin-top:34px}
.ab b{font:600 32px/1 'Pixelify Sans',monospace}.ab span{font-size:12px;transform:rotate(24deg);margin-top:4px}
@media (max-width:760px){.console{grid-template-columns:1fr}.ab{transform:none;justify-content:center}
 .ab div:nth-child(2){margin-top:0}.ab span{transform:none}}
section.blk{margin:0 0 34px}
section.blk h2{font:600 24px 'Pixelify Sans',monospace;color:var(--l3);margin:0 0 4px}
section.blk>p.sub{margin:0 0 12px;color:var(--mut);max-width:72ch}
.panel{background:var(--l0);border-radius:10px;padding:14px;box-shadow:inset 0 0 0 3px var(--l1);overflow-x:auto}
.panel svg{display:block;width:100%;height:auto}.panel.wide svg{min-width:640px}.panel.dv{max-width:560px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media (max-width:860px){.two{grid-template-columns:1fr}}
.pts{list-style:none;margin:0;padding:0}
.pts li{display:grid;grid-template-columns:92px 1fr;gap:14px;padding:12px 0;border-top:2px dashed var(--line)}
.pts li:first-child{border-top:0}
.pts .t{font:600 18px 'Pixelify Sans',monospace}.pts .t a{color:var(--mag)}
.pts h3{margin:0;font-size:16px}.pts p{margin:4px 0 0;color:var(--mut);max-width:80ch}
.tag{display:inline-block;font-size:12px;font-weight:700;padding:1px 8px;border-radius:6px;margin-right:6px;vertical-align:1px}
.tag.l3{background:var(--mag);color:#fff}.tag.l2{background:#e7c9d6;color:var(--mag)}.tag.l1{background:#efdcb8;color:#7a4a05}.tag.l0{background:var(--shell2);color:var(--mut)}
.checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.checks div{background:#e3e1da;border-radius:10px;padding:12px 14px}
.checks b{display:block;font:600 30px/1.1 'Pixelify Sans',monospace;color:var(--l3)}
.checks span{font-size:14px;color:var(--mut)}
details{margin-top:8px}details summary{cursor:pointer;color:var(--l2);font-weight:700}
.log{max-height:420px;overflow:auto;font-size:14px;margin-top:8px}.log div{padding:3px 0;border-bottom:1px solid var(--line)}
.log .px{display:inline-block;width:86px;color:var(--l2)}
.warn{border-left:6px solid var(--amb);background:#e9e2cf;padding:10px 14px;border-radius:0 10px 10px 0;font-size:14px;max-width:90ch;margin:0 0 26px}
.back{display:inline-block;margin:22px 0 8px;font-weight:700}
.ev{display:flex;gap:10px;flex-wrap:wrap;margin:10px 0 2px}
img.cadrage{display:block;width:100%;max-width:960px;height:auto;border:2px solid var(--l2);border-radius:6px;margin-top:8px}
.ev figure{margin:0;flex:1 1 110px;max-width:240px}.ev img{display:block;width:100%;height:auto;image-rendering:pixelated;
 border:2px solid var(--l2);border-radius:6px}
.ev figcaption{font-size:12px;color:var(--mut);margin-top:3px}
.dl{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:0 0 18px}
.dl a,.dl button{font:600 14px 'Atkinson Hyperlegible',sans-serif;color:var(--l3);background:transparent;cursor:pointer;
 border:2px solid var(--l2);border-radius:10px;padding:7px 14px;text-decoration:none;display:inline-flex;gap:8px;align-items:center}
.dl a:hover,.dl button:hover{background:var(--l2);color:var(--l0)}
.dl a:focus-visible,.dl button:focus-visible{outline:3px solid var(--mag);outline-offset:2px}
.dl svg{flex:none}.dl small{font-weight:400;opacity:.8}
@media print{.back,.dl,footer,.games,.pick,.search,.langs{display:none!important}body{background:#fff}
 details>div{display:block!important}}
footer{color:var(--mut);font-size:13px;padding:30px 0 40px}
@media (prefers-reduced-motion:no-preference){.lcd .big{animation:boot .9s steps(6) both}}
@keyframes boot{from{filter:blur(3px);transform:scale(.98)}to{filter:none;transform:none}}
"""

DISCLAIMER = ("Analyse automatique : elle peut se tromper (lecture d'écran, vidéo compressée). Un point à vérifier "
              "n'est pas une accusation, c'est un moment de la vidéo à regarder. Toutes ces runs ont été validées "
              "par les modérateurs de speedrun.com, qui restent seuls juges.")
DISCLAIMER_EN = ("Automatic analysis: it can be wrong (screen reading, compressed video). A point to check is not an "
                 "accusation, it's a moment of the video worth watching. All these runs were verified by the "
                 "speedrun.com moderators, who remain the only judges.")


def disclaimer():
    return t(DISCLAIMER, DISCLAIMER_EN)


# --------------------------------------------------------------------------
# petits outils
# --------------------------------------------------------------------------
def _method_file():
    return t("methode.html", "method.html")


def _other(path):
    """Même page dans l'autre langue, depuis la page `path` (chemin depuis la racine de sa langue)."""
    depth = path.count("/")
    if lang() == "fr":
        return "../" * depth + "en/" + path.replace("methode.html", "method.html")
    return "../" * (depth + 1) + path.replace("method.html", "methode.html")


def _langs(path):
    """Bouton de langue : la langue en cours est marquée, l'autre mène à la même page."""
    other = E(_other(path))
    fr_a = (f'<a lang="fr" hreflang="fr" href="{other}">Français</a>' if lang() == "en"
            else '<a lang="fr" aria-current="true">Français</a>')
    en_a = (f'<a lang="en" hreflang="en" href="{other}">English</a>' if lang() == "fr"
            else '<a lang="en" aria-current="true">English</a>')
    return f'<nav class="langs" aria-label="Langue / Language">{fr_a}{en_a}</nav>'


LANG_JS = ("<script>document.querySelectorAll('.langs a[href]').forEach(function(a){a.onclick=function(e){"
           f"try{{localStorage.setItem('{LANG_KEY}',a.lang)}}catch(x){{}}e.preventDefault();"
           "location.href=a.getAttribute('href')+location.hash}})</script>")


def _redirect_js():
    """Accueil : suit le choix déjà fait, sinon la langue du navigateur (français ou anglais)."""
    if lang() == "fr":
        cond = (f"l==='en'||(!l&&!/^fr/i.test((navigator.languages&&navigator.languages[0])||navigator.language||'fr'))")
        dest = "en/index.html"
    else:
        cond, dest = "l==='fr'", "../index.html"
    return (f"<script>try{{var l=localStorage.getItem('{LANG_KEY}');if({cond})location.replace('{dest}'+location.hash)}}"
            "catch(e){}</script>")


def _page(title, body, depth=0, path="index.html", head=""):
    """depth : profondeur de la page dans le site de sa langue ; path : son chemin depuis cette racine."""
    up = "../" * depth
    root = "../" * (depth + (1 if lang() == "en" else 0))
    when = datetime.now()
    gen = t(f"Généré le {when:%d/%m/%Y à %H:%M} avec PokeCheck {__version__}.",
            f"Generated on {when:%Y-%m-%d at %H:%M} with PokeCheck {__version__}.")
    return f"""<!DOCTYPE html><html lang="{lang()}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{E(title)} | PokeCheck</title>
<link rel="alternate" hreflang="{'en' if lang() == 'fr' else 'fr'}" href="{E(_other(path))}">{head}
<link rel="stylesheet" href="{root}style.css"></head><body><div class="wrap">{body}
<footer>{gen} <a href="{up}{_method_file()}">{t("Comment l'analyse fonctionne", "How the analysis works")}</a>
</footer></div>{LANG_JS}</body></html>"""


DL_ICON = ('<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" shape-rendering="crispEdges">'
           '<path fill="currentColor" d="M6 0h2v7h2l-3 4-3-4h2zM0 12h14v2H0z"/></svg>')


def _video_url(video, t):
    t = int(max(0, t or 0))
    sep = "&" if "?" in (video or "") else "?"
    if "twitch.tv" in (video or ""):
        h, rem = divmod(t, 3600)
        m, s = divmod(rem, 60)
        return f"{video}{sep}t={h}h{m}m{s}s"
    return f"{video}{sep}t={t}s"


def _tlink(video, t):
    if t is None:
        return "—"
    return f'<a href="{E(_video_url(video, t))}" target="_blank" rel="noopener">{fmt_time(t)[:-3]}</a>'


def _medal(rank):
    if rank not in (1, 2, 3):
        return f'<span class="px">{rank}</span>'
    col = {1: ("#e8b923", "#9a7410"), 2: ("#c9ccd3", "#7d818b"), 3: ("#d08a4e", "#8a5326")}[rank]
    ordinal = t(f"{rank}e" if rank > 1 else "1er", f"{rank}{ {1: 'st', 2: 'nd', 3: 'rd'}[rank]}")
    return (f'<svg width="34" height="34" viewBox="0 0 16 16" role="img" aria-label="{ordinal}" shape-rendering="crispEdges">'
            f'<rect x="4" y="1" width="8" height="1" fill="{col[1]}"/><rect x="2" y="2" width="12" height="12" rx="0" fill="{col[1]}"/>'
            f'<rect x="3" y="3" width="10" height="10" fill="{col[0]}"/><rect x="4" y="14" width="8" height="1" fill="{col[1]}"/>'
            f'<text x="8" y="11.2" text-anchor="middle" font-family="Pixelify Sans,monospace" font-size="8" '
            f'font-weight="600" fill="{col[1]}">{rank}</text></svg>')


def _points(res):
    return [f for f in (res.get("analysis") or {}).get("findings", []) if f.get("severity", 0) >= 1]


def _event_kind(txt):
    for pre, k in (("Rencontre", "enc"), ("K.O.", "ko"), ("Attaque", "atk"), ("IGT", "igt"), ("RNG", "rng"),
                   ("Stats au level up", "lvl"), ("Résumé", "lvl")):
        if txt.startswith(pre):
            return k
    if "monte au niveau" in txt:
        return "lvl"
    return "autre"


def _ticks(duration, width, x0):
    step = 600 if duration > 2400 else (300 if duration > 900 else 60)
    out = []
    t = 0
    while t <= duration:
        out.append((x0 + t / max(duration, 1) * width, t))
        t += step
    return out


# --------------------------------------------------------------------------
# graphiques SVG
# --------------------------------------------------------------------------
def svg_barcode(duration, timeline, points, w=230, h=26):
    if not duration:
        return ""
    parts = [f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{t("Frise de la run", "Run strip")}" '
             f'shape-rendering="crispEdges"><rect width="{w}" height="{h}" rx="4" fill="{L0}"/>']
    for tt, txt in timeline:
        if _event_kind(txt) in ("enc", "ko", "lvl"):
            x = 3 + tt / duration * (w - 6)
            parts.append(f'<rect x="{x:.1f}" y="{h * .55:.1f}" width="1.4" height="{h * .3:.1f}" fill="{L2}"/>')
    for p in points:
        if p.get("time_s") is None:
            continue
        x = 3 + p["time_s"] / duration * (w - 6)
        col = MAG if p["severity"] >= 2 else AMB
        parts.append(f'<rect x="{x - 1:.1f}" y="3" width="3" height="{h - 6}" fill="{col}"/>')
    parts.append("</svg>")
    return "".join(parts)


def svg_timeline(duration, timeline, points, video):
    W, x0, lane_h = 1000, 110, 26
    lanes = [("enc", t("Rencontres", "Encounters")), ("ko", t("K.O.", "KOs")), ("lvl", t("Niveaux", "Levels")),
             ("atk", t("Attaques", "Attacks")), ("igt", t("IGT affiché", "IGT shown")), ("pts", t("À vérifier", "To check"))]
    H = 24 + lane_h * len(lanes) + 26
    width = W - x0 - 14
    X = lambda t: x0 + t / max(duration, 1) * width
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{t("Chronologie de la run", "Run timeline")}" font-family="Atkinson Hyperlegible,sans-serif">']
    for i, (k, name) in enumerate(lanes):
        y = 20 + i * lane_h
        o.append(f'<rect x="{x0}" y="{y}" width="{width}" height="{lane_h - 6}" rx="3" fill="{L1}" opacity=".55"/>')
        o.append(f'<text x="{x0 - 10}" y="{y + 15}" text-anchor="end" font-size="13" fill="{L3}">{name}</text>')
    for x, tt in _ticks(duration, width, x0):
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="16" y2="{H - 22}" stroke="{L2}" stroke-width=".6" opacity=".45"/>')
        o.append(f'<text x="{x:.1f}" y="{H - 6}" text-anchor="middle" font-size="12" fill="{L2}" '
                 f'font-family="Pixelify Sans,monospace">{int(tt // 60)} min</text>')
    idx = {k: i for i, (k, _) in enumerate(lanes)}
    for tt, txt in timeline:
        k = _event_kind(txt)
        if k not in idx:
            continue
        y = 20 + idx[k] * lane_h + 4
        s = 7 if k != "atk" else 5
        o.append(f'<rect x="{X(tt) - s / 2:.1f}" y="{y + (12 - s) / 2:.1f}" width="{s}" height="{s}" fill="{L3}" '
                 f'shape-rendering="crispEdges"><title>{fmt_time(tt)} — {E(tx(txt))}</title></rect>')
    for p in points:
        if p.get("time_s") is None:
            continue
        x = X(p["time_s"])
        col = MAG if p["severity"] >= 2 else AMB
        y = 20 + idx["pts"] * lane_h + 10
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="18" y2="{y}" stroke="{col}" stroke-width="1.5" opacity=".7"/>')
        o.append(f'<a href="{E(_video_url(video, p["time_s"]))}" target="_blank" rel="noopener">'
                 f'<path d="M{x:.1f} {y - 8} l8 8 l-8 8 l-8 -8z" fill="{col}"><title>{fmt_time(p["time_s"])} — '
                 f'{E(tx(p["title"]))}</title></path></a>')
    o.append("</svg>")
    return "".join(o)


def svg_luck(windows):
    if not windows:
        return ""
    W, H, x0, pad = 1000, 230, 50, 14
    zs = [w[2] for w in windows]
    m = max(2.5, max(abs(z) for z in zs) * 1.15)
    mid = H / 2
    bw = (W - x0 - pad) / len(windows)
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{t("Chance par tranche de 5 minutes", "Luck per 5-minute slice")}" font-family="Pixelify Sans,monospace">']
    for z in (-2, 0, 2):
        y = mid - z / m * (mid - 22)
        o.append(f'<line x1="{x0}" x2="{W - pad}" y1="{y:.1f}" y2="{y:.1f}" stroke="{L2}" '
                 f'stroke-width="{1.4 if z == 0 else .7}" stroke-dasharray="{"" if z == 0 else "4 4"}"/>')
        o.append(f'<text x="{x0 - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="12" fill="{L2}">{z:+d}</text>')
    o.append(f'<text x="{x0 + 6}" y="16" font-size="13" fill="{L3}">{t("plus chanceux", "luckier")}</text>'
             f'<text x="{x0 + 6}" y="{H - 6}" font-size="13" fill="{L3}">{t("moins chanceux", "unluckier")}</text>')
    for i, (a, b, z, n) in enumerate(windows):
        h = abs(z) / m * (mid - 22)
        x = x0 + i * bw + bw * .15
        y = mid - h if z >= 0 else mid
        col = L3 if z >= 0 else AMB
        o.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw * .7:.1f}" height="{max(h, 1):.1f}" fill="{col}" '
                 f'shape-rendering="crispEdges"><title>{int(a // 60)}-{int(b // 60)} min{t(" :", ":")} {z:+.2f} ({n} {t("tirages", "draws")})</title></rect>')
    o.append("</svg>")
    return "".join(o)


def svg_crits(crits, side, title):
    cs = [c for c in crits if c[1] == side]
    W, H, x0, y0, pad = 600, 310, 46, 30, 16
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{E(title)}" font-family="Atkinson Hyperlegible,sans-serif">',
         f'<text x="{x0}" y="18" font-size="15" font-weight="700" fill="{L3}">{E(title)}</text>']
    if not cs:
        o.append(f'<text x="{W / 2}" y="{H / 2}" text-anchor="middle" fill="{L2}">{t("Aucun coup lu", "No hit read")}</text></svg>')
        return "".join(o)
    tmax = max(c[0] for c in cs) or 1
    exp = var = 0.0
    obs = 0
    pts = []
    for tt, _s, p, crit, _l in cs:
        exp += p
        var += p * (1 - p)
        obs += 1 if crit else 0
        pts.append((tt, exp, math.sqrt(var), obs))
    ymax = max(max(p[3] for p in pts), max(p[1] + 2 * p[2] for p in pts)) * 1.08 or 1
    X = lambda t: x0 + t / tmax * (W - x0 - pad)
    Y = lambda v: H - y0 - v / ymax * (H - y0 - 50)
    up = " ".join(f"{X(tt):.1f},{Y(e + 2 * s):.1f}" for tt, e, s, _o in pts)
    dn = " ".join(f"{X(tt):.1f},{Y(max(0, e - 2 * s)):.1f}" for tt, e, s, _o in reversed(pts))
    o.append(f'<polygon points="{up} {dn}" fill="{L1}" opacity=".8"/>')
    o.append(f'<polyline points="{" ".join(f"{X(tt):.1f},{Y(e):.1f}" for tt, e, _s, _o in pts)}" fill="none" '
             f'stroke="{L2}" stroke-width="2" stroke-dasharray="6 5"/>')
    step = []
    prev = (X(0), Y(0))
    for tt, _e, _s, ob in pts:
        step += [f"{X(tt):.1f},{prev[1]:.1f}", f"{X(tt):.1f},{Y(ob):.1f}"]
        prev = (X(tt), Y(ob))
    col = L3 if side == "player" else MAG
    o.append(f'<polyline points="{X(0):.1f},{Y(0):.1f} {" ".join(step)}" fill="none" stroke="{col}" stroke-width="3"/>')
    for k in range(0, int(ymax) + 1, max(1, int(ymax // 5) or 1)):
        o.append(f'<text x="{x0 - 8}" y="{Y(k) + 4:.1f}" text-anchor="end" font-size="12" fill="{L2}" '
                 f'font-family="Pixelify Sans,monospace">{k}</text>')
    for x, tt in _ticks(tmax, W - x0 - pad, x0):
        o.append(f'<text x="{x:.1f}" y="{H - 8}" text-anchor="middle" font-size="12" fill="{L2}" '
                 f'font-family="Pixelify Sans,monospace">{int(tt // 60)} min</text>')
    e, s, ob = pts[-1][1], pts[-1][2], pts[-1][3]
    o.append(f'<text x="{x0}" y="36" font-size="13" fill="{L2}">{t("obtenu", "got")} {ob}, {t("attendu", "expected")} {e:.1f} ± {2 * s:.1f}</text>')
    o.append("</svg>")
    return "".join(o)


def svg_dv(per_stat):
    names = [("hp", t("PV", "HP")), ("atk", t("Attaque", "Attack")), ("def", t("Défense", "Defense")),
             ("spd", t("Vitesse", "Speed")), ("spc", t("Spécial", "Special"))]
    cell, x0 = 26, 92
    W, H = x0 + 16 * cell + 10, 26 + len(names) * (cell + 6)
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{t("DV possibles", "Possible DVs")}" shape-rendering="crispEdges" '
         f'font-family="Atkinson Hyperlegible,sans-serif">']
    for v in range(16):
        o.append(f'<text x="{x0 + v * cell + cell / 2}" y="14" text-anchor="middle" font-size="11" fill="{L2}" '
                 f'font-family="Pixelify Sans,monospace">{v}</text>')
    for i, (k, name) in enumerate(names):
        y = 22 + i * (cell + 6)
        o.append(f'<text x="{x0 - 10}" y="{y + cell * .68}" text-anchor="end" font-size="13" fill="{L3}">{name}</text>')
        ok = set(per_stat.get(k, []))
        for v in range(16):
            o.append(f'<rect x="{x0 + v * cell + 2}" y="{y + 2}" width="{cell - 4}" height="{cell - 4}" '
                     f'fill="{L3 if v in ok else L1}" opacity="{1 if v in ok else .5}"/>')
    o.append("</svg>")
    return "".join(o)


def _d(s):
    try:
        return date.fromisoformat(s[:10])
    except Exception:
        return None


def _date(d):
    return f"{d:%d/%m/%Y}" if lang() == "fr" else f"{d:%Y-%m-%d}"


def svg_pbs(group, highlight_time=None):
    runs = [(_d(d), t) for d, t, st in group.get("runs", []) if _d(d) and t and st != "rejected"]
    pbs = [(_d(d), t) for d, t in group.get("pbs", []) if _d(d) and t]
    if not pbs:
        return ""
    W, H, x0, pad = 1000, 260, 70, 16
    d0 = min(d for d, _ in runs + pbs)
    d1 = max(max(d for d, _ in runs + pbs), date.today())
    span = max((d1 - d0).days, 1)
    ts = [v for _, v in runs + pbs] + ([group["wr"]] if group.get("wr") else [])
    lo, hi = min(ts), max(ts)
    rngt = max(hi - lo, 30)
    lo -= rngt * .08
    hi += rngt * .08
    X = lambda d: x0 + (d - d0).days / span * (W - x0 - pad)
    Y = lambda t: 18 + (t - lo) / (hi - lo) * (H - 50)
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{t("Records personnels", "Personal bests")}" font-family="Pixelify Sans,monospace">']
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        o.append(f'<line x1="{x0}" x2="{W - pad}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{L2}" stroke-width=".5" opacity=".5"/>'
                 f'<text x="{x0 - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" font-size="12" fill="{L2}">{fmt_time(v)[:-3]}</text>')
    if group.get("wr"):
        o.append(f'<line x1="{x0}" x2="{W - pad}" y1="{Y(group["wr"]):.1f}" y2="{Y(group["wr"]):.1f}" stroke="{MAG}" '
                 f'stroke-dasharray="5 4"/><text x="{W - pad}" y="{Y(group["wr"]) - 6:.1f}" text-anchor="end" '
                 f'font-size="12" fill="{MAG}">{t("record du monde", "world record")}</text>')
    for d, v in runs:
        o.append(f'<rect x="{X(d) - 3:.1f}" y="{Y(v) - 3:.1f}" width="6" height="6" fill="{L2}" opacity=".6"><title>'
                 f'{_date(d)}{t(" :", ":")} {fmt_time(v)}</title></rect>')
    path = []
    for i, (d, v) in enumerate(pbs):
        if i:
            path.append(f"{X(d):.1f},{Y(pbs[i - 1][1]):.1f}")
        path.append(f"{X(d):.1f},{Y(v):.1f}")
    path.append(f"{X(d1):.1f},{Y(pbs[-1][1]):.1f}")
    o.append(f'<polyline points="{" ".join(path)}" fill="none" stroke="{L3}" stroke-width="3"/>')
    for d, v in pbs:
        big = highlight_time and abs(v - highlight_time) < 0.5
        o.append(f'<rect x="{X(d) - (6 if big else 4):.1f}" y="{Y(v) - (6 if big else 4):.1f}" width="{12 if big else 8}" '
                 f'height="{12 if big else 8}" fill="{MAG if big else L3}"><title>{t("Record le", "Record on")} {_date(d)}{t(" :", ":")} {fmt_time(v)}</title></rect>')
    o.append(f'<text x="{x0}" y="{H - 8}" font-size="12" fill="{L2}">{d0:%m/%Y}</text>'
             f'<text x="{W - pad}" y="{H - 8}" text-anchor="end" font-size="12" fill="{L2}">{d1:%m/%Y}</text></svg>')
    return "".join(o)


# --------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------
def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def build_site(folder: str = "pokecheck_resultats", top: int = 100):
    """Site français à la racine de DOSSIER/site, le même en anglais dans DOSSIER/site/en."""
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
    img_dir = os.path.join(out, "runs", "img")
    try:
        for lg in ("fr", "en"):
            set_lang(lg)
            base = out if lg == "fr" else os.path.join(out, "en")
            os.makedirs(os.path.join(base, "runs"), exist_ok=True)
            for rid, res in results.items():
                with open(os.path.join(base, "runs", f"{rid}.html"), "w", encoding="utf-8") as f:
                    f.write(_run_page(res, img_dir, write_images=(lg == "fr")))
            exp = write_exports(base, runs, results, disclaimer())
            with open(os.path.join(base, "index.html"), "w", encoding="utf-8") as f:
                f.write(_index_page(runs, results, exp, top))
            with open(os.path.join(base, _method_file()), "w", encoding="utf-8") as f:
                f.write(_page(t("Comment l'analyse fonctionne", "How the analysis works"),
                              f'<div class="pagebar"><a class="back" href="index.html">'
                              f'{t("Retour aux classements", "Back to the leaderboards")}</a>'
                              f'{_langs(_method_file())}</div>' + t(METHOD, METHOD_EN), path=_method_file()))
    finally:
        set_lang("fr")
    print(f"Site généré : {os.path.abspath(os.path.join(out, 'index.html'))} (anglais : en/index.html)")
    return out


GAMES = {"Rouge / Bleu": "Red / Blue", "Jaune": "Yellow", "Extensions Rouge / Bleu": "Red / Blue Extensions",
         "Extensions Jaune": "Yellow Extensions"}


def _index_page(runs, results, exp, top):
    dl = dl_dir()
    downloads = (f'<div class="dl"><a href="{dl}/{zip_name()}" download>{DL_ICON}'
                 f'{t("Tous les comptes rendus", "All reports")} '
                 f'<small>.zip, {exp["n"]} run{"s" if exp["n"] > 1 else ""}, {human_size(exp["zip"])}</small></a>'
                 f'<a href="{dl}/{csv_name()}" download>{DL_ICON}{t("Tableau récapitulatif", "Summary table")} '
                 f'<small>.csv, Excel</small></a></div>') if results else ""

    boards = defaultdict(list)
    for r in runs:
        boards[r["board"]].append(r)

    def game_of(r):
        gname = r.get("game", "")
        low = gname.lower()
        base = "Jaune" if ("yellow" in low or "jaune" in low) else ("Rouge / Bleu" if ("red" in low or "blue" in low)
                                                                    else gname)
        return ("Extensions " + base) if "extension" in low else base

    def label_of(r):
        return r.get("category", "?") + (f" ({r['subcategory']})" if r.get("subcategory") else "")

    def game_label(gname):
        return t(gname, GAMES.get(gname, gname))

    games = defaultdict(list)
    for b, rs in boards.items():
        games[game_of(rs[0])].append(b)
    game_order = sorted(games, key=lambda g: (list(GAMES) + [g]).index(g))

    def analyzed(b):
        return sum(1 for r in boards[b] if r["id"] in results)

    def board_key(b):
        cat = label_of(boards[b][0]).lower()
        main = 0 if "glitchless" in cat and "any%" in cat else (1 if cat.startswith("any%") else 2)
        return (0 if analyzed(b) else 1, main, -len(boards[b]), cat)

    tabs, picks, secs = [], [], []
    first_board = None
    for gi, gname in enumerate(game_order):
        gid = "g-" + _slug(gname)
        bl = sorted(games[gname], key=board_key)
        tabs.append(f'<button role="tab" aria-selected="{str(gi == 0).lower()}" data-g="{gid}">{E(game_label(gname))}'
                    f'<small>{len(bl)}</small></button>')
        opts = []
        for b in bl:
            sid = "b-" + _slug(b)
            first_board = first_board or sid
            n = analyzed(b)
            opts.append(f'<option value="{sid}">{E(label_of(boards[b][0]))} '
                        + t(f'({n} analysée{"s" if n > 1 else ""} sur {len(boards[b])})',
                            f'({n} of {len(boards[b])} analyzed)') + '</option>')
        picks.append(f'<div class="pick" data-g="{gid}" {"hidden" if gi else ""}>'
                     f'<label for="sel-{gid}">{t("Catégorie", "Category")}</label><select id="sel-{gid}">'
                     f'{"".join(opts)}</select></div>')
        for b in bl:
            sid = "b-" + _slug(b)
            rows = []
            for r in sorted(boards[b], key=lambda x: (x["time"], x.get("rank", 9999)))[:top or None]:
                res = results.get(r["id"])
                a = (res or {}).get("analysis") or {}
                if res is None:
                    status, bar = f'<span class="chip wait">{t("En attente", "Waiting")}</span>', ""
                elif is_blocked(res):
                    status, bar = (f'<span class="chip wait" title="{t("YouTube a refusé le téléchargement depuis le serveur", "YouTube refused the download from the server")}">'
                                   f'{t("Bloqué par YouTube", "Blocked by YouTube")}</span>'), ""
                elif res.get("status") != "ok":
                    err = (res.get("error") or "").lower()
                    gone = any(k in err for k in ("does not exist", "unavailable", "private", "removed", "404"))
                    status = (f'<span class="chip wait">{t("Vidéo supprimée", "Video removed")}</span>' if gone else
                              f'<span class="chip wait">{t("Vidéo illisible", "Unreadable video")}</span>')
                    bar = ""
                else:
                    pts = _points(res)
                    n2 = sum(1 for p in pts if p["severity"] >= 2)
                    partial = (a.get("screen_status") or {}).get("ok") is False
                    if stale_alert(res):
                        status = (f'<span class="chip wait" title="{t("Analysée avec une ancienne version : fausses alertes corrigées depuis", "Analyzed with an older version: false alerts fixed since")}">'
                                  f'{t("Analyse à refaire", "Analysis to redo")}</span>')
                    elif n2:
                        pl = "s" if n2 > 1 else ""
                        status = f'<span class="chip a">{n2} moment{pl} {t("à voir", "to watch")}</span>'
                    elif partial:
                        status = (f'<span class="chip wait" title="{t("L&#39;écran du jeu n&#39;a pas pu être lu", "The game screen could not be read")}">'
                                  f'{t("Analyse partielle", "Partial analysis")}</span>')
                    else:
                        status = f'<span class="chip ok">{t("Rien à signaler", "Nothing to report")}</span>'
                    bar = svg_barcode(a.get("duration"), a.get("timeline") or [], pts)
                href = f'runs/{r["id"]}.html' if res else (r.get("weblink") or "#")
                rows.append(f'<tr data-href="{E(href)}" data-q="{E(" ".join(r["players"]).lower())}">'
                            f'<td class="rank">{_medal(r.get("rank", 0))}</td>'
                            f'<td class="runner"><a href="{E(href)}">{E(", ".join(r["players"]))}</a></td>'
                            f'<td class="time">{fmt_time(r["time"])[:-3]}</td><td class="date">{E(r.get("date") or "")}</td>'
                            f'<td class="bar">{bar}</td><td class="status">{status}</td></tr>')
            secs.append(f'<section id="{sid}" data-g="{gid}" {"" if sid == first_board else "hidden"}>'
                        f'<h2 class="boardtitle">{E(game_label(gname))}{t(" :", ":")} {E(label_of(boards[b][0]))}</h2>'
                        f'<table class="lb"><thead><tr>'
                        f'<th>{t("Rang", "Rank")}</th><th>Runner</th><th>{t("Temps", "Time")}</th><th>Date</th>'
                        f'<th>{t("La run en un coup d&#39;œil", "The run at a glance")}</th>'
                        f'<th>{t("Analyse", "Analysis")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>')
    n_ok = sum(1 for d in results.values() if d.get("status") == "ok")
    intro = t(f"Les speedruns Pokémon Rouge, Bleu et Jaune de speedrun.com, analysées image par image : vidéo, écran du "
              f"jeu, combats et RNG. {n_ok} run{'s' if n_ok > 1 else ''} analysée{'s' if n_ok > 1 else ''}.",
              f"Pokémon Red, Blue and Yellow speedruns from speedrun.com, analyzed frame by frame: video, game "
              f"screen, battles and RNG. {n_ok} run{'s' if n_ok > 1 else ''} analyzed.")
    legend = t("Dans la frise, chaque trait vert est une rencontre, un K.O. ou un level up ; chaque trait magenta, un "
               "moment à regarder.",
               "In the strip, each green line is an encounter, a KO or a level up; each magenta line, a moment to "
               "watch.")
    search = t("Chercher un runner", "Search for a runner")
    body = f"""<div class="top"><div class="brand"><h1>PokeCheck</h1>{_langs("index.html")}</div>
<p>{intro}</p></div><div class="stripe"></div>
<nav class="games" role="tablist" aria-label="{t("Jeu", "Game")}">{"".join(tabs)}</nav>{"".join(picks)}
{downloads}<input class="search" type="search" placeholder="{search}" aria-label="{search}" oninput="q(this.value)">
{"".join(secs)}<p class="note">{disclaimer()} {legend}</p>
<script>
function showBoard(id){{var sec=document.getElementById(id);if(!sec)return;var g=sec.dataset.g;
document.querySelectorAll('.games button').forEach(function(x){{x.setAttribute('aria-selected',x.dataset.g===g)}});
document.querySelectorAll('.pick').forEach(function(p){{p.hidden=p.dataset.g!==g;if(!p.hidden)p.querySelector('select').value=id}});
document.querySelectorAll('section[data-g]').forEach(function(s){{s.hidden=s.id!==id}});
try{{history.replaceState(null,'','#'+id)}}catch(e){{}}}}
document.querySelectorAll('.games button').forEach(function(b){{b.onclick=function(){{
var sel=document.querySelector('.pick[data-g="'+b.dataset.g+'"] select');showBoard(sel.options[0].value)}}}});
document.querySelectorAll('.pick select').forEach(function(sel){{sel.onchange=function(){{showBoard(sel.value)}}}});
if(location.hash.length>1)showBoard(location.hash.slice(1));
document.querySelectorAll('tr[data-href]').forEach(function(tr){{tr.onclick=function(e){{if(e.target.tagName!=='A')location=tr.dataset.href}}}});
function q(v){{v=v.toLowerCase();document.querySelectorAll('tr[data-q]').forEach(function(tr){{tr.style.display=tr.dataset.q.indexOf(v)>=0?'':'none'}})}}
</script>"""
    return _page(t("Classements", "Leaderboards"), body, head=_redirect_js())


def _evidence_html(res, p, img_dir, img_href="img/", write_images=True):
    """Captures avant / après d'un moment, écrites en fichiers à côté de la page."""
    if not img_dir or p.get("time_s") is None:
        return ""
    ev = next((e for e in (res.get("analysis") or {}).get("evidence") or []
               if e.get("kind") == p.get("kind") and abs(e.get("t", -1e9) - p["time_s"]) < 0.06), None)
    if not ev:
        return ""
    import base64
    figs = []
    for j, b64 in enumerate(ev.get("images") or []):
        name = f'{res["run"]["id"]}_{int(round(ev["t"] * 100))}_{j}.jpg'
        if write_images:
            os.makedirs(img_dir, exist_ok=True)
            try:
                with open(os.path.join(img_dir, name), "wb") as fh:
                    fh.write(base64.b64decode(b64))
            except Exception:
                continue
        cap = t("juste avant", "just before") if j == 0 else t("juste après", "just after")
        figs.append(f'<figure><a href="{img_href}{name}" target="_blank" rel="noopener"><img src="{img_href}{name}" '
                    f'alt="{t("Écran", "Screen")} {cap} ({fmt_time(p["time_s"])[:-3]})" loading="lazy"></a>'
                    f'<figcaption>{cap}</figcaption></figure>')
    return f'<div class="ev">{"".join(figs)}</div>' if figs else ""


def _run_page(res, img_dir=None, write_images=True):
    r = res["run"]
    a = res.get("analysis") or {}
    video = r.get("video") or ""
    who = ", ".join(r["players"])
    rid = E(r["id"])
    path = f"runs/{r['id']}.html"
    img_href = "img/" if lang() == "fr" else "../../runs/img/"
    json_href = f"../{DL_DIR_FR}/{rid}.json" if lang() == "fr" else f"../../{DL_DIR_FR}/{rid}.json"
    pts = sorted(_points(res), key=lambda x: (x.get("time_s") is None, x.get("time_s") or 0))
    n2 = 0 if stale_alert(res) else sum(1 for p in pts if p["severity"] >= 2)
    timeline = a.get("timeline") or []
    findings = a.get("findings", [])
    n_checks = len([f for f in findings if f.get("severity", 0) == 0]) + sum(
        1 for _, x in timeline if _event_kind(x) in ("enc", "atk", "igt", "lvl"))
    hero = f"""<div class="pagebar"><a class="back" href="../index.html">{t("Retour aux classements", "Back to the leaderboards")}</a>
{_langs(path)}</div>
<div class="console"><div class="bezel"><div class="hdr"><span class="led"></span><i></i><span>{t("Analyse PokeCheck", "PokeCheck analysis")}</span></div>
<div class="lcd"><div class="who">{E(who)}</div><div class="big">{fmt_time(r["time"])[:-3]}</div>
<div class="meta"><span>{t("Rang", "Rank")} <b>{r.get("rank", "?")}</b></span><span>{E(r["board"])}</span>
<span>{E(r.get("date") or "")}</span></div></div></div>
<div class="ab" aria-hidden="true"><div><b>{n2}</b><span>{t("à voir", "to watch")}</span></div><div><b>{n_checks}</b><span>{t("vérifiés", "checked")}</span></div></div></div>
<p class="note"><a href="{E(video)}" target="_blank" rel="noopener">{t("Voir la vidéo", "Watch the video")}</a> {t("ou", "or")}
<a href="{E(r.get("weblink") or "#")}" target="_blank" rel="noopener">{t("la run sur speedrun.com", "the run on speedrun.com")}</a>.</p>
<div class="dl"><a href="../{dl_dir()}/{rid}.txt" download>{DL_ICON}{t("Compte rendu", "Report")} <small>.txt</small></a>
<a href="{json_href}" download>{DL_ICON}{t("Données complètes", "Full data")} <small>.json</small></a>
<button type="button" onclick="document.querySelectorAll('details').forEach(function(d){{d.open=true}});window.print()">
{DL_ICON}{t("Enregistrer en PDF", "Save as PDF")}</button></div>
<div class="warn">{disclaimer()}</div>"""
    title = f"{who} {fmt_time(r['time'])[:-3]}"
    if res.get("status") != "ok":
        return _page(title, hero + f'<section class="blk"><h2>{t("Vidéo illisible", "Unreadable video")}</h2>'
                     f'<p class="sub">{E(tx(res.get("error", "")))}</p></section>', 1, path)
    body = [hero]
    if stale_alert(res):
        v = E(res.get("pokecheck_version", ""))
        body.append('<div class="warn">' + t(
            f"<b>Analyse à refaire.</b> Cette run a été analysée avec PokeCheck {v}. Des fausses alertes ont été "
            "corrigées depuis : les moments à voir ci-dessous seront revus à la prochaine analyse. N'en tire pas de "
            "conclusion d'ici là.",
            f"<b>Analysis to redo.</b> This run was analyzed with PokeCheck {v}. False alerts have been fixed since: "
            "the moments to watch below will be reviewed at the next analysis. Don't draw conclusions from them "
            "until then.") + '</div>')
    dur = a.get("duration") or 0
    ss = a.get("screen_status") or {}
    if ss.get("ok") is False:
        body.append(t(f'<div class="warn"><b>Analyse partielle.</b> L\'écran du jeu n\'a pas pu être lu : '
                      f'{E(ss.get("reason", ""))}. Seules la vidéo (coupures, overlay, passages copiés) et l\'historique '
                      f'du runner ont été analysés.</div>',
                      f'<div class="warn"><b>Partial analysis.</b> The game screen could not be read: '
                      f'{E(tx(ss.get("reason", "")))}. Only the video (cuts, overlay, copied passages) and the runner\'s '
                      f'history were analyzed.</div>'))
    prev = a.get("framing_preview")
    if prev and img_dir:
        import base64
        name = f'{r["id"]}_cadrage.jpg'
        try:
            if write_images:
                os.makedirs(img_dir, exist_ok=True)
                with open(os.path.join(img_dir, name), "wb") as fh:
                    fh.write(base64.b64decode(prev))
            g = a.get("regions", {}).get("game")
            zone = ", ".join(str(int(round(v))) for v in g) if g else t("aucune", "none")
            fix = t(f'<p class="sub">Si le cadre vert n\'entoure pas l\'écran du jeu, ajoute dans <code>zones.json</code> '
                    f'(dossier des résultats) la ligne <code>"{rid}": [x, y, largeur, hauteur]</code> en pixels de la '
                    f'vidéo, d\'après les graduations (à peu près suffit, la zone est recalée toute seule), puis relance '
                    f'le batch : cette run sera refaite.</p>',
                    f'<p class="sub">If the green frame doesn\'t surround the game screen, add the line '
                    f'<code>"{rid}": [x, y, width, height]</code> to <code>zones.json</code> (results folder), in video '
                    f'pixels from the scale marks (roughly is enough, the area is refined automatically), then run the '
                    f'batch again: this run will be redone.</p>')
            body.append(f'<section class="blk"><details{" open" if ss.get("ok") is False else ""}><summary>'
                        f'{t("Cadrage utilisé", "Framing used")} ({t("zone", "area")} {zone})</summary>{fix}'
                        f'<a href="{img_href}{name}" target="_blank" rel="noopener">'
                        f'<img class="cadrage" src="{img_href}{name}" alt="{t("Images de la vidéo avec la zone de jeu en vert", "Video frames with the game area in green")}" '
                        f'loading="lazy"></a></details></section>')
        except Exception:
            pass
    body.append(f'<section class="blk"><h2>{t("La run, minute par minute", "The run, minute by minute")}</h2>'
                f'<p class="sub">{t("Tout ce que PokeCheck a lu à l&#39;écran. Survole un carré pour le détail ; clique un losange pour ouvrir la vidéo à ce moment.", "Everything PokeCheck read on screen. Hover a square for details; click a diamond to open the video at that moment.")}</p>'
                f'<div class="panel wide">{svg_timeline(dur, timeline, pts, video)}</div></section>')
    h_watch = t("Moments à regarder", "Moments to watch")
    if pts:
        items = "".join(
            f'<li><div class="t">{_tlink(video, p.get("time_s"))}</div>'
            f'<div><h3><span class="tag {_level(p["severity"])[1]}">{_level(p["severity"])[0]}</span>{E(tx(p["title"]))}</h3>'
            f'<p>{E(tx(p["detail"]))}</p>{_evidence_html(res, p, img_dir, img_href, write_images)}</div></li>' for p in pts)
        body.append(f'<section class="blk"><h2>{h_watch}</h2><p class="sub">'
                    f'{t("Classés dans l&#39;ordre de la vidéo.", "In video order.")}</p>'
                    f'<ul class="pts">{items}</ul></section>')
    else:
        body.append(f'<section class="blk"><h2>{h_watch}</h2><p class="sub">'
                    f'{t("Aucun : l&#39;analyse automatique n&#39;a rien relevé dans cette run.", "None: the automatic analysis found nothing in this run.")}'
                    f'</p></section>')
    # vérifications
    cnt = lambda k: sum(1 for _, x in timeline if _event_kind(x) == k)
    dmg = next((f for f in findings if f["kind"] == "auto_damage_summary"), None)
    dmg_n = re.match(r"(\d+)", dmg["detail"]).group(1) if dmg else "0"
    rngs = a.get("rng") or {}
    luck = rngs.get("luck_z")
    cards = [(cnt("enc"), t("rencontres comparées aux tables du jeu", "encounters compared with the game's tables")),
             (dmg_n, t("coups dont les dégâts ont été recalculés", "hits whose damage was recomputed")),
             (cnt("lvl"), t("relevés de stats (level up, résumé)", "stat readings (level up, summary)")),
             (cnt("igt"), t("IGT comparés à la durée de la vidéo", "IGTs compared with the video length")),
             (f"{luck:+.1f}" if luck is not None else "—", t("indice de chance (0 = moyenne)", "luck index (0 = average)"))]
    q = a.get("screen_quality") or {}
    if q.get("score") is not None:
        lvl = q.get("level", "")
        cards.insert(0, (f"{q['score']}", t(f"fiabilité de la lecture de l'écran sur 100 ({lvl})",
                                            f"reliability of the screen reading out of 100 "
                                            f"({ {'bonne': 'good', 'moyenne': 'fair', 'faible': 'poor'}.get(lvl, lvl)})")))
    body.append(f'<section class="blk"><h2>{t("Ce qui a été vérifié", "What was checked")}</h2><div class="checks">' +
                "".join(f"<div><b>{v}</b><span>{E(x)}</span></div>" for v, x in cards) + '</div></section>')
    if rngs.get("windows"):
        body.append(f'<section class="blk"><h2>{t("La chance au fil de la run", "Luck through the run")}</h2><p class="sub">'
                    + t("Par tranche de 5 minutes : critiques, précision et jets de dégâts comparés aux probabilités du "
                        "jeu. Une run normale alterne des tranches chanceuses et malchanceuses.",
                        "Per 5-minute slice: crits, accuracy and damage rolls compared with the game's probabilities. "
                        "A normal run alternates lucky and unlucky slices.")
                    + f'</p><div class="panel wide">{svg_luck(rngs["windows"])}</div></section>')
    crits = a.get("crits") or []
    if crits:
        body.append(f'<section class="blk"><h2>{t("Coups critiques", "Critical hits")}</h2><p class="sub">'
                    + t("Trait plein : critiques obtenus. Pointillés : attendus d'après la probabilité de chaque coup. "
                        "Zone claire : marge normale.",
                        "Solid line: crits obtained. Dotted: expected from each hit's probability. Light area: "
                        "normal range.")
                    + f'</p><div class="two"><div class="panel">{svg_crits(crits, "player", t("Pour le runner", "For the runner"))}</div>'
                    f'<div class="panel">{svg_crits(crits, "enemy", t("Subis", "Taken"))}</div></div></section>')
    for nick, dv in (a.get("dv") or {}).items():
        if dv.get("possible"):
            n = dv.get("n", 0)
            body.append(f'<section class="blk"><h2>{t("DV de", "DVs of")} {E(nick)}</h2><p class="sub">'
                        + t(f"Valeurs possibles d'après les stats lues à l'écran ({n} combinaison{'s' if n > 1 else ''}).",
                            f"Possible values from the stats read on screen ({n} combination{'s' if n > 1 else ''}).")
                        + f'</p><div class="panel dv">{svg_dv(dv["per_stat"])}</div></section>')
    for name, groups in (res.get("history_groups") or {}).items():
        g = next((x for x in groups if x["label"] == r["board"]), None)
        if g and g.get("pbs"):
            body.append(f'<section class="blk"><h2>{t("Records de", "Records of")} {E(name)}</h2><p class="sub">'
                        + t("Dans cette catégorie. Le grand carré magenta est la run analysée ici ; les petits carrés, "
                            "ses autres runs.",
                            "In this category. The big magenta square is the run analyzed here; the small squares, "
                            "their other runs.")
                        + f'</p><div class="panel wide">{svg_pbs(g, r["time"])}</div></section>')
    hist_pts = [f for fs in (res.get("history") or {}).values() for f in fs if f.get("severity", 0) >= 1]
    if hist_pts:
        body.append(f'<section class="blk"><h2>{t("Historique sur speedrun.com", "History on speedrun.com")}</h2>'
                    '<ul class="pts">' + "".join(
                        f'<li><div class="t">—</div><div><h3><span class="tag {_level(f["severity"])[1]}">'
                        f'{_level(f["severity"])[0]}</span>{E(tx(f["title"]))}</h3><p>{E(tx(f["detail"]))}</p></div></li>'
                        for f in hist_pts) + '</ul></section>')
    if timeline:
        body.append(f'<section class="blk"><h2>{t("Journal de lecture", "Reading log")}</h2><details><summary>'
                    + t(f"Afficher les {len(timeline)} éléments lus à l'écran",
                        f"Show the {len(timeline)} items read on screen")
                    + '</summary><div class="log">' + "".join(
                        f'<div><a class="px" href="{E(_video_url(video, tt))}" target="_blank" rel="noopener">'
                        f'{fmt_time(tt)[:-3]}</a>{E(tx(txt))}</div>' for tt, txt in timeline) + '</div></details></section>')
    fps = f"{a.get('fps', 0):.0f}"
    when = E(res.get("analyzed_at", ""))[:10]
    ver = E(res.get("pokecheck_version", ""))
    body.append('<p class="note">' + t(f"Vidéo de {fmt_time(dur)[:-3]} à {fps} images/s, analysée le {when} avec "
                                       f"PokeCheck {ver}.",
                                       f"{fmt_time(dur)[:-3]} video at {fps} fps, analyzed on {when} with "
                                       f"PokeCheck {ver}.") + '</p>')
    return _page(title, "".join(body), 1, path)


METHOD = """<section class="blk"><h2>Comment l'analyse fonctionne</h2>
<p class="sub">Pour chaque run, PokeCheck télécharge la vidéo, l'analyse de bout en bout, puis la supprime.</p>
<h3>L'écran du jeu</h3><p>L'écran Game Boy est repéré grâce à la boîte de texte du début de la run, puis lu avec la
police du jeu (désassemblages pret/pokered et pokered-fr) : rencontres, K.O., level up, résumés, IGT, attaques,
critiques et PV.</p>
<h3>Les règles du jeu</h3><p>Chaque rencontre doit exister dans la version jouée, chaque relevé de stats doit
correspondre à des DV possibles, chaque coup doit faire des dégâts que le jeu peut produire, et l'IGT doit avancer au
même rythme que la vidéo.</p>
<h3>Le RNG</h3><p>Les DV d'un Pokémon sauvage doivent être compatibles avec le RNG du jeu, le DSum est suivi d'une
rencontre à l'autre, et la chance (critiques, précision, jets de dégâts) est comparée aux probabilités.</p>
<h3>La vidéo</h3><p>Coupures, décalage de l'overlay, images figées et passages copiés-collés.</p>
<h3>Les limites</h3><p>Les vidéos YouTube et Twitch sont recompressées, la lecture d'écran peut se tromper sur une
palette inhabituelle, et une run record est chanceuse par nature. Seuls les modérateurs de speedrun.com décident de
la validité d'une run.</p></section>"""

METHOD_EN = """<section class="blk"><h2>How the analysis works</h2>
<p class="sub">For each run, PokeCheck downloads the video, analyzes it from start to finish, then deletes it.</p>
<h3>The game screen</h3><p>The Game Boy screen is located from the text box at the start of the run, then read with
the game's own font (pret/pokered and pokered-fr disassemblies): encounters, KOs, level ups, summaries, IGT, attacks,
crits and HP.</p>
<h3>The game's rules</h3><p>Every encounter must exist in the version played, every stat reading must match possible
DVs, every hit must deal damage the game can produce, and the IGT must advance at the same pace as the video.</p>
<h3>The RNG</h3><p>A wild Pokémon's DVs must be compatible with the game's RNG, the DSum is tracked from one encounter
to the next, and luck (crits, accuracy, damage rolls) is compared with the probabilities.</p>
<h3>The video</h3><p>Cuts, overlay shifts, frozen frames and copy-pasted passages.</p>
<h3>The limits</h3><p>YouTube and Twitch videos are re-compressed, screen reading can be wrong on an unusual palette,
and a record run is lucky by nature. Only the speedrun.com moderators decide whether a run is valid.</p></section>"""


def main(argv=None):
    folder = (argv or sys.argv[1:] or ["pokecheck_resultats"])[0]
    build_site(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
