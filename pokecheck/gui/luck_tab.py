"""Onglet Chance : probabilité cumulée des événements chanceux d'une run."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QFormLayout, QSpinBox, QCheckBox,
                               QPushButton, QLineEdit, QLabel, QTableWidget, QTableWidgetItem, QHeaderView,
                               QGridLayout, QMessageBox, QAbstractItemView)

from ..core import luck
from ..core.luck import LuckEvent


def parse_prob(s: str) -> float:
    s = s.strip().replace(",", ".").replace("%", " %")
    if "/" in s:
        a, b = s.split("/", 1)
        return float(a) / float(b)
    if s.endswith("%"):
        return float(s[:-1]) / 100
    return float(s)


class LuckTab(QWidget):
    findings_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.events = []
        root = QHBoxLayout(self)
        left = QVBoxLayout()

        g = QGroupBox("Coup critique")
        f = QFormLayout(g)
        self.sp_speed = QSpinBox(); self.sp_speed.setRange(1, 255); self.sp_speed.setValue(80)
        self.chk_high = QCheckBox("Attaque à taux élevé (Tranche, Pince-Masse, Poing-Karaté, Tranch'Herbe)")
        self.chk_focus = QCheckBox("Sous Puissance (bug Gen 1)")
        self.sp_crit_n = QSpinBox(); self.sp_crit_n.setRange(1, 99)
        b = QPushButton("Ajouter")
        b.clicked.connect(lambda: self._add(
            f"Critique (vit. base {self.sp_speed.value()}{', taux élevé' if self.chk_high.isChecked() else ''})",
            luck.crit_chance(self.sp_speed.value(), self.chk_high.isChecked(), self.chk_focus.isChecked()),
            self.sp_crit_n.value()))
        f.addRow("Vitesse de base de l'attaquant", self.sp_speed)
        f.addRow(self.chk_high)
        f.addRow(self.chk_focus)
        f.addRow("Nombre de fois", self.sp_crit_n)
        f.addRow(b)
        left.addWidget(g)

        g = QGroupBox("Rencontre sauvage (emplacements Gen 1)")
        gl = QGridLayout(g)
        self.slots = []
        for i, w in enumerate(luck.ENCOUNTER_SLOTS):
            c = QCheckBox(f"{i + 1} ({w / 256 * 100:.1f} %)")
            self.slots.append(c)
            gl.addWidget(c, i // 5, i % 5)
        self.sp_enc_n = QSpinBox(); self.sp_enc_n.setRange(1, 99)
        b = QPushButton("Ajouter")
        b.clicked.connect(self._add_enc)
        gl.addWidget(QLabel("Fois"), 2, 0)
        gl.addWidget(self.sp_enc_n, 2, 1)
        gl.addWidget(b, 2, 4)
        gl.addWidget(QLabel("Coche les emplacements qui donnent le Pokémon voulu (voir la table de la route)."),
                     3, 0, 1, 5)
        left.addWidget(g)

        g = QGroupBox("DV minimum du Pokémon capturé / reçu")
        f = QFormLayout(g)
        self.dv = []
        row = QHBoxLayout()
        for name in ("Att", "Déf", "Vit", "Spé"):
            s = QSpinBox(); s.setRange(0, 15)
            self.dv.append(s)
            row.addWidget(QLabel(name)); row.addWidget(s)
        b = QPushButton("Ajouter")
        b.clicked.connect(lambda: self._add(
            "DV ≥ " + "/".join(str(s.value()) for s in self.dv), luck.dv_chance(*[s.value() for s in self.dv]), 1))
        f.addRow(row)
        f.addRow(b)
        left.addWidget(g)

        g = QGroupBox("Autres")
        f = QFormLayout(g)
        self.sp_miss = QSpinBox(); self.sp_miss.setRange(1, 99)
        b = QPushButton("Ajouter un raté 1/256 subi")
        b.clicked.connect(lambda: self._add("Raté 1/256", luck.miss_1_256(), self.sp_miss.value()))
        f.addRow("Fois", self.sp_miss)
        f.addRow(b)
        self.sp_roll = QSpinBox(); self.sp_roll.setRange(217, 255); self.sp_roll.setValue(255)
        b = QPushButton("Ajouter un jet de dégâts")
        b.clicked.connect(lambda: self._add(f"Jet de dégâts ≥ {self.sp_roll.value()}",
                                            luck.damage_roll_chance(self.sp_roll.value()), 1))
        f.addRow("Jet mini (217-255)", self.sp_roll)
        f.addRow(b)
        self.sp_moves = QSpinBox(); self.sp_moves.setRange(2, 4); self.sp_moves.setValue(4)
        self.sp_ai_n = QSpinBox(); self.sp_ai_n.setRange(1, 99)
        b = QPushButton("Ajouter un choix d'attaque de l'adversaire")
        b.setToolTip("Pokémon sauvage : attaque tirée au hasard parmi celles qu'il connaît")
        b.clicked.connect(lambda: self._add(f"Attaque choisie par l'adversaire (1 parmi {self.sp_moves.value()})",
                                            1 / self.sp_moves.value(), self.sp_ai_n.value()))
        f.addRow("Attaques connues par l'adversaire", self.sp_moves)
        f.addRow("Fois", self.sp_ai_n)
        f.addRow(b)
        self.ed_name = QLineEdit(); self.ed_name.setPlaceholderText("ex : Capture du premier coup")
        self.ed_p = QLineEdit(); self.ed_p.setPlaceholderText("ex : 1/16, 0.25 ou 12 %")
        b = QPushButton("Ajouter un événement personnalisé")
        b.clicked.connect(self._add_custom)
        f.addRow("Événement", self.ed_name)
        f.addRow("Probabilité", self.ed_p)
        f.addRow(b)
        left.addWidget(g)
        left.addStretch(1)
        root.addLayout(left, 1)

        right = QVBoxLayout()
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Événement", "Probabilité", "Fois"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        right.addWidget(self.table, 1)
        row = QHBoxLayout()
        b = QPushButton("Supprimer la ligne")
        b.clicked.connect(self._remove)
        row.addWidget(b)
        row.addWidget(QLabel("Tentatives du runner :"))
        self.sp_att = QSpinBox(); self.sp_att.setRange(0, 10_000_000)
        self.sp_att.setToolTip("Compteur de tentatives LiveSplit (0 = inconnu)")
        self.sp_att.valueChanged.connect(self._update)
        row.addWidget(self.sp_att)
        right.addLayout(row)
        self.lbl = QLabel("Ajoute les moments de chance vus dans la run.")
        self.lbl.setWordWrap(True)
        self.lbl.setStyleSheet("font-size:14px;padding:8px;background:#f3f3f6;border-radius:6px")
        right.addWidget(self.lbl)
        root.addLayout(right, 1)

    def _add(self, name, p, n=1):
        self.events.append(LuckEvent(name, p, n))
        self._update()

    def _add_enc(self):
        sel = [i + 1 for i, c in enumerate(self.slots) if c.isChecked()]
        if not sel:
            QMessageBox.information(self, "Rencontre", "Coche au moins un emplacement.")
            return
        self._add(f"Rencontre (emplacements {', '.join(map(str, sel))})",
                  luck.encounter_slot_chance(sel), self.sp_enc_n.value())

    def _add_custom(self):
        try:
            p = parse_prob(self.ed_p.text())
            if not 0 < p <= 1:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "Erreur", "Probabilité invalide (entre 0 et 1, ou 1/16, ou 12 %).")
            return
        self._add(self.ed_name.text().strip() or "Événement", p, 1)

    def _remove(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.events):
            self.events.pop(r)
            self._update()

    def _update(self):
        self.table.setRowCount(len(self.events))
        for r, e in enumerate(self.events):
            self.table.setItem(r, 0, QTableWidgetItem(e.name))
            self.table.setItem(r, 1, QTableWidgetItem(f"{e.p * 100:.3g} %  ({luck.describe(e.p)})"))
            self.table.setItem(r, 2, QTableWidgetItem(str(e.count)))
        fs = self.all_findings()
        self.lbl.setText(fs[0].detail if fs else "Ajoute les moments de chance vus dans la run.")
        self.findings_changed.emit()

    def all_findings(self):
        return luck.luck_findings(self.events, self.sp_att.value())

    def meta(self):
        return {"Événements de chance notés": str(len(self.events))} if self.events else {}
