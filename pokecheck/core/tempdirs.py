"""Dossiers temporaires des analyses (vidéo téléchargée, images) et ménage de ceux laissés par une analyse
plantée ou arrêtée de force (redémarrage du serveur, instance tuée) : sans ça ils s'accumulent et remplissent
le disque.

Chaque dossier porte le numéro du processus qui l'a créé (fichier .pokecheck_pid) : s'il ne tourne plus, le
dossier est un reste et il est supprimé. Les anciens dossiers sans ce fichier (versions précédentes) sont supprimés
s'ils datent d'avant le lancement du batch en cours, ou quand plus rien n'y a été écrit depuis ANCIEN heures. Un dossier gardé exprès (--garder-video) porte .pokecheck_garder et n'est jamais
touché."""
from __future__ import annotations

import os
import shutil
import tempfile
import time

PREFIX = "pokecheck_"
PID_FILE = ".pokecheck_pid"
KEEP_FILE = ".pokecheck_garder"
ANCIEN = float(os.environ.get("POKECHECK_TEMP_ANCIEN", "24"))      # heures


def make(prefix: str = PREFIX) -> str:
    """Comme tempfile.mkdtemp, avec le numéro du processus propriétaire."""
    d = tempfile.mkdtemp(prefix=prefix)
    try:
        with open(os.path.join(d, PID_FILE), "w") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    return d


def keep(d: str):
    """Le dossier est gardé exprès : le ménage ne le supprimera pas."""
    try:
        open(os.path.join(d, KEEP_FILE), "w").close()
        os.remove(os.path.join(d, PID_FILE))
    except OSError:
        pass


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:                 # Windows : os.kill(pid, 0) n'est pas fiable, on considère vivant
        return True
    return True


def _last_write(d: str) -> float:
    t = os.path.getmtime(d)
    for root, _dirs, files in os.walk(d):
        for f in files:
            try:
                t = max(t, os.path.getmtime(os.path.join(root, f)))
            except OSError:
                pass
    return t


def _size(d: str) -> int:
    n = 0
    for root, _dirs, files in os.walk(d):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n


def stale(d: str, now: float | None = None, before: float | None = None) -> bool:
    if os.path.exists(os.path.join(d, KEEP_FILE)):
        return False
    try:
        pid = int(open(os.path.join(d, PID_FILE)).read().strip())
    except (OSError, ValueError):
        pid = None
    if pid is not None:
        return pid != os.getpid() and not _alive(pid)
    last = _last_write(d)
    return (before is not None and last < before) or (now or time.time()) - last > ANCIEN * 3600


def cleanup(base: str | None = None, log=None, before: float | None = None) -> tuple[int, int]:
    """Supprime les restes d'analyses terminées ou plantées. before : heure de lancement du batch, les dossiers
    sans numéro de processus écrits avant sont des restes. Renvoie (nombre de dossiers, octets libérés)."""
    base = base or tempfile.gettempdir()
    n = freed = 0
    now = time.time()
    try:
        names = os.listdir(base)
    except OSError:
        return 0, 0
    for name in names:
        d = os.path.join(base, name)
        if not name.startswith(PREFIX) or not os.path.isdir(d) or os.path.islink(d):
            continue
        try:
            if not stale(d, now, before):
                continue
            size = _size(d)
            shutil.rmtree(d, ignore_errors=True)
            if not os.path.exists(d):
                n += 1
                freed += size
        except OSError:
            continue
    if n and log:
        log(f"Ménage : {n} dossier(s) temporaire(s) d'analyses terminées ou plantées supprimé(s) "
            f"({freed / 1e9:.1f} Go libérés).")
    return n, freed
