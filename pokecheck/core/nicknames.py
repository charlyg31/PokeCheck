"""Suivi des surnoms : quelle espèce se cache derrière « A », « J », « BIBICHE »…

L'écran de combat n'affiche que le surnom et le niveau. L'espèce est retrouvée avec les textes du jeu
(pret/pokered, pret/pokeyellow, einstein95/pokered-fr) :
  - « Do you want to / give a nickname / to RATTATA? »  (capture, cadeau) : un nouveau Pokémon arrive,
    avec le niveau de la capture ;
  - « A evolved / into NIDORINO! »  (évolution) : l'espèce change à partir de ce moment ;
  - les échanges du jeu, dont les surnoms sont fixes (TERRY, MARCEL, BIBICHE…) ;
  - l'écran de statut (numéro du Pokédex) et les surnoms passés en option (--surnom A=NIDORAN_M) ;
  - le sprite de dos du Pokémon en combat (sprites.py), qui a le dernier mot : il corrige une capture
    mal attribuée et sépare deux Pokémon d'espèces différentes qui portent le même surnom.

Plusieurs Pokémon peuvent porter le même surnom. Chacun est suivi à part, et le niveau affiché en combat
dit lequel est sur le terrain : un Pokémon ne perd jamais de niveau, et ses montées de niveau s'affichent.
"""
from __future__ import annotations

import re
from typing import Optional

# échanges en jeu : surnom -> espèce reçue (anglais Rouge/Bleu, Jaune, français)
TRADES = {
    "TERRY": "NIDORINA", "MARCEL": "MR_MIME", "CHIKUCHIKU": "BEEDRILL", "SAILOR": "SEEL", "DUX": "FARFETCHD",
    "MARC": "LICKITUNG", "LOLA": "JYNX", "DORIS": "ELECTRODE", "CRINKLES": "TANGELA", "SPOT": "NIDORAN_F",
    "GURIO": "DUGTRIO", "MILES": "MR_MIME", "STINGER": "BEEDRILL", "STICKY": "MUK", "BART": "MEW",
    "SPIKE": "PARASECT", "MARTY": "PIDGEOT", "BUFFY": "RHYDON", "CEZANNE": "DEWGONG", "RICKY": "MACHOKE",
    "BIBICHE": "NIDORINA", "BIBI": "SEEL", "JULIO": "FARFETCHD", "GLAVIOTEUR": "LICKITUNG", "NINI": "JYNX",
    "KOURJUS": "ELECTRODE", "BIGOUDI": "TANGELA", "FABI": "NIDORAN_F",
}

_SEND = re.compile(r"^(?:Go!|Do it!|Get'm!)\s+(\S+?)!?$")
_SEND_FR = ("En avant!", "Attaque,", "A toi,", "À toi,")
RESOLVE_WAIT = 10.0       # secondes pour voir le niveau du Pokémon envoyé avant de décider sans lui


def norm(name: str) -> str:
    """Surnom nettoyé : « N  ? » ou « N? » (caractères parasites lus après le nom) → « N »."""
    toks = (name or "").split()
    if len(toks) > 1 and all(set(x) <= set("?") for x in toks[1:]):
        toks = toks[:1]
    return " ".join(toks).rstrip("!?.,").strip()


class Mon:
    """Un Pokémon du joueur."""

    def __init__(self, nick, sp, t, level=None, sure=False):
        self.nick = nick
        self.timeline = [(t, sp)] if sp else []
        self.level = level
        self.sure = sure                   # espèce vue (sprite, résumé, évolution) et pas seulement déduite

    def species_at(self, t):
        if not self.timeline:
            return None
        cur = self.timeline[0][1]
        for tt, sp in self.timeline:
            if tt <= t + 1:
                cur = sp
        return cur

    def set_species(self, sp, t):
        if sp and (not self.timeline or self.species_at(t) != sp):
            self.timeline.append((t, sp))
            self.timeline.sort(key=lambda x: x[0])


class NickTracker:
    def __init__(self, given: Optional[dict] = None):
        self.mons = []                     # tous les Pokémon du joueur vus
        self.pending = []                  # [(espèce, niveau de capture ou None)] en attente d'un surnom
        self.sends = []                    # [(t, Mon)] : qui est sur le terrain à partir de t
        self.active = None                 # Mon sur le terrain
        self.unresolved = None             # (surnom, t) envoyé, en attente de son niveau
        self.given = {norm(n): sp for n, sp in (given or {}).items()}
        self.wild_level = None             # niveau du dernier Pokémon sauvage (= niveau de capture)
        self._seen = None                  # (surnom, espèce, nombre d'échantillons d'affilée) du sprite de dos
        self._send_ok = -1                 # dernier envoi au combat confirmé par le sprite

    # ---------------------------------------------------------------- consultation
    @property
    def timeline(self) -> dict:
        """Nom affiché (« J », « J (2) »…) -> [(t, espèce)]."""
        out, count = {}, {}
        for m in self.mons:
            count[m.nick] = count.get(m.nick, 0) + 1
            key = m.nick if count[m.nick] == 1 else f"{m.nick} ({count[m.nick]})"
            if m.timeline:
                out[key] = list(m.timeline)
        return out

    def _resolve_nick(self, nick):
        nick = norm(nick)
        names = {m.nick for m in self.mons}
        if nick in names or not nick:
            return nick
        # surnom lu avec des caractères illisibles : correspondance avec '?' joker
        cands = [n for n in names if len(n) == len(nick) and all(a == b or b == "?" for a, b in zip(n, nick))]
        return cands[0] if len(cands) == 1 else nick

    def at(self, nick, t) -> Optional[str]:
        """Espèce du Pokémon « nick » sur le terrain au temps t."""
        nick = self._resolve_nick(nick)
        mon = None
        for ts, m in self.sends:
            if ts <= t + 0.5 and m.nick == nick:
                mon = m
        if mon is None:
            mine = [m for m in self.mons if m.nick == nick]
            mon = mine[0] if mine else None
        if mon is not None and mon.timeline:
            return mon.species_at(t)
        if nick in self.given:
            return self.given[nick]
        from .screen_analysis import match_species
        return match_species(nick) if nick else None

    def __call__(self, nick, t):
        return self.at(nick, t)

    # ---------------------------------------------------------------- mise à jour
    def _new_mon(self, nick, level, t):
        from .screen_analysis import match_species
        own = match_species(nick)
        sp = None
        if own:                              # pas de surnom : le nom de l'espèce est affiché
            for k, (psp, _plv) in enumerate(self.pending):
                if psp == own:
                    del self.pending[k]
                    break
            sp = own
        elif self.given.get(nick):
            sp = self.given[nick]
        elif self.pending:
            k = 0
            if level is not None:            # la capture du même niveau d'abord
                for j, (_psp, plv) in enumerate(self.pending):
                    if plv == level:
                        k = j
                        break
            sp = self.pending.pop(k)[0]
        elif nick.upper() in TRADES:
            sp = TRADES[nick.upper()]
        m = Mon(nick, sp, t, level)
        self.mons.append(m)
        return m

    def _pick(self, nick, level, t, sp=None):
        """Quel Pokémon nommé « nick », de niveau `level` (et d'espèce `sp` d'après son sprite), vient d'entrer
        sur le terrain."""
        from .sprites import same_mon_possible
        mine = [m for m in self.mons if m.nick == nick]
        if sp and mine:
            ok = [m for m in mine if same_mon_possible(m.species_at(t), sp) or not m.sure]
            exact = [m for m in ok if m.species_at(t) == sp]
            mine = exact or ok
        if not mine:
            return self._new_mon(nick, level, t)
        if level is None:
            if self.active is not None and self.active.nick == nick:
                return self.active
            return mine[-1]
        same = [m for m in mine if m.level == level]
        if same:
            return same[-1]
        # un Pokémon capturé à ce niveau attend encore son surnom : c'est lui
        if any(plv == level for _, plv in self.pending):
            return self._new_mon(nick, level, t)
        lower = [m for m in mine if m.level is None or m.level < level]
        if lower:                            # montée de niveau pas vue (hors champ)
            m = max(lower, key=lambda m: m.level or 0)
            m.level = level
            return m
        return self._new_mon(nick, level, t)   # tous d'un niveau plus haut : un autre Pokémon

    def _resolve(self, level, sp=None):
        nick, ts = self.unresolved
        self.unresolved = None
        m = self._pick(nick, level, ts, sp)
        if m.level is None:
            m.level = level
        self.active = m
        self.sends.append((ts, m))

    def _send(self, nick, t):
        nick = norm(nick)
        if not nick or "?" in nick:
            return
        if self.unresolved:
            self._resolve(None)
        self.unresolved = (nick, t)

    def set(self, nick, sp, t, level=None):
        """Espèce connue (écran de statut, option) pour le Pokémon « nick » (de ce niveau si donné)."""
        nick = norm(nick)
        if not nick or not sp:
            return
        mine = [m for m in self.mons if m.nick == nick]
        if level is not None:
            mine = [m for m in mine if m.level == level] or mine
        if not mine:
            self.mons.append(Mon(nick, sp, t, level, sure=True))
            return
        mine[-1].set_species(sp, t)
        mine[-1].sure = True

    def _sprite(self, nick, sp, t, level):
        """Le sprite de dos montre `sp` pour le Pokémon « nick » sur le terrain."""
        from .sprites import same_mon_possible
        m = self.active
        if m is None or m.nick != nick:
            m = self._pick(nick, level, t)
            self.active = m
            self.sends.append((t, m))
        cur = m.species_at(t)
        if cur == sp:
            m.sure = True
            self._send_ok = len(self.sends) - 1
            return
        if cur and same_mon_possible(cur, sp):
            m.set_species(sp, t)             # évolution pas vue à l'écran
            m.sure = True
            self._send_ok = len(self.sends) - 1
            return
        if not m.sure:
            # espèce seulement déduite (capture attribuée au mauvais surnom) : le sprite la corrige
            if cur:
                self.pending.insert(0, (cur, None))
            t0 = next((ts for ts, x in self.sends if x is m), t)
            m.timeline = [(min(t0, t), sp)]
            m.sure = True
            for k, (psp, _plv) in enumerate(self.pending):
                if psp == sp:
                    del self.pending[k]
                    break
            self._send_ok = len(self.sends) - 1
            return
        # un autre Pokémon qui porte le même surnom
        other = [x for x in self.mons if x is not m and x.nick == nick and same_mon_possible(x.species_at(t), sp)
                 and (level is None or x.level is None or x.level <= level)]
        if other:
            o = max(other, key=lambda x: (x.species_at(t) == sp, x.level or 0))
            if o.species_at(t) != sp:
                o.set_species(sp, t)
            o.sure = True
        else:
            o = Mon(nick, sp, t, level, sure=True)
            self.mons.append(o)
            for k, (psp, _plv) in enumerate(self.pending):
                if psp == sp:
                    del self.pending[k]
                    break
        if level is not None and (o.level is None or o.level < level):
            o.level = level
        if self.sends and self.sends[-1][1] is m and self._send_ok != len(self.sends) - 1:
            self.sends[-1] = (self.sends[-1][0], o)      # l'envoi venait d'être attribué au mauvais Pokémon
        else:
            self.sends.append((t, o))                    # changement de Pokémon dont le texte n'a pas été lu
        self.active = o
        self._send_ok = len(self.sends) - 1

    def see(self, t, hud, p_lv, p_sp):
        """Sprite de dos lu : il compte à partir de deux échantillons d'affilée qui disent la même chose."""
        nk = norm(hud) if hud else ""
        if p_sp and nk and "?" not in nk:
            key = (nk, p_sp)
            n = self._seen[2] + 1 if self._seen and self._seen[:2] == key else 1
            self._seen = key + (n,)
            if n == 2 and not self.unresolved:
                self._sprite(nk, p_sp, t, p_lv)
        elif p_lv is None:
            self._seen = None

    def feed(self, t, l1, l2, hud=None, p_lv=None, e_lv=None, p_sp=None):
        from .screen_analysis import match_species
        l1, l2 = (l1 or "").strip(), (l2 or "").strip()
        # niveau du Pokémon envoyé, visible dans la barre de combat
        if self.unresolved:
            if p_lv and hud and norm(hud) == self.unresolved[0]:
                self._resolve(p_lv, p_sp)
            elif t - self.unresolved[1] > RESOLVE_WAIT:
                self._resolve(None)
        elif self.active is not None and p_lv and hud and norm(hud) == self.active.nick:
            if self.active.level is None or p_lv > self.active.level:
                self.active.level = p_lv
        self.see(t, hud, p_lv, p_sp)
        if e_lv:
            self.wild_level = e_lv
        # combat sauvage : on repart du niveau de l'adversaire (= niveau de capture)
        if (l1.startswith("Wild") and "appeared" in l2) or (l1.startswith("Un ") and l2.startswith("sauvage")):
            self.wild_level = e_lv
            return
        # proposition de surnom (capture, cadeau)
        if "nickname" in l1 or "surnom" in l1:
            m = re.match(r"^(?:to|à|a)\s+(\S+?)\?*$", l2)
            if m:
                sp = match_species(m.group(1))
                if sp and (not self.pending or self.pending[-1][0] != sp):
                    self.pending.append((sp, self.wild_level))
            return
        # évolution
        m1 = re.match(r"^(\S+)\s+(?:evolved|évolue)$", l1)
        m2 = re.match(r"^(?:into|en)\s+(\S+?)!?$", l2)
        if m1 and m2:
            sp = match_species(m2.group(1))
            nick = norm(m1.group(1))
            if sp and nick and "?" not in nick:
                from .sprites import later_forms, previous_form
                # celui des Pokémon nommés ainsi qui peut évoluer en `sp` (le Pokémon sur le terrain d'abord)
                mine = [x for x in self.mons if x.nick == nick]
                can = [x for x in mine if x.species_at(t) is None or sp in later_forms(x.species_at(t))]
                if self.active is not None and self.active in can:
                    mon = self.active
                elif can:
                    mon = can[-1]
                elif self.active is not None and self.active.nick == nick:
                    mon = self.active
                else:
                    mon = mine[-1] if mine else self._new_mon(nick, None, t)
                if not mon.timeline and previous_form(sp):
                    # espèce d'avant inconnue : c'est forcément la forme précédente (une seule en 1re génération),
                    # sinon le Pokémon serait pris pour un Nidoking dès sa capture
                    mon.timeline.append((-1e9, previous_form(sp)))
                mon.set_species(sp, t)
                mon.sure = True
            return
        # envoi au combat
        m = _SEND.match(l1)
        if m:
            self._send(m.group(1), t)
            return
        if l1 in _SEND_FR and l2:
            self._send(l2, t)
            return
        # montée de niveau du Pokémon sur le terrain
        m = re.match(r"^(\S+)\s+(?:grew|monte)$", l1)
        if m:
            nick = norm(m.group(1))
            lv = re.search(r"(\d{1,3})", l2)
            if self.unresolved and self.unresolved[0] == nick:
                self._resolve(int(lv.group(1)) - 1 if lv else None)
            mon = self.active if self.active is not None and self.active.nick == nick else None
            if mon is None and nick and "?" not in nick:
                mon = self._pick(nick, int(lv.group(1)) - 1 if lv else None, t)
                self.active = mon
                self.sends.append((t, mon))
            if mon is not None and lv:
                mon.level = int(lv.group(1))
            return
        # attaque d'un Pokémon du joueur dont l'envoi n'a pas été vu (début de vidéo coupé…)
        if (l2.startswith("used ") or l2.startswith("lance ")) and not (l1.startswith("Enemy") or l1.endswith("ennemi")):
            from .battle_check import match_move
            if not match_move(l2.split(" ", 1)[1].rstrip("!.")):
                return            # « MISTY used SUPER POTION! » : un dresseur qui utilise un objet
            nick = norm(l1)
            if nick and "?" not in nick and not self.unresolved and \
                    (self.active is None or self.active.nick != nick):
                self.unresolved = (nick, t)

    def finish(self):
        if self.unresolved:
            self._resolve(None)


def track_samples(samples, given=None) -> NickTracker:
    tr = NickTracker(given)
    prev = None
    for s in samples or []:
        hud, p_lv, p_sp = getattr(s, "hud", None), getattr(s, "p_lv", None), getattr(s, "p_species", None)
        key = (s.l1, s.l2, hud, p_lv)
        if key == prev:
            tr.see(s.t, hud, p_lv, p_sp)
            continue
        prev = key
        tr.feed(s.t, s.l1, s.l2, hud, p_lv, getattr(s, "e_lv", None), p_sp)
    tr.finish()
    return tr
