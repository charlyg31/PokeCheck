"""Une attaque relue plusieurs fois (texte qui s'écrit, flash, lettre mal lue) ne compte qu'une fois."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck.core.battle_check import parse_battles


def S(t, l1, l2=""):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud="A", p_hp=None, e_bar=None, e_lv=None, p_lv=None)


seq = [
    S(0.0, "Wild PIDGEY", "appeared!"),
    S(1.0, "A", ""), S(1.2, "A", "used TAC"), S(1.4, "A", "used TACKLE"),     # écriture lettre par lettre
    S(1.6, "A", "used TACKLE!"), S(1.8, "", ""), S(2.0, "A", "used TACKLE!"),  # flash de l'animation
    S(2.2, "A", "used TACK?E!"), S(2.4, "A", "used TACKLE!"),                   # lettre mal lue
    S(2.6, "Critical hit!", ""), S(2.8, "A", "used TACKLE!"),                   # relu après coup
    S(3.4, "Enemy PIDGEY", "used GUST!"), S(3.6, "", ""), S(3.8, "Enemy PIDGEY", "used GUST!"),
    S(4.4, "A", "used TACKLE!"),                                                # vrai 2e coup
    S(5.0, "Enemy PIDGEY", "is fast asleep!"),
    S(5.6, "A", "used TACKLE!"),                                                # vrai 3e coup
    S(6.0, "A", "used TACKLE!"),
]
hits = parse_battles(seq)
got = [(h.attacker, h.move, h.crit) for h in hits]
assert got == [("player", "TACKLE", True), ("enemy", "GUST", False),
               ("player", "TACKLE", False), ("player", "TACKLE", False)], got
print("ok :", got)

# Thrash : « N's thrashing about! » est une nouvelle attaque de N ; son critique n'appartient pas au coup adverse
seq = [S(0.0, "Wild GOLDEEN", "appeared!"),
       S(1.0, "A", "used THRASH!"), S(2.0, "Enemy GOLDEEN", "used PECK!"),
       S(3.0, "A's", "thrashing about!"), S(3.4, "Critical hit!", ""),
       S(4.0, "Enemy GOLDEEN", "used PECK!"),
       S(5.0, "Enemy GOLDEEN", "is fast asleep!"), S(5.4, "Critical hit!", ""),   # lecture parasite
       S(6.0, "A's", "thrashing about!"), S(7.0, "Enemy GOLDEEN", "used PECK!")]
got = [(h.attacker, h.move, h.crit) for h in parse_battles(seq)]
assert got == [("player", "THRASH", False), ("enemy", "PECK", False), ("player", "THRASH", True),
               ("enemy", "PECK", False), ("player", "THRASH", False), ("enemy", "PECK", False)], got
print("Thrash ok :", got)

# nom d'attaque lu pendant qu'il s'écrit (« used THUNDER » puis « used THUNDERBOLT! ») et surnom avec parasites
seq = [S(0.0, "Wild ZUBAT", "appeared!"),
       S(1.0, "N", "used THUNDER"), S(1.2, "N", "used THUNDERBOLT!"), S(2.0, "Enemy ZUBAT", "used BITE!"),
       S(3.0, "N  ?", "used HORN ATTACK!")]
hits = parse_battles(seq)
got = [(h.attacker, h.move) for h in hits]
assert got == [("player", "THUNDERBOLT"), ("enemy", "BITE"), ("player", "HORN_ATTACK")], got
print("Thunderbolt ok :", got)
from pokecheck.core.nicknames import norm
assert norm("N  ?") == "N" and norm("N?") == "N" and norm("MR.MIME") == "MR.MIME"

# l'adversaire frappe : tout l'écran tremble et la boîte de texte se lit de travers une demi-seconde. Ce n'est pas
# une nouvelle attaque : sinon chaque coup adverse compte deux fois et ses critiques une seule (critiques reçus
# toujours « sous la courbe », vu sur les résultats de la 1.2.0)
def P(t, l1, l2="", php=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud="A", p_hp=php, p_max=24, p_bar=None, e_bar=None, e_lv=None,
                           p_lv=None)


seq = [P(0, "Wild WEEDLE", "appeared!"),
       P(1.0, "A", "used TACKLE!", 21), P(1.2, "A", "used TACKLE!", 21),
       P(2.0, "Enemy WEEDLE", "used POISON STING!", 21), P(2.2, "Enemy WEEDLE", "used POISON STING!", 21),
       P(2.4, "?n?my W??DL?", "u??d PO?S?N", 21), P(2.6, "Fnemy WFFDLF", "nsed POISON STlNG"),
       P(2.8, "Enemy WEEDLE", "used POISON STING!", 18), P(3.0, "Enemy WEEDLE", "used POISON STING!", 18),
       P(3.4, "Critical hit!", "", 18), P(3.6, "Critical hit!", "", 18),
       P(4.4, "A", "used TACKLE!", 18), P(4.6, "A", "used TACKLE!", 18),
       # 2e Dard-Venin d'affilée, le joueur ayant utilisé un objet entre les deux : deux attaques
       P(6.0, "Enemy WEEDLE", "used POISON STING!", 18), P(6.4, "Enemy WEEDLE", "used POISON STING!", 16),
       P(7.0, "RED used", "POTION!", 16), P(7.2, "RED used", "POTION!", 16),
       P(8.0, "Enemy WEEDLE", "used POISON STING!", 24), P(8.2, "Enemy WEEDLE", "used POISON STING!", 22)]
got = [(h.attacker, h.move, h.crit, h.hp_before, h.hp_after) for h in parse_battles(seq)]
want = [("player", "TACKLE", False, None, None), ("enemy", "POISON_STING", True, 21, 18),
        ("player", "TACKLE", False, 18, 18), ("enemy", "POISON_STING", False, 18, 16),
        ("enemy", "POISON_STING", False, 16, 22)]
assert [g_[:3] for g_ in got] == [w[:3] for w in want], got
print("écran qui tremble ok :", [g_[:3] for g_ in got])

# Ligotage : les tours suivants reprennent les dégâts du premier, sans critique ni précision
seq = [S(0.0, "Wild EKANS", "appeared!"), S(1.0, "Enemy EKANS", "used WRAP!"), S(1.2, "Enemy EKANS", "used WRAP!"),
       S(2.0, "Enemy EKANS's", "attack continues!"), S(2.2, "Enemy EKANS's", "attack continues!")]
hs = parse_battles(seq)
assert [(h.move, h.trap_cont) for h in hs] == [("WRAP", False), ("WRAP", True)], [(h.move, h.trap_cont) for h in hs]
print("Ligotage ok")

# Puissance (Focus Energy) : à cause d'un bug du jeu, les critiques de l'attaquant deviennent 4 fois plus rares
seq = [S(0.0, "Wild MANKEY", "appeared!"), S(1.0, "Enemy MANKEY", "used FOCUS ENERGY!"),
       S(1.4, "Enemy MANKEY's", "getting pumped!"), S(2.0, "A", "used TACKLE!"),
       S(3.0, "Enemy MANKEY", "used KARATE CHOP!"), S(4.0, "Wild PIDGEY", "appeared!"),
       S(5.0, "Enemy PIDGEY", "used GUST!")]
assert [(h.move, h.focus) for h in parse_battles(seq)] == [("FOCUS_ENERGY", False), ("TACKLE", False),
                                                     ("KARATE_CHOP", True), ("GUST", False)]
print("Puissance ok")

# « It doesn't affect » : pas de dégâts, pas de message de critique possible
seq = [S(0.0, "Wild DIGLETT", "appeared!"), S(1.0, "Enemy DIGLETT", "used SCRATCH!"),
       S(2.0, "A", "used THUNDERSHOCK!"), S(2.6, "It doesn't", "affect Enemy DIGLETT!")]
assert [(h.move, h.no_effect) for h in parse_battles(seq)] == [("SCRATCH", False), ("THUNDERSHOCK", True)]
print("sans effet ok")
