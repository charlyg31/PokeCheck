"""Téléchargement d'une vidéo YouTube / Twitch (yt-dlp)."""
import os


def download_video(url: str, folder: str, progress=None, max_height: int = 1080):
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
            "format": f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b", "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg_exe(), "progress_hooks": [hook], "quiet": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
        path = y.prepare_filename(info)
    base = os.path.splitext(path)[0]
    for ext in (".mp4", ".mkv", ".webm", os.path.splitext(path)[1]):
        if os.path.exists(base + ext):
            return base + ext
    return path
