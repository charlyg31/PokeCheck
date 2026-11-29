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
