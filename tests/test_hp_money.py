"""PV qui remontent sans soin en combat, argent sorti de nulle part : ce que laisse une sauvegarde rechargée ou un
montage de deux essais, et rien d'autre (potion, Vol-Vie, ventes, gains de combat)."""
import os
import sys
from types import SimpleNamespace

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.gbscreen import _CODES, DATA, hp_to_pixels, money, read_screen
from pokecheck.core.ledger import hp_findings, money_findings


def S(t, l1="", l2="", hp=None, pm=40, mo=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud="A", p_species="NIDORAN_M", p_hp=hp, p_max=pm, p_lv=12,
                           p_bar=hp_to_pixels(hp, pm) if hp is not None else None, money=mo)


def two(t, l1, l2="", hp=None, mo=None):
    return [S(t, l1, l2, hp, mo=mo), S(t + 0.2, l1, l2, hp, mo=mo)]


# --- PV ------------------------------------------------------------------------------------------
start = two(0, "Wild PIDGEY", "appeared!", 40)
hit = two(1, "Enemy PIDGEY", "used GUST!", 40) + two(1.6, "Enemy PIDGEY", "used GUST!", 31)
back = two(3, "A", "used TACKLE!", 31) + two(4, "Enemy PIDGEY", "used GUST!", 40)
F = hp_findings(start + hit + back)
assert [f.kind for f in F] == ["hp_rollback"], F
print("PV qui remontent sans soin ok :", F[0].detail[:80])
for heal, after in ((two(2.4, "RED used", "POTION!", 31) + two(3, "A recovered", "by 20!", 40), 40),
                    (two(2.4, "A", "used ABSORB!", 31) + two(3, "Sucked health from", "Enemy PIDGEY!", 35), 35),
                    (two(2.4, "A", "used REST!", 31) + two(3, "A fell asleep and", "became healthy!", 40), 40),
                    (two(2.4, "???? ??", "?? ??????", 31) + two(3, "Something odd", "happened here", 40), 40)):
    assert not hp_findings(start + hit + heal + two(4, "Enemy PIDGEY", "used GUST!", after)), heal
# un autre combat (Centre POKéMON entre les deux) : pas comparé
assert not hp_findings(start + hit + two(60, "Wild RATTATA", "appeared!", 40) + two(61, "A", "used TACKLE!", 40))
print("soins, texte inconnu, nouveau combat ok")

# --- argent ---------------------------------------------------------------------------------------
mart1 = two(0, "", "", mo=3000)
fight = two(10, "BUG CATCHER", "wants to fight!") + two(30, "RED got ¥120", "for winning!")
mart2_ok = two(60, "", "", mo=3120) + two(62, "", "", mo=2920)          # achat : l'argent baisse
assert not money_findings(mart1 + fight + mart2_ok)
F = money_findings(mart1 + fight + two(60, "", "", mo=4120))
assert [f.kind for f in F] == ["money_rollback"], F
print("argent sorti de nulle part ok :", F[0].detail[:80])
sale = two(40, "I can pay you", "¥5000 for that.")
assert not money_findings(mart1 + fight + sale + two(60, "", "", mo=8120))
# combat sans gain lu (texte raté) : on ne conclut rien
assert not money_findings(mart1 + two(10, "BUG CATCHER", "wants to fight!") + two(60, "", "", mo=4120))
# français : « RED gagne / 120¥! », « J'en donne / 5000¥. »
fr = two(10, "SCOUT", "veut se battre!") + two(30, "RED gagne", "120¥!") + two(40, "J'en donne", "5000¥.")
assert not money_findings(mart1 + fr + two(60, "", "", mo=8120))
assert money_findings(mart1 + fr + two(60, "", "", mo=9120))
print("ventes, combat sans gain lu, français ok")

# --- lecture de la boîte d'argent du magasin et de la carte dresseur --------------------------------
font = cv2.imread(DATA + "/gen1_font.png", 0)
rev = {}
for code, ch in _CODES.items():
    if len(ch) == 1 and ch not in rev:
        rev[ch] = code


def screen(texts):
    img = np.full((144, 160), 255, np.uint8)
    per = font.shape[1] // 8
    for col, row, txt in texts:
        for i, ch in enumerate(txt):
            if ch != " ":
                r, c = divmod(rev[ch] - 0x80, per)
                img[row * 8:(row + 1) * 8, (col + i) * 8:(col + i + 1) * 8] = font[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
    return img


assert money(read_screen(screen([(13, 0, "MONEY"), (12, 1, "¥003120")]))) == 3120
assert money(read_screen(screen([(2, 4, "MONEY/¥3120")]))) == 3120
assert money(read_screen(screen([(2, 4, "NAME/RED")]))) is None
print("lecture de l'argent ok")
