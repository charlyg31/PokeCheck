# PokeCheck

Outil d'aide à la vérification des speedruns **Pokémon Gen 1** (Rouge, Bleu, Jaune, Vert), toutes catégories.

PokeCheck ne dit jamais « triché » ou « légit » : il repère les moments et les éléments qui méritent
d'être vérifiés à la main, avec un indice de suspicion sur 100 et un rapport exportable.

## Installation (Windows)

1. Installe [Python 3.10+](https://www.python.org/downloads/) (coche « Add Python to PATH »).
2. Double-clique sur `lancer.bat`. La première fois, il installe tout seul les dépendances.

Linux / macOS : `./lancer.sh`

## Ce que l'outil analyse

### 🎞️ Vidéo
| Vérification | Ce que ça détecte |
|---|---|
| **Coupures (splices)** | Plusieurs signaux qui cassent au même instant : saut de webcam, saut du timer, coupure audio, images manquantes, changement d'encodage |
| **Overlay** | Décalage sub-pixel des parties fixes du layout (la preuve qui a démasqué le faux record de Pokémon Rouge de Jadiwi) |
| **Images manquantes** | Trous dans l'horodatage de la vidéo |
| **Gels** | Image entièrement figée qui peut masquer un raccord |
| **Netteté** | Portion ré-encodée (qualité différente des zones fixes) |
| **Audio** | Micro-coupures numériques, sauts de volume, durée audio ≠ vidéo |
| **Passages copiés** | Séquences de jeu identiques image par image dans la même vidéo ou avec une autre run (deux vraies tentatives n'ont jamais le même RNG) |
| **Points de contrôle** | Timer LiveSplit et IGT relevés à la main, comparés à la durée réelle de la vidéo |

Pour l'IGT : le jeu compte 60 images par seconde alors que la Game Boy tourne à 59,7275 img/s,
donc l'IGT avance ~0,46 % moins vite que le temps réel. S'il avance **plus** vite que la vidéo,
du temps de jeu a été retiré.

### 📈 Historique du runner (speedrun.com)
Progression des PB, gros sauts près du record, montée très rapide dans le top, avance anormale sur
le n°2, runs refusées ou sans vidéo, records dans beaucoup de catégories en peu de temps.

### 🎲 Chance
Probabilité cumulée des événements chanceux, avec les formules du moteur Gen 1 :
coups critiques (vitesse de base / 512, x8 pour les attaques à taux élevé), emplacements de
rencontre (51, 51, 39, 25, 25, 25, 13, 13, 11, 3 sur 256), DV, raté 1/256, jet de dégâts (217-255).
Comparée au nombre de tentatives du runner.

## Utilisation

1. **Vidéo** : ouvre le fichier (ou colle un lien YouTube/Twitch).
2. Dessine les zones : écran de jeu, webcam, timer, et une ou plusieurs **parties fixes de l'overlay**
   (logo, cadre, image de fond — pas les splits). « Détection automatique » propose des zones.
3. Ajoute au moins deux points de contrôle du timer et/ou de l'IGT.
4. Lance l'analyse. Double-clique un résultat pour aller à ce moment de la vidéo.
5. **Historique** : entre le pseudo speedrun.com du runner.
6. **Chance** : note les moments de chance vus dans la run.
7. **Rapport** : exporte le rapport HTML (avec captures) ou JSON.

Les zones et les points de contrôle sont enregistrés à côté de la vidéo (`*.pokecheck.json`).

## Limites

- Un indice faible n'est pas une preuve : webcam agitée, stream instable ou débit variable peuvent
  donner des faux positifs.
- Un splice très propre entre deux vraies tentatives, sans webcam ni timer visible, reste difficile à voir.
- Les runs sur console n'offrent que la vidéo : pas de fichier d'inputs à rejouer.

## Prévu

- Lecture automatique du timer et de l'IGT (OCR de la police Gen 1)
- Rejeu du RNG sur émulateur pour vérifier que les rencontres / DV / critiques vus sont possibles
- Gen 2 et Gen 3

## Tests

`python tests/make_fake_run.py tests/fake_run.mp4` génère une fausse run truquée
(splice, overlay décalé, passage copié) ; `python tests/run_core.py` l'analyse.
