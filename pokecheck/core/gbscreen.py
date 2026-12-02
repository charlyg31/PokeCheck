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

import math
import os
import re
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from .models import Finding, fix_frame, fmt_time
from .sprites import back_sprite_species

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


_CODES_FR = dict(_CODES)
for i, c in enumerate("àèéùßçÄÖÜäöüëïâôûêî"):
    _CODES_FR[0xBA + i] = c
for i, c in enumerate(["c'", "d'", "j'", "l'", "m'", "n'", "p'", "s'", "'s", "t'", "u'", "y'"]):
    _CODES_FR[0xD4 + i] = c
_CODES_FR[0xE4] = "+"


def _norm_tiles(t: np.ndarray):
    """t : (..., 64) -> tuiles centrées réduites + écart-type."""
    t = t.astype(np.float32)
    m = t.mean(axis=-1, keepdims=True)
    c = t - m
    s = np.linalg.norm(c, axis=-1, keepdims=True)
    return c / np.maximum(s, 1e-6), s[..., 0] / 8.0


class Font:
    """Polices anglaise (pret/pokered) et française (einstein95/pokered-fr) réunies."""
    def __init__(self):
        tiles, chars = [], []
        for fn, codes in (("gen1_font.png", _CODES), ("gen1_font_fr.png", _CODES_FR)):
            path = os.path.join(DATA, fn)
            if not os.path.exists(path):
                continue
            img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
            per_row = img.shape[1] // 8
            for k in range(128):
                code = 0x80 + k
                if code not in codes or (k // per_row + 1) * 8 > img.shape[0]:
                    continue
                r, c = divmod(k, per_row)
                t = img[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8].reshape(-1)
                if t.std() < 1:
                    continue
                if any(np.array_equal(t, u) and ch == codes[code] for u, ch in zip(tiles, chars)):
                    continue
                tiles.append(t)
                chars.append(codes[code])
        # bordure des boîtes de texte (┌ ─ ┐ │ └ ┘, gfx/font/font_extra.png chargée en $60) : pas du texte, mais le
        # meilleur repère d'alignement (toute la largeur de l'écran, en haut et en bas de la boîte)
        ex = os.path.join(DATA, "gen1_font_extra.png")
        if os.path.exists(ex):
            img = cv2.imread(ex, cv2.IMREAD_GRAYSCALE)
            for code, ch in ((0x79, "┌"), (0x7A, "─"), (0x7B, "┐"), (0x7C, "│"), (0x7D, "└"), (0x7E, "┘")):
                k = code - 0x60
                r, c = divmod(k, img.shape[1] // 8)
                t = img[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8].reshape(-1)
                if t.std() >= 1:
                    tiles.append(t)
                    chars.append(ch)
        # versions floutées de chaque lettre : une capture floue ressemble plus à elles qu'à la lettre nette
        extra_t, extra_c = [], []
        for t, ch in zip(tiles, chars):
            big = cv2.resize(t.reshape(8, 8).astype(np.float32), (32, 32), interpolation=cv2.INTER_NEAREST)
            for sigma in (2.0, 3.6):
                bl = cv2.resize(cv2.GaussianBlur(big, (0, 0), sigma), (8, 8), interpolation=cv2.INTER_AREA)
                extra_t.append(bl.reshape(-1))
                extra_c.append(ch)
        self.n_sharp = len(tiles)             # les premières sont les lettres nettes (servent à l'alignement)
        tiles = list(tiles) + extra_t
        chars = chars + extra_c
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
    grid: list            # 18 chaînes de 20 caractères (' ' vide, '?' inconnu) — 1 caractère par case
    tiles: np.ndarray     # (18, 20, 64) normalisées
    std: np.ndarray       # (18, 20)
    conf: float           # confiance moyenne des caractères reconnus
    cells: list = None    # 18 x 20 jetons (certaines tuiles valent 2 caractères : « l' », « 's »)

    def text(self, row: int, c0: int = 0, c1: int = 20) -> str:
        return "".join(self.cells[row][c0:c1]).strip() if self.cells else self.grid[row][c0:c1].strip()


BOX_CHARS = set("┌─┐│└┘")


def row_value(row: str) -> float:
    """Valeur d'une ligne lue pour l'alignement : les lettres comptent ; la bordure de boîte seulement si elle
    forme vraiment une boîte (ligne de ─ sur presque toute la largeur, ou │ aux deux bords), car une carte mal
    alignée peut ressembler à des bouts de traits."""
    letters = sum(ch.isalnum() for ch in row)          # ▷ [ ] … naissent aussi des bords de tuiles mal coupées
    bonus = 0
    n_h = row.count("─")
    if n_h >= 14:
        bonus += n_h
        if len(row) >= 20 and row[0] in "┌└" and row[-1] in "┐┘":
            bonus += 12                # coins exactement aux colonnes 0 et 19 : pas décalé d'une tuile
    if len(row) >= 20 and row[0] == "│" and row[-1] == "│":
        bonus += 3
    return math.sqrt(letters + bonus)


def box_aligned(sc) -> bool:
    """Boîte de texte du bas lue exactement à sa place : coins en colonnes 0 et 19, lignes 12 et 17."""
    top, bot = sc.grid[12], sc.grid[17]
    return (top[0] == "┌" and top[19] == "┐" and top.count("─") >= 14 and
            bot[0] == "└" and bot[19] == "┘" and bot.count("─") >= 14)


def text_chars(sc) -> int:
    """Nombre de lettres et chiffres lus (sans bordure ni symboles, qui naissent aussi d'un mauvais cadrage)."""
    return sum(ch.isalnum() for row in sc.grid for ch in row)


def to_gb(frame_bgr, rect) -> np.ndarray:
    """Écran Game Boy 160 x 144 extrait de la vidéo. La zone peut être à virgule (sous-pixel) et dépasser
    du bord de la vidéo (écran coupé) : la partie manquante est remplie en blanc au lieu de déformer l'image."""
    x, y, w, h = [float(v) for v in rect]
    if w < 16 or h < 16:
        return np.full((144, 160), 255, np.uint8)
    g = frame_bgr if frame_bgr.ndim == 2 else cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    if w > 640 or h > 576:
        # grand écran : on réduit d'abord la zone à ~4 pixels par pixel Game Boy (même résultat, bien plus rapide)
        k = min(640 / w, 576 / h)
        H_, W_ = g.shape[:2]
        x0, y0 = max(0, int(math.floor(x)) - 2), max(0, int(math.floor(y)) - 2)
        x1, y1 = min(W_, int(math.ceil(x + w)) + 2), min(H_, int(math.ceil(y + h)) + 2)
        if x1 - x0 > 8 and y1 - y0 > 8:
            roi = g[y0:y1, x0:x1]
            kx, ky = round((x1 - x0) * k) / (x1 - x0), round((y1 - y0) * k) / (y1 - y0)
            g = cv2.resize(roi, (int(round((x1 - x0) * k)), int(round((y1 - y0) * k))), interpolation=cv2.INTER_AREA)
            x, y, w, h = (x - x0) * kx, (y - y0) * ky, w * kx, h * ky
    up = max(4, int(math.ceil(w / 160)))        # suréchantillonnage puis moyenne : pas de crénelage
    sx, sy = w / (160 * up), h / (144 * up)
    M = np.float32([[sx, 0, x + sx / 2 - 0.5], [0, sy, y + sy / 2 - 0.5]])
    big = cv2.warpAffine(g, M, (160 * up, 144 * up), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=255)
    return cv2.resize(big, (160, 144), interpolation=cv2.INTER_AREA)


def to_gb_multi(frames, rect) -> np.ndarray:
    """Médiane de plusieurs images consécutives : le texte reste affiché, le bruit de compression s'en va."""
    if len(frames) == 1:
        return to_gb(frames[0], rect)
    return np.median(np.stack([to_gb(f, rect) for f in frames]), axis=0).astype(np.uint8)


def read_screen(gb: np.ndarray, min_conf: float = 0.72, sharp_only: bool = False) -> Screen:
    f = font()
    t = gb.reshape(18, 8, 20, 8).transpose(0, 2, 1, 3).reshape(18, 20, 64)
    tn, sd = _norm_tiles(t)
    T = f.T[:f.n_sharp] if sharp_only else f.T
    corr = tn.reshape(-1, 64) @ T.T                        # (360, N)
    best = corr.argmax(axis=1)
    bc = corr.max(axis=1)
    rows, confs, cells = [], [], []
    for r in range(18):
        s, cl = "", []
        for c in range(20):
            k = r * 20 + c
            blurred = best[k] >= f.n_sharp
            if sd[r, c] < 6 or (sd[r, c] < 16 and bc[k] < 0.6):
                tok = " "                          # case vide (les bords flous des lettres voisines y bavent)
            elif bc[k] >= (0.82 if blurred else min_conf):
                tok = f.chars[best[k]]
                confs.append(bc[k])
            else:
                tok = "?"
            cl.append(tok)
            s += tok[-1] if len(tok) > 1 and tok[-1] != "'" else tok[0]
        rows.append(s)
        cells.append(cl)
    return Screen(rows, tn, sd, float(np.mean(confs)) if confs else 0.0, cells)


def read_number(sc: Screen, row: int, c0: int, c1: int, min_conf: float = 0.7) -> Optional[int]:
    """Nombre entre les colonnes c0 et c1 incluses (espaces autour tolérés, pas au milieu)."""
    f = font()
    T = f.T[f.digit_idx]
    s = ""
    ended = False
    for c in range(c0, c1 + 1):
        cr = T @ sc.tiles[row, c]
        if sc.std[row, c] < 6 or (sc.std[row, c] < 20 and float(cr.max()) < 0.6):
            if s:
                ended = True
            continue
        if ended:
            return None
        k = int(cr.argmax())
        if cr[k] < min_conf:
            return None
        s += f.chars[f.digit_idx[k]]
    return int(s) if s else None


# --------------------------------------------------------------------------
# Détection des écrans
# --------------------------------------------------------------------------
# libellés de la boîte de stats du level up (pret/pokered .StatsText), 3 premières lettres : anglais, français
# (FOR DEF VIT SPE), allemand, espagnol, italien
_BOX_LABELS = (("ATT", "FOR", "ANG", "ATA"), ("DEF", "VER", "DIF"), ("SPE", "VIT", "INI", "VEL"),
               ("SPE", "ESP"))


def _label_ok(txt: str, labels) -> bool:
    head = txt[:3]
    return any(sum(a == b for a, b in zip(head, lab)) >= 2 for lab in labels)


def levelup_box(sc: Screen):
    """Boîte de stats du level up (pret/pokered PrintStatsBox, cadre en 9,2). Chacune des quatre lignes doit porter
    son libellé : le jeu envoie l'écran à l'affichage en trois morceaux, et une image prise pendant que la boîte
    apparaît ou disparaît mélange le haut de la boîte avec le bas de l'interface de combat (niveau et PV du
    Pokémon lus à la place de la Vitesse et du Spécial)."""
    vals = [read_number(sc, r, 15, 17) for r in (4, 6, 8, 10)]
    if any(v is None for v in vals):
        return None
    if not all(_label_ok(sc.text(r, 11, 18), labs) for r, labs in zip((3, 5, 7, 9), _BOX_LABELS)):
        return None
    return dict(zip(("atk", "def", "spd", "spc"), vals))


def status_screen(sc: Screen):
    dex = read_number(sc, 7, 3, 5)
    lvl = read_number(sc, 2, 15, 16) or read_number(sc, 2, 14, 16)
    hp_max = read_number(sc, 4, 16, 18)
    vals = [read_number(sc, r, 6, 8) for r in (10, 12, 14, 16)]
    if dex is None or not 1 <= dex <= 151 or lvl is None or not 2 <= lvl <= 100 or any(v is None for v in vals):
        return None
    name = sc.text(1, 9, 19)
    st = dict(zip(("atk", "def", "spd", "spc"), vals))
    if hp_max:
        st["hp"] = hp_max
    return {"dex": dex, "level": lvl, "stats": st, "name": name}


_IGT_RE = re.compile(r"(TIME|TEMPS|ZEIT|TIEMPO|TEMPO)\S*\s*(\d{1,3})\S(\d\d)")


_MONEY_RE = re.compile(r"(MONEY|ARGENT)[^\d]{0,3}(\d{1,6})")
_MONEY_LABEL = re.compile(r"MONEY|ARG\.")


def _yen_number(sc: Screen, row: int, c0: int = 0, c1: int = 20):
    """Somme écrite après le signe ¥ sur une ligne, lue chiffre par chiffre avec les seuls modèles de chiffres
    (la lecture du texte peut prendre un 8 pour un B et couper la somme)."""
    cells = sc.cells[row] if sc.cells else list(sc.grid[row])
    for c in range(c0, min(c1, len(cells))):
        if cells[c] == "¥":
            return read_number(sc, row, c + 1, min(c + 6, 19))
    return None


def money(sc: Screen):
    """Argent affiché : boîte du magasin (pret/pokered DisplayMoneyBox : « MONEY » en haut à droite, la somme
    juste dessous) ou carte dresseur (« MONEY/¥3000 »)."""
    if _MONEY_LABEL.search(sc.text(0, 11, 20)):
        v = _yen_number(sc, 1, 11, 20)
        return v if v is not None else read_number(sc, 1, 13, 18)     # ¥ en 12,1, chiffres à gauche dès 13,1
    for r in range(18):
        if _MONEY_RE.search(sc.text(r)):
            return _yen_number(sc, r)
    return None


def igt(sc: Screen):
    for r in range(18):
        m = _IGT_RE.search(sc.text(r))
        if m:
            return int(m.group(2)) * 3600 + int(m.group(3)) * 60
    return None


def gb_region(frame_bgr, rect, gx: float, gy: float, gw: int, gh: int, up: int = 8) -> np.ndarray:
    """Morceau de l'écran Game Boy (en pixels GB) suréchantillonné `up` fois, pris directement dans la vidéo :
    garde la précision sous-pixel que l'image réduite à 160 x 144 perd."""
    x, y, w, h = [float(v) for v in rect]
    g = frame_bgr if frame_bgr.ndim == 2 else cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    sx, sy = w / (160 * up), h / (144 * up)
    M = np.float32([[sx, 0, x + gx * w / 160 + sx / 2 - 0.5], [0, sy, y + gy * h / 144 + sy / 2 - 0.5]])
    return cv2.warpAffine(g, M, (gw * up, gh * up), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=255)


def _bar_from_strip(st: np.ndarray, U: int) -> Optional[int]:
    """`st` : bande de 10 lignes GB (de y0-1 à y0+9) sur les 48 pixels de la barre, suréchantillonnée U fois.

    Forme exacte (pret/pokered, DrawHPBar et gfx/font/font_battle_extra.png) : « HP: », un embout, 6 tuiles de
    8 pixels, un embout. Dans chaque tuile, bords noirs aux lignes 2 et 5, remplissage gris foncé aux lignes 3-4.
    """
    g = st.astype(np.float32)
    prof = g.mean(axis=1)
    k = max(1, U // 8)

    def row(c):
        c = int(round(c))
        return float(prof[max(0, c - k):c + k + 1].mean())

    c1, c2 = 3.5 * U, 6.5 * U                  # centres des deux bords (lignes 2 et 5 de la tuile)
    best = None
    for d in range(-U, U + 1):                 # décalage vertical, au 1/U de pixel près
        if c1 + d - k < 0 or c2 + d + k >= len(prof):
            continue
        v = row(c1 + d) + row(c2 + d)
        if best is None or v < best[0]:
            best = (v, d)
    if best is None:
        return None
    d = best[1]

    def band(c, half):
        c = int(round(c))
        return g[max(0, c - half):c + half + 1]

    h4 = max(0, U // 4)
    border = np.concatenate([band(c1 + d, h4 // 2).mean(axis=0), band(c2 + d, h4 // 2).mean(axis=0)])
    outside = np.concatenate([band(2.5 * U + d, h4).mean(axis=0), band(7.5 * U + d, h4).mean(axis=0)])
    white, black = float(np.median(outside)), float(np.median(border))
    glob = float(np.percentile(g, 98) - np.percentile(g, 2))
    if white - black < max(25.0, 0.45 * glob):
        return None                            # pas de barre ici
    if (border > white - 0.5 * (white - black)).mean() > 0.12:
        return None                            # bords pas sombres sur toute la longueur : pas une barre
    fill_rows = band(5.0 * U + d, h4).mean(axis=0)          # milieu des lignes 3-4 de la tuile
    cols = np.array([fill_rows[int(x * U + U * 0.25):int(x * U + U * 0.75) + 1].mean() for x in range(48)])
    rng_ = white - black
    # la barre se remplit depuis la gauche : meilleure coupure entre une partie remplie (à gauche) et une partie
    # vide (à droite), au sens des moindres carrés ; insensible à quelques pixels parasites
    c = cols.astype(np.float64)
    cs, cs2 = np.concatenate([[0], np.cumsum(c)]), np.concatenate([[0], np.cumsum(c * c)])
    best_n, best_cost = 0, None
    for n_ in range(1, 48):
        a, b = n_, 48 - n_
        cost = (cs2[n_] - cs[n_] ** 2 / a) + ((cs2[48] - cs2[n_]) - (cs[48] - cs[n_]) ** 2 / b)
        if best_cost is None or cost < best_cost:
            best_n, best_cost = n_, cost
    left, right = c[:best_n].mean(), c[best_n:].mean()
    if right - left > 0.2 * rng_ and right > white - 0.3 * rng_:
        n = best_n                              # partie remplie nette, partie vide proche du blanc
    else:
        n = 48 if c.mean() < white - 0.25 * rng_ else 0   # toute pleine ou toute vide
    # contrôle : la partie « vide » doit l'être vraiment
    if n < 48 and (c[n:] < (white + left) / 2).sum() > 2 and n > 0:
        return None
    return int(n)


def hp_bar_pixels(img: np.ndarray, x0: int, y0: int) -> Optional[int]:
    """Barre de PV dans l'écran 160 x 144 (moins précis que read_hp_bars, qui lit dans la vidéo)."""
    if img.shape[0] < y0 + 9 or img.shape[1] < x0 + 48 or y0 < 1:
        return None
    return _bar_from_strip(img[y0 - 1:y0 + 9, x0:x0 + 48], 1)


BAR_ENEMY = (32, 16)       # hlcoord 2, 2 : « HP: » en colonne 2, embout en 3, barre colonnes 4 à 9
BAR_PLAYER = (96, 72)      # hlcoord 10, 9 : barre colonnes 12 à 17


def read_hp_bars(frames, rect, up: int = 8):
    """(barre adverse, barre du joueur) en pixels 0-48, lues dans la vidéo au sous-pixel près (médiane des images)."""
    out = []
    for x0, y0 in (BAR_ENEMY, BAR_PLAYER):
        try:
            strips = [gb_region(f, rect, x0, y0 - 1, 48, 10, up) for f in frames]
            st = strips[0] if len(strips) == 1 else np.median(np.stack(strips), axis=0)
            out.append(_bar_from_strip(st, up))
        except Exception:
            out.append(None)
    return tuple(out)


def enemy_hp_pixels(gb: np.ndarray) -> Optional[int]:
    return hp_bar_pixels(gb, *BAR_ENEMY)


def player_hp_pixels(gb: np.ndarray) -> Optional[int]:
    return hp_bar_pixels(gb, *BAR_PLAYER)


def hp_to_pixels(hp: int, max_hp: int) -> int:
    """Pixels affichés par le jeu pour hp/max_hp (au moins 1 si le Pokémon n'est pas K.O.)."""
    if not max_hp:
        return 0
    px = hp * 48 // max_hp
    return 1 if (hp > 0 and px == 0) else px


def _clean(line: str) -> str:
    return re.sub(r"(?<=[A-Za-zé!.])\?(?=[A-Za-z0-9])", " ", line)


def text_event(sc: Screen):
    """Textes anglais (pret/pokered) et français (einstein95/pokered-fr)."""
    l1 = _clean(sc.text(14, 1, 19))
    l2 = _clean(sc.text(16, 1, 19))
    # un événement n'est retenu qu'une fois le texte entièrement écrit (le jeu l'écrit lettre par lettre) :
    # « Wild RATT » puis « Wild RATTATA / appeared! » ; « Wild POKéMON live in tall grass » (Chen) n'en est pas un
    m = re.match(r"^Wild\s+(\S+)", l1)
    if m and l2.startswith("appeared"):
        return ("wild", m.group(1).rstrip("!"), None)
    m = re.match(r"^Un\s+(\S+)", l1)                      # « Un X / sauvage apparaît! »
    if m and l2.startswith("sauvage"):
        return ("wild", m.group(1), None)
    m = re.match(r"^Enemy\s+(\S+)", l1)
    if m and l2.startswith("fainted"):
        return ("ko", m.group(1), None)
    m = re.match(r"^Le\s+(\S+)", l1)                      # « Le X / ennemi est K.O.! »
    if m and l2.startswith("ennemi") and "K.O" in l2:
        return ("ko", m.group(1), None)
    m1 = re.match(r"^(\S+)\s+(grew|monte)", l1)            # « X monte / au niveau N! »
    m2 = re.search(r"(\d{1,3})!", l2)                      # « to level 2 » puis « to level 23! »
    if m1 and m2:
        return ("level", m1.group(1), int(m2.group(1)))
    return None


# --------------------------------------------------------------------------
# Alignement automatique de la zone de jeu sur la grille de tuiles
# --------------------------------------------------------------------------
def _work_scale(rect, target: float = 3.0) -> float:
    """Réduction des images pour qu'un pixel Game Boy fasse ~`target` pixels : bien assez pour lire la police
    du jeu, et beaucoup plus rapide sur un grand écran."""
    return min(1.0, target * 160 / max(1.0, float(rect[2])), target * 144 / max(1.0, float(rect[3])))


def refine_rect(path: str, rect, samples: int = 30, progress=None):
    """Recale la zone de jeu au pixel près pour que les tuiles 8x8 tombent juste."""
    k = _work_scale(rect)
    if k < 0.999:
        r = _refine_rect(path, tuple(v * k for v in rect), samples, k)
        return tuple(round(v / k, 2) for v in r)
    return _refine_rect(path, rect, samples, 1.0)


def _refine_rect(path: str, rect, samples: int, k: float):
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    frames = []
    for i in np.linspace(n * 0.02, max(1, n * 0.98 - 1), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        if ok:
            f = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
            if k < 0.999:
                f = cv2.resize(f, (int(round(f.shape[1] * k)), int(round(f.shape[0] * k))), interpolation=cv2.INTER_AREA)
            frames.append(f)
    cap.release()
    cache = {}

    FH, FW = frames[0].shape[:2] if frames else (0, 0)

    def score(r):
        if r in cache:
            return cache[r]
        ix = max(0.0, min(FW, r[0] + r[2]) - max(0, r[0]))
        iy = max(0.0, min(FH, r[1] + r[3]) - max(0, r[1]))
        if r[2] <= 0 or r[3] <= 0 or ix * iy < 0.6 * r[2] * r[3]:
            cache[r] = -1.0       # écran surtout hors de la vidéo : impossible
            return -1.0
        s = 0.0
        for f in frames:
            sc = read_screen(to_gb(f, r), sharp_only=True)
            s += sum(row_value(row) for row in sc.grid) * sc.conf ** 4
        cache[r] = s
        return s

    def to_rect(e):
        return (e[0], e[1], e[2] - e[0], e[3] - e[1])

    x, y, w, h = (float(round(v)) for v in rect)
    best = (x, y, x + w, y + h)          # bords gauche, haut, droit, bas
    px = max(1.0, w / 160)               # taille d'un pixel Game Boy dans l'image
    all_frames = list(frames)
    # recherche grossière sur les images les plus riches en texte, par demi-pixels Game Boy : un cadre décalé
    # d'un demi-pixel lit mal, et un cadre un peu étiré pourrait alors sembler meilleur que le vrai
    def nchars(f, r):
        return text_chars(read_screen(to_gb(f, r), sharp_only=True))
    for _round in range(3):
        # images les plus riches en texte pour le cadre actuel (on les rechoisit quand le cadre change)
        rich = sorted(all_frames, key=lambda f: -nchars(f, to_rect(best)))
        frames[:] = rich[:12]
        cache.clear()
        bs = score(to_rect(best))
        start_round = best
        steps = [d * 0.5 for d in range(-6, 7)] if _round == 0 else [d * 0.5 for d in range(-3, 4)]
        for pair in ((1, 3), (0, 2), (1, 3), (0, 2)):
            center = best
            for da in steps:
                for db in steps:
                    cand = list(center)
                    cand[pair[0]] += da * px
                    cand[pair[1]] += db * px
                    if cand[2] - cand[0] < 40 or cand[3] - cand[1] < 36:
                        continue
                    cand = tuple(cand)
                    sc = score(to_rect(cand))
                    if sc > bs:
                        best, bs = cand, sc
        if best == start_round:
            break
    frames[:] = all_frames
    cache.clear()
    # finition : recherche exhaustive à ±2 px sur les images qui contiennent du texte
    text_frames = [f for f in frames if text_chars(read_screen(to_gb(f, to_rect(best)), sharp_only=True)) > 6]
    if text_frames:
        frames[:] = text_frames[:14]
        cache.clear()
        bs = score(to_rect(best))
        center = best
        for d0 in range(-1, 2):
            for d1 in range(-1, 2):
                for d2 in range(-1, 2):
                    for d3 in range(-1, 2):
                        cand = (center[0] + d0, center[1] + d1, center[2] + d2, center[3] + d3)
                        sc = score(to_rect(cand))
                        if sc > bs:
                            best, bs = cand, sc
        # finition sous-pixel (indispensable pour un petit écran : 1 pixel vidéo = 2/3 de pixel Game Boy),
        # sur toutes les images : le haut de l'écran (stats, niveaux, PV) doit être aligné autant que le bas
        frames[:] = all_frames
        cache.clear()
        bs = score(to_rect(best))
        for step in (1.0, 0.5, 0.25):
            improved = True
            while improved:
                improved = False
                for k in range(4):
                    for sgn in (1, -1):
                        cand = list(best)
                        cand[k] += sgn * step
                        cand = tuple(cand)
                        sc = score(to_rect(cand))
                        if sc > bs:
                            best, bs, improved = cand, sc, True
    r = to_rect(best)
    return tuple(round(float(v), 2) for v in r)


def box_alignment(path: str, rect, samples: int = 80) -> float:
    """Part des images où la boîte de texte du bas est lue exactement à sa place (coins aux bonnes colonnes).
    Tranche entre deux cadres décalés d'une tuile entière, que le nombre de lettres lues ne distingue pas."""
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    ok_n = tot = 0
    for i in np.linspace(n * 0.01, max(1, n * 0.99 - 1), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        if not ok:
            continue
        tot += 1
        ok_n += box_aligned(read_screen(to_gb(f, rect)))
    cap.release()
    return ok_n / tot if tot else 0.0


def readability(path: str, rect, samples: int = 160):
    """Lisibilité de l'écran : (caractères reconnus par image en moyenne, part des images avec du texte,
    pixels vidéo par pixel Game Boy)."""
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    chars, with_text = [], 0
    for i in np.linspace(n * 0.01, max(1, n * 0.99 - 1), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        fr = []
        for _ in range(3):
            ok, f = cap.read()
            if ok:
                fr.append(f)
        if not fr:
            continue
        sc = read_screen(to_gb_multi(fr, rect))
        k = text_chars(sc)
        chars.append(k)
        with_text += k >= 12
    cap.release()
    if not chars:
        return 0.0, 0.0, rect[2] / 160
    return float(np.mean(chars)), with_text / len(chars), rect[2] / 160


# --------------------------------------------------------------------------
# Balayage d'une vidéo
# --------------------------------------------------------------------------
@dataclass
class ScreenEvent:
    t: float
    kind: str        # wild, ko, level, levelup_box, status, igt
    data: dict = field(default_factory=dict)


@dataclass
class Sample:
    t: float
    l1: str
    l2: str
    hud: str
    p_hp: Optional[int]
    p_max: Optional[int]
    p_lv: Optional[int]
    e_lv: Optional[int]
    e_bar: Optional[int]
    luma: float = 0.0
    p_bar: Optional[int] = None
    p_species: Optional[str] = None       # espèce reconnue au sprite de dos (None si incertain)
    money: Optional[int] = None           # argent affiché (magasin, carte dresseur)


def scan_video(path: str, rect, every_s: float = 0.2, progress=None, cancel=lambda: False, samples=None) -> list:
    progress = progress or (lambda p, m: None)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    size0 = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))) or None
    step = max(1, int(round(every_s * fps)))
    events = []
    last = {}
    i = 0
    buf = []
    while True:
        if cancel():
            break
        if not cap.grab():
            break
        if i % step < 3:                      # 3 images consécutives par échantillon (médiane)
            ok, f = cap.retrieve()
            f = fix_frame(f, size0) if ok else None
            if f is not None:
                buf.append(f)
        if i % step == min(2, step - 1) and buf:
            f = buf[-1]
            ok = True
            frames3, buf = buf, []
            if ok:
                t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                gbi = to_gb_multi(frames3, rect)
                sc = read_screen(gbi)
                if samples is not None:
                    l1 = _clean(sc.text(14, 1, 19))
                    l2 = _clean(sc.text(16, 1, 19))
                    php = read_number(sc, 10, 11, 13)
                    pmax = read_number(sc, 10, 15, 17)
                    e_bar, p_bar = read_hp_bars(frames3, rect)
                    p_lv = read_number(sc, 8, 15, 16)
                    p_sp = None
                    if p_lv is not None and p_bar is not None:
                        r = back_sprite_species(gbi)
                        p_sp = r[0] if r else None
                    samples.append(Sample(t, l1, l2, sc.text(7, 10, 20), php, pmax,
                                          p_lv, read_number(sc, 1, 5, 6),
                                          e_bar, float(gbi.mean()), p_bar, p_sp, money(sc)))
                found = {}
                te = text_event(sc)
                if te:
                    hud = sc.text(7, 10, 20)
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
                            # même texte relu quelques secondes plus tard (boîte de level up, animation) : un seul
                            dup = any(e.kind == kind and e.data.get("name") == name and e.data.get("num") == num
                                      and t - e.t < 6 for e in events[-6:])
                            if not dup:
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
