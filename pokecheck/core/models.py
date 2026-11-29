"""Structures de données communes."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

SEVERITY_LABELS = {0: "Info", 1: "Faible", 2: "Moyen", 3: "Fort"}


@dataclass
class Finding:
    """Un indice relevé par un des modules d'analyse."""
    source: str            # "vidéo", "audio", "timer", "historique", "chance"
    kind: str              # identifiant court (ex: "overlay_shift")
    severity: int          # 0 info, 1 faible, 2 moyen, 3 fort
    title: str
    detail: str = ""
    time_s: Optional[float] = None
    end_s: Optional[float] = None

    @property
    def severity_label(self) -> str:
        return SEVERITY_LABELS.get(self.severity, "?")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["severity_label"] = self.severity_label
        return d


@dataclass
class Regions:
    """Zones de l'image (en pixels de la vidéo d'origine) : (x, y, w, h)."""
    game: Optional[tuple] = None
    webcam: Optional[tuple] = None
    timer: Optional[tuple] = None
    overlays: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Regions":
        r = Regions()
        for k in ("game", "webcam", "timer"):
            v = d.get(k)
            r.__setattr__(k, tuple(v) if v else None)
        r.overlays = [tuple(o) for o in d.get("overlays", [])]
        return r


def fmt_time(t: Optional[float]) -> str:
    """Secondes -> h:mm:ss.cc"""
    if t is None:
        return "—"
    neg = t < 0
    t = abs(t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    out = f"{h}:{m:02d}:{s:05.2f}" if h else f"{m}:{s:05.2f}"
    return ("-" if neg else "") + out


def parse_time(text: str) -> float:
    """'1:43:52', '43:52.3', '52.1', '1h43m52s' -> secondes."""
    s = text.strip().lower().replace(",", ".")
    if not s:
        raise ValueError("temps vide")
    if any(c in s for c in "hms") and ":" not in s:
        total, num = 0.0, ""
        for c in s:
            if c.isdigit() or c == ".":
                num += c
            elif c in "hms" and num:
                total += float(num) * {"h": 3600, "m": 60, "s": 1}[c]
                num = ""
        if num:
            total += float(num)
        return total
    parts = s.split(":")
    if len(parts) > 3:
        raise ValueError(f"format de temps invalide : {text}")
    total = 0.0
    for p in parts:
        total = total * 60 + float(p)
    return total


def fix_frame(f, size=None):
    """Image lue dans la vidéo, ramenée à la taille du début (une VOD peut changer de résolution en cours
    de route). None si l'image est vide ou illisible."""
    if f is None or getattr(f, "size", 0) == 0 or f.ndim < 2:
        return None
    if size and (f.shape[1], f.shape[0]) != tuple(size):
        import cv2
        f = cv2.resize(f, tuple(size), interpolation=cv2.INTER_AREA)
    return f


def safe_crop(img, x, y, w, h):
    """Découpe bornée à l'image ; None si la zone est vide."""
    H, W = img.shape[:2]
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(W, int(x + w)), min(H, int(y + h))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return img[y0:y1, x0:x1]
