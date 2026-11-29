"""Téléchargement d'une vidéo YouTube / Twitch (yt-dlp)."""
import os


def download_video(url: str, folder: str, progress=None, max_height: int = 1080):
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
            "ffmpeg_location": ffmpeg_exe(), "progress_hooks": [hook], "quiet": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
        path = y.prepare_filename(info)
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
