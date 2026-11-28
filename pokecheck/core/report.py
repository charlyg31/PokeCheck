"""Score de suspicion et rapport HTML / JSON."""
from __future__ import annotations

import base64
import html
import json
from datetime import datetime

import cv2

from .models import Finding, fmt_time

WEIGHTS = {0: 0.0, 1: 0.05, 2: 0.18, 3: 0.40}


def suspicion_score(findings: list) -> tuple:
    """Au plus 3 indices comptés par type : 100 répétitions d'un même signal ne valent pas 100 preuves."""
    from collections import defaultdict
    by = defaultdict(list)
    for f in findings:
        by[f.kind].append(f.severity)
    p = 1.0
    for sevs in by.values():
        for sv in sorted(sevs, reverse=True)[:3]:
            p *= 1 - WEIGHTS.get(sv, 0)
    score = round(100 * (1 - p))
    if score < 20:
        label = "Rien de notable"
    elif score < 50:
        label = "À examiner"
    elif score < 80:
        label = "Suspect"
    else:
        label = "Très suspect"
    return score, label


def _thumb(cap, t: float, width: int = 360) -> str:
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, f = cap.read()
    if not ok:
        return ""
    h = int(f.shape[0] * width / f.shape[1])
    f = cv2.resize(f, (width, h), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else ""


CSS = """
body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#1d1d1f;background:#fafafa}
h1{margin-bottom:4px} .sub{color:#666;margin-top:0}
.score{display:flex;gap:20px;align-items:center;background:#fff;border-radius:12px;padding:16px 20px;box-shadow:0 1px 3px #0002}
.big{font-size:48px;font-weight:700}
.warn{background:#fff8e1;border-left:4px solid #f0b400;padding:10px 14px;border-radius:6px;margin:16px 0}
table{border-collapse:collapse;width:100%;background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 1px 3px #0002;margin-bottom:20px}
th,td{padding:8px 10px;border-bottom:1px solid #eee;text-align:left;vertical-align:top;font-size:14px}
th{background:#f0f0f3}
.s3{color:#fff;background:#c62828}.s2{color:#fff;background:#ef6c00}.s1{background:#fdd835}.s0{background:#e0e0e0}
.badge{padding:2px 8px;border-radius:10px;font-size:12px;font-weight:600;white-space:nowrap}
img{border-radius:4px;max-width:100%} .imgs{display:flex;gap:6px}
"""


def build_html(findings: list, meta: dict, video_path: str = None, charts=None) -> str:
    score, label = suspicion_score(findings)
    cap = cv2.VideoCapture(video_path) if video_path else None
    rows = []
    thumbs_left = 40          # captures limitées pour garder un rapport léger
    for f in sorted(findings, key=lambda x: (-x.severity, x.time_s if x.time_s is not None else 0)):
        imgs = ""
        if cap is not None and cap.isOpened() and f.time_s is not None and f.severity >= 2 and thumbs_left > 0 \
                and f.source in ("vidéo", "audio", "timer", "écran"):
            thumbs_left -= 1
            a = _thumb(cap, f.time_s - 0.2)
            b = _thumb(cap, (f.end_s if f.end_s and f.end_s - f.time_s < 3 else f.time_s) + 0.2)
            if a or b:
                imgs = f'<div class="imgs"><img src="{a}"><img src="{b}"></div>'
        when = fmt_time(f.time_s) if f.time_s is not None else ""
        if f.end_s is not None and f.time_s is not None and f.end_s - f.time_s > 0.5:
            when += " → " + fmt_time(f.end_s)
        rows.append(
            f"<tr><td><span class='badge s{f.severity}'>{html.escape(f.severity_label)}</span></td>"
            f"<td>{html.escape(f.source)}</td><td>{when}</td>"
            f"<td><b>{html.escape(f.title)}</b><br>{html.escape(f.detail)}{imgs}</td></tr>")
    if cap is not None:
        cap.release()
    charts_html = "".join("<h2>" + html.escape(tt) + '</h2><img src="data:image/png;base64,' +
                          base64.b64encode(png).decode() + '">' for tt, png in (charts or []))
    meta_rows = "".join(f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>"
                        for k, v in meta.items())
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Rapport PokeCheck</title><style>{CSS}</style></head><body>
<h1>Rapport PokeCheck</h1><p class="sub">Généré le {datetime.now():%d/%m/%Y à %H:%M}</p>
<div class="score"><div class="big">{score}</div><div><b>{label}</b><br>
Indice de suspicion sur 100 — {len(findings)} élément(s) relevé(s)</div></div>
<div class="warn">Ce rapport ne prouve rien à lui seul : il liste les moments et les éléments à vérifier
à la main. Une run peut être parfaitement légitime avec plusieurs indices faibles.</div>
<h2>Informations</h2><table>{meta_rows}</table>
{charts_html}
<h2>Éléments relevés</h2>
<table><tr><th>Gravité</th><th>Source</th><th>Moment</th><th>Détail</th></tr>{''.join(rows) or '<tr><td colspan=4>Aucun</td></tr>'}</table>
</body></html>"""


def build_json(findings: list, meta: dict) -> str:
    score, label = suspicion_score(findings)
    return json.dumps({"score": score, "label": label, "meta": meta,
                       "findings": [f.to_dict() for f in findings]}, ensure_ascii=False, indent=2)
