import sys; sys.path.insert(0, ".")
from pokecheck.core import gen1 as g
assert g.calc_stats("MEW", 100, (15,15,15,15), (65535,)*5) == {"hp":403,"atk":298,"def":298,"spd":298,"spc":298}
# solveur : Nidoran♂ DV 15/14/13/12, quelques KO
dvs=(15,14,13,12); kos=[]; obs=[]
for lvl, ko in [(4,"RATTATA"),(5,"PIDGEY"),(6,"SPEAROW"),(8,"RATTATA"),(10,"GEODUDE"),(12,"ZUBAT")]:
    kos.append((ko,1)); se=g.statexp_from_kos(kos)
    obs.append(g.StatObservation(lvl, g.calc_stats("NIDORAN_M", lvl, dvs, se), se))
r=g.solve_dvs("NIDORAN_M", obs); print("candidats", len(r.candidates), r.per_stat)
assert (15,14,13,12) in [tuple(c) for c in r.candidates]
bad=list(obs); bad[3]=g.StatObservation(8, dict(obs[3].stats, atk=obs[3].stats["atk"]+3), obs[3].statexp)
print("impossible:", g.solve_dvs("NIDORAN_M", bad).impossible_at)
# rencontres
print(g.encounter_finding("red","Route 22","NIDORAN_M",3)[0].detail)
print(g.encounter_finding("blue","Route 24","ODDISH",12)[0].title)
# crit : vitesse de base 40 normal / Tranche
print(g.crit_chance(40), g.crit_chance(40, True), g.crit_chance(130, True), g.crit_chance(100, True, True))
# dégâts : Nidoking niv 30 Thunderbolt sur Starmie dresseur
att=g.Side("NIDOKING",30,80,70,60); st=g.calc_stats("STARMIE",30,g.TRAINER_DVS)
de=g.Side("STARMIE",30,st["atk"],st["def"],st["spc"])
t=g.damage_table(att,de,"THUNDERBOLT"); vals=sorted(set(t.values())); print("dégâts", vals[0], vals[-1])
print(g.damage_finding(att,de,"THUNDERBOLT",vals[3],None)[0].detail)
print(g.damage_finding(att,de,"THUNDERBOLT",999,False)[0].title)
