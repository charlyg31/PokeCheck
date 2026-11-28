"""Extrait les données Gen 1 des désassemblages pret/pokered et pret/pokeyellow.

Usage : python tools/extract_pokered.py chemin/pokered chemin/pokeyellow [chemin/pokered-fr]
Produit pokecheck/data/gen1.json
"""
import json
import os
import re
import sys

FR_NAMES = """Bulbizarre Herbizarre Florizarre Salamèche Reptincel Dracaufeu Carapuce Carabaffe Tortank Chenipan
Chrysacier Papilusion Aspicot Coconfort Dardargnan Roucool Roucoups Roucarnage Rattata Rattatac Piafabec
Rapasdepic Abo Arbok Pikachu Raichu Sabelette Sablaireau Nidoran♀ Nidorina Nidoqueen Nidoran♂ Nidorino
Nidoking Mélofée Mélodelfe Goupix Feunard Rondoudou Grodoudou Nosferapti Nosferalto Mystherbe Ortide
Rafflesia Paras Parasect Mimitoss Aéromite Taupiqueur Triopikeur Miaouss Persian Psykokwak Akwakwak
Férosinge Colossinge Caninos Arcanin Ptitard Têtarte Tartard Abra Kadabra Alakazam Machoc Machopeur
Mackogneur Chétiflor Boustiflor Empiflor Tentacool Tentacruel Racaillou Gravalanch Grolem Ponyta Galopa
Ramoloss Flagadoss Magnéti Magnéton Canarticho Doduo Dodrio Otaria Lamantine Tadmorv Grotadmorv Kokiyas
Crustabri Fantominus Spectrum Ectoplasma Onix Soporifik Hypnomade Krabby Krabboss Voltorbe Électrode
Noeunoeuf Noadkoko Osselait Ossatueur Kicklee Tygnon Excelangue Smogo Smogogo Rhinocorne Rhinoféros
Leveinard Saquedeneu Kangourex Hypotrempe Hypocéan Poissirène Poissoroy Stari Staross M.Mime Insécateur
Lippoutou Élektek Magmar Scarabrute Tauros Magicarpe Léviator Lokhlass Métamorph Évoli Aquali Voltali
Pyroli Porygon Amonita Amonistar Kabuto Kabutops Ptéra Ronflex Artikodin Électhor Sulfura Minidraco Draco
Dracolosse Mewtwo Mew""".split()
FR_NAMES[FR_NAMES.index("M.Mime")] = "M. Mime"
assert len(FR_NAMES) == 151, len(FR_NAMES)

TYPE_FR = {"NORMAL": "Normal", "FIGHTING": "Combat", "FLYING": "Vol", "POISON": "Poison", "GROUND": "Sol",
           "ROCK": "Roche", "BIRD": "Oiseau", "BUG": "Insecte", "GHOST": "Spectre", "FIRE": "Feu",
           "WATER": "Eau", "GRASS": "Plante", "ELECTRIC": "Électrik", "PSYCHIC_TYPE": "Psy", "ICE": "Glace",
           "DRAGON": "Dragon"}
SPECIAL_TYPES = {"FIRE", "WATER", "GRASS", "ELECTRIC", "PSYCHIC_TYPE", "ICE", "DRAGON"}


def read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        return f.read()


def pretty_map(const):
    words = const.split("_")
    out = []
    for w in words:
        if re.fullmatch(r"B?\d+F", w):
            out.append(w)
        elif w == "SS":
            out.append("S.S.")
        else:
            out.append(w.capitalize())
    return " ".join(out).replace("Pokemon", "Pokémon")


def species(red):
    dex = {}
    for m in re.finditer(r"const DEX_(\w+)\s*;\s*(\d+)", read(red, "constants/pokedex_constants.asm")):
        dex[m.group(1)] = int(m.group(2))
    out = {}
    base_dir = os.path.join(red, "data/pokemon/base_stats")
    for fn in sorted(os.listdir(base_dir)):
        txt = read(base_dir, fn)
        name = re.search(r"db DEX_(\w+)", txt).group(1)
        nums = re.search(r"db\s+(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)\s*\n\s*;\s*hp", txt)
        types = re.search(r"db (\w+), (\w+) ; type", txt)
        catch = int(re.search(r"db (\d+) ; catch rate", txt).group(1))
        n = dex[name]
        t1, t2 = types.group(1), types.group(2)
        out[name] = {"dex": n, "fr": FR_NAMES[n - 1], "en": name.replace("_", " ").title().replace("Nidoran F", "Nidoran♀").replace("Nidoran M", "Nidoran♂").replace("Mr Mime", "Mr. Mime").replace("Farfetchd", "Farfetch'd"),
                     "base": [int(nums.group(i)) for i in range(1, 6)], "types": [t1, t2], "catch": catch}
    assert len(out) == 151, len(out)
    return out


def moves(red):
    names = re.findall(r'li "([^"]+)"', read(red, "data/moves/names.asm"))
    rows = re.findall(r"^\s*move (\w+),\s*(\w+),\s*(\d+),\s*(\w+),\s*(\d+),\s*(\d+)",
                      read(red, "data/moves/moves.asm"), re.M)
    out = {}
    high = re.findall(r"db (\w+)", read(red, "data/battle/critical_hit_moves.asm"))
    for i, (const, effect, power, typ, acc, pp) in enumerate(rows):
        out[const] = {"id": i + 1, "name": names[i].title(), "effect": effect, "power": int(power), "type": typ,
                      "acc": int(acc), "pp": int(pp), "special": typ in SPECIAL_TYPES, "high_crit": const in high}
    return out


def type_chart(red):
    vals = {"SUPER_EFFECTIVE": 20, "NOT_VERY_EFFECTIVE": 5, "NO_EFFECT": 0}
    return [[a, d, vals[e]] for a, d, e in
            re.findall(r"db (\w+),\s+(\w+),\s+(\w+)", read(red, "data/types/type_matchups.asm")) if e in vals]


def parse_wild_block(lines, version):
    """Retourne les lignes 'db niveau, ESPÈCE' actives pour la version."""
    out, active = [], True
    for ln in lines:
        s = ln.strip()
        m = re.match(r"IF DEF\(_(\w+)\)", s)
        if m:
            active = m.group(1) == version
            continue
        if s == "ENDC":
            active = True
            continue
        m = re.match(r"db\s+(\d+),\s*(\w+)", s)
        if m and active:
            out.append([int(m.group(1)), m.group(2)])
    return out


def wild(root, version):
    ptrs = re.findall(r"dw (\w+WildMons)[ \t]*(?:;[ \t]*(\w+))?", read(root, "data/wild/grass_water.asm"))
    labels = {}
    for label, mapc in ptrs:
        if label == "NothingWildMons":
            continue
        if mapc and mapc.isupper():
            name = pretty_map(mapc)
        else:
            name = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z][a-z])", " ", label[:-8])
            name = name.replace("Pokemon", "Pokémon").replace("Mt Moon", "Mt. Moon")
        if name not in labels.setdefault(label, []):
            labels[label].append(name)
    files = {}
    mdir = os.path.join(root, "data/wild/maps")
    for fn in os.listdir(mdir):
        txt = read(mdir, fn)
        m = re.match(r"\s*(\w+WildMons):", txt)
        if m:
            files[m.group(1)] = txt
    out = {}
    for label, maps in labels.items():
        txt = files.get(label)
        if not txt:
            continue
        g = re.search(r"def_grass_wildmons (\d+)(.*?)end_grass_wildmons", txt, re.S)
        w = re.search(r"def_water_wildmons (\d+)(.*?)end_water_wildmons", txt, re.S)
        entry = {"maps": maps}
        for key, mm in (("grass", g), ("water", w)):
            rate = int(mm.group(1)) if mm else 0
            slots = parse_wild_block(mm.group(2).splitlines(), version) if mm else []
            if rate and len(slots) == 10:
                entry[key] = {"rate": rate, "slots": slots}
        if "grass" in entry or "water" in entry:
            out[" / ".join(maps)] = entry
    return out


def fishing(root):
    out = [[5, "MAGIKARP"]]           # Canne
    for fn in ("data/wild/good_rod.asm", "data/wild/super_rod.asm"):
        try:
            txt = read(root, fn)
        except OSError:
            continue
        for lv, spc in re.findall(r"db\s+(\d+),\s*(\w+)", txt):
            if [int(lv), spc] not in out:
                out.append([int(lv), spc])
    return out


# Combats fixes (pas dans les tables de rencontres)
STATIC = [[30, "SNORLAX"], [50, "ARTICUNO"], [50, "ZAPDOS"], [50, "MOLTRES"], [70, "MEWTWO"],
          [40, "VOLTORB"], [43, "ELECTRODE"], [30, "MAROWAK"]]


def main():
    red, yellow = sys.argv[1], sys.argv[2]
    fr = sys.argv[3] if len(sys.argv) > 3 else None
    data = {
        "source": "pret/pokered + pret/pokeyellow + einstein95/pokered-fr",
        "types_fr": TYPE_FR,
        "species": species(red),
        "moves": moves(red),
        "type_chart": type_chart(red),
        "encounter_slots": [51, 51, 39, 25, 25, 25, 13, 13, 11, 3],
        "wild": {"red": wild(red, "RED"), "blue": wild(red, "BLUE"), "yellow": wild(yellow, "YELLOW")},
        "fishing": {"red": fishing(red), "blue": fishing(red), "yellow": fishing(yellow)},
        "static": STATIC,
    }
    if fr:
        names_fr = re.findall(r'li "([^"]+)"', read(fr, "data/moves/names.asm"))
        for key, mv in data["moves"].items():
            mv["fr"] = names_fr[mv["id"] - 1]
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "..", "pokecheck", "data", "gen1.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("ok", out, {k: len(v) for k, v in data["wild"].items()}, len(data["moves"]))


if __name__ == "__main__":
    main()
