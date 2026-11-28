"""Fenêtre principale."""
from __future__ import annotations

from PySide6.QtWidgets import (QMainWindow, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QFileDialog, QMessageBox)

from .. import __version__
from ..core.report import suspicion_score, build_html, build_json
from .common import FindingsTable
from .video_tab import VideoTab
from .history_tab import HistoryTab
from .luck_tab import LuckTab
from .combat_tab import CombatTab

SCORE_COLORS = ["#2e7d32", "#f9a825", "#ef6c00", "#c62828"]


class ReportTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        v = QVBoxLayout(self)
        h = QHBoxLayout()
        self.lbl_score = QLabel("—")
        self.lbl_score.setStyleSheet("font-size:44px;font-weight:bold;padding:4px 16px")
        self.lbl_label = QLabel("")
        self.lbl_label.setStyleSheet("font-size:16px")
        h.addWidget(self.lbl_score)
        h.addWidget(self.lbl_label, 1)
        b_html = QPushButton("💾 Exporter le rapport HTML")
        b_html.clicked.connect(self.export_html)
        b_json = QPushButton("Exporter en JSON")
        b_json.clicked.connect(self.export_json)
        h.addWidget(b_html)
        h.addWidget(b_json)
        v.addLayout(h)
        warn = QLabel("Ce score ne prouve rien à lui seul : il sert à savoir où regarder. Vérifie toujours "
                      "chaque indice à la main avant d'accuser qui que ce soit.")
        warn.setWordWrap(True)
        warn.setStyleSheet("background:#fff8e1;border-left:4px solid #f0b400;padding:8px")
        v.addWidget(warn)
        self.table = FindingsTable()
        self.table.seek.connect(self._seek)
        v.addWidget(self.table, 1)

    def _seek(self, t):
        self.main.tabs.setCurrentWidget(self.main.video)
        self.main.video.seek_time(t)

    def refresh(self):
        fs = self.main.all_findings()
        score, label = suspicion_score(fs)
        col = SCORE_COLORS[0 if score < 20 else 1 if score < 50 else 2 if score < 80 else 3]
        self.lbl_score.setText(str(score))
        self.lbl_score.setStyleSheet(f"font-size:44px;font-weight:bold;padding:4px 16px;color:{col}")
        self.lbl_label.setText(f"<b>{label}</b><br>{len(fs)} élément(s) — indice de suspicion sur 100")
        self.table.set_findings(fs)

    def export_html(self):
        p, _ = QFileDialog.getSaveFileName(self, "Enregistrer le rapport", "rapport_pokecheck.html", "HTML (*.html)")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(build_html(self.main.all_findings(), self.main.meta(), self.main.video.path,
                                   self.main.combat.charts()))
            QMessageBox.information(self, "PokeCheck", "Rapport enregistré.")

    def export_json(self):
        p, _ = QFileDialog.getSaveFileName(self, "Enregistrer", "rapport_pokecheck.json", "JSON (*.json)")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(build_json(self.main.all_findings(), self.main.meta()))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"PokeCheck {__version__} — vérification de speedruns Pokémon Gen 1")
        self.resize(1400, 900)
        self.tabs = QTabWidget()
        self.video = VideoTab()
        self.history = HistoryTab()
        self.luck = LuckTab()
        self.combat = CombatTab(self.video, self.luck)
        self.report = ReportTab(self)
        self.tabs.addTab(self.video, "🎞️ Vidéo")
        self.tabs.addTab(self.history, "📈 Historique du runner")
        self.tabs.addTab(self.combat, "⚔️ Combats && DV")
        self.tabs.addTab(self.luck, "🎲 Chance")
        self.tabs.addTab(self.report, "📋 Rapport")
        self.setCentralWidget(self.tabs)
        for t in (self.video, self.history, self.combat, self.luck):
            t.findings_changed.connect(self.report.refresh)
        self.video.ed_claimed.editingFinished.connect(self.video._update_cp_findings)
        self.video.screen_read.connect(self.combat.set_screen)
        self.tabs.currentChanged.connect(lambda _: self.report.refresh())
        self.statusBar().showMessage("Ouvre une vidéo ou analyse un runner pour commencer.")

    def closeEvent(self, e):
        self.video.cleanup()
        super().closeEvent(e)

    def all_findings(self):
        return (self.video.all_findings() + self.history.all_findings() + self.combat.all_findings()
                + self.luck.all_findings())

    def meta(self):
        m = {}
        for t in (self.video, self.history, self.combat, self.luck):
            m.update(t.meta())
        return m
