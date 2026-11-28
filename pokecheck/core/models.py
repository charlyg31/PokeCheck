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
