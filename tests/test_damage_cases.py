"""Fausses alertes de dégâts vues sur une vraie run (barre adverse pas relue, stats d'un niveau plus bas)."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck.core import gen1 as g
from pokecheck.core.battle_check import parse_battles, check_hits


def S(t, l1, l2="", hud="N", p_lv=None, p_hp=None, e_bar=None, e_lv=None):
    return SimpleNamespace(t=t, l1=l1, l2=l2, hud=hud, p_lv=p_lv, p_hp=p_hp, e_bar=e_bar, e_lv=e_lv)


st10 = g.calc_stats("NIDORAN_M", 10, (12, 10, 11, 10))
obs = {"N": [(100, 10, st10, "NIDORAN_M")]}

# 1) barre lue au combat précédent, jamais relue ensuite : pas « impossible »
seq = [S(200, "Wild CATERPIE", "appeared!", p_lv=10, e_lv=4, e_bar=48), S(200.2, "", "", p_lv=10, e_bar=48),
       S(205, "Wild WEEDLE", "appeared!", p_lv=10, e_lv=4),
       S(207, "N", "used HORN ATTACK!", p_lv=10), S(208, "", "", p_lv=10), S(209, "", "", p_lv=10),
       S(212, "Enemy WEEDLE", "used STRING SHOT!", p_lv=10)]
hits = parse_battles(seq)
F = check_hits(hits, obs)
assert not [f for f in F if f.kind == "auto_damage_impossible"], [f.detail for f in F]

# 2) barre relue mais restée pleine (coup qui touche = au moins 1 pixel) : barre pas relue, pas « impossible »
seq = [S(300, "Wild WEEDLE", "appeared!", p_lv=10, e_lv=4, e_bar=48), S(300.2, "", "", p_lv=10, e_bar=48),
       S(302, "N", "used HORN ATTACK!", p_lv=10, e_bar=48), S(302.6, "", "", p_lv=10, e_bar=48),
       S(302.8, "", "", p_lv=10, e_bar=48), S(306, "Enemy WEEDLE", "used STRING SHOT!", p_lv=10, e_bar=48)]
F = check_hits(parse_battles(seq), obs)
assert not [f for f in F if f.kind == "auto_damage_impossible"], [f.detail for f in F]

# 3) N niveau 18 (stats lues au niveau 10) frappé par un Roucoups : stats inconnues, pas « impossible »
seq = [S(400, "Wild PIDGEOTTO", "appeared!", p_lv=18, e_lv=17, p_hp=59), S(400.2, "", "", p_lv=18, p_hp=59),
       S(402, "Enemy PIDGEOTTO", "used QUICK ATTACK!", p_lv=18, p_hp=59), S(402.6, "", "", p_lv=18, p_hp=51),
       S(402.8, "", "", p_lv=18, p_hp=51), S(406, "N", "used HORN ATTACK!", p_lv=18, p_hp=51)]
F = check_hits(parse_battles(seq), obs)
assert not [f for f in F if f.kind == "auto_damage_impossible"], [f.detail for f in F]

# 4) vraie anomalie au bon niveau : toujours signalée
es = g.calc_stats("WEEDLE", 4, (8, 8, 8, 8))
seq = [S(500, "Wild WEEDLE", "appeared!", p_lv=10, e_lv=4, e_bar=48), S(500.2, "", "", p_lv=10, e_bar=48),
       S(502, "N", "used HORN ATTACK!", p_lv=10, e_bar=48), S(502.6, "", "", p_lv=10, e_bar=46),
       S(502.8, "", "", p_lv=10, e_bar=46), S(506, "Enemy WEEDLE", "used STRING SHOT!", p_lv=10, e_bar=46)]
F = check_hits(parse_battles(seq), obs)
assert [f for f in F if f.kind == "auto_damage_impossible"], "un Horn Attack qui n'enlève que 2 px doit être signalé"
print("ok")
