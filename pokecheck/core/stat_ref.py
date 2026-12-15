"""Stats du Pokémon principal comparées à celles des autres runs de la même version.

Tous les runners de Rouge/Bleu attrapent le même Nidoran (manip du Nidoran) : mêmes DV, donc exactement les mêmes
stats à chaque niveau, run après run. Une run dont les stats lues sont nettement plus faibles à plusieurs niveaux,
sans jamais retomber sur celles des autres, joue avec un autre Pokémon : à vérifier (manip ratée, autre version du
jeu, ou vidéo montée à partir d'une autre partie).

La référence se construit à partir des résultats déjà analysés (journal « Stats au level up »), sans table écrite à
la main : elle suit d'elle-même les routes et les versions."""
from __future__ import annotations

import glob
import json
import os
import re
from collections import Counter, defaultdict

from .models import Finding

_LEVEL = re.compile(r" monte au niveau (\d+)")
_STATS = re.compile(r"^Stats au level up : (.+)$")
_ITEM = re.compile(r"(Attaque|Défense|Spécial|Vitesse) (\d+)")
KEYS = ("Attaque", "Défense", "Spécial", "Vitesse")

MIN_RUNS = 5          # runs qui ont un relevé à ce niveau
MIN_SHARE = 0.5       # part de ces runs qui ont exactement les mêmes stats
MIN_LEVEL = 15


def level_stats(timeline) -> dict:
    """{niveau: (Attaque, Défense, Spécial, Vitesse)} d'après le journal d'une run (dernier relevé par niveau)."""
    out = {}
    lv, t_lv = None, -1e9
    for t, txt in timeline or []:
        m = _LEVEL.search(txt)
        if m:
            lv, t_lv = int(m.group(1)), t
            continue
        m = _STATS.match(txt)
        if m and lv is not None and t - t_lv < 15:
            d = dict((k, int(v)) for k, v in _ITEM.findall(m.group(1)))
            if all(k in d for k in KEYS):
                out[lv] = tuple(d[k] for k in KEYS)
    return out


_CACHE = {}                 # fichier -> (date, version, stats) : chaque résultat n'est lu qu'une fois


def _run_stats(p: str):
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return None, {}, 0.0
    c = _CACHE.get(p)
    if c and c[0] == mt:
        return c[1:]
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return None, {}, 0.0
    v, stats, tm = None, {}, 0.0
    if d.get("status") == "ok":
        v = (d.get("run") or {}).get("version")
        tm = float((d.get("run") or {}).get("time") or 0)
        stats = level_stats((d.get("analysis") or {}).get("timeline"))
    _CACHE[p] = (mt, v, stats, tm)
    return v, stats, tm


def reference(res_dir: str, version: str, exclude: str = "") -> dict:
    """{niveau: (stats, nombre de runs, part)} : stats partagées par la majorité des runs de cette version."""
    by = defaultdict(Counter)
    times = []
    for p in glob.glob(os.path.join(res_dir, "*.json")):
        if os.path.basename(p)[:-5] == exclude:
            continue
        v, stats, tm = _run_stats(p)
        if v != version:
            continue
        if stats and tm:
            times.append(tm)
        for lv, st in stats.items():
            by[lv][st] += 1
    ref = {}
    for lv, c in by.items():
        n = sum(c.values())
        st, k = c.most_common(1)[0]
        if lv >= MIN_LEVEL and n >= MIN_RUNS and k / n >= MIN_SHARE:
            ref[lv] = (st, n, k / n)
    if times:
        ref["median_time"] = sorted(times)[len(times) // 2]
    return ref


def compare(stats: dict, ref: dict):
    """Classe chaque niveau commun : (« même », « plus faible », « autre »), avec le détail."""
    same, weak, other = [], [], []
    for lv in sorted(set(stats) & {k for k in ref if isinstance(k, int)}):
        r, n, share = ref[lv]
        s = stats[lv]
        d = [a - b for a, b in zip(s, r)]
        if all(abs(x) <= 2 for x in d):
            same.append(lv)
        elif sum(d) <= -6 or d[2] <= -4:
            weak.append((lv, s, r, n, share))
        else:
            other.append(lv)
    return same, weak, other


def stat_findings(timeline, res_dir: str, version: str, exclude: str = "", claimed: float = 0.0) -> list:
    ref = reference(res_dir, version, exclude)
    median = ref.pop("median_time", 0.0)
    if not ref:
        return []
    same, weak, other = compare(level_stats(timeline), ref)
    if len(weak) < 3 or same:
        return []
    # Spécial nettement plus bas à 3 niveaux ou plus : autre DV de Spécial, pas seulement moins d'expérience de stats
    strong = sum(1 for lv, s, r, n, share in weak if s[2] - r[2] <= -5) >= 3
    # une run lente sans la manip, c'est courant ; un temps de haut niveau avec un Pokémon plus faible, non
    slow = bool(claimed and median and claimed > median)
    sev = 2 if strong and not slow else 1
    rows = "; ".join(f"niveau {lv} : {'/'.join(map(str, s))} au lieu de {'/'.join(map(str, r))} "
                     f"({share * 100:.0f} % de {n} runs)" for lv, s, r, n, share in weak[:5])
    return [Finding("écran", "stats_vs_runs", sev, "Pokémon principal plus faible que dans toutes les autres runs",
                    f"Stats lues au level up (Attaque/Défense/Spécial/Vitesse) : {rows}. Les runs de cette version "
                    "ont presque toutes exactement les mêmes stats à ces niveaux (même Pokémon attrapé avec la même "
                    "manip, donc mêmes DV) ; celle-ci ne les a à aucun niveau. Manip ratée, autre version du jeu, ou "
                    "vidéo faite à partir d'une autre partie : à vérifier.")]
