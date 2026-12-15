__version__ = "1.7.10"
# dernière version qui change les résultats de l'analyse : les runs plus anciennes qui ont des moments à voir sont
# signalées « Analyse à refaire » (fausses alertes corrigées depuis) et refaites avec --refaire-alertes
ANALYSIS_VERSION = "1.7.6"


# dernière version qui a amélioré la recherche de l'écran du jeu : les analyses partielles (écran non trouvé) plus
# anciennes sont refaites avec --refaire-alertes
FRAMING_VERSION = "1.7.7"


def _vt(v) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except ValueError:
        return (0,)


def stale_alert(res: dict) -> bool:
    """Résultat avec au moins un moment à voir, calculé avant la dernière version qui a changé l'analyse."""
    if res.get("status") != "ok" or _vt(res.get("pokecheck_version")) >= _vt(ANALYSIS_VERSION):
        return False
    return any(f.get("severity", 0) >= 2 for f in (res.get("analysis") or {}).get("findings", []))


def stale_partial(res: dict) -> bool:
    """Analyse partielle (écran du jeu non lu) faite avant la dernière amélioration du cadrage."""
    if res.get("status") != "ok" or _vt(res.get("pokecheck_version")) >= _vt(FRAMING_VERSION):
        return False
    return ((res.get("analysis") or {}).get("screen_status") or {}).get("ok") is False
