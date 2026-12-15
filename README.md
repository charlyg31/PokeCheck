# PokeCheck

Outil d'aide à la vérification des speedruns **Pokémon Gen 1** (Rouge, Bleu, Jaune, Vert), toutes catégories.

PokeCheck ne dit jamais « triché » ou « légit » : il repère les moments et les éléments qui méritent
d'être vérifiés à la main, avec un indice de suspicion sur 100 et un rapport exportable.

## Installation (Windows)

1. Installe [Python 3.10+](https://www.python.org/downloads/) (coche « Add Python to PATH »).
2. Double-clique sur `lancer.bat`. La première fois, il installe tout seul les dépendances.

Linux / macOS : `./lancer.sh`

## Toutes les runs de speedrun.com + site (un seul lancement)

```
./lancer.sh --batch --nouvelles --site     # analyse seulement les runs qui n'ont pas encore de résultat
./lancer.sh --batch --tout --site          # recalcule toutes les runs
./lancer.sh --site pokecheck_resultats     # régénère seulement le site
```

Sur le site, chaque run a ses boutons « Compte rendu » (.txt), « Données complètes » (.json) et « Enregistrer en
PDF » ; la page d'accueil propose l'archive de tous les comptes rendus (.zip) et un tableau récapitulatif (.csv,
pour Excel). Tout est dans `site/telechargements/`, régénéré à chaque `--site`.

Pour chaque run vérifiée des jeux Gen 1 (record actuel de chaque joueur, ou `--portee toutes`), PokeCheck
télécharge la vidéo (720p par défaut) dans un dossier temporaire, cadre l'écran automatiquement, fait toute
l'analyse (vidéo, audio, écran du jeu, combats, DV, RNG, critiques, passages copiés, historique du runner),
écrit `pokecheck_resultats/resultats/<id>.json`, puis supprime la vidéo. On peut l'arrêter et le relancer :
`--nouvelles` reprend où il s'était arrêté (`--reessayer` refait les runs en erreur).
Les dossiers temporaires laissés par une analyse plantée ou arrêtée de force (redémarrage, instance tuée) sont
supprimés automatiquement au lancement du batch et à la fin de chaque analyse.

Les stats du Pokémon principal relevées au level up sont comparées à celles de toutes les autres runs de la même
version déjà analysées : en Rouge/Bleu, tout le monde a exactement les mêmes (manip du Nidoran). Une run nettement plus
faible à plusieurs niveaux, sans jamais retomber sur les stats habituelles, est signalée (« à voir » si le temps annoncé
est de haut niveau, simple information pour une run lente). Les résultats déjà enregistrés sont revus au lancement du
batch, sans retélécharger la vidéo ; `analyse_video.py` / `--reference` fait la même chose pour une vidéo isolée.

Quand une version corrige des fausses alertes, les runs analysées avant qui ont des moments à voir apparaissent
« Analyse à refaire » sur le site, sans leurs alertes. `--refaire-alertes` (avec `--nouvelles`) refait seulement
celles-là :

```
./lancer.sh --batch --nouvelles --refaire-alertes --site
```
Options : `--jeu Yellow`, `--categorie Glitchless`, `--top 100` (défaut ; 0 = tous), `--limite 20`, `--hauteur 1080`
(défaut), `--hacks` pour inclure les ROM hacks (exclues par défaut : leurs données de jeu diffèrent).

Plusieurs vidéos en même temps : `--instances 4` lance 4 analyses en parallèle, chacune dans son propre
processus (environ 2 Go de mémoire et un cœur par instance, plus la place des vidéos téléchargées).
Chaque ligne du journal commence par le numéro de l'instance ; une run qui plante n'arrête pas les autres.
```
./lancer.sh --batch --nouvelles --instances 4 --site
```

Si l'écran du jeu n'a pas pu être lu (cadrage incertain, écran trop petit, jeu différent), la run est marquée
« Analyse partielle » avec la raison, au lieu de « Rien à signaler ».

Le timer LiveSplit est trouvé tout seul : là où des chiffres défilent au rythme de la vidéo, hors de l'écran du
jeu et de la webcam (le plus grand, pas celui du segment). Ses chiffres sont appris là où il s'arrête à la fin de
la run (il affiche alors le temps annoncé), ou à défaut au début de la run (discours du Prof. Chen). Il est
ensuite lu toutes les demi-secondes : un timer qui saute par rapport à la vidéo montre un morceau retiré, un
temps final différent du temps annoncé est signalé. Si la lecture n'est pas cohérente, le timer est laissé de côté.

#### YouTube : « Sign in to confirm you're not a bot »
Après beaucoup de téléchargements depuis la même adresse IP, YouTube peut bloquer le serveur. Les runs concernées
sont marquées « Bloqué par YouTube » (pas « Erreur »), le batch s'arrête après 3 blocages d'affilée au lieu de
tout marquer, et elles sont refaites automatiquement au lancement suivant.

Quel que soit le nombre d'instances, un seul téléchargement a lieu à la fois, avec 20 s de pause entre deux
(`--pause-telechargements 60` pour espacer plus) : ce sont les rafales de téléchargements qui déclenchent le
blocage. Les analyses, elles, tournent toujours en parallèle.

**Sans compte ni cookies (à essayer d'abord)** : un fournisseur de jetons PO fait passer yt-dlp pour un vrai
navigateur auprès de YouTube, sans rien qui expire. Avec Docker sur le serveur :
```
docker run --name bgutil-provider -d --restart unless-stopped -p 4416:4416 --init brainicism/bgutil-ytdlp-pot-provider
.venv/bin/pip install -U bgutil-ytdlp-pot-provider "yt-dlp[default]"
./lancer.sh --batch --nouvelles --instances 14 --site
```
yt-dlp trouve le fournisseur tout seul. Ne donne pas `--cookies` en même temps : jetons et cookies d'un autre
navigateur se contredisent. yt-dlp a aussi besoin de Deno pour YouTube (`curl -fsSL https://deno.land/install.sh | sh`, puis `~/.deno/bin` dans le PATH).

**Connecter un compte YouTube** (si le blocage continue) : le bot garde les jetons PO et ne se sert du compte
que pour les vidéos que YouTube refuse sans compte, pour l'exposer le moins possible. Utilise un **compte Google
secondaire**, jamais ton compte principal (un compte qui télécharge beaucoup peut être limité) :
1. ouvre une fenêtre de navigation privée et connecte-toi à YouTube avec ce compte ;
2. dans le même onglet, va sur `https://www.youtube.com/robots.txt` ;
3. exporte les cookies de youtube.com au format Netscape (extension « Get cookies.txt LOCALLY ») dans un fichier
   `compte_youtube.txt` ;
4. ferme la fenêtre privée **sans te déconnecter** : les cookies ne sont alors plus jamais renouvelés par le
   navigateur et restent valables bien plus longtemps ;
5. dépose `compte_youtube.txt` dans le dossier des résultats (`pokecheck_resultats/`, à côté de `resultats/`), ou
   donne son chemin avec `--compte`. Rien d'autre à changer : le batch le trouve au lancement suivant.

Le fichier n'est jamais modifié (chaque téléchargement travaille sur sa propre copie). `compte_youtube.etat`, à côté,
donne le résultat du dernier essai avec le compte : « ok », ou « refusé » quand les cookies ont expiré ; il suffit
alors de refaire les étapes 1 à 5. `--cookies` existe toujours pour forcer des cookies sur tous les téléchargements.

Le site (`pokecheck_resultats/site/index.html`) est statique : il se met sur n'importe quel hébergement
(GitHub Pages, serveur web…). Aux couleurs de la Game Boy : un onglet par catégorie, le classement trié par
temps comme le top 100 de speedrun.com (médailles, recherche, mini-frise de chaque run), et un clic sur une run
ouvre sa page : écran-titre façon Game Boy, frise minute par minute, moments à regarder (liens directs vers la
vidéo), chance par tranche de 5 minutes, courbes des critiques, DV, progression des records du runner, journal
de lecture. Graphiques en SVG. Présentation neutre : pas de note de suspicion.

Le site existe en français et en anglais : le français à la racine, l'anglais dans `site/en/`, avec un bouton
« Français / English » en haut de l'accueil et de chaque page (qui ouvre la même page dans l'autre langue). Au
premier passage, l'accueil suit la langue du navigateur ; ensuite, le choix du visiteur est retenu. Les constats
de l'analyse, écrits en français, sont traduits à l'affichage (`pokecheck/i18n.py`), y compris pour les runs
analysées avec une ancienne version : pas besoin de refaire les analyses, un `--site` suffit. Les comptes rendus
et le tableau récapitulatif anglais sont dans `site/en/downloads/`.

Comptez environ 25 à 40 minutes d'analyse par run d'1 h 45 sur un processeur récent.

### Cadrage automatique
L'écran de jeu est trouvé grâce à la boîte de texte du jeu, toujours sur les 6 dernières lignes de l'écran Game
Boy et sur toute sa largeur. Elle est cherchée au début de la vidéo **et** dans toute la vidéo (une longue attente
avant la run ne gêne pas), avec deux méthodes indépendantes :
1. **sa bordure** (traits horizontaux et verticaux, détectés par leurs contours) : ne dépend ni de la palette ni des
   proportions, donc marche aussi sur un écran étiré en 4:3 ou en 16:9 ; la zone est ensuite ajustée avec les
   vraies tuiles de la bordure, largeur et hauteur cherchées séparément ;
2. **la corrélation avec les vraies tuiles**, à toutes les échelles et plusieurs étirements, pour les écrans petits
   ou flous.

Chaque zone candidate est recalée au pixel près sur la grille des tuiles (par demi-pixels, puis au sous-pixel). Les
tuiles de la bordure font partie de l'alphabet du lecteur : la boîte doit tomber exactement à sa place, coins en
colonnes 0 et 19, ce qui écarte un cadre décalé d'une tuile entière. On garde la zone où la boîte est à sa place
sur le plus d'images, puis celle où l'on lit le plus de lettres.

Testé sur 9 vidéos difficiles : écran étiré en 16:9 et en
4:3, palette verte d'émulateur avec overlays, Super Game Boy avec bordure, Jaune en couleur, petit écran (×1,5) en
1080p, grand écran plein hauteur, 8 minutes d'attente avant la run, écran étiré au milieu d'overlays : les 9 sont
cadrés à moins d'un demi-pixel Game Boy près.

**Si un écran n'est vraiment pas trouvé** (jeu filmé avec un téléphone, par exemple) : chaque page de run montre le
cadrage utilisé, avec des graduations en pixels. Ajoute la zone dans `zones.json` (dossier des résultats) :
```json
{ "z0e15k8m": [480, 14, 770, 693] }
```
À peu près suffit (la zone est recalée toute seule) ; au lancement suivant du batch, la run est refaite.

Sur un grand écran (6 à 8 pixels vidéo par pixel Game Boy), la boîte de texte est recalée sur les deux traits
verticaux de chaque côté de sa bordure, lus dans un profil médian (le texte y disparaît) : la corrélation du
gabarit entier, dominée par les longs traits horizontaux, acceptait parfois une boîte trop étroite d'une tuile,
et le cadre partait alors de travers. Si la lecture reste presque nulle ou incohérente (qualité < 40/100), la
run est marquée « Analyse partielle » au lieu de « Rien à signaler ». Les versions japonaises ne sont pas lues
à l'écran (police japonaise non prise en charge) : seules la vidéo, le son et le temps sont vérifiés.

**Pour que le cadrage automatique soit corrigé**, lance un diagnostic sur la run : il rassemble dans
`diagnostic_<id>.zip` (environ 10 Mo) des images de la vidéo en pleine résolution et le journal détaillé du
cadrage, sans garder la vidéo :
```
python run.py --batch --diagnostic mr5x75gy ydo5qpvz --cookies cookies.txt
```

La lecture fonctionne aussi sur les vidéos difficiles :
- écran coupé en haut ou sur un bord par le layout (la partie visible suffit) ;
- petit écran (moins de 2 pixels vidéo par pixel Game Boy) : recalage au quart de pixel ;
- vidéo floue ou très compressée : lecture sur la médiane de 3 images consécutives et polices floutées ;
- palettes colorées (Super Game Boy, GBC, émulateur).

### Pokémon renommés
En combat, l'écran n'affiche que le surnom (« A », « NIDO »…). L'espèce est retrouvée avec les textes du jeu :
la proposition de surnom après une capture ou un cadeau, les évolutions (« A evolved into NIDORINO! »), et les
surnoms fixes des échanges en jeu. Les critiques et les stats sont ensuite calculés avec la bonne espèce, avant et
après chaque évolution. Plusieurs Pokémon peuvent porter le même surnom : le niveau affiché en combat dit
lequel est sur le terrain, et chacun garde sa propre espèce.

Surtout, l'espèce du Pokémon du joueur est **reconnue à son sprite de dos** en combat (les 151 sprites de
pret/pokered, agrandis deux fois et coupés comme le fait le jeu, `ScaleSpriteByTwo`) : un Carapuce « A » et un
Nidoran♂ « A » ne sont plus confondus, même au même niveau, et une capture attribuée au mauvais surnom est
corrigée. Chaque relevé de stats, chaque coup et chaque K.O. est rattaché à l'espèce vue à l'écran à ce
moment-là. Sur 604 sprites de test (4 palettes, écran de 2,25 à 4 fois, flou, compression forte) : 100 %
reconnus, aucune erreur, et rien n'est reconnu hors combat. Si l'espèce reste inconnue : `--surnom A=NIDORAN_M`.

## Mode ligne de commande (serveur sans écran)

```
./lancer.sh --cli "https://youtu.be/xxxx"
./lancer.sh --cli run.mp4 --game 720,0,1200,1080 --timer 370,470,250,90 --timer-cp 95=1:02.35 \
            --overlay 10,10,200,60 --version rb --claimed 1:43:40 --runner SlNNED --out rapport/
```

Produit `rapport.html`, `rapport.json` et `lu_a_l_ecran.txt` dans le dossier de sortie. Un lien est
téléchargé dans un dossier temporaire supprimé à la fin (sauf `--keep-video`). `--help` liste les options.

Conseils de réglage :
- `--timer` : seulement le grand chiffre du timer LiveSplit, et un `--timer-cp` (moment de la vidéo =
  valeur affichée) pour activer la lecture automatique ;
- `--overlay` : un logo, un texte ou un cadre **bien contrasté** qui ne bouge jamais ; une zone sombre et
  unie est refusée (« trop peu contrastée ») ;
- si un même indice revient des centaines de fois, l'outil le met en « Info » et l'indique : c'est un
  réglage de zone, pas la run.

## Ce que l'outil analyse

### 🎞️ Vidéo
| Vérification | Ce que ça détecte |
|---|---|
| **Coupures (splices)** | Plusieurs signaux qui cassent au même instant : saut de webcam, saut du timer, coupure audio, images manquantes, changement d'encodage |
| **Overlay** | Décalage sub-pixel des parties fixes du layout (la preuve qui a démasqué le faux record de Pokémon Rouge de Jadiwi) |
| **Images manquantes** | Trous dans l'horodatage de la vidéo (moins de 3 s : indice faible, courant sur une diffusion ; le chrono à l'écran doit avoir avancé d'autant) |
| **Gels** | Image entièrement figée qui peut masquer un raccord (indice faible : sur une diffusion, c'est presque toujours le stream qui perd des images) |
| **Netteté** | Portion ré-encodée (qualité différente des zones fixes) |
| **Audio** | Micro-coupures numériques, sauts de volume, durée audio ≠ vidéo, décalage son/image qui change d'un coup (sessions d'enregistrement recollées) |
| **Passages copiés** | Séquences de jeu identiques image par image dans la même vidéo ou avec une autre run (deux vraies tentatives n'ont jamais le même RNG). Si le timer et la webcam diffèrent aux deux endroits, c'est le jeu qui a rejoué la même séquence (démarrage après un reset, même manip) : simple indice |
| **Points de contrôle** | Timer LiveSplit et IGT relevés à la main, comparés à la durée réelle de la vidéo |
| **Lecture automatique du timer** | À partir d'un seul point de contrôle, l'outil apprend la police du timer dans la vidéo, lit le timer sur toute la run et repère chaque saut par rapport à la vidéo |

### 📜 Lecture de l'écran du jeu
PokeCheck lit l'écran Game Boy avec la police exacte du jeu (grille de 20 x 18 tuiles, positions
reprises de pokered). La zone de jeu est recalée automatiquement au pixel près. Il relève :
- les rencontres sauvages (espèce + niveau) et signale celles qui n'existent nulle part dans la version ;
- les K.O. et le Pokémon du joueur au moment du K.O. (pour la stat exp) ;
- les level up et la boîte de stats, et l'écran de résumé (n° Pokédex, niveau, PV max, stats) :
  les DV sont vérifiés automatiquement ;
- l'IGT affiché sur la carte dresseur et l'écran de sauvegarde, comparé à la durée de la vidéo ;
- les combats : attaques utilisées, coups critiques, ratés, changements de stats (+/-), Protection et
  Mur Lumière, PV du joueur et barre de PV adverse. Chaque coup est recalculé : dégâts exacts pour les
  attaques adverses (PV du joueur en chiffres), à ±1 pixel pour le premier coup porté à un Pokémon
  adverse. Ce qui n'est pas visible à l'écran (badges, DV adverses) est testé dans toutes ses valeurs
  pour ne jamais signaler un coup légitime.

Les barres de PV sont lues avec leur forme exacte (pret/pokered `DrawHPBar`, tuiles de
`font_battle_extra.png` : bords noirs aux lignes 2 et 5, remplissage aux lignes 3-4), directement dans la vidéo
suréchantillonnée 8 fois, au sous-pixel près. Sur 800 barres de test (écran de 1,3 à 5 fois la taille d'origine,
flou, compression forte, palettes Game Boy, DMG, Super Game Boy et couleurs, cadrage décalé d'un demi-pixel),
100 % sont lues, toutes à 1 pixel près, et aucune barre n'est inventée sur un écran qui n'en a pas.

### ⏱️ Début et fin de la run
Une vidéo contient souvent des essais avant la run (resets pour une manip), ou la suite de la diffusion après.
Chaque nouvelle partie commence par le discours du Prof. Chen (« Hello there! Welcome to the world of
POKéMON! », « Bien le bonjour! »…) : chaque discours lu est un départ de partie, et la run est celle qui dure le
temps annoncé sur speedrun.com. L'écran n'est vérifié que pendant la run (pas de « A », « A (2) », « A (3) »
venus des essais), et ce que l'analyse vidéo trouve avant ou après (gels, coupures, passages identiques) est
seulement indiqué, sans compter.

### 💾 Retour en arrière du jeu (sauvegarde rechargée, essais montés)
Le RNG de la 1re génération ne se suit pas depuis une vidéo (il mélange à chaque tirage le registre DIV de la
console, qui dépend de chaque cycle depuis l'allumage). Mais l'état du jeu a une comptabilité stricte, et une
sauvegarde rechargée (savestate) ou un montage de plusieurs essais la casse :
- **le niveau ne baisse jamais** : chaque Pokémon (surnom + espèce vue sur le sprite) est suivi niveau par
  niveau ; un niveau déjà dépassé qui revient, avec les mêmes PV max qu'avant, est signalé. Un deuxième Pokémon
  du même nom (niveaux qui alternent) ou un chiffre mal lu (mêmes PV max à deux niveaux) ne le sont pas ;
- **l'expérience ne baisse jamais** : chaque « X gained N EXP. Points! » est relu et gardé seulement s'il
  respecte la formule exacte du jeu (expérience de base de l'adversaire × niveau / 7, partagée, x1,5 contre un
  dresseur ou pour un Pokémon échangé : engine/battle/experience.asm). Si un Pokémon a gagné de quoi passer au
  niveau suivant (courbes de croissance du jeu) mais est encore au même niveau ensuite, de l'expérience a été
  perdue. Pas de comptabilité avec le Multi Exp, ni quand deux Pokémon du même nom ont combattu ensemble ;
- **les vitamines** (PV Plus, Protéine, Fer, Carbone, Calcium : « A's ATTACK rose. ») ajoutent 2560 points de
  stat exp ; elles sont relevées et comptées dans la vérification des DV et des stats ;
- **les PV ne remontent pas tout seuls en combat** : entre deux lectures sûres (même nombre deux fois, d'accord
  avec la barre) du même Pokémon (surnom, espèce, PV max), des PV qui remontent sans objet, Repos, Soin, Vol-Vie
  ou Vampigraine lus entre les deux sont signalés. Au moindre texte inconnu entre les deux, rien n'est conclu ;
- **l'argent ne sort pas de nulle part** : l'argent affiché (boîte du magasin, carte dresseur) ne peut pas
  dépasser l'argent d'avant + les gains de fin de combat, ventes et Jackpot lus entre-temps (les achats ne font
  que baisser). Comparé seulement si chaque combat de dresseur entre les deux a son gain lu.

Une run découpée avec des sauvegardes d'émulateur, coupée exactement à l'image de la sauvegarde, garde tout
cela parfaitement continu : c'est le **décalage son/image** qui la trahit. Les bruits du jeu (menu, coups, entrée
en combat, PV qui descendent) démarrent avec ce qui change à l'écran ; le décalage entre le son et l'image est
mesuré par tranches de 2 minutes (corrélation entre les attaques du son et les changements brusques de l'écran
du jeu). Il reste le même tout au long d'un enregistrement continu ; deux sessions d'enregistrement recollées
n'ont presque jamais exactement le même, et le décalage change alors d'un coup à l'endroit de la coupure.

### 🛡️ Fiabilité
Rien de ce qui vient de l'écran n'est pris pour argent comptant :
- les PV chiffrés du joueur doivent donner exactement la barre affichée (`hp × 48 ÷ max` pixels) ;
  un chiffre mal lu est rejeté ;
- une valeur n'est retenue qu'après plusieurs lectures identiques (au moins 3 après un coup) ;
- les stats du joueur ne servent qu'au même niveau et à la même espèce que pendant le coup ;
- si une bonne partie des coups paraît impossible, c'est la lecture qui se trompe, pas le jeu : ces coups
  sont mis en info et le rapport le dit ;
- chaque run reçoit une **note de fiabilité de la lecture** (0-100) : valeurs qui « scintillent » sur une seule
  lecture, caractères illisibles dans les textes, accord PV / barre. En dessous de 85 aucun point tiré de
  l'écran ne peut être « À regarder de près », en dessous de 65 il reste une simple remarque ;
- chaque moment à voir est accompagné d'une capture de l'écran juste avant et juste après, sur le site
  et dans le rapport, pour vérifier d'un coup d'œil.

Tout est listé dans « Combats & DV → Lu à l'écran » et peut être envoyé au solveur de DV pour correction.
Les textes sont reconnus en anglais (pret/pokered) et en français (einstein95/pokered-fr, police avec
accents et noms d'attaques français) ; les nombres dans toutes les langues.

Un lien YouTube ou Twitch peut être analysé directement : la vidéo est téléchargée dans un dossier
temporaire, les zones sont détectées automatiquement, et le fichier est supprimé quand on ouvre une
autre vidéo ou qu'on ferme PokeCheck.

Pour l'IGT : le jeu compte 60 images par seconde alors que la Game Boy tourne à 59,7275 img/s,
donc l'IGT avance ~0,46 % moins vite que le temps réel. S'il avance **plus** vite que la vidéo,
du temps de jeu a été retiré. Le même IGT relu plusieurs minutes plus tard veut dire que la même sauvegarde a
été rechargée (reset puis CONTINUER) : simple information. Les indices vidéo des 15 premières et dernières
secondes (début ou fin du stream, générique) sont aussi seulement indiqués.

### 📈 Historique du runner (speedrun.com)
Progression des PB, gros sauts près du record, montée très rapide dans le top, avance anormale sur
le n°2, runs refusées ou sans vidéo, records dans beaucoup de catégories en peu de temps.

### ⚔️ Combats & DV
Toutes les formules viennent du désassemblage [pret/pokered](https://github.com/pret/pokered)
(`CalcStat`, `CalculateDamage`, `CriticalHitTest`, `GainExperience`…).

- **Solveur de DV** : on note les K.O. (stat exp calculée, partage entre participants compris),
  les vitamines et les stats affichées à chaque level up. L'outil retrouve les DV possibles, ou
  signale des stats impossibles (ROM modifiée, tentatives différentes recollées…).
- **Rencontres** : vérifie qu'un Pokémon à ce niveau existe bien à cet endroit dans la version
  jouée (Rouge, Bleu, Jaune), et donne sa probabilité.
- **Dégâts** : recalcule les 39 jets possibles (217 à 255), critique ou non, avec STAB, table des
  types Gen 1, niveaux de stats, boosts de badge (et leur bug de cumul), Protection / Mur Lumière.
  Contre un Pokémon sauvage, tous ses DV possibles sont testés.

### 🔀 Suivi du RNG
L'état exact du RNG ne peut pas être lu dans une vidéo (la routine `Random_` ajoute à chaque tirage le
registre DIV de la Game Boy, jamais affiché). PokeCheck suit donc deux choses :

- **Le DSum** (hRandomAdd + hRandomSub, modulo 256) : DIV s'y annule, il ne bouge que par les retenues
  (environ −0,5 par frame en exploration, +0,5 en combat). Chaque rencontre sauvage, datée à la frame
  par le flash d'écran, donne une plage de DSum (rencontre si hRandomAdd < taux de la zone, emplacement
  choisi par hRandomSub). Un filtre suit le DSum d'une rencontre à l'autre et signale les **ruptures de
  continuité**, typiques d'un raccord entre deux tentatives. Les vitesses de dérive sont réestimées sur la
  run elle-même. Validé avec un simulateur qui exécute la routine `Random_` exacte : aucune fausse alerte
  sur les runs honnêtes simulées, mais seulement une partie des raccords est repérée (environ 1 sur 4) :
  c'est un indice, pas un détecteur fiable à lui seul.
- **Les DV d'un Pokémon sauvage** : une rencontre utilise des valeurs consécutives de hRandomAdd (test
  de rencontre < taux de la zone, puis octet bas puis octet haut des DV). Le DIV avançant d'un nombre fixe
  de cycles entre ces appels, elles sont liées : en Rouge/Bleu `(3 × bas − 2 × haut − 202) mod 256 < taux + 6`,
  en Jaune `(3 × bas − 2 × haut − 200) mod 256 < taux + 7` (bas = 16 × Vitesse + Spécial, haut = 16 × Attaque
  + Défense). Cette relation reproduit exactement les 14 listes publiées de DV possibles par taux de
  rencontre. Des DV hors de cette relation pour un Pokémon capturé sont signalés (« impossibles pour un
  Pokémon sauvage »), automatiquement si la capture est lue à l'écran, ou via le solveur de DV.
- **La courbe des critiques** : critiques obtenus comparés aux critiques attendus (probabilité exacte de
  chaque coup, d'après la vitesse de base et les attaques à taux élevé), au fil de la run, pour le joueur
  (favorables) et pour les adversaires (défavorables), avec la marge normale (± 2 écarts-types). Probabilité
  exacte (loi de Poisson-binomiale) d'avoir autant de chance ; affichée dans « Combats & DV → Critiques »,
  dans le rapport HTML et dans `critiques.png` en ligne de commande. Ne comptent pas : les tours suivants de
  Ligotage, Étreinte, Danse Flamme ou Claquoir (le jeu reprend les dégâts du premier tour sans nouveau tirage),
  les attaques sans effet (« It doesn't affect »), et l'attaquant sous Puissance voit ses critiques divisés par
  4 (bug du jeu). Quand l'adversaire frappe, tout l'écran tremble : la boîte de texte relue de travers ne crée
  plus une deuxième attaque (avant la 1.3.2, chaque coup adverse comptait souvent deux fois, et la courbe des
  critiques subis tombait vers la moitié de l'attendu).
  Les runs envoyées sur speedrun.com restent un peu sous l'attendu pour les critiques subis : une run où un
  critique adverse a coûté trop cher est en général recommencée, pas terminée ni envoyée.
- **La cohérence statistique** : critiques, précision (touche si aléatoire < précision × 255 / 100), jets de
  dégâts et DV comparés aux probabilités exactes du jeu. Indice de chance global et par tranche de 5 minutes ;
  une run sans aucun passage malchanceux est signalée (signature d'une run recollée à partir des meilleures
  tentatives).

### 🎲 Chance
Probabilité cumulée des événements chanceux, avec les formules du moteur Gen 1 :
coups critiques (vitesse de base / 512, x8 pour les attaques à taux élevé, bug de Puissance), emplacements de
rencontre (51, 51, 39, 25, 25, 25, 13, 13, 11, 3 sur 256), DV, raté 1/256, jet de dégâts (217-255),
choix d'attaque de l'adversaire.
Comparée au nombre de tentatives du runner.

## Utilisation

1. **Vidéo** : ouvre le fichier, ou colle un lien YouTube/Twitch.
2. Dessine les zones : écran de jeu, webcam, timer, et une ou plusieurs **parties fixes de l'overlay**
   (logo, cadre, image de fond — pas les splits). « Détection automatique » propose des zones.
3. Ajoute un point de contrôle du timer (pour la lecture automatique) et/ou deux de l'IGT.
4. Lance l'analyse. Double-clique un résultat pour aller à ce moment de la vidéo.
5. **Historique** : entre le pseudo speedrun.com du runner.
6. **Combats & DV** : note les K.O., les level up, les rencontres et les dégâts vus.
7. **Chance** : note les moments de chance vus dans la run.
8. **Rapport** : exporte le rapport HTML (avec captures) ou JSON.

Les zones et les points de contrôle sont enregistrés à côté de la vidéo (`*.pokecheck.json`).

## Limites

- Un indice faible n'est pas une preuve : webcam agitée, stream instable ou débit variable peuvent
  donner des faux positifs.
- Un splice très propre entre deux vraies tentatives, sans webcam ni timer visible, reste difficile à voir.
- Les runs sur console n'offrent que la vidéo : pas de fichier d'inputs à rejouer.

## Prévu

- Rejeu de fichiers d'inputs d'émulateur (.bk2) pour vérifier le RNG des runs sur émulateur
- Pas sans rencontre dans les herbes comme observations supplémentaires du DSum
- Gen 2 et Gen 3

## Données

Les polices viennent de pret/pokered (`gen1_font.png`) et einstein95/pokered-fr (`gen1_font_fr.png`) ; les
Pokémon, attaques, sprites de dos, évolutions et courbes d'expérience de `pokecheck/data` sont extraits de
pret/pokered, pret/pokeyellow et einstein95/pokered-fr.

## Développement

Les tests automatiques et les scripts d'extraction des données ne sont pas dans ce dépôt : ils sont dans le kit
de développement (`PokeCheck-dev.zip`), à décompresser dans ce dossier, à côté de `run.py`, puis
`python tests/run_all.py --rapide` (sans vidéo) ou `python tests/run_all.py` (tout).
