"""Suivi des surnoms : quelle espèce se cache derrière « A », « NIDO », « BIBICHE »…

L'écran de combat n'affiche que le surnom. L'espèce est retrouvée avec les textes du jeu
(pret/pokered, pret/pokeyellow, einstein95/pokered-fr) :
  - « Do you want to / give a nickname / to NIDORAN♂? »  (capture, cadeau)  → le prochain nom
    inconnu envoyé au combat est le surnom de cette espèce ;
  - « A evolved / into NIDORINO! »  (évolution)  → l'espèce change à partir de ce moment ;
  - les échanges du jeu, dont les surnoms sont fixes (TERRY, MARCEL, BIBICHE…) ;
  - l'écran de statut (numéro du Pokédex) et les surnoms passés en option (--surnom A=NIDORAN_M).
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


def norm(name: str) -> str:
    return (name or "").strip().rstrip("!?.,").strip()


class NickTracker:
    def __init__(self, given: Optional[dict] = None):
        self.timeline = {}                 # surnom -> [(t, espèce)]
        self.pending = []                  # espèces en attente d'un surnom
        for n, sp in (given or {}).items():
            self.set(norm(n), sp, -1.0)

    def set(self, nick, sp, t):
        if not nick or not sp:
            return
        tl = self.timeline.setdefault(nick, [])
        if not tl or tl[-1][1] != sp:
            tl.append((t, sp))
            tl.sort(key=lambda x: x[0])

    def seen(self, nick, t):
        """Un Pokémon du joueur apparaît sous ce nom."""
        from .screen_analysis import match_species
        nick = norm(nick)
        if not nick or "?" in nick or nick in self.timeline:
            return
        sp = match_species(nick)
        if sp:                              # pas de surnom : le nom de l'espèce est affiché
            if sp in self.pending:
                self.pending.remove(sp)
            self.set(nick, sp, t)
        elif self.pending:
            self.set(nick, self.pending.pop(0), t)
        elif nick.upper() in TRADES:
            self.set(nick, TRADES[nick.upper()], t)

    def feed(self, t, l1, l2):
        from .screen_analysis import match_species
        l1, l2 = (l1 or "").strip(), (l2 or "").strip()
        # proposition de surnom (capture, cadeau)
        if ("nickname" in l1 or "surnom" in l1):
            m = re.match(r"^(?:to|à|a)\s+(\S+?)\?*$", l2)
            if m:
                sp = match_species(m.group(1))
                if sp and (not self.pending or self.pending[-1] != sp):
                    self.pending.append(sp)
            return
        # évolution
        m1 = re.match(r"^(\S+)\s+(?:evolved|évolue)$", l1)
        m2 = re.match(r"^(?:into|en)\s+(\S+?)!?$", l2)
        if m1 and m2:
            sp = match_species(m2.group(1))
            nick = norm(m1.group(1))
            if sp and "?" not in nick:
                self.set(nick, sp, t)
            return
        # envoi au combat
        m = _SEND.match(l1)
        if m:
            self.seen(m.group(1), t)
            return
        if l1 in _SEND_FR and l2:
            self.seen(l2, t)
            return
        # attaque du joueur, montée de niveau
        if (l2.startswith("used ") or l2.startswith("lance ")) and not (l1.startswith("Enemy") or l1.endswith("ennemi")):
            self.seen(l1, t)
        elif re.match(r"^\S+\s+(?:grew|monte)$", l1):
            self.seen(l1.split()[0], t)

    def at(self, nick, t) -> Optional[str]:
        """Espèce du Pokémon « nick » au temps t."""
        nick = norm(nick)
        tl = self.timeline.get(nick)
        if tl is None and nick:
            # surnom lu avec des caractères illisibles : correspondance avec '?' joker
            cands = [n for n in self.timeline if len(n) == len(nick)
                     and all(a == b or b == "?" for a, b in zip(n, nick))]
            if len(cands) == 1:
                tl = self.timeline[cands[0]]
        if not tl:
            from .screen_analysis import match_species
            return match_species(nick) if nick else None
        cur = tl[0][1]
        for tt, sp in tl:
            if tt <= t + 1:
                cur = sp
        return cur

    def __call__(self, nick, t):
        return self.at(nick, t)


def track_samples(samples, given=None) -> NickTracker:
    tr = NickTracker(given)
    prev = None
    for s in samples or []:
        txt = (s.l1, s.l2)
        if txt == prev:
            continue
        prev = txt
        tr.feed(s.t, s.l1, s.l2)
    return tr
