"""Client minimal de l'API publique speedrun.com (v1)."""
from __future__ import annotations

import time
from typing import Optional

import requests

BASE = "https://www.speedrun.com/api/v1"
HEADERS = {"User-Agent": "PokeCheck/1.0 (Gen 1 run verification tool)"}


class SrcError(RuntimeError):
    pass


class SrcClient:
    def __init__(self, session: Optional[requests.Session] = None, delay: float = 0.7):
        self.s = session or requests.Session()
        self.s.headers.update(HEADERS)
        self.delay = delay          # l'API limite à ~100 requêtes / minute
        self._last = 0.0
        self._cache = {}

    def _get(self, path_or_url: str, params: Optional[dict] = None) -> dict:
        url = path_or_url if path_or_url.startswith("http") else BASE + path_or_url
        key = (url, tuple(sorted((params or {}).items())))
        if key in self._cache:
            return self._cache[key]
        for attempt in range(4):
            wait = self.delay - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            r = self.s.get(url, params=params, timeout=30)
            if r.status_code == 420 or r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 404:
                raise SrcError("Introuvable sur speedrun.com")
            if r.status_code >= 400:
                raise SrcError(f"Erreur speedrun.com {r.status_code} : {r.text[:200]}")
            data = r.json()
            self._cache[key] = data
            return data
        raise SrcError("speedrun.com limite les requêtes, réessaie dans une minute")

    # ------------------------------------------------------------------
    def find_user(self, name: str) -> dict:
        data = self._get("/users", {"lookup": name}).get("data") or []
        if not data:
            data = self._get("/users", {"name": name}).get("data") or []
        if not data:
            raise SrcError(f"Aucun utilisateur « {name} » sur speedrun.com")
        return data[0]

    def user_runs(self, user_id: str, progress=None) -> list:
        runs = []
        url = "/runs"
        params = {"user": user_id, "max": 200, "embed": "game,category,players",
                  "orderby": "date", "direction": "asc"}
        while url:
            d = self._get(url, params)
            runs.extend(d.get("data") or [])
            if progress:
                progress(len(runs))
            nxt = [l["uri"] for l in (d.get("pagination") or {}).get("links", []) if l.get("rel") == "next"]
            url, params = (nxt[0], None) if nxt else (None, None)
        return runs

    def leaderboard(self, game_id: str, cat_id: str, values: Optional[dict] = None, top: int = 20) -> dict:
        params = {"top": top, "embed": "players"}
        for k, v in (values or {}).items():
            params[f"var-{k}"] = v
        try:
            return self._get(f"/leaderboards/{game_id}/category/{cat_id}", params).get("data") or {}
        except SrcError:
            if values:
                return self._get(f"/leaderboards/{game_id}/category/{cat_id}",
                                 {"top": top, "embed": "players"}).get("data") or {}
            raise

    def category_variables(self, cat_id: str) -> list:
        return self._get(f"/categories/{cat_id}/variables").get("data") or []


def player_name(p: dict) -> str:
    if p.get("rel") == "guest":
        return p.get("name") or "invité"
    names = p.get("names") or {}
    return names.get("international") or p.get("name") or p.get("id", "?")
