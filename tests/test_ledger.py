"""Expérience, niveaux et vitamines : ce qui ne revient jamais en arrière."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core import gen1 as g
from pokecheck.core.battle_check import parse_battles
from pokecheck.core.ledger import check_ledger, exp_for_level, possible_gains, read_ledger

# courbes d'expérience (valeurs connues du jeu)
assert exp_for_level("NIDORAN_M", 5) == 135 and exp_for_level("RATTATA", 10) == 1000
assert exp_for_level("CHANSEY", 100) == 800000 and exp_for_level("DRATINI", 100) == 1250000
# gain d'un K.O. : base 53 (Chenipan) niveau 7 / 7 = 53, x1,5 contre un dresseur = 79
assert 79 in possible_gains("CATERPIE", 7, trainer=True) and 53 in possible_gains("CATERPIE", 7, trainer=False)


def S(t, l1="", l2="", lv=None, sp=None, e_lv=None, hud="A", pm=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud=hud, p_lv=lv, p_species=sp, e_lv=e_lv, p_hp=None, p_max=pm,
                           p_bar=None, e_bar=None)


def battle(t, lv, enemy="PIDGEY", e_lv=9, pts=None, sp="NIDORAN_M", pm="auto"):
    pm = 12 + 2 * lv if pm == "auto" else pm             # PV max qui montent avec le niveau
    out = [S(t, f"Wild {enemy}", "appeared!", e_lv=e_lv)]
    out += [S(t + 1 + 0.2 * k, "A", "used TACKLE!", lv=lv, sp=sp, e_lv=e_lv, pm=pm) for k in range(4)]
    out += [S(t + 3, f"Enemy {enemy}", "fainted!", lv=lv, sp=sp, e_lv=e_lv, pm=pm)]
    if pts is not None:
        out += [S(t + 4, "A gained", "", lv=lv, sp=sp, pm=pm),
                S(t + 4.4, "A gained", f"{pts} EXP. Points!", lv=lv, sp=sp, pm=pm)]
    return out


# 1) niveau qui redescend puis remonte niveau par niveau : retour en arrière du jeu
seq = battle(100, 12) + battle(200, 13) + battle(300, 12) + battle(400, 13) + battle(500, 14)
F = check_ledger(read_ledger(seq, parse_battles(seq)))
assert [f.kind for f in F] == ["level_rollback"], [(f.kind, f.detail) for f in F]
print("niveau qui redescend ok :", F[0].detail[:90])

# 1b) niveau mal lu tout un combat (13 lu 18, mêmes PV max) : pas un retour en arrière
seq = battle(100, 12) + battle(200, 13) + battle(300, 18, pm=12 + 2 * 13) + battle(400, 13) + battle(500, 14)
assert not check_ledger(read_ledger(seq, parse_battles(seq)))
# sans PV max lisibles : un niveau plus haut vu une seule fois ne suffit pas
seq = battle(100, 12, pm=None) + battle(200, 18, pm=None) + battle(300, 12, pm=None)
assert not check_ledger(read_ledger(seq, parse_battles(seq)))
print("niveau mal lu ok")

# 2) deux « A » de la même espèce qui alternent (12, 8, 12, 8) : deux Pokémon, pas un retour en arrière
seq = battle(100, 12, pm=40) + battle(200, 8, pm=27) + battle(300, 12, pm=40) + battle(400, 8, pm=27)
assert not check_ledger(read_ledger(seq, parse_battles(seq)))
print("deux Pokémon du même nom ok")

# 3) expérience perdue : niveau 10 (560 points), +62 +62 +62 (Roucool niv. 9 : 55*9//7 = 70… on prend le vrai
#    nombre) — assez pour le niveau 11 (742), mais encore niveau 10 ensuite
gain = 55 * 9 // 7
need = exp_for_level("NIDORAN_M", 11) - exp_for_level("NIDORAN_M", 10)
k = need // gain + 1
seq = battle(100, 10)
for i in range(k):
    seq += battle(200 + 50 * i, 10, pts=gain)
seq += battle(200 + 50 * k, 10)
F = check_ledger(read_ledger(seq, parse_battles(seq)))
assert any(f.kind == "exp_rollback" for f in F), [(f.kind, f.detail) for f in F]
print("expérience perdue ok :", [f.detail[:100] for f in F if f.kind == "exp_rollback"][0])

# 4) même chose avec le passage au niveau 11 : tout va bien ; et un nombre mal lu (hors formule) ne compte pas
seq = battle(100, 10)
for i in range(k):
    seq += battle(200 + 50 * i, 10, pts=gain)
seq += battle(200 + 50 * k, 11) + battle(1000, 11, pts=9999)
led = read_ledger(seq, parse_battles(seq))
assert not check_ledger(led), [(f.kind, f.detail) for f in check_ledger(led)]
assert [ok for _t, _n, p, ok, _f in led.gains if p == 9999] == [False]
print("expérience cohérente ok,", sum(x[3] for x in led.gains), "gains vérifiés par la formule")

# 4b) un Carapuce « A » qui gagne de l'EXP ne compte pas pour le Nidoran « A » ; et le niveau lu juste après un
#     gain (avant « grew to level ») ne compte pas
seq = battle(100, 10)
for i in range(k - 1):                       # le Carapuce, lui, reste sous le niveau 11 : rien d'anormal
    seq += battle(200 + 50 * i, 10, pts=gain, sp="SQUIRTLE")
seq += battle(200 + 50 * (k - 1), 10) + battle(300 + 50 * k, 10, pts=gain)
seq += battle(330 + 50 * k, 10, pts=gain) + [S(334.5 + 50 * k + 0.2 * j, "A", "used TACKLE!", lv=10, sp="NIDORAN_M")
                                             for j in range(4)]
F = check_ledger(read_ledger(seq, parse_battles(seq)))
assert not F, [(f.kind, f.detail) for f in F]
print("EXP d'un autre « A » ok")

# 5) vitamines (anglais et français)
seq = [S(10, "A's", ""), S(10.4, "A's", "ATTACK rose."), S(20, "FOR de", "A"), S(20.6, "A", "augmente.")]
led = read_ledger(seq)
assert [(n, s_) for _t, n, s_ in led.vitamins] == [("A", "atk"), ("A", "atk")], led.vitamins
print("vitamines ok")

# 6) les vitamines comptent dans la vérification des stats
from pokecheck.core.gbscreen import ScreenEvent
from pokecheck.core.screen_analysis import analyze_events
st = g.calc_stats("NIDORAN_M", 12, (8, 8, 8, 8), (0, 2560 * 3, 0, 0, 0))     # 3 Protéines
box = {k_: v for k_, v in st.items() if k_ != "hp"}
ev = [ScreenEvent(200, "level", {"name": "A", "num": 12, "hud": "A"}), ScreenEvent(201, "levelup_box", {"stats": box})]
vit = [S(50 + 10 * i, "A's", "ATTACK rose.") for i in range(3)]
pre = [S(40 + 10 * i, "A's", "") for i in range(3)]
base = battle(150, 11)
with_vit = sorted(pre + vit + base, key=lambda x: x.t)
r1 = analyze_events(ev, ("red", "blue"), 400, with_vit)
r0 = analyze_events(ev, ("red", "blue"), 400, base)
k1 = {f.kind for f in r1.findings}
k0 = {f.kind for f in r0.findings}
assert "dv_impossible" not in k1 and "dv_needs_statexp" not in k1, k1
assert "dv_needs_statexp" in k0 or "dv_impossible" in k0, k0
print("stats avec vitamines ok")
