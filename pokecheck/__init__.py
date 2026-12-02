__version__ = "1.7.2"
# dernière version qui change les résultats de l'analyse : les runs plus anciennes qui ont des moments à voir sont
# signalées « Analyse à refaire » (fausses alertes corrigées depuis) et refaites avec --refaire-alertes
ANALYSIS_VERSION = "1.7.1"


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
