"""La relation de corrélation du RNG reproduit les listes publiées de DV sauvages possibles."""
import sys
sys.path.insert(0, ".")
from pokecheck.core import gen1 as g

# nombre de combinaisons possibles = 256 x (taux + 6) en Rouge/Bleu, 256 x (taux + 7) en Jaune
for ver, rate, expected in [("red", 10, 4096), ("red", 25, 7936), ("red", 30, 9216), ("yellow", 3, 2560),
                            ("yellow", 25, 8192)]:
    n = sum(g.wild_dv_possible((a, d, s, c), rate, ver)
            for a in range(16) for d in range(16) for s in range(16) for c in range(16))
    assert n == expected, (ver, rate, n)
# premières entrées de la liste publiée Rouge/Bleu taux 10 : 0/0/4/4 … 0/0/4/8, 0/0/9/9 …
for dv in [(0, 0, 4, 4), (0, 0, 4, 8), (0, 0, 9, 9), (0, 0, 15, 3), (0, 1, 4, 9)]:
    assert g.wild_dv_possible(dv, 10, "red"), dv
for dv in [(0, 0, 4, 3), (0, 0, 4, 9), (15, 15, 15, 15)]:
    assert not g.wild_dv_possible(dv, 10, "red"), dv
assert not g.wild_dv_possible((15, 15, 15, 15), 25, "red")      # 15/15/15/15 impossible en sauvage
print("corrélation des DV sauvages : OK (listes Rouge/Bleu et Jaune reproduites)")
# exemple : Nidoran♂ de la Route 22 (taux 25)
print(sorted(g.wild_rates("NIDORAN_M", 3, ("red",))), g.wild_dv_possible((15, 14, 15, 15), 25, "red"))
