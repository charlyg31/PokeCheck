"""Téléchargement d'une vidéo YouTube / Twitch (yt-dlp)."""
import os


class YouTubeBlocked(RuntimeError):
    """YouTube refuse le téléchargement (« Sign in to confirm you're not a bot ») : l'adresse du serveur est prise
    pour un robot. Rien à voir avec la vidéo : à réessayer plus tard, ou avec des cookies de navigateur."""


def is_blocked(res: dict) -> bool:
    """Résultat d'une run que YouTube a refusé de télécharger, y compris les anciens résultats enregistrés comme
    « erreur » avant que ce cas soit reconnu."""
    if not res:
        return False
    if res.get("status") == "bloqué":
        return True
    e = str(res.get("error") or "").lower()
    return res.get("status") == "erreur" and ("not a bot" in e or "sign in to confirm" in e or "http error 429" in e)


BOT_HELP = ("YouTube bloque les téléchargements depuis ce serveur (« Sign in to confirm you're not a bot »). Solutions : "
            "1) installer un fournisseur de jetons PO (sans compte, voir le README : bgutil-ytdlp-pot-provider) ; "
            "2) connecter un compte YouTube secondaire : ses cookies exportés depuis une fenêtre privée, dans "
            "compte_youtube.txt (voir le README, « Connecter un compte YouTube ») ; ils servent seulement quand "
            "YouTube bloque ; "
            "3) attendre quelques heures et relancer avec --nouvelles (les runs bloquées sont refaites "
            "automatiquement).")


def _alive(pid: int) -> bool:
    if os.name != "posix":
        return True                     # sous Windows, seul l'âge du verrou compte
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except Exception:
        return True


class download_slot:
    """Un seul téléchargement YouTube à la fois sur la machine, avec une pause entre deux (POKECHECK_DL_GAP
    secondes, 20 par défaut) : plusieurs instances qui téléchargent en même temps depuis la même adresse sont
    vite prises pour un robot (« not a bot »). Les analyses, elles, continuent en parallèle."""

    def __init__(self):
        import tempfile
        self.lock = os.path.join(tempfile.gettempdir(), "pokecheck_download.lock")
        self.stamp = self.lock + ".last"
        self.gap = float(os.environ.get("POKECHECK_DL_GAP", "20") or 0)

    def __enter__(self):
        import time
        while True:
            try:
                fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                break
            except FileExistsError:
                try:
                    pid = int(open(self.lock).read().strip() or 0)
                    old = time.time() - os.path.getmtime(self.lock) > 2 * 3600
                    if old or (pid and not _alive(pid)):
                        os.remove(self.lock)          # verrou laissé par une instance arrêtée
                        continue
                except (OSError, ValueError):
                    pass
                time.sleep(2)
        try:
            last = float(open(self.stamp).read())
        except (OSError, ValueError):
            last = 0.0
        wait = last + self.gap - time.time()
        if wait > 0:
            time.sleep(min(wait, self.gap))
        return self

    def __exit__(self, *exc):
        import time
        try:
            with open(self.stamp, "w") as f:
                f.write(str(time.time()))
        finally:
            try:
                os.remove(self.lock)
            except OSError:
                pass
        return False


def _clean_err(e) -> str:
    import re
    return re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "").strip()


def _fetch(yt_dlp, opts, url) -> str:
    try:
        with download_slot(), yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=True)
            return y.prepare_filename(info)
    except Exception as e:
        msg = _clean_err(e)
        low = msg.lower()
        if ("not a bot" in low or "sign in to confirm" in low or "http error 429" in low
                or "cookies are no longer valid" in low):
            raise YouTubeBlocked(msg.splitlines()[0][:200]) from None
        raise RuntimeError(msg.splitlines()[0][:300]) from None


def account_file():
    """Compte YouTube connecté au bot : fichier de cookies (format Netscape) donné par POKECHECK_ACCOUNT, sinon
    compte_youtube.txt dans le dossier de travail. Voir le README, « Connecter un compte YouTube »."""
    p = os.environ.get("POKECHECK_ACCOUNT") or "compte_youtube.txt"
    return p if os.path.isfile(p) and os.path.getsize(p) > 0 else None


def account_state(state: str):
    """État du compte (dernier essai) dans compte_youtube.etat, à côté du fichier de cookies."""
    p = account_file()
    if not p:
        return
    try:
        import time
        with open(os.path.splitext(p)[0] + ".etat", "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + state + "\n")
    except OSError:
        pass


def download_video(url: str, folder: str, progress=None, max_height: int = 1080, cookies: str = None):
    if os.path.isfile(url):                # fichier local : copié comme un téléchargement (supprimé après)
        import shutil
        dst = os.path.join(folder, os.path.basename(url))
        shutil.copy(url, dst)
        return dst
    try:
        import yt_dlp
    except ImportError as e:
        raise RuntimeError("yt-dlp n'est pas installé (pip install yt-dlp)") from e
    from .audio import ffmpeg_exe
    progress = progress or (lambda p, m: None)

    def hook(d):
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            progress(d.get("downloaded_bytes", 0) / tot if tot else 0, "Téléchargement…")
    opts = {"outtmpl": os.path.join(folder, "%(title).80s [%(id)s].%(ext)s"),
            # H.264 d'abord : OpenCV ne sait pas toujours décoder l'AV1 (fréquent en 1080p sur YouTube)
            "format": (f"bv*[height<={max_height}][vcodec^=avc1]+ba/bv*[height<={max_height}][vcodec!^=av01]+ba/"
                       f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b"), "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg_exe(), "progress_hooks": [hook], "quiet": True, "noprogress": True,
            "no_color": True, "sleep_interval_requests": 1}
    cookies = cookies or os.environ.get("POKECHECK_COOKIES")
    if cookies:
        if os.path.isfile(cookies):
            # yt-dlp réécrit le fichier de cookies à chaque téléchargement (il en retire ceux que YouTube refuse) :
            # avec plusieurs instances en parallèle, elles l'écriraient toutes en même temps et l'abîmeraient.
            # Chaque téléchargement travaille sur sa propre copie ; le fichier donné n'est jamais modifié.
            import shutil
            own = os.path.join(folder, ".cookies.txt")
            shutil.copyfile(cookies, own)
            opts["cookiefile"] = own                           # fichier cookies.txt (format Netscape)
        else:
            opts["cookiesfrombrowser"] = (cookies,)            # « firefox », « chrome »… sur la même machine
    try:
        path = _fetch(yt_dlp, opts, url)
    except YouTubeBlocked:
        # compte YouTube connecté (compte_youtube.txt) : utilisé seulement quand YouTube bloque sans compte, pour
        # l'exposer le moins possible
        account = account_file()
        if cookies or not account:
            raise
        import shutil
        own = os.path.join(folder, ".compte.txt")
        shutil.copyfile(account, own)
        opts = dict(opts, cookiefile=own)
        try:
            path = _fetch(yt_dlp, opts, url)
            account_state("ok")
        except YouTubeBlocked as e:
            account_state("refusé : " + str(e)[:150])
            raise YouTubeBlocked(f"{e} (même avec le compte connecté : ses cookies ont sans doute expiré, "
                                 "reconnecte-le)") from None
    base = os.path.splitext(path)[0]
    for ext in (".mp4", ".mkv", ".webm", os.path.splitext(path)[1]):
        if os.path.exists(base + ext):
            return base + ext
    return path


def video_height(path: str) -> int:
    import cv2
    cap = cv2.VideoCapture(path)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return h


LOW_RES_HELP = ("YouTube n'a fourni qu'une basse résolution : yt-dlp a besoin d'un moteur JavaScript pour obtenir "
                "les formats HD. Installe Deno (curl -fsSL https://deno.land/install.sh | sh, puis ajoute ~/.deno/bin "
                "au PATH) et mets yt-dlp à jour (pip install -U \"yt-dlp[default]\").")


def readable_frames(path: str, n: int = 30) -> int:
    """Nombre d'images que OpenCV arrive à décoder au début de la vidéo (sur n)."""
    import cv2
    cap = cv2.VideoCapture(path)
    ok_n = 0
    if cap.isOpened():
        for _ in range(n):
            ok, f = cap.read()
            if not ok:
                break
            if f is not None and f.size:
                ok_n += 1
    cap.release()
    return ok_n


def ensure_readable(path: str, progress=None) -> str:
    """Si OpenCV ne sait pas décoder la vidéo (AV1, codec rare…), la convertit en H.264 à côté.
    Lève une erreur claire si elle reste illisible, au lieu d'analyser une vidéo vide."""
    import subprocess
    if readable_frames(path) >= 10:
        return path
    progress = progress or (lambda p, m: None)
    progress(0.0, "Codec vidéo illisible : conversion en H.264…")
    from .audio import ffmpeg_exe
    dst = os.path.splitext(path)[0] + ".h264.mp4"
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-i", path, "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", dst]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0 and readable_frames(dst) >= 10:
        return dst
    raise RuntimeError("Vidéo illisible : aucune image n'a pu être décodée"
                       + (f" (conversion impossible : {r.stderr.strip()[:200]})" if r.returncode else ""))
