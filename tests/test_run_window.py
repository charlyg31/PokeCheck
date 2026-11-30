"""Fenêtre de la run : essais avant la run, resets et suite de la diffusion sont mis de côté."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pokecheck.core.models import Finding
from pokecheck.core.run_window import find_run_window, is_intro, new_games, outside_run


def S(t, l1="", l2=""):
    return SimpleNamespace(t=t, l1=l1, l2=l2)


def intro(t, fr=False):
    if fr:
        return [S(t, "Bien le bonjour!", "Bienvenue dans le"), S(t + 2, "Mon nom est CHEN!", "Les gens souvent")]
    return [S(t, "Hello there!", "Welcome to the"), S(t + 1.5, "Welcome to the", "world of POK?MON!"),
            S(t + 4, "My name is OAK!", "People call me"), S(t + 8, "This world is", "inhabited by")]


assert is_intro("Hello there!", "Welcome to the") and is_intro("He?lo there!", "Welcome to th?")
assert not is_intro("Welcome to the", "SAFARI ZONE!") and not is_intro("Welcome to the", "Cable Club!")
assert not is_intro("Hello there!", "")

# 1) trois essais ratés puis la run (2 h) : la run est la dernière partie
smp = intro(30) + intro(330) + intro(900) + intro(1620) + [S(1620 + k * 60, "A", "used TACKLE!") for k in range(100)]
assert new_games(smp) == [30, 330, 900, 1620]
w = find_run_window(smp, 1620 + 7700, claimed=7200)
assert w and abs(w.start - 1600) < 1 and abs(w.end - (1620 + 7200 + 180)) < 1, w
assert w.others == 3
F = [Finding("vidéo", "freeze", 2, "Image figée", "", 400), Finding("vidéo", "freeze", 2, "Image figée", "", 5000),
     Finding("vidéo", "freeze", 2, "Image figée", "", 9100), Finding("vidéo", "cut", 2, "Coupure", "")]
assert outside_run(F, w) == 2
assert [f.severity for f in F] == [0, 2, 0, 2] and "avant la run" in F[0].title and "après la run" in F[2].title

# 2) la run puis un nouvel essai abandonné dans la même diffusion : la run est la première partie
smp = intro(60, fr=True) + intro(60 + 5500, fr=True)
w = find_run_window(smp, 60 + 5500 + 900, claimed=5400)
assert w and abs(w.start - 40) < 1 and w.end <= 60 + 5500, w

# 3) une seule partie qui occupe toute la vidéo : pas de fenêtre (rien à exclure)
assert find_run_window(intro(10), 7300, claimed=7200) is None
# 4) aucune partie assez longue pour le temps annoncé (vidéo coupée) : on ne devine pas
assert find_run_window(intro(10) + intro(400), 3000, claimed=7200) is None
# 5) sans temps annoncé : la partie la plus longue
w = find_run_window(intro(10) + intro(400) + intro(500), 8000)
assert w and abs(w.start - 480) < 1 and w.end == 8000, w
print("fenêtre de la run ok")

# indices vidéo dans les 15 premières ou dernières secondes : information
from pokecheck.core.run_window import video_edges
F = [Finding("vidéo", "splice", 3, "Coupure probable", "", 6559), Finding("vidéo", "splice", 2, "Coupure", "", 3000),
     Finding("vidéo", "freeze", 1, "Image figée", "", 4), Finding("écran", "dv_impossible", 3, "Stats", "", 6560)]
assert video_edges(F, 6564) == 2
assert [f.severity for f in F] == [0, 2, 0, 3] and "fin de la vidéo" in F[0].title
print("début et fin de la vidéo ok")
