"""Fausse vidéo Gen 1 : textes, level up, résumé, IGT, à l'échelle x3 dans une scène 720p."""
import subprocess, sys
import cv2, numpy as np
sys.path.insert(0, ".")
from pokecheck.core import gen1 as g
from pokecheck.core.gbscreen import _CODES, _CODES_FR, DATA
FR = "--fr" in sys.argv
font = cv2.imread(DATA + ("/gen1_font_fr.png" if FR else "/gen1_font.png"), 0)
PER = font.shape[1] // 8
rev = {}
for code, ch in (_CODES_FR if FR else _CODES).items():
    if len(ch) == 1 and ch not in rev:
        rev[ch] = code
def tile(ch):
    k = rev[ch] - 0x80; r, c = divmod(k, PER)
    return font[r*8:(r+1)*8, c*8:(c+1)*8]
T = (lambda en, fr: fr if FR else en)
def screen(texts, bg=None):
    s = np.full((144, 160), 255, np.uint8) if bg is None else bg.copy()
    for (col, row, txt) in texts:
        for i, ch in enumerate(txt):
            if ch != " ":
                s[row*8:(row+1)*8, (col+i)*8:(col+i+1)*8] = tile(ch)
            else:
                s[row*8:(row+1)*8, (col+i)*8:(col+i+1)*8] = 255
    return s
rng = np.random.default_rng(3)
def back_sprite(key):
    """Sprite de dos comme en combat : 28 x 28 premiers pixels agrandis deux fois (ScaleSpriteByTwo)."""
    import json
    keys = json.load(open(DATA + "/gen1_back.json"))
    atlas = cv2.imread(DATA + "/gen1_back.png", 0)
    r, c = divmod(keys.index(key), 16)
    return atlas[r*32:r*32+28, c*32:c*32+28].repeat(2, 0).repeat(2, 1)
def battle_bg():
    b = np.full((144, 160), 255, np.uint8)
    b[24:56, 96:150] = 120
    b[40:96, 8:64] = back_sprite("NIDORAN_M")
    return b
dvs = (15, 14, 13, 12)
se = g.statexp_from_kos([("PIDGEY", 1)])
st5 = g.calc_stats("NIDORAN_M", 5, dvs, se)
def r3(v): return f"{v:>3}"
scenes = []
scenes.append((0, 2, screen([(5, 1, "3"), (10, 7, "NIDORAN♂"), (1, 14, T("Wild PIDGEY", "Un ROUCOOL")), (1, 16, T("appeared!", "sauvage apparaît!"))], battle_bg())))
scenes.append((2, 4, screen([(10, 7, "NIDORAN♂"), (1, 14, T("Enemy PIDGEY", "Le ROUCOOL")), (1, 16, T("fainted!", "ennemi est K.O.!"))], battle_bg())))
scenes.append((4, 5, screen([(10, 7, "NIDORAN♂"), (1, 14, T("NIDORAN♂ grew", "NIDORAN♂ monte")), (1, 16, T("to level 5!", "au niveau 5!"))], battle_bg())))
scenes.append((5, 7, screen([(11, 3, T("ATTACK", "ATTAQUE")), (15, 4, r3(st5["atk"])), (11, 5, T("DEFENSE", "DEFENSE")), (15, 6, r3(st5["def"])),
                            (11, 7, T("SPEED", "VITESSE")), (15, 8, r3(st5["spd"])), (11, 9, "SPECIAL"), (15, 10, r3(st5["spc"]))], battle_bg())))
scenes.append((7, 9, screen([(9, 1, "NIDORAN♂"), (15, 2, "5"), (12, 4, f"{st5['hp']:>3}/{st5['hp']:>3}"), (3, 7, "032"),
                            (1, 9, "ATTACK"), (6, 10, r3(st5["atk"])), (1, 11, "DEFENSE"), (6, 12, r3(st5["def"])),
                            (1, 13, "SPEED"), (6, 14, r3(st5["spd"])), (1, 15, "SPECIAL"), (6, 16, r3(st5["spc"]))])))
scenes.append((9, 11, screen([(2, 4, "NAME/RED"), (2, 6, "MONEY/"), (2, 8, T("TIME/   0:12", "TEMPS/  0:12"))])))
scenes.append((20, 22, screen([(5, 1, "5"), (10, 7, "NIDORAN♂"), (1, 14, T("Wild MEWTWO", "Un MEWTWO")), (1, 16, T("appeared!", "sauvage apparaît!"))], battle_bg())))
scenes.append((50, 52, screen([(2, 4, "NAME/RED"), (2, 6, "MONEY/"), (2, 8, T("TIME/   0:15", "TEMPS/  0:15"))])))
from pokecheck.core.gen1 import Side, damage_table, calc_stats
P = st5
e_dv = (7, 9, 5, 8)
es = calc_stats("RATTATA", 3, e_dv)
att = Side("RATTATA", 3, es["atk"], es["def"], es["spc"])
dfn = Side("NIDORAN_M", 5, P["atk"], P["def"], P["spc"])
legit = damage_table(att, dfn, "TACKLE")[(False, 240)]
pl = Side("NIDORAN_M", 5, P["atk"], P["def"], P["spc"])
en = Side("RATTATA", 3, es["atk"], es["def"], es["spc"])
pd = damage_table(pl, en, "TACKLE")[(False, 230)]
px_after = (es["hp"] - pd) * 48 // es["hp"]
print("dégâts légitimes", legit, "joueur", pd, "px", px_after)
BFONT = cv2.imread(DATA + "/gen1_font_battle.png", 0)
def btile(code):
    k = code - 0x62; r, c = divmod(k, BFONT.shape[1] // 8)
    t = BFONT[r*8:(r+1)*8, c*8:(c+1)*8].copy()
    t[(t > 64) & (t < 200)] = 85              # gris foncé du remplissage (palette Game Boy)
    return t
def hp_bar(sc, col, row, px):
    """Barre de PV comme le jeu (pret/pokered DrawHPBar) : « HP: », embout, 6 tuiles, embout."""
    y = row * 8
    sc[y:y+8, col*8:(col+1)*8] = btile(0x71)
    sc[y:y+8, (col+1)*8:(col+2)*8] = btile(0x62)
    for k in range(6):
        fill = max(0, min(8, px - 8 * k))
        sc[y:y+8, (col+2+k)*8:(col+3+k)*8] = btile(0x63 + fill)
    sc[y:y+8, (col+8)*8:(col+9)*8] = btile(0x6d)
def bscreen(texts, hp, bar):
    sc = screen(texts + [(5, 1, "3"), (10, 7, "NIDORAN♂"), (15, 8, "5"), (11, 10, f"{hp:>3}/{P['hp']:>3}")], battle_bg())
    hp_bar(sc, 2, 2, bar)
    php = hp * 48 // P["hp"]
    hp_bar(sc, 10, 9, 1 if (hp > 0 and php == 0) else php)
    return sc
h1 = P["hp"] - legit
h2 = h1 - 9 if h1 - 9 > 0 else 1
scenes += [
    (24, 26, bscreen([(1, 14, T("Wild RATTATA", "Un RATTATA")), (1, 16, T("appeared!", "sauvage apparaît!"))], P["hp"], 48)),
    (26, 27, bscreen([(1, 14, T("Enemy RATTATA", "RATTATA ennemi")), (1, 16, T("used TACKLE!", "lance CHARGE!"))], P["hp"], 48)),
    (27, 29, bscreen([(1, 14, T("Enemy RATTATA", "RATTATA ennemi")), (1, 16, T("used TACKLE!", "lance CHARGE!"))], h1, 48)),
    (29, 30, bscreen([(1, 14, "NIDORAN♂"), (1, 16, T("used TACKLE!", "lance CHARGE!"))], h1, 48)),
    (30, 32, bscreen([(1, 14, "NIDORAN♂"), (1, 16, T("used TACKLE!", "lance CHARGE!"))], h1, px_after)),
    (32, 33, bscreen([(1, 14, T("Enemy RATTATA", "RATTATA ennemi")), (1, 16, T("used TACKLE!", "lance CHARGE!"))], h1, px_after)),
    (33, 35, bscreen([(1, 14, T("Enemy RATTATA", "RATTATA ennemi")), (1, 16, T("used TACKLE!", "lance CHARGE!"))], h2, px_after)),
]

def gb_at(t):
    for a, b, s in scenes:
        if a <= t < b: return s
    o = int(t * 8) % 160
    s = np.full((144, 160), 200, np.uint8); s[60:80, :] = np.roll(np.tile(np.arange(160) % 32 * 6, (20, 1)), o, axis=1).astype(np.uint8)
    return s
W, H, FPS, DUR = 1280, 720, 30, 60
X, Y = 100, 60
cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", [a for a in sys.argv[1:] if not a.startswith("--")][0] if len(sys.argv) > 1 else "tests/gb_run.mp4"]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for i in range(DUR * FPS):
    f = np.full((H, W, 3), 30, np.uint8)
    gb = cv2.resize(gb_at(i / FPS), (480, 432), interpolation=cv2.INTER_NEAREST)
    pal = np.stack([gb * 0.9 + 10, gb * 0.95 + 5, gb], -1).astype(np.uint8)   # légère teinte
    f[Y:Y + 432, X:X + 480] = pal
    p.stdin.write(f.tobytes())
p.stdin.close(); p.wait(); print("ok", st5)
