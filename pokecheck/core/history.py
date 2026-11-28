"""Analyse de l'historique d'un runner sur speedrun.com."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .models import Finding, fmt_time
from .src_api import SrcClient, player_name

GEN1_RE = re.compile(r"pok[eé]mon\s+(red|blue|yellow|green|rouge|bleu|jaune|vert|rgb|r/b|red/blue)", re.I)


# Jeux officiels Gen 1 sur speedrun.com (les ROM hacks comme « Pokémon Red ++ » ont d'autres données de jeu)
OFFICIAL = re.compile(r"^pok[eé]mon (red/blue|red|blue|yellow|green|red/green|rouge/bleu|jaune|vert)"
                      r"( category extensions| \(jp\)| japanese)?$", re.I)


def is_gen1(game_name: str, include_hacks: bool = False) -> bool:
    name = (game_name or "").strip()
    if include_hacks:
        return bool(GEN1_RE.search(name))
    return bool(OFFICIAL.match(name))


def _d(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


@dataclass
class RunInfo:
    id: str
    date: Optional[date]
    time_s: float
    status: str
    video: str
    weblink: str
    comment: str = ""


@dataclass
class Group:
    game_id: str
    game: str
    cat_id: str
    category: str
    sub: str
    values: dict
    runs: list = field(default_factory=list)
    pbs: list = field(default_factory=list)       # RunInfo des PB successifs
    rank: Optional[int] = None
    wr_time: Optional[float] = None
    second_time: Optional[float] = None
    board: list = field(default_factory=list)     # [(rang, nom, temps)]
    findings: list = field(default_factory=list)

    @property
    def label(self) -> str:
        s = f"{self.game} — {self.category}"
        return s + (f" ({self.sub})" if self.sub else "")


@dataclass
class HistoryResult:
    user: str
    user_id: str
    signup: Optional[date]
    groups: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    total_runs: int = 0


def analyze_runner(name: str, gen1_only: bool = True, client: Optional[SrcClient] = None,
                   progress=None) -> HistoryResult:
    progress = progress or (lambda p, m: None)
    c = client or SrcClient()
    progress(0.02, "Recherche du runner…")
    u = c.find_user(name)
    uname = player_name(u)
    res = HistoryResult(uname, u["id"], _d(u.get("signup")))
    progress(0.05, "Récupération des runs…")
    runs = c.user_runs(u["id"], lambda k: progress(0.05, f"{k} runs récupérées…"))
    res.total_runs = len(runs)

    subvars_cache = {}
    groups = {}
    for r in runs:
        if r.get("level"):
            continue  # runs de niveaux isolés : ignorées
        g = (r.get("game") or {}).get("data") or {}
        cat = (r.get("category") or {}).get("data") or {}
        gname = (g.get("names") or {}).get("international", "?")
        if gen1_only and not is_gen1(gname):
            continue
        cid = cat.get("id") or r.get("category")
        if cid not in subvars_cache:
            try:
                vs = c.category_variables(cid)
            except Exception:
                vs = []
            subvars_cache[cid] = {v["id"]: v for v in vs if v.get("is-subcategory")}
        sv = subvars_cache[cid]
        values = {k: v for k, v in (r.get("values") or {}).items() if k in sv}
        sub = " / ".join(
            ((sv[k].get("values") or {}).get("values", {}).get(v, {}) or {}).get("label", v)
            for k, v in sorted(values.items()))
        key = (g.get("id"), cid, tuple(sorted(values.items())))
        if key not in groups:
            groups[key] = Group(g.get("id"), gname, cid, cat.get("name", "?"), sub, values)
        vids = [l.get("uri", "") for l in ((r.get("videos") or {}).get("links") or [])]
        groups[key].runs.append(RunInfo(
            r["id"], _d(r.get("date")) or _d(r.get("submitted")),
            float((r.get("times") or {}).get("primary_t") or 0),
            (r.get("status") or {}).get("status", "?"),
            vids[0] if vids else "", r.get("weblink", ""), (r.get("comment") or "")[:300]))

    gl = list(groups.values())
    for k, grp in enumerate(gl):
        progress(0.1 + 0.85 * k / max(1, len(gl)), f"Classement : {grp.label}")
        grp.runs.sort(key=lambda x: (x.date or date.min, x.time_s))
        best = None
        for run in grp.runs:
            if run.status == "rejected" or run.time_s <= 0:
                continue
            if best is None or run.time_s < best.time_s:
                grp.pbs.append(run)
                best = run
        try:
            lb = c.leaderboard(grp.game_id, grp.cat_id, grp.values)
            players = {p.get("id"): player_name(p) for p in ((lb.get("players") or {}).get("data") or [])}
            for entry in lb.get("runs") or []:
                run = entry.get("run") or {}
                t = float((run.get("times") or {}).get("primary_t") or 0)
                names = []
                for p in run.get("players") or []:
                    names.append(players.get(p.get("id")) or p.get("name") or "?")
                grp.board.append((entry.get("place"), ", ".join(names), t))
                if any(p.get("id") == res.user_id for p in run.get("players") or []):
                    grp.rank = entry.get("place")
            if grp.board:
                grp.wr_time = grp.board[0][2]
                if len(grp.board) > 1:
                    grp.second_time = grp.board[1][2]
        except Exception as e:
            grp.findings.append(Finding("historique", "lb_error", 0, "Classement indisponible", str(e)))
        _analyze_group(grp, res)
        res.groups.append(grp)

    _analyze_global(res)
    progress(1.0, "Terminé")
    return res


def _analyze_group(g: Group, res: HistoryResult):
    F = g.findings
    lab = g.label
    size = len(g.board)                       # joueurs classés (20 = « 20 ou plus »)
    big = size >= 10                          # dans un petit classement, être dans le top 3 ne veut rien dire
    rejected = [r for r in g.runs if r.status == "rejected"]
    if rejected:
        F.append(Finding("historique", "rejected", 1, f"Runs refusées — {lab}",
                         f"{len(rejected)} run(s) refusée(s) par les modérateurs."))
    novid = [r for r in g.runs if r.status != "rejected" and not r.video]
    if novid:
        F.append(Finding("historique", "no_video", 1, f"Runs sans vidéo — {lab}",
                         f"{len(novid)} run(s) sans lien vidéo."))

    # gros sauts de PB
    for a, b in zip(g.pbs, g.pbs[1:]):
        if a.time_s <= 0:
            continue
        gain = (a.time_s - b.time_s) / a.time_s
        days = (b.date - a.date).days if a.date and b.date else None
        near_top = g.wr_time and b.time_s <= g.wr_time * 1.03
        thr = 0.02 if near_top else 0.05
        if gain >= thr and g.wr_time and b.time_s <= g.wr_time * 1.10 and big:
            sev = 2 if (near_top and gain >= 0.03 and size >= 20) else 1
            F.append(Finding("historique", "pb_jump", sev, f"Gros saut de PB — {lab}",
                             f"{fmt_time(a.time_s)} → {fmt_time(b.time_s)} (−{gain * 100:.1f} %)"
                             + (f" en {days} jours" if days is not None else "") +
                             ". Près du record, les progrès se font normalement par petits pas."))

    # montée rapide au sommet
    first = next((r.date for r in g.runs if r.date), None)
    if g.rank and g.rank <= 3 and first and g.pbs and g.pbs[-1].date and big:
        days = (g.pbs[-1].date - first).days
        if days < 180:
            F.append(Finding("historique", "fast_rise", 2 if (days < 90 and size >= 20) else 1,
                             f"Top {g.rank} très rapide — {lab}",
                             f"Top {g.rank} atteint {days} jours après sa première run soumise dans cette "
                             "catégorie."))

    # écart avec le n°2
    if g.rank == 1 and g.second_time and g.wr_time and big:
        gap = (g.second_time - g.wr_time) / g.second_time
        if gap > 0.01:
            F.append(Finding("historique", "wr_gap", 2 if gap > 0.03 else 1, f"Record très en avance — {lab}",
                             f"Son record est {gap * 100:.1f} % plus rapide que le n°2 "
                             f"({fmt_time(g.wr_time)} contre {fmt_time(g.second_time)})."))


def _analyze_global(res: HistoryResult):
    tops = [g for g in res.groups if g.rank and g.rank <= 3 and len(g.board) >= 10]
    if len(tops) >= 3:
        dates = [d for g in tops for d in [next((r.date for r in g.runs if r.date), None)] if d]
        span = (max(dates) - min(dates)).days if len(dates) >= 2 else 0
        sev = 2 if (len(tops) >= 5 and span < 400) else 1
        res.findings.append(Finding(
            "historique", "many_tops", sev, "Records dans beaucoup de catégories",
            f"Top 3 dans {len(tops)} catégories" + (f", toutes commencées sur {span} jours" if span else "") +
            ". C'était le schéma de Jadiwi (10 records sur 4 jeux en un an) — mais aussi celui de très bons "
            "runners, à croiser avec le reste."))
    for g in res.groups:
        res.findings.extend(g.findings)
    res.findings.sort(key=lambda f: -f.severity)
