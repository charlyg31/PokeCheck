"""Fiabilité de la lecture de l'écran, mesurée sur la vidéo elle-même.

Trois mesures, sans rien supposer de la run :
  - scintillement : une valeur lue (PV, niveau, barre, nom) qui change sur une seule lecture puis revient
    (« 37, 37, 31, 37, 37 ») ; le jeu ne fait jamais ça, c'est une erreur de lecture ;
  - caractères illisibles : part des « ? » dans les textes lus ;
  - accord PV / barre : les PV chiffrés du joueur doivent donner exactement la barre affichée
    (hp * 48 // max pixels, formule du jeu).

La note (0-100) plafonne la gravité de tout ce qui est tiré de l'écran : une lecture peu fiable ne peut pas
produire d'alerte forte.
"""
from __future__ import annotations

from .gbscreen import hp_to_pixels


def _spikes(values):
    """(nombre de valeurs isolées, nombre de triplets lisibles)."""
    n = bad = 0
    for a, b, c in zip(values, values[1:], values[2:]):
        if a is None or b is None or c is None:
            continue
        n += 1
        if a == c and b != a:
            bad += 1
    return bad, n


def reading_quality(samples) -> dict:
    samples = list(samples or [])
    bad = tot = 0
    per = {}
    def val(s, name):
        v = getattr(s, name, None)
        if name == "hud":                      # nom : seulement s'il contient des lettres (pas « ???? »)
            return v.strip() if v and any(c.isalpha() for c in v) else None
        return v
    for name in ("p_hp", "p_max", "p_lv", "e_lv", "e_bar", "p_bar", "hud"):
        vals = [val(s, name) for s in samples]
        b, n = _spikes(vals)
        per[name] = (b, n)
        bad += b
        tot += n
    spike = bad / tot if tot else 0.0

    chars = unk = 0
    for s in samples:
        for line in (s.l1, s.l2):
            t = (line or "").replace(" ", "")
            # seulement les vraies lignes de texte (au moins 4 lettres reconnues) : la carte ou les sprites
            # lus comme « ? » ne disent rien de la qualité de lecture
            if sum(c.isalpha() for c in t) >= 4:
                chars += len(t)
                unk += t.count("?")
    unknown = unk / chars if chars else 0.0

    agree = checked = 0
    for s in samples:
        if s.p_hp is not None and getattr(s, "p_max", None) and getattr(s, "p_bar", None) is not None \
                and s.p_hp <= s.p_max:
            checked += 1
            agree += abs(hp_to_pixels(s.p_hp, s.p_max) - s.p_bar) <= 1
    agreement = agree / checked if checked >= 20 else None

    useful = sum(1 for s in samples if any(val(s, n) is not None for n in ("p_hp", "p_lv", "e_lv", "e_bar", "hud"))
                 or any(sum(c.isalpha() for c in (x or "")) >= 4 for x in (s.l1, s.l2)))
    penalty = 4.0 * spike + 1.5 * unknown + (0.8 * (1 - agreement) if agreement is not None else 0.0)
    score = int(round(100 * max(0.0, 1.0 - penalty)))
    if useful < 30:
        score = min(score, 60)                 # trop peu de lectures pour juger
    level = "bonne" if score >= 85 else ("moyenne" if score >= 65 else "faible")
    return {"score": score, "level": level, "spike_rate": round(spike, 4), "unknown_chars": round(unknown, 4),
            "hp_bar_agreement": None if agreement is None else round(agreement, 3), "readings": useful,
            "per_value": {k: [b, n] for k, (b, n) in per.items()}}


def max_severity(score: int) -> int:
    """Gravité maximale autorisée pour un point tiré de l'écran."""
    return 3 if score >= 85 else (2 if score >= 65 else 1)


def describe(q: dict) -> str:
    parts = [f"{q['score']}/100 ({q['level']})"]
    parts.append(f"valeurs qui scintillent : {q['spike_rate']:.1%}")
    parts.append(f"caractères illisibles : {q['unknown_chars']:.1%}")
    if q.get("hp_bar_agreement") is not None:
        parts.append(f"PV chiffrés d'accord avec la barre : {q['hp_bar_agreement']:.0%}")
    return ", ".join(parts)
