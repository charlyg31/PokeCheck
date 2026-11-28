"""Lecture de l'écran Game Boy Gen 1 (police exacte du jeu, grille 20x18 tuiles de 8x8).

Positions reprises de pret/pokered :
  - boîte de stats du level up  : bordure en (9,2), valeurs en colonnes 15-17, lignes 4/6/8/10
  - écran de résumé             : n° Pokédex (3-5, 7), niveau (15-16, 2), PV x/max (12-18, 4),
                                  stats en colonnes 6-8, lignes 10/12/14/16, nom (9, 1)
  - combat                      : nom du Pokémon du joueur ligne 7 (col. 10-19), niveau adverse (5-6, 1),
                                  PV du joueur (11-17, 10)
  - boîte de texte              : lignes 14 et 16, colonnes 1 à 18
  - IGT : « TIME/ h:mm » (carte dresseur) et « TIME h:mm » (écran de sauvegarde)
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from .models import Finding, fmt_time

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

_CODES = {}
for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ():;[]"):
    _CODES[0x80 + i] = c
for i, c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    _CODES[0xA0 + i] = c
_CODES.update({0xBA: "é", 0xBB: "'d", 0xBC: "'l", 0xBD: "'s", 0xBE: "'t", 0xBF: "'v", 0xE0: "'",
               0xE1: "P", 0xE2: "M", 0xE3: "-", 0xE4: "'r", 0xE5: "'m", 0xE6: "?", 0xE7: "!", 0xE8: ".",
               0xEC: "▷", 0xED: "▶", 0xEE: "▼", 0xEF: "♂", 0xF0: "¥", 0xF1: "×", 0xF2: ".", 0xF3: "/",
               0xF4: ",", 0xF5: "♀"})
for i in range(10):
    _CODES[0xF6 + i] = str(i)


def _norm_tiles(t: np.ndarray):
    """t : (..., 64) -> tuiles centrées réduites + écart-type."""
    t = t.astype(np.float32)
    m = t.mean(axis=-1, keepdims=True)
    c = t - m
    s = np.linalg.norm(c, axis=-1, keepdims=True)
    return c / np.maximum(s, 1e-6), s[..., 0] / 8.0


class Font:
    def __init__(self):
        img = cv2.imread(os.path.join(DATA, "gen1_font.png"), cv2.IMREAD_GRAYSCALE)
        tiles, chars = [], []
        for k in range(128):
            code = 0x80 + k
            if code not in _CODES:
                continue
            r, c = divmod(k, 16)
            t = img[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8].reshape(-1)
            if t.std() < 1:
                continue
            tiles.append(t)
            chars.append(_CODES[code])
        self.chars = chars
        self.T, _ = _norm_tiles(np.array(tiles))
        self.digit_idx = np.array([i for i, c in enumerate(chars) if c.isdigit()])


_FONT = None


def font() -> Font:
    global _FONT
    if _FONT is None:
        _FONT = Font()
    return _FONT


@dataclass
class Screen:
    grid: list            # 18 chaînes de 20 caractères (' ' vide, '?' inconnu)
    tiles: np.ndarray     # (18, 20, 64) normalisées
    std: np.ndarray       # (18, 20)
    conf: float           # confiance moyenne des caractères reconnus


def to_gb(frame_bgr, rect) -> np.ndarray:
    x, y, w, h = [int(v) for v in rect]
    g = cv2.cvtColor(frame_bgr[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (160, 144), interpolation=cv2.INTER_AREA)


def read_screen(gb: np.ndarray, min_conf: float = 0.72) -> Screen:
    f = font()
    t = gb.reshape(18, 8, 20, 8).transpose(0, 2, 1, 3).reshape(18, 20, 64)
    tn, sd = _norm_tiles(t)
    corr = tn.reshape(-1, 64) @ f.T.T                      # (360, N)
    best = corr.argmax(axis=1)
    bc = corr.max(axis=1)
    rows, confs = [], []
    for r in range(18):
        s = ""
        for c in range(20):
            k = r * 20 + c
            if sd[r, c] < 6:
                s += " "
            elif bc[k] >= min_conf:
                ch = f.chars[best[k]]
                s += ch[-1] if len(ch) > 1 else ch
                confs.append(bc[k])
            else:
                s += "?"
        rows.append(s)
    return Screen(rows, tn, sd, float(np.mean(confs)) if confs else 0.0)


def read_number(sc: Screen, row: int, c0: int, c1: int, min_conf: float = 0.7) -> Optional[int]:
    """Nombre entre les colonnes c0 et c1 incluses (espaces autour tolérés, pas au milieu)."""
    f = font()
    T = f.T[f.digit_idx]
    s = ""
    ended = False
    for c in range(c0, c1 + 1):
        if sc.std[row, c] < 6:
            if s:
                ended = True
            continue
        if ended:
            return None
        cr = T @ sc.tiles[row, c]
        k = int(cr.argmax())
        if cr[k] < min_conf:
            return None
        s += f.chars[f.digit_idx[k]]
    return int(s) if s else None


# --------------------------------------------------------------------------
# Détection des écrans
# --------------------------------------------------------------------------
def levelup_box(sc: Screen):
    vals = [read_number(sc, r, 15, 17) for r in (4, 6, 8, 10)]
    if any(v is None for v in vals):
        return None
    letters = sum(ch.isalpha() for r in (3, 5, 7, 9) for ch in sc.grid[r][11:18])
    if letters < 12:
        return None
    return dict(zip(("atk", "def", "spd", "spc"), vals))


def status_screen(sc: Screen):
    dex = read_number(sc, 7, 3, 5)
    lvl = read_number(sc, 2, 15, 16) or read_number(sc, 2, 14, 16)
    hp_max = read_number(sc, 4, 16, 18)
    vals = [read_number(sc, r, 6, 8) for r in (10, 12, 14, 16)]
    if dex is None or not 1 <= dex <= 151 or lvl is None or not 2 <= lvl <= 100 or any(v is None for v in vals):
        return None
    name = sc.grid[1][9:19].strip()
    st = dict(zip(("atk", "def", "spd", "spc"), vals))
    if hp_max:
        st["hp"] = hp_max
    return {"dex": dex, "level": lvl, "stats": st, "name": name}


_IGT_RE = re.compile(r"(TIME|TEMPS|ZEIT|TIEMPO|TEMPO)\S*\s*(\d{1,3})\S(\d\d)")


def igt(sc: Screen):
    for row in sc.grid:
        m = _IGT_RE.search(row)
        if m:
            return int(m.group(2)) * 3600 + int(m.group(3)) * 60
    return None


def text_event(sc: Screen):
    l1 = sc.grid[14][1:19].strip()
    l2 = sc.grid[16][1:19].strip()
    m = re.match(r"^(?:Wild|Un)\s+(\S+)", l1)
    if m and (l1.startswith("Wild") or "sauvage" in l1 + l2):
        return ("wild", m.group(1).rstrip("!"), None)
    m = re.match(r"^Enemy\s+(\S+)", l1)
    if m and l2.startswith("fainted"):
        return ("ko", m.group(1), None)
    m = re.match(r"^(\S+)\s+ennemi", l1)
    if m and "K.O" in l1 + l2:
        return ("ko", m.group(1), None)
    m1 = re.match(r"^(\S+)\s+(grew|monte)", l1)
    m2 = re.search(r"(\d{1,3})", l2)
    if m1 and m2:
        return ("level", m1.group(1), int(m2.group(1)))
    return None


# --------------------------------------------------------------------------
# Alignement automatique de la zone de jeu sur la grille de tuiles
# --------------------------------------------------------------------------
def refine_rect(path: str, rect, samples: int = 60, progress=None):
    """Recale la zone de jeu au pixel près pour que les tuiles 8x8 tombent juste."""
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    frames = []
    for i in np.linspace(n * 0.02, max(1, n * 0.98 - 1), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        if ok:
            frames.append(f)
    cap.release()
    cache = {}

    def score(r):
        if r in cache:
            return cache[r]
        s = 0.0
        for f in frames:
            sc = read_screen(to_gb(f, r))
            s += sum(ch not in " ?" for row in sc.grid for ch in row) * sc.conf ** 4
        cache[r] = s
        return s

    def to_rect(e):
        return (e[0], e[1], e[2] - e[0], e[3] - e[1])

    x, y, w, h = (int(round(v)) for v in rect)
    best = (x, y, x + w, y + h)          # bords gauche, haut, droit, bas : indépendants
    bs = score(to_rect(best))
    for step in (6, 3, 2, 1):
        improved = True
        while improved:
            improved = False
            for k in range(4):
                for sgn in (1, -1):
                    cand = list(best)
                    cand[k] += sgn * step
                    if cand[2] - cand[0] < 40 or cand[3] - cand[1] < 36:
                        continue
                    cand = tuple(cand)
                    sc = score(to_rect(cand))
                    if sc > bs:
                        best, bs, improved = cand, sc, True
    # finition : recherche exhaustive à ±2 px sur les images qui contiennent du texte
    text_frames = [f for f in frames
                   if sum(ch not in " ?" for row in read_screen(to_gb(f, to_rect(best))).grid for ch in row) > 6]
    if text_frames:
        frames[:] = text_frames[:20]
        cache.clear()
        bs = score(to_rect(best))
        center = best
        for d0 in range(-2, 3):
            for d1 in range(-2, 3):
                for d2 in range(-2, 3):
                    for d3 in range(-2, 3):
                        cand = (center[0] + d0, center[1] + d1, center[2] + d2, center[3] + d3)
                        sc = score(to_rect(cand))
                        if sc > bs:
                            best, bs = cand, sc
    return to_rect(best)


# --------------------------------------------------------------------------
# Balayage d'une vidéo
# --------------------------------------------------------------------------
@dataclass
class ScreenEvent:
    t: float
    kind: str        # wild, ko, level, levelup_box, status, igt
    data: dict = field(default_factory=dict)


def scan_video(path: str, rect, every_s: float = 0.2, progress=None, cancel=lambda: False) -> list:
    progress = progress or (lambda p, m: None)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    step = max(1, int(round(every_s * fps)))
    events = []
    last = {}
    i = 0
    while True:
        if cancel():
            break
        if not cap.grab():
            break
        if i % step == 0:
            ok, f = cap.retrieve()
            if ok:
                t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                sc = read_screen(to_gb(f, rect))
                found = {}
                te = text_event(sc)
                if te:
                    hud = sc.grid[7][10:20].strip()
                    found["text"] = (te, hud)
                b = levelup_box(sc)
                if b:
                    found["box"] = tuple(sorted(b.items()))
                s = status_screen(sc)
                if s:
                    found["status"] = (s["dex"], s["level"], tuple(sorted(s["stats"].items())), s["name"])
                g = igt(sc)
                if g is not None:
                    found["igt"] = g
                if te and te[0] == "wild":
                    lv = read_number(sc, 1, 5, 6)
                    if lv:
                        found["enemy_lv"] = lv
                for k, v in found.items():
                    if last.get(k) != v:
                        if k == "text":
                            (kind, name, num), hud = v
                            events.append(ScreenEvent(t, kind, {"name": name, "num": num, "hud": hud}))
                        elif k == "box":
                            events.append(ScreenEvent(t, "levelup_box", {"stats": dict(v)}))
                        elif k == "status":
                            dex, lvl, st, name = v
                            events.append(ScreenEvent(t, "status", {"dex": dex, "level": lvl, "stats": dict(st),
                                                                     "name": name}))
                        elif k == "igt":
                            events.append(ScreenEvent(t, "igt", {"value": v}))
                        elif k == "enemy_lv":
                            for e in reversed(events):
                                if e.kind == "wild" and t - e.t < 5:
                                    e.data["level"] = v
                                    break
                for k in list(last):
                    if k not in found:
                        del last[k]
                last.update(found)
        i += 1
        if i % 3000 == 0:
            progress(i / n if n else 0, f"Lecture de l'écran {fmt_time(i / fps)}")
    cap.release()
    return events
