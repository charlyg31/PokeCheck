"""Espèce du Pokémon du joueur reconnue à son sprite de dos, en combat.

Les surnoms ne disent rien (beaucoup de runners appellent tout « A ») ; le sprite, lui, ne ment pas.
Forme exacte (pret/pokered, engine/battle/scale_sprites.asm : ScaleSpriteByTwo ; engine/battle/core.asm :
hlcoord 1, 5) : les 28 premières lignes et colonnes du sprite de dos 32 x 32 sont agrandies deux fois et
affichées en 56 x 56 pixels, de x = 8 à 64 et de y = 40 à 96 de l'écran Game Boy. Les sprites de dos sont les
mêmes dans Rouge, Bleu et Jaune (pret/pokeyellow).
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Optional

import cv2
import numpy as np

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
X0, Y0, SIZE = 8, 40, 56


@lru_cache(maxsize=1)
def _bank():
    atlas = cv2.imread(os.path.join(DATA, "gen1_back.png"), cv2.IMREAD_GRAYSCALE)
    keys = json.load(open(os.path.join(DATA, "gen1_back.json"), encoding="utf-8"))
    vecs, names = [], []
    for k, key in enumerate(keys):
        r, c = divmod(k, 16)
        sp = atlas[r * 32:(r + 1) * 32, c * 32:(c + 1) * 32][:28, :28]
        big = sp.repeat(2, 0).repeat(2, 1).astype(np.float32)          # 56 x 56, comme dans le jeu
        # léger flou : une capture n'est jamais aussi nette que le sprite d'origine
        for img in (big, cv2.GaussianBlur(big, (0, 0), 0.8)):
            v = img.reshape(-1) - img.mean()
            n = np.linalg.norm(v)
            if n > 0:
                vecs.append(v / n)
                names.append(key)
    return np.stack(vecs), names


def back_sprite_species(gb: np.ndarray, min_score: float = 0.72, min_margin: float = 0.04) -> Optional[tuple]:
    """(espèce, score) si le sprite de dos est reconnu sans ambiguïté, sinon None.

    Le score est une corrélation normalisée (insensible à la palette tant que l'ordre des teintes est gardé) ;
    on tolère un décalage d'un pixel. Il faut un net écart avec la meilleure autre espèce."""
    if gb is None or gb.shape[0] < Y0 + SIZE + 1 or gb.shape[1] < X0 + SIZE + 1:
        return None
    vecs, names = _bank()
    best = {}
    for dy in (0, -1, 1):
        for dx in (0, -1, 1):
            reg = gb[Y0 + dy:Y0 + dy + SIZE, X0 + dx:X0 + dx + SIZE].astype(np.float32)
            if reg.shape != (SIZE, SIZE) or reg.std() < 12:
                continue
            v = reg.reshape(-1) - reg.mean()
            v /= np.linalg.norm(v)
            sc = vecs @ v
            for i in np.argsort(-sc)[:6]:
                if sc[i] > best.get(names[i], -1):
                    best[names[i]] = float(sc[i])
    if not best:
        return None
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    top, s1 = ranked[0]
    s2 = ranked[1][1] if len(ranked) > 1 else -1.0
    if s1 >= min_score and s1 - s2 >= min_margin:
        return top, s1
    return None


# ---------------------------------------------------------------- évolutions (tools/extract_evos.py)
@lru_cache(maxsize=1)
def _evos():
    return json.load(open(os.path.join(DATA, "gen1_evos.json"), encoding="utf-8"))


def later_forms(sp: str) -> set:
    """Toutes les espèces vers lesquelles `sp` peut évoluer (directement ou non)."""
    out, todo = set(), list(_evos().get(sp, []))
    while todo:
        x = todo.pop()
        if x not in out:
            out.add(x)
            todo.extend(_evos().get(x, []))
    return out


def previous_form(sp: Optional[str]) -> Optional[str]:
    """Espèce dont `sp` est l'évolution directe (NIDORINO -> NIDORAN_M), ou None."""
    return next((a for a, bs in _evos().items() if sp in bs), None) if sp else None


def family(sp: Optional[str]) -> Optional[str]:
    """Forme de base de la famille d'évolution (NIDORINO -> NIDORAN_M)."""
    if not sp:
        return None
    parent = {b: a for a, bs in _evos().items() for b in bs}
    while sp in parent:
        sp = parent[sp]
    return sp


def same_mon_possible(before: Optional[str], after: Optional[str]) -> bool:
    """Un même Pokémon peut-il être `before` puis `after` (égal ou évolution) ?"""
    return not before or not after or before == after or after in later_forms(before)
