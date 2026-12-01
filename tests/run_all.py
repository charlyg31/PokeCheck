"""Lance tous les tests et affiche un tableau. `--rapide` : sans les vidéos ; `--cadrage` : avec le test du
cadrage automatique sur 9 vidéos difficiles (environ 25 minutes de plus)."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

UNIT = [
    ("test_gen1", "formules du jeu (stats, dégâts, critiques, rencontres)"),
    ("test_wild_dvs", "corrélation des DV sauvages (listes publiées)"),
    ("test_crits", "statistiques de critiques"),
    ("test_history", "historique speedrun.com"),
    ("test_nicknames", "surnoms, évolutions, échanges, surnoms partagés"),
    ("test_double_hits", "attaques comptées une fois, Thrash, textes en cours d'écriture"),
    ("test_dv_cases", "DV : surnoms partagés, vitamines, vraie impossibilité"),
    ("test_damage_cases", "dégâts : barre non relue, stats périmées, vraie anomalie"),
    ("test_hpbar", "barres de PV : taille, flou, compression, palettes"),
    ("test_sprites", "espèce du Pokémon du joueur reconnue à son sprite de dos"),
    ("test_run_window", "fenêtre de la run (essais avant, resets, suite de la diffusion)"),
    ("test_blocked", "blocage YouTube (« not a bot »)"),
    ("test_textbox_fit", "grand écran : boîte de texte recalée sur sa bordure"),
    ("test_ledger", "expérience, niveaux et vitamines (retour en arrière du jeu)"),
    ("test_hp_money", "PV qui remontent sans soin, argent sorti de nulle part"),
]
VIDEO = [
    ("test_dsum", "suivi du DSum (simulateur, long)"),
    ("test_screen", "vidéo Game Boy avec 3 triches plantées"),
    ("test_ocr", "lecture du timer, morceau retiré"),
    ("test_dsum_video", "DSum sur vidéo"),
    ("run_core", "run truquée (coupure, copie, timer)"),
    ("run_legit", "run propre difficile (aucune fausse alerte)"),
    ("test_hard", "écran coupé, petit écran flou"),
    ("test_reuse_routine", "copies contre routines répétées"),
    ("test_reuse_replay", "séquence rejouée par le jeu contre vidéo recollée"),
    ("test_avsync", "décalage son/image : continu contre sessions recollées"),
    ("test_batch", "batch speedrun.com (simulé)"),
    ("test_parallel", "plusieurs instances"),
    ("test_zones", "zone de jeu donnée à la main (zones.json)"),
]

CADRAGE = [("test_framing", "cadrage : étiré, palettes, SGB, petit/grand écran, attente, overlays (long)")]

if __name__ == "__main__":
    tests = UNIT + ([] if "--rapide" in sys.argv else VIDEO) + (CADRAGE if "--cadrage" in sys.argv else [])
    rows, failed = [], 0
    for name, what in tests:
        t = time.time()
        try:
            r = subprocess.run([sys.executable, os.path.join(HERE, name + ".py")], cwd=ROOT, capture_output=True,
                               text=True, timeout=1800)
            ok, tail = r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
        except subprocess.TimeoutExpired:
            ok, tail = False, ["délai dépassé"]
        failed += not ok
        rows.append((name, what, ok, time.time() - t, tail[0]))
        print(f"{'OK    ' if ok else 'ÉCHEC '} {name:20} {time.time() - t:6.0f} s  {what}" +
              ("" if ok else f"\n        {tail[0][:160]}"), flush=True)
    print(f"\n{len(rows) - failed}/{len(rows)} tests réussis")
    sys.exit(1 if failed else 0)
