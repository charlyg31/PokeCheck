"""Langues du site : français (langue de l'analyse) et anglais.

L'analyse écrit ses constats en français et les résultats déjà calculés sont gardés tels quels : pour le site en
anglais, `en()` traduit ces textes à l'aide des modèles ci-dessous (un modèle par phrase produite par l'analyse,
les {champs} sont repris et traduits à leur tour). Un texte inconnu est découpé en phrases ; une phrase sans
modèle reste en français.

Quand une phrase de l'analyse change, mettre son modèle à jour ici (tests/test_i18n.py signale les oublis).
"""
from __future__ import annotations

import re
import string
from functools import lru_cache

LANGS = ("fr", "en")
_cur = "fr"


def set_lang(lang: str) -> None:
    global _cur
    _cur = lang if lang in LANGS else "fr"


def lang() -> str:
    return _cur


def t(fr: str, en_: str) -> str:
    """Texte de l'interface dans la langue en cours."""
    return en_ if _cur == "en" else fr


def tx(text: str) -> str:
    """Texte produit par l'analyse, dans la langue en cours."""
    return en(text) if _cur == "en" else (text or "")


# --------------------------------------------------------------------------
# noms
# --------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _species():
    from .core import gen1
    sp = gen1.data()["species"]
    return {v["fr"]: v["en"] for v in sp.values() if v.get("fr") and v.get("en")}


@lru_cache(maxsize=1)
def _species_re():
    names = sorted(_species(), key=len, reverse=True)
    return re.compile(r"(?<![\wÀ-ÿ])(" + "|".join(re.escape(n) for n in names) + r")(?![\wÀ-ÿ])")


STATS = {"PV": "HP", "Attaque": "Attack", "Défense": "Defense", "Vitesse": "Speed", "Spécial": "Special"}
VERSIONS = {"Rouge": "Red", "Bleu": "Blue", "Jaune": "Yellow"}
LEVEL_WORDS = {"bonne": "good", "moyenne": "fair", "faible": "poor"}
SIGNALS = {"saut de webcam": "webcam jump", "changement brusque du jeu": "sudden game change",
           "déplacement de l'overlay": "overlay movement", "coupure audio": "audio cut",
           "images manquantes": "missing frames", "changement de netteté/encodage": "sharpness/encoding change",
           "image figée": "frozen picture", "saut de volume": "volume jump"}


def _names(s: str) -> str:
    """Noms d'espèces (français -> anglais), « niv. » -> « lv. », guillemets."""
    s = _species_re().sub(lambda m: _species()[m.group(1)], s)
    s = re.sub(r"\bniv\. ", "lv. ", s)
    s = re.sub(r"\bniveau (\d+) à ", r"level \1 at ", s)
    return s.replace(", lu à l'écran)", ", read on screen)")


def _stats(s: str) -> str:
    return _names(re.sub(r"\b(PV|Attaque|Défense|Vitesse|Spécial)\b", lambda m: STATS[m.group(1)], s))


def _versions(s: str) -> str:
    return re.sub(r"\b(Rouge|Bleu|Jaune)\b", lambda m: VERSIONS[m.group(1)], s)


def _who(s: str) -> str:
    """« Coup de X sur Y » des titres de dégâts."""
    m = re.fullmatch(r"(.+?) de (.+?) sur (.+)", s)
    if m:
        return f"{m.group(1)} by {_names(m.group(2))} on {_names(m.group(3))}"
    m = re.fullmatch(r"(.+?) de (.+)", s)
    if m:
        return f"{m.group(1)} from {_names(m.group(2))}"
    m = re.fullmatch(r"(.+?) sur (.+)", s)
    if m:
        return f"{m.group(1)} on {_names(m.group(2))}"
    return _names(s)


def _rolls(s: str) -> str:
    return s.replace("critique", "critical").replace(" ; ", "; ")


def _attacker(s: str) -> str:
    m = re.fullmatch(r"(.+) adverse", s)
    if m:
        return "Enemy " + _names(m.group(1))
    return "player" if s == "joueur" else s


def _hit(s: str) -> str:
    s = s.replace(" — critique", " — critical hit").replace(" — raté", " — missed")
    s = re.sub(r"\(barre (\d+) → (\d+) px\)", r"(bar \1 → \2 px)", s)
    return re.sub(r"\((\d+) → (\d+) PV\)", r"(\1 → \2 HP)", s)


def _map(table):
    return lambda s: table.get(s, s)


def _plural_days(s):
    return s


# --------------------------------------------------------------------------
# modèles
# --------------------------------------------------------------------------
_RULES: list = []
_END = r"(?<!niv)(?<!Prof)(?<!Mr)(?<!\bM)\. [A-ZÀ-Ý0-9«¥x]"          # fin de phrase (pas « niv. 5 » ni « Prof. Chen »)


def _compile(fr_tpl: str):
    pat = ""
    for lit, field, _spec, _conv in string.Formatter().parse(fr_tpl):
        pat += re.escape(lit)
        if field is not None:
            # un champ ne déborde pas sur la phrase suivante, sauf {body} (texte entier déjà construit)
            pat += f"(?P<{field}>.*?)" if field == "body" else f"(?P<{field}>(?:(?!{_END}).)*?)"
    return re.compile(pat + r"\Z", re.S)


def R(fr_tpl: str, en_tpl: str, **conv) -> None:
    _RULES.append((fr_tpl, _compile(fr_tpl), en_tpl, conv))


T = lambda s: en(s)            # champ qui contient lui-même une phrase à traduire
N = _names
ST = _stats

# ---- suffixes ajoutés après coup (hors de la run, bords de la vidéo, lecture douteuse)
R("{x} (avant la run)", "{x} (before the run)", x=T)
R("{x} (après la run)", "{x} (after the run)", x=T)
R("{x} (début de la vidéo)", "{x} (start of the video)", x=T)
R("{x} (fin de la vidéo)", "{x} (end of the video)", x=T)
R("{body} Situé {w} la run ({a} – {b}) : sans effet sur le résultat.",
  "{body} Located {w} the run ({a} – {b}): no effect on the result.", body=T,
  w=_map({"avant": "before", "après": "after"}))
R("Situé {w} la run ({a} – {b}) : sans effet sur le résultat.",
  "Located {w} the run ({a} – {b}): no effect on the result.", w=_map({"avant": "before", "après": "after"}))
R("Dégâts incohérents (lecture douteuse) : {x}", "Inconsistent damage (doubtful reading): {x}", x=_who)

# ---- journal de lecture
R("Rencontre : {x}", "Encounter: {x}", x=N)
R("K.O. : {x} (par {y})", "KO: {x} (by {y})", x=N)
R("K.O. : {x}", "KO: {x}", x=N)
R("{x} monte au niveau {n}", "{x} grew to level {n}", x=N)
R("Stats au level up : {s} (lecture incomplète, ignorée)", "Stats at level up: {s} (incomplete reading, ignored)", s=ST)
R("Stats au level up : {s}", "Stats at level up: {s}", s=ST)
R("Résumé : {x} (n° {d}) niv. {lv} — {s}", "Summary: {x} (#{d}) lv. {lv} — {s}", x=N, s=ST)
R("IGT affiché : {v}", "IGT shown: {v}")
R("Attaque : {w} utilise {m}", "Attack: {w} uses {m}", w=_attacker, m=_hit)
R("EXP : {n} +{p} (nombre lu non vérifié)", "EXP: {n} +{p} (number read but not verified)")
R("EXP : {n} +{p}", "EXP: {n} +{p}")
R("Multi Exp utilisé : pas de comptabilité de l'expérience", "Exp. All used: no experience bookkeeping")
R("Surnom « {n} » = {c}", "Nickname “{n}” = {c}", c=N)
R("Vitamine : {n} +{s} (2560 points de stat exp)", "Vitamin: {n} +{s} (2560 stat exp points)", s=ST)

# ---- audio
R("Pas de piste audio", "No audio track")
R("Longs passages muets", "Long silent stretches")
R("Silence complet : {x}. Souvent un passage coupé pour droits d'auteur (Twitch).",
  "Complete silence: {x}. Often a part muted for copyright (Twitch).")
R("Micro-coupures audio très fréquentes", "Very frequent audio micro-cuts")
R("{n} coupures nettes du son ({h} par heure) : c'est le traitement du son de la capture (porte de bruit qui coupe "
  "les silences), pas un montage. Elles ne sont pas utilisées pour chercher des coupures.",
  "{n} clean audio cuts ({h} per hour): this is the capture's audio processing (a noise gate cutting silences), "
  "not editing. They are not used to look for cuts.")
R("Micro-coupures audio", "Audio micro-cuts")
R("{n} coupure(s) nette(s) du son (silence parfait de 20 ms à 10 s). Croisées avec la vidéo dans « Coupure probable ».",
  "{n} clean audio cut(s) (perfect silence from 20 ms to 10 s). Cross-checked with the video in “Probable cut”.")
R("Sauts de volume brusques", "Sudden volume jumps")
R("{n} saut(s) de volume net(s). Utilisés seulement en croisement avec la vidéo.",
  "{n} sharp volume jump(s). Only used when cross-checked with the video.")
R("Décalage son/image", "Audio/video offset")
R("Décalage mesuré sur {n} tranches de 2 minutes : {ms} ms (+ : le son arrive après l'image). Il doit rester le même "
  "tout au long d'un enregistrement continu.",
  "Offset measured over {n} 2-minute slices: {ms} ms (+: the sound comes after the picture). It should stay the "
  "same throughout a continuous recording.")
R("Le décalage son/image change d'un coup", "The audio/video offset suddenly changes")
R("{a} ms avant, {b} ms après, changement entre {t0} et {t1}. Un enregistrement continu garde le même décalage : un "
  "changement net trahit des morceaux de sessions d'enregistrement différentes recollés entre ces deux instants (ou "
  "un stream qui s'est resynchronisé). À croiser avec les autres indices.",
  "{a} ms before, {b} ms after, change between {t0} and {t1}. A continuous recording keeps the same offset: a sharp "
  "change betrays pieces of different recording sessions joined between these two moments (or a stream that "
  "resynced). Cross-check with the other clues.")
R("Durées audio et vidéo différentes", "Different audio and video lengths")
R("Audio : {a} / vidéo : {b}. Ça arrive avec certains enregistrements, mais aussi quand une vidéo a été montée.",
  "Audio: {a} / video: {b}. This happens with some recordings, but also when a video was edited.")
R("Analyse audio impossible", "Audio analysis impossible")

# ---- dégâts
R("Vérification des dégâts non concluante", "Damage check inconclusive")
R("{a} coups sur {b} ne collent pas aux formules du jeu : bien trop pour une triche, c'est la lecture de l'écran qui "
  "se trompe sur cette vidéo (cadrage, palette, résolution). Ces coups sont gardés en info, sans valeur de preuve.",
  "{a} hits out of {b} don't fit the game's formulas: far too many for cheating, the screen reading is wrong on this "
  "video (framing, palette, resolution). These hits are kept as info, with no value as evidence.")
R("Dégâts vérifiés automatiquement", "Damage checked automatically")
R("{a} coup(s) vérifié(s) à partir de l'écran, {b} impossible(s).", "{a} hit(s) checked from the screen, {b} impossible.")
R("Dégâts impossibles : {x}", "Impossible damage: {x}", x=_who)
R("Dégâts possibles : {x}", "Possible damage: {x}", x=_who)
R("Dégâts au K.O. : {x}", "Damage on a KO: {x}", x=_who)
_CRIT = _map({" sur un coup critique": " on a critical hit", "": ""})
R("Lu à l'écran à {t} : {o} PV perdus ({a} → {b}){c}, mais le jeu ne peut infliger que {lo}-{hi} dans cette "
  "situation. Tous les DV adverses, les boosts de badge et une baisse de stat non lue ont été testés. À vérifier "
  "image par image.",
  "Read on screen at {t}: {o} HP lost ({a} → {b}){c}, but the game can only deal {lo}-{hi} in this situation. Every "
  "enemy DV, badge boosts and an unread stat drop were tested. Check frame by frame.", c=_CRIT)
R("Lu à l'écran à {t} : la barre de PV adverse passe de 48 à {px} pixels{c}, ce qu'aucun DV adverse ni jet de "
  "dégâts ne permet, même avec une baisse de stat non lue. À vérifier image par image.",
  "Read on screen at {t}: the enemy HP bar goes from 48 to {px} pixels{c}, which no enemy DV or damage roll allows, "
  "even with an unread stat drop. Check frame by frame.", c=_CRIT)
R("Lu à l'écran à {t} : {o} PV perdus ({a} → {b}){c}, mais le jeu ne peut infliger que {lo}-{hi} dans cette "
  "situation. La barre de PV n'a pas confirmé la lecture, et {l} PV (un chiffre manqué) donnerait des dégâts normaux.",
  "Read on screen at {t}: {o} HP lost ({a} → {b}){c}, but the game can only deal {lo}-{hi} in this situation. The HP "
  "bar didn't confirm the reading, and {l} HP (a missed digit) would give normal damage.", c=_CRIT)
R("{o} dégâts → jet(s) {r} ({n}/39). Possibles : {x}.", "{o} damage → roll(s) {r} ({n}/39). Possible: {x}.", x=_rolls)
R("{o} dégâts observés, mais le calcul du jeu donne : {x}. Vérifie les stats, les niveaux de stats (+/-), les badges, "
  "Protection/Mur Lumière ; si tout est juste, la run est modifiée.",
  "{o} damage observed, but the game's formula gives: {x}. Check the stats, stat stages (+/-), badges, Reflect/Light "
  "Screen; if everything is right, the run is modified.", x=_rolls)
R("{o} PV perdus (K.O.) ; dégâts possibles : {x}.", "{o} HP lost (KO); possible damage: {x}.", x=_rolls)

# ---- temps
R("Vidéo plus courte que le temps annoncé", "Video shorter than the claimed time")
R("Temps annoncé {a}, vidéo de {b}.", "Claimed time {a}, video of {b}.")
R("Timer incohérent avec la vidéo", "Timer inconsistent with the video")
R("Le timer avance de {a} mais la vidéo seulement de {b} : il manque {d} s de vidéo. Un morceau a été coupé.",
  "The timer advances by {a} but the video only by {b}: {d} s of video are missing. A piece was cut.")
R("Le timer avance de {a} pour {b} de vidéo ({d} s de moins) : timer en pause, ou vidéo ralentie / bouclée.",
  "The timer advances by {a} for {b} of video ({d} s less): timer paused, or video slowed down / looped.")
R("IGT plus avancé que la vidéo", "IGT ahead of the video")
R("L'IGT a avancé de {a} alors que la vidéo ne dure que {b} entre ces deux points (attendu ≈ {c}). Impossible sur "
  "une vidéo continue : du temps de jeu a été retiré.",
  "The IGT advanced by {a} while the video only lasts {b} between these two points (expected ≈ {c}). Impossible on "
  "a continuous video: play time was removed.")
R("Même IGT relu plus tard", "Same IGT read again later")
R("L'IGT affiche toujours {a} {b} plus tard : la même sauvegarde a été rechargée (reset puis CONTINUER). Sans effet "
  "sur le chrono.",
  "The IGT still shows {a} {b} later: the same save was reloaded (reset then CONTINUE). No effect on the time.")
R("IGT en retard sur la vidéo", "IGT behind the video")
R("L'IGT n'a avancé que de {a} pour {b} de vidéo. Possible avec un reset/rechargement de sauvegarde (catégories "
  "glitchées), sinon à vérifier.",
  "The IGT only advanced by {a} for {b} of video. Possible with a reset/save reload (glitched categories), "
  "otherwise worth checking.")
R("Lecture automatique du timer", "Automatic timer reading")
R("{n} lectures fiables. Temps final lu : {t}.", "{n} reliable readings. Final time read: {t}.")
R("Le chiffre des heures n'était pas dans la zone lue : il a été déduit de la durée de la vidéo.",
  "The hours digit wasn't in the read area: it was inferred from the video length.")
R("Timer illisible sur la majorité de la vidéo", "Timer unreadable for most of the video")
R("Seulement {n} lecture(s) fiables.", "Only {n} reliable reading(s).")
R("Petit écart avec le temps annoncé", "Small gap with the claimed time")
R("Le timer affiche {a} à la fin, le temps annoncé est {b} ({d} s d'écart) : souvent un retiming par les modérateurs.",
  "The timer shows {a} at the end, the claimed time is {b} ({d} s apart): often a retime by the moderators.")
R("Temps final différent du temps annoncé", "Final time differs from the claimed time")
R("Le timer affiche {a} à la fin, le temps annoncé est {b}.", "The timer shows {a} at the end, the claimed time is {b}.")
R("Le timer saute en avant", "The timer jumps forward")
R("Entre {a} et {b}, le timer avance de {j} s de plus que la vidéo (lecture automatique) : un morceau de vidéo a été "
  "retiré à cet endroit.",
  "Between {a} and {b}, the timer advances {j} s more than the video (automatic reading): a piece of video was "
  "removed here.")
R("Le timer prend du retard", "The timer falls behind")
R("Entre {a} et {b}, le timer avance de {j} s de moins que la vidéo : passage dupliqué, ralenti, ou timer en pause.",
  "Between {a} and {b}, the timer advances {j} s less than the video: duplicated passage, slow motion, or paused "
  "timer.")
R("Sauts du timer dus à un chiffre mal lu", "Timer jumps caused by a misread digit")
R("{n} saut(s) du timer ignoré(s) ({x} s) : un chiffre mal lu (minutes, dizaines de minutes, dixièmes…) et non une "
  "coupure. Les sauts d'une valeur de chiffre exacte ou qui reviennent en arrière juste après ne sont pas comptés.",
  "{n} timer jump(s) ignored ({x} s): a misread digit (minutes, tens of minutes, tenths…), not a cut. Jumps worth "
  "exactly one digit value, or that go back right after, are not counted.")
R("Temps final différent du temps annoncé (lecture douteuse)", "Final time differs from the claimed time (doubtful reading)")
R("Le timer affiche {a} à la fin, le temps annoncé est {b}, mais des chiffres du timer ont été mal lus sur cette "
  "vidéo : à vérifier à l'œil.",
  "The timer shows {a} at the end, the claimed time is {b}, but some timer digits were misread on this video: "
  "check it by eye.")
R("Le timer s'arrête pendant la run", "The timer stops during the run")
R("Zone du timer immobile à : {x}. Normal si le timer a été mis en pause, sinon à vérifier.",
  "Timer area still at: {x}. Normal if the timer was paused, otherwise worth checking.")

# ---- passages copiés
_WHERE = lambda s: (re.sub(r"^plus loin dans la même vidéo", "later in the same video", s)
                    if s.startswith("plus loin") else re.sub(r"^dans « (.*?) »", r"in “\1”", s))
R("Passages répétés (routines)", "Repeated passages (routines)")
R("{n} passage(s) se ressemblent image par image mais l'écran change entre eux (argent, pièces, texte) ou ils "
  "reviennent en boucle : achat en boucle, menus de PC… Ce n'est pas une copie. Premier : {x}.",
  "{n} passage(s) look alike frame by frame but the screen changes between them (money, coins, text) or they loop: "
  "repeated buying, PC menus… It's not a copy. First: {x}.")
R("Séquence de jeu identique à une autre", "Gameplay sequence identical to another")
R("{d} s de jeu ({m} s en mouvement) identiques image par image {w}. Deux vraies tentatives n'ont pas le même RNG ni "
  "le même timing : vérifie les rencontres, les PV et les dégâts à ces deux endroits.",
  "{d} s of gameplay ({m} s moving) identical frame by frame {w}. Two real attempts never share the same RNG and "
  "timing: check the encounters, HP and damage at both places.", w=_WHERE)
R("Séquence identique à un passage hors de la run", "Sequence identical to a passage outside the run")
R("{d} s de jeu identiques image par image {w}, dont l'un est hors de la run (essai avant, rediffusion après) : sans "
  "effet sur le résultat.",
  "{d} s of gameplay identical frame by frame {w}, one of them outside the run (attempt before, replay after): no "
  "effect on the result.", w=_WHERE)
R("Séquence fixe du jeu rejouée à l'identique", "Fixed game sequence replayed identically")
R("{d} s de jeu identiques image par image {w}, mais le timer et la webcam ne sont pas les mêmes aux deux endroits : "
  "le jeu a rejoué la même séquence (démarrage après un reset, même manip, cinématique), la vidéo n'a pas été "
  "recollée telle quelle. Seul cas à vérifier : un jeu collé seul dans le layout.",
  "{d} s of gameplay identical frame by frame {w}, but the timer and webcam differ between the two places: the game "
  "replayed the same sequence (start after a reset, same setup, cutscene), the video wasn't pasted as is. Only case "
  "worth checking: a game pasted alone into the layout.", w=_WHERE)
R("Même chemin parcouru deux fois (Route 1)", "Same path walked twice (Route 1)")
R("{d} s de jeu identiques image par image {w}, au début de la run : la Route 1 est remontée deux fois vers Jadielle "
  "(après le rival, puis après le colis du Prof. Chen), au même pas, ce qui donne les mêmes images sans montage.",
  "{d} s of gameplay identical frame by frame {w}, early in the run: Route 1 is walked north to Viridian twice (after "
  "the rival, then after Oak's parcel) at the same pace, which gives the same frames without any editing.", w=_WHERE)

_ROWS = lambda s: re.sub(r"\((\d+) % de (\d+) runs\)", r"(\1 % of \2 runs)",
                         s.replace("niveau ", "level ").replace(" au lieu de ", " instead of "))
R("Pokémon principal plus faible que dans toutes les autres runs", "Main Pokémon weaker than in all the other runs")
R("Stats lues au level up (Attaque/Défense/Spécial/Vitesse) : {r}. Les runs de cette version ont presque toutes "
  "exactement les mêmes stats à ces niveaux (même Pokémon attrapé avec la même manip, donc mêmes DV) ; celle-ci ne "
  "les a à aucun niveau. Manip ratée, autre version du jeu, ou vidéo faite à partir d'une autre partie : à vérifier.",
  "Stats read at level up (Attack/Defense/Special/Speed): {r}. Runs of this version almost all have exactly the same "
  "stats at these levels (same Pokémon caught with the same manip, so same DVs); this one never has them. Failed "
  "manip, another version of the game, or a video made from another playthrough: to be checked.", r=_ROWS)

# ---- RNG
R("Suivi du DSum (état du RNG)", "DSum tracking (RNG state)")
R("{n} rencontres datées à la frame. Dérives estimées : {a} / frame en exploration, {b} / frame en combat (théorie : "
  "-0,5 / +0,5). Cohérence globale : {c} que le hasard (log-rapport {g}). {k} rupture(s) détectée(s). Ce test ne "
  "signale presque jamais à tort, mais il ne repère qu'une partie des raccords (environ 1 sur 4 au simulateur).",
  "{n} encounters timed to the frame. Estimated drift: {a} / frame overworld, {b} / frame in battle (theory: "
  "-0.5 / +0.5). Overall consistency: {c} than chance (log-ratio {g}). {k} break(s) detected. This test almost "
  "never flags wrongly, but it only catches part of the splices (about 1 in 4 in simulation).",
  c=_map({"meilleure": "better", "moins bonne": "worse"}))
R("Rupture dans la continuité du RNG", "Break in RNG continuity")
R("Le DSum observé à partir de {t} ne prolonge pas celui d'avant (rapport {r} en faveur d'une rupture). Ça arrive "
  "quand deux tentatives sont recollées, mais aussi si la lecture de l'écran s'est trompée de rencontre : vérifie ce "
  "passage.",
  "The DSum observed from {t} doesn't continue the previous one (ratio {r} in favour of a break). This happens when "
  "two attempts are joined, but also if the screen reading got an encounter wrong: check this passage.")
R("Suivi du DSum impossible", "DSum tracking impossible")
R("Suivi du RNG", "RNG tracking")
R("{n} tirages observés (précision, critiques, jets de dégâts, DV). Indice de chance global : {z} écart-type (0 = "
  "chance moyenne, + = chanceux). Tranches de 5 min malchanceuses : {a}/{b}.",
  "{n} draws observed (accuracy, crits, damage rolls, DVs). Overall luck index: {z} standard deviations (0 = average "
  "luck, + = lucky). Unlucky 5-minute slices: {a}/{b}.")
R("Critiques du joueur", "Player crits")
R("Critiques des adversaires", "Enemy crits")
R("{o} critique(s) sur {n} coups, {e} attendu(s) (± {sd}). Probabilité d'en avoir {d} autant : {p} %.",
  "{o} crit(s) out of {n} hits, {e} expected (± {sd}). Probability of getting {d} as many: {p} %.",
  d=_map({"au moins": "at least", "au plus": "at most"}))
R("Chance très au-dessus de la normale", "Luck far above normal")
R("Indice de chance {z} écart-type sur {n} tirages : moins d'une chance sur {k} pour une seule run honnête. Les "
  "records sont des runs chanceuses par nature, mais à ce niveau il faut vérifier les passages les plus chanceux.",
  "Luck index {z} standard deviations over {n} draws: less than one chance in {k} for a single honest run. Records "
  "are lucky runs by nature, but at this level the luckiest passages should be checked.")
R("Run plutôt malchanceuse", "Rather unlucky run")
R("Indice de chance {z} écart-type : rien de suspect de ce côté.",
  "Luck index {z} standard deviations: nothing suspicious here.")
R("Beaucoup de critiques pour le joueur", "Many crits for the player")
R("Très peu de critiques subis", "Very few crits taken")
R("{o} critique(s) pour {e} attendu(s) sur {n} coups : {p} de chance avec un RNG normal (1 run sur {k}). Favorable "
  "au runner : à croiser avec les autres indices.",
  "{o} crit(s) for {e} expected over {n} hits: {p} chance with a normal RNG (1 run in {k}). In the runner's favour: "
  "cross-check with the other clues.")
R("Run très chanceuse", "Very lucky run")
R("Indice de chance {z} écart-type sur {n} tirages (environ 1 run sur {k}). Normal pour un record, à croiser avec "
  "les autres indices.",
  "Luck index {z} standard deviations over {n} draws (about 1 run in {k}). Normal for a record; cross-check with "
  "the other clues.")
R("Presque aucun passage malchanceux", "Almost no unlucky passage")
R("Seulement {a} tranche(s) de 5 min malchanceuse(s) sur {b} (probabilité {p} si le RNG est normal). C'est la "
  "signature d'une run recollée à partir des meilleures tentatives de chaque passage. À vérifier, pas une preuve.",
  "Only {a} unlucky 5-minute slice(s) out of {b} (probability {p} if the RNG is normal). That's the signature of a "
  "run stitched together from the best attempts at each passage. Worth checking, not proof.")
R("Chance de la run", "Luck of the run")
R("Probabilité d'avoir toute cette chance dans une même run : {p} ({d}).",
  "Probability of having all this luck in a single run: {p} ({d}).",
  d=lambda s: re.sub(r"1 run sur (.+)", r"1 run in \1", s))
R("Avec {a} tentatives, la chance d'obtenir ça au moins une fois est de {p} %.",
  "With {a} attempts, the chance of getting this at least once is {p} %.")
R("Indique le nombre de tentatives du runner (compteur LiveSplit) pour juger.",
  "Give the runner's attempt count (LiveSplit counter) to judge.")
R("Attention : les meilleures runs sont par définition les plus chanceuses parmi des milliers d'essais, ce n'est pas "
  "une preuve à lui seul.",
  "Careful: the best runs are by definition the luckiest out of thousands of attempts; this alone is not proof.")

# ---- DV et rencontres
R("DV possibles de {x}", "Possible DVs of {x}", x=N)
R("{n} combinaison(s) possible(s) : {s}.", "{n} possible combination(s): {s}.", s=ST)
R("DV de {x} compatibles avec le RNG{l}", "DVs of {x} compatible with the RNG{l}", x=N)
R("{k} combinaison(s) sur {n} restent possibles pour une rencontre sauvage (taux {r}).",
  "{k} combination(s) out of {n} remain possible for a wild encounter (rate {r}).", r=_versions)
R("DV de {x} impossibles pour un Pokémon sauvage{l}", "DVs of {x} impossible for a wild Pokémon{l}", x=N)
R("Les DV possibles d'après les stats ({n} combinaison(s)) ne peuvent pas sortir d'une rencontre sauvage avec un taux "
  "de {r} : le RNG du jeu lie le test de rencontre aux deux octets de DV. Causes possibles : Pokémon obtenu autrement "
  "(échange, cadeau), stats mal lues, ROM ou sauvegarde modifiée, ou (rare) une frame de lag en plus pendant la "
  "rencontre.",
  "The DVs possible from the stats ({n} combination(s)) can't come from a wild encounter with a rate of {r}: the "
  "game's RNG ties the encounter check to the two DV bytes. Possible causes: Pokémon obtained another way (trade, "
  "gift), misread stats, modified ROM or save, or (rarely) one extra lag frame during the encounter.", r=_versions)
R("DV de {x} différents de ceux attendus", "DVs of {x} differ from the expected ones", x=N)
R("Les DV annoncés/attendus {e} ne sont pas compatibles avec les stats vues.",
  "The announced/expected DVs {e} are not compatible with the stats seen.")
R("Stats impossibles pour {x}", "Impossible stats for {x}", x=N)
R("Aucune combinaison de DV ne donne les stats relevées{o}. Causes possibles : stats mal recopiées, KO oubliés dans le "
  "journal (augmente la marge de stat exp), ROM modifiée, ou morceaux de tentatives différentes recollés.",
  "No DV combination gives the recorded stats{o}. Possible causes: stats copied wrong, KOs missing from the log "
  "(raises the stat exp margin), modified ROM, or pieces of different attempts joined.", o=N)
R("Rencontre possible : {x}", "Possible encounter: {x}", x=N)
R("Emplacement(s) {s} à {a} : {p} % des rencontres.", "Slot(s) {s} in {a}: {p} % of encounters.")
R("Rencontre impossible : {x}", "Impossible encounter: {x}", x=N)
R("{x} n'existe pas {w} à {a} en version {v}. Possibles : {l}. Vérifie la version et le lieu ; sinon, ROM modifiée ou "
  "vidéo montée.",
  "{x} doesn't exist {w} in {a} in the {v} version. Possible: {l}. Check the version and place; otherwise modified "
  "ROM or edited video.", x=N, w=_map({"dans l'eau": "in the water", "dans les herbes": "in the grass"}),
  v=_versions, l=lambda s: "no encounter" if s == "aucune rencontre" else N(s))
R("Lu à l'écran à {t} : ce Pokémon à ce niveau n'existe dans aucune zone sauvage, pêche ou combat fixe de la version "
  "choisie. Vérifie la version ; sinon ROM modifiée ou vidéo montée.",
  "Read on screen at {t}: this Pokémon at this level doesn't exist in any wild area, fishing spot or fixed battle "
  "of the chosen version. Check the version; otherwise modified ROM or edited video.")

# ---- historique
R("Runs refusées — {x}", "Rejected runs — {x}")
R("{n} run(s) refusée(s) par les modérateurs.", "{n} run(s) rejected by the moderators.")
R("Runs sans vidéo — {x}", "Runs without video — {x}")
R("{n} run(s) sans lien vidéo.", "{n} run(s) with no video link.")
R("Records dans beaucoup de catégories", "Records in many categories")
R("Top 3 dans {n} catégories{s}. C'était le schéma de Jadiwi (10 records sur 4 jeux en un an) — mais aussi celui de "
  "très bons runners, à croiser avec le reste.",
  "Top 3 in {n} categories{s}. That was Jadiwi's pattern (10 records across 4 games in a year) — but also that of "
  "very good runners; cross-check with the rest.",
  s=lambda s: re.sub(r", toutes commencées sur (\d+) jours", r", all started within \1 days", s))
R("Gros saut de PB — {x}", "Big PB jump — {x}")
R("{a} → {b} (−{g} %){d}. Près du record, les progrès se font normalement par petits pas.",
  "{a} → {b} (−{g} %){d}. Near the record, progress normally comes in small steps.",
  d=lambda s: re.sub(r" en (\d+) jours", r" in \1 days", s))
R("Top {r} très rapide — {x}", "Very fast top {r} — {x}")
R("Top {r} atteint {d} jours après sa première run soumise dans cette catégorie.",
  "Top {r} reached {d} days after their first run submitted in this category.")
R("Record très en avance — {x}", "Record far ahead — {x}")
R("Son record est {g} % plus rapide que le n°2 ({a} contre {b}).", "Their record is {g} % faster than #2 ({a} vs {b}).")
R("Classement indisponible", "Leaderboard unavailable")
R("Historique indisponible", "History unavailable")

# ---- niveaux, EXP, PV, argent
R("Niveau qui redescend", "Level going back down")
R("« {n} » était niveau {a} à {t1}, puis de nouveau niveau {b} à {t2} (déjà vu à ce niveau à {t3}). Un niveau ne "
  "baisse jamais dans le jeu : une sauvegarde a été rechargée (savestate) ou des essais différents ont été montés "
  "ensemble. À vérifier image par image autour de ces instants.",
  "“{n}” was level {a} at {t1}, then level {b} again at {t2} (already seen at this level at {t3}). A level never "
  "drops in the game: a save was reloaded (savestate) or different attempts were edited together. Check frame by "
  "frame around these moments.")
R("Expérience perdue", "Lost experience")
R("« {n} » a gagné au moins {w} points d'EXP depuis le niveau {s} ({t0}) : assez pour le niveau {v1}, mais il est "
  "encore niveau {v} à {t}. L'expérience ne redescend jamais : une sauvegarde a été rechargée ou des essais différents "
  "ont été montés ensemble.",
  "“{n}” gained at least {w} EXP points since level {s} ({t0}): enough for level {v1}, but it is still level {v} at "
  "{t}. Experience never goes down: a save was reloaded or different attempts were edited together.")
R("PV qui remontent sans soin", "HP going up without healing")
R("« {n} » ({x}) passe de {a} à {b} PV sur {m} entre {t0} et {t1}, en plein combat, sans objet, ni Repos, ni attaque "
  "qui soigne lus entre les deux. Le jeu ne rend jamais de PV ainsi : une sauvegarde a pu être rechargée (savestate) "
  "à cet endroit, ou deux essais montés.",
  "“{n}” ({x}) goes from {a} to {b} HP out of {m} between {t0} and {t1}, mid-battle, with no item, Rest or healing "
  "move read in between. The game never gives HP back like this: a save may have been reloaded (savestate) here, or "
  "two attempts edited together.", x=N)
R("Argent sorti de nulle part", "Money out of nowhere")
R("¥{a} à {t0}, puis ¥{b} à {t1} : ¥{d} de plus que ce qui a été gagné entre les deux (¥{g} de combats, ventes et "
  "Jackpot lus). Les achats ne font que baisser l'argent : une sauvegarde a pu être rechargée, ou deux essais montés "
  "ensemble.",
  "¥{a} at {t0}, then ¥{b} at {t1}: ¥{d} more than what was earned in between (¥{g} from battles, sales and Pay Day "
  "read). Purchases only lower the money: a save may have been reloaded, or two attempts edited together.")

# ---- lecture de l'écran
R("Début et fin de la run", "Start and end of the run")
R("Run repérée de {a} à {b} (nouvelle partie à {c}, discours du Prof. Chen).",
  "Run found from {a} to {b} (new game at {c}, Prof. Oak's speech).")
R("{n} autre(s) nouvelle(s) partie(s) dans la vidéo, à {x} : essais ou resets.",
  "{n} other new game(s) in the video, at {x}: attempts or resets.")
R("Ce qui se passe hors de la run n'est pas vérifié à l'écran, et ce que l'analyse vidéo y trouve est seulement "
  "indiqué.",
  "What happens outside the run isn't checked on screen, and what the video analysis finds there is shown for "
  "information only.")
R("Lecture de l'écran du jeu", "Reading the game screen")
R("{n} éléments lus : {e} rencontre(s), {k} K.O., {s} relevé(s) de stats, {i} IGT.",
  "{n} items read: {e} encounter(s), {k} KOs, {s} stat reading(s), {i} IGT.")
R("Plusieurs Pokémon avec le même surnom", "Several Pokémon with the same nickname")
R("Surnom(s) {x} porté(s) par des Pokémon d'espèces différentes, reconnues à leur sprite de dos : chacun est vérifié "
  "avec sa propre espèce.",
  "Nickname(s) {x} used by Pokémon of different species, recognized by their back sprite: each one is checked with "
  "its own species.", x=N)
R("Surnom(s) {x} porté(s) par plusieurs Pokémon impossibles à distinguer (niveau qui baisse ou stats différentes au "
  "même niveau) : ils sont vérifiés séparément, sans compter les K.O., qu'on ne peut pas attribuer au bon Pokémon.",
  "Nickname(s) {x} used by several Pokémon that can't be told apart (level going down or different stats at the same "
  "level): they are checked separately, without counting KOs, which can't be attributed to the right Pokémon.")
R("Fiabilité de la lecture de l'écran", "Reliability of the screen reading")
_Q = _map(LEVEL_WORDS)
R("{s}/100 ({l}), valeurs qui scintillent : {a}, caractères illisibles : {b}, PV chiffrés d'accord avec la barre : "
  "{c}.", "{s}/100 ({l}), flickering values: {a}, unreadable characters: {b}, HP numbers matching the bar: {c}.", l=_Q)
R("{s}/100 ({l}), valeurs qui scintillent : {a}, caractères illisibles : {b}.",
  "{s}/100 ({l}), flickering values: {a}, unreadable characters: {b}.", l=_Q)
R("{n} point(s) ramené(s) au niveau {c} : la lecture n'est pas assez sûre pour en tirer une alerte plus forte.",
  "{n} point(s) lowered to level {c}: the reading isn't reliable enough for a stronger alert.")
R("Stats de « {k} » lues mais espèce inconnue", "Stats of “{k}” read but species unknown")
R("Ouvre le résumé de ce Pokémon une fois dans la run (ou renseigne-le avec --surnom) pour que ses stats soient "
  "vérifiées.",
  "Open this Pokémon's summary once in the run (or set it with --surnom) so its stats get checked.")
R("Stats de « {k} » plus hautes que prévu ({x})", "Stats of “{k}” higher than expected ({x})", x=N)
R("Les stats lues sont possibles, mais demandent plus d'expérience de stats que les K.O. vus dans la vidéo : "
  "vitamines, K.O. hors champ ou partage d'expérience. À vérifier seulement si le runner n'a utilisé aucune vitamine.",
  "The stats read are possible, but need more stat experience than the KOs seen in the video: vitamins, off-screen "
  "KOs or shared experience. Only worth checking if the runner used no vitamins.")
R("Espèce inconnue pour {x}", "Unknown species for {x}")
R("Ces surnoms n'ont pas pu être reliés à une espèce (capture ou évolution hors champ), leurs coups critiques ne sont "
  "pas comptés. Indique-la avec l'option --surnom, par exemple --surnom A=NIDORAN_M.",
  "These nicknames couldn't be linked to a species (capture or evolution off screen), their crits aren't counted. "
  "Set it with the --surnom option, for example --surnom A=NIDORAN_M.")
R("Lecture de l'écran impossible", "Screen reading impossible")
R("Lecture de l'écran pas fiable", "Screen reading unreliable")
R("Écran de jeu petit dans la vidéo", "Small game screen in the video")
R("x{s} pixel vidéo par pixel Game Boy : une partie du texte peut ne pas être lue.",
  "x{s} video pixels per Game Boy pixel: some of the text may not be read.")
R("Écran non lu (version japonaise)", "Screen not read (Japanese version)")
R("Analyse partielle : {w}. Rencontres, combats, DV et RNG n'ont pas pu être vérifiés pour cette run.",
  "Partial analysis: {w}. Encounters, battles, DVs and RNG couldn't be checked for this run.", w=T)
R("Analyse partielle : {w}. Les points tirés de l'écran sont seulement indiqués. Corrige la zone de jeu dans "
  "zones.json, ou lance --diagnostic sur cette run.",
  "Partial analysis: {w}. Points taken from the screen are shown for information only. Fix the game area in "
  "zones.json, or run --diagnostic on this run.", w=T)
R("Analyse partielle : {w}.", "Partial analysis: {w}.", w=T)
R("l'écran de jeu ne fait que {w} x {h} pixels dans la vidéo (x{s}) : avec la compression, le texte du jeu est trop "
  "flou pour être lu",
  "the game screen is only {w} x {h} pixels in the video (x{s}): with compression, the game text is too blurry to read")
R("aucun texte du jeu reconnu : cadrage incertain, palette de couleurs inhabituelle ou jeu différent (ROM hack, autre "
  "version)",
  "no game text recognized: uncertain framing, unusual color palette or a different game (ROM hack, other version)")
R("lecture de l'écran presque nulle ou incohérente (qualité {q}/100, {n} lectures utiles) : cadrage probablement faux",
  "screen reading almost empty or inconsistent (quality {q}/100, {n} useful readings): framing probably wrong")
R("version japonaise : le texte japonais n'est pas encore lu ; seuls les contrôles de la vidéo, du son et du temps "
  "sont faits",
  "Japanese version: Japanese text isn't read yet; only the video, audio and time checks are done")

# ---- vidéo
R("Indice « {x} » beaucoup trop fréquent", "Clue “{x}” far too frequent", x=T)
R("{n} occurrences ({h} par heure). Une vraie run truquée n'en a que quelques-unes : c'est presque sûrement une zone "
  "mal réglée ou une vidéo très compressée. Ces indices ont été mis en « Info » ; corrige les zones et relance "
  "l'analyse.",
  "{n} occurrences ({h} per hour). A real faked run only has a few: it's almost certainly a badly set area or a "
  "heavily compressed video. These clues were set to “Info”; fix the areas and run the analysis again.")
R("La vidéo dure {a} pour un temps annoncé de {b} ({c} de moins). Souvent une vidéo raccourcie ou montée après coup "
  "(version YouTube d'une diffusion), mais à vérifier : sur une vidéo continue de la run, c'est impossible.",
  "The video lasts {a} for a claimed time of {b} ({c} less). Often a video shortened or edited afterwards (YouTube "
  "version of a broadcast), but worth checking: on a continuous video of the run, it's impossible.")
R("Vidéo trop courte ou illisible", "Video too short or unreadable")
R("Vidéo analysée en {h}p seulement", "Video analyzed at only {h}p")
R("YouTube n'a fourni qu'une basse résolution : yt-dlp a besoin d'un moteur JavaScript pour obtenir les formats HD. "
  "Installe Deno (curl -fsSL https://deno.land/install.sh | sh, puis ajoute ~/.deno/bin au PATH) et mets yt-dlp à "
  "jour (pip install -U \"yt-dlp[default]\").",
  "YouTube only provided a low resolution: yt-dlp needs a JavaScript engine to get the HD formats. Install Deno "
  "(curl -fsSL https://deno.land/install.sh | sh, then add ~/.deno/bin to the PATH) and update yt-dlp (pip install "
  "-U \"yt-dlp[default]\").")
R("La vidéo n'existe pas en meilleure qualité sur {x} (souvent le cas des anciennes VOD) : le texte du jeu peut être "
  "plus difficile à lire.",
  "The video isn't available in better quality on {x} (often the case for old VODs): the game text may be harder "
  "to read.")
R("Beaucoup d'images dupliquées", "Many duplicated frames")
R("{p} % des images sont identiques à la précédente : la source tournait à un nombre d'images par seconde plus faible "
  "que la vidéo. Seuls les gels de plus de 3 s sont retenus.",
  "{p} % of the frames are identical to the previous one: the source ran at a lower frame rate than the video. Only "
  "freezes longer than 3 s are kept.")
R("Coupure probable (plusieurs indices au même instant)", "Probable cut (several clues at the same moment)")
R("Au même moment : {x}. Regarde image par image autour de cet instant.",
  "At the same moment: {x}. Look frame by frame around this moment.",
  x=lambda s: ", ".join(SIGNALS.get(p, p) for p in s.split(", ")))
R("Changements de netteté isolés", "Isolated sharpness changes")
R("{n} changement(s) de qualité d'image des zones fixes sans autre indice. Souvent dû au débit du stream, parfois à un "
  "ré-encodage.",
  "{n} image quality change(s) in fixed areas with no other clue. Often due to the stream bitrate, sometimes to "
  "re-encoding.")
R("Petites pertes d'images", "Small frame losses")
R("{n} images perdues au total en petits morceaux (souvent dû au stream/encodage).",
  "{n} frames lost in total, in small pieces (often due to the stream/encoding).")
R("La zone webcam est une image fixe", "The webcam area is a still image")
R("La zone prise pour la webcam ne bouge presque jamais, même quand le jeu bouge : c'est une image du layout. Elle ne "
  "sert pas à vérifier les gels.",
  "The area taken for the webcam almost never moves, even when the game moves: it is a picture in the layout. It is "
  "not used to check freezes.")
R("Image totalement figée", "Completely frozen picture")
R("L'image entière, timer et webcam compris, ne bouge plus pendant {d} s alors que le timer devrait tourner. Sur une "
  "diffusion, c'est presque toujours le stream qui a perdu des images ; un gel peut aussi masquer un raccord : regarde "
  "si le jeu reprend exactement là où il s'était arrêté.",
  "The whole picture, timer and webcam included, stops moving for {d} s while the timer should be running. On a "
  "broadcast, it's almost always the stream dropping frames; a freeze can also hide a splice: check whether the game "
  "resumes exactly where it stopped.")
R("Passages où l'image entière est fixe", "Passages where the whole picture is still")
R("{n} passage(s). Sans zone webcam ni timer, c'est normal (menus, textes) ; définis ces zones pour que les gels "
  "soient vérifiés.",
  "{n} passage(s). Without a webcam or timer area, that's normal (menus, text); set these areas so freezes get "
  "checked.")
R("Webcam très agitée", "Very busy webcam")
R("{n} sauts brusques dans la webcam : cet indice sera moins fiable (lumière qui change, mouvements rapides…).",
  "{n} sudden jumps in the webcam: this clue will be less reliable (changing light, fast movement…).")
R("Zone overlay {k} trop peu contrastée", "Overlay area {k} has too little contrast")
R("Contraste mesuré {c} (il faut au moins 6) : impossible de mesurer un décalage au pixel près. Choisis un logo, un "
  "texte ou un cadre bien net.",
  "Measured contrast {c} (at least 6 needed): an offset can't be measured to the pixel. Pick a sharp logo, text or "
  "frame.")
R("Zone overlay {k} pas assez fixe", "Overlay area {k} not still enough")
R("Le contenu de cette zone change trop pour mesurer un décalage. Choisis une partie vraiment fixe (logo, cadre, image "
  "de fond).",
  "This area's content changes too much to measure an offset. Pick a truly fixed part (logo, frame, background).")
R("Overlay décalé (zone {k})", "Overlay shifted (area {k})")
R("Pendant {d} s, l'overlay est décalé de {x} px horizontalement et {y} px verticalement par rapport au reste de la "
  "vidéo (mesure stable, bruit de fond ±{n} px). Sur un vrai live, l'overlay ne bouge pas : c'est ce qui a trahi "
  "Jadiwi (portion de vidéo recollée dans la scène).",
  "For {d} s, the overlay is shifted by {x} px horizontally and {y} px vertically relative to the rest of the video "
  "(stable measurement, background noise ±{n} px). On a real live, the overlay doesn't move: that's what exposed "
  "Jadiwi (portion of video pasted into the scene).")
R("RNG : rencontre {x} — DSum estimé {e} (80 % entre {s} valeurs), cohérence x{r}",
  "RNG: encounter {x} — estimated DSum {e} (80 % within {s} values), consistency x{r}", x=N)
R("Introuvable sur speedrun.com", "Not found on speedrun.com")
R("speedrun.com limite les requêtes, réessaie dans une minute", "speedrun.com is rate-limiting, try again in a minute")
R("Erreur speedrun.com {c} : {x}", "speedrun.com error {c}: {x}")
R("Aucun utilisateur « {x} » sur speedrun.com", "No user “{x}” on speedrun.com")
R("Vidéo illisible : seulement {n} image(s) lue(s) ({d}), l'analyse n'aurait aucune valeur",
  "Unreadable video: only {n} frame(s) read ({d}), the analysis would be worthless")
R("Vidéo illisible : aucune image n'a pu être décodée (conversion impossible : {x})",
  "Unreadable video: no frame could be decoded (conversion failed: {x})")
R("Vidéo illisible : aucune image n'a pu être décodée", "Unreadable video: no frame could be decoded")
# formulations des versions précédentes (résultats déjà calculés)
R("L'image entière, timer et webcam compris, ne bouge plus pendant {d} s alors que le timer devrait tourner. Un gel "
  "peut masquer un raccord.",
  "The whole picture, timer and webcam included, stops moving for {d} s while the timer should be running. A freeze "
  "can hide a splice.")
R("{m} images manquantes ({s} s sautées). Ça peut être une coupure du stream, ou une partie retirée.",
  "{m} missing frames ({s} s skipped). It can be a stream cut, or a removed part.")
R("Surnom(s) {x} porté(s) par plusieurs Pokémon (niveau qui baisse ou stats différentes au même niveau) : ils sont "
  "vérifiés séparément, sans compter les K.O., qu'on ne peut pas attribuer au bon Pokémon.",
  "Nickname(s) {x} used by several Pokémon (level going down or different stats at the same level): they are "
  "checked separately, without counting KOs, which can't be attributed to the right Pokémon.")
R("Trou dans la vidéo", "Gap in the video")
R("{m} images manquantes ({s} s sautées). Souvent le stream qui perd des images : vérifie que le chrono à l'écran a "
  "avancé du même temps. Sinon, une partie a pu être retirée.",
  "{m} missing frames ({s} s skipped). Often the stream dropping frames: check that the on-screen timer advanced by "
  "the same amount. Otherwise, a part may have been removed.")


# --------------------------------------------------------------------------
# moteur
# --------------------------------------------------------------------------
def _quotes(s: str) -> str:
    return s.replace("« ", "“").replace(" »", "”").replace("«", "“").replace("»", "”")


def _one(s: str):
    for _fr, rx, en_tpl, conv in _RULES:
        m = rx.match(s)
        if m:
            vals = {k: (conv.get(k, _names)(v) if v is not None else "") for k, v in m.groupdict().items()}
            return en_tpl.format(**vals)
    return None


_SPLIT = re.compile(r"(?<!niv\.)(?<!Prof\.)(?<!Mr\.)(?<!\bM\.)(?<=[.!?…])\s+(?=[A-ZÀ-ÖØ-Ý«0-9¥x])")


def _chunks(s: str):
    """Découpe en morceaux traduisibles : à chaque fois le plus long groupe de phrases qui a un modèle.
    Renvoie [(texte, traduction ou None)]."""
    parts = _SPLIT.split(s)
    out, i = [], 0
    while i < len(parts):
        for j in range(len(parts), i, -1):
            cand = " ".join(parts[i:j])
            tr = _one(cand)
            if tr is not None:
                out.append((cand, tr))
                i = j
                break
        else:
            out.append((parts[i], None))
            i += 1
    return out


@lru_cache(maxsize=20000)
def en(text: str) -> str:
    """Texte de l'analyse (français) -> anglais. Les phrases sans modèle restent telles quelles."""
    if not text:
        return text or ""
    s = text.strip()
    out = _one(s)
    if out is None:
        out = " ".join(tr if tr is not None else fr for fr, tr in _chunks(s))
    return _quotes(out)


def covered(text: str) -> bool:
    """Vrai si tout le texte a un modèle. Sert aux tests."""
    if not text:
        return True
    s = text.strip()
    return _one(s) is not None or all(tr is not None for _fr, tr in _chunks(s))
