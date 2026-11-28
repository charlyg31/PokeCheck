"""Onglet Historique speedrun.com."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QCheckBox, QLabel,
                               QComboBox, QTableWidget, QTableWidgetItem, QHeaderView, QProgressBar,
                               QSplitter, QMessageBox, QAbstractItemView)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from ..core.history import analyze_runner
from ..core.models import fmt_time
from .common import Worker, FindingsTable

STATUS = {"verified": "Validée", "new": "En attente", "rejected": "Refusée"}


class HistoryTab(QWidget):
    findings_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.worker = None
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("Pseudo speedrun.com du runner")
        self.ed_name.returnPressed.connect(self.fetch)
        self.chk_gen1 = QCheckBox("Gen 1 seulement")
        self.chk_gen1.setChecked(True)
        self.b_fetch = QPushButton("🔎 Analyser l'historique")
        self.b_fetch.clicked.connect(self.fetch)
        top.addWidget(self.ed_name, 1)
        top.addWidget(self.chk_gen1)
        top.addWidget(self.b_fetch)
        root.addLayout(top)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.lbl = QLabel("")
        root.addWidget(self.progress)
        root.addWidget(self.lbl)

        split = QSplitter(Qt.Vertical)
        mid = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.cmb = QComboBox()
        self.cmb.currentIndexChanged.connect(self.show_group)
        lv.addWidget(self.cmb)
        self.lbl_group = QLabel("")
        self.lbl_group.setWordWrap(True)
        lv.addWidget(self.lbl_group)
        self.runs = QTableWidget(0, 4)
        self.runs.setHorizontalHeaderLabels(["Date", "Temps", "Statut", "Vidéo"])
        self.runs.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.runs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.runs.verticalHeader().setVisible(False)
        self.runs.cellDoubleClicked.connect(self._open_link)
        lv.addWidget(self.runs)
        mid.addWidget(left)
        self.fig = Figure(figsize=(5, 3), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.fig)
        mid.addWidget(self.canvas)
        split.addWidget(mid)
        self.table = FindingsTable()
        split.addWidget(self.table)
        root.addWidget(split, 1)
        self._links = []

    def fetch(self):
        name = self.ed_name.text().strip()
        if not name or (self.worker and self.worker.isRunning()):
            return
        self.b_fetch.setEnabled(False)
        self.worker = Worker(analyze_runner, name, self.chk_gen1.isChecked())
        self.worker.progress.connect(lambda p, m: (self.progress.setValue(int(p * 1000)), self.lbl.setText(m)))
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _fail(self, msg):
        self.b_fetch.setEnabled(True)
        self.lbl.setText("Erreur")
        QMessageBox.critical(self, "speedrun.com", msg)

    def _done(self, res):
        self.b_fetch.setEnabled(True)
        self.result = res
        self.lbl.setText(f"{res.user} — {res.total_runs} runs au total, {len(res.groups)} catégorie(s) analysée(s)"
                         + (f" — inscrit le {res.signup:%d/%m/%Y}" if res.signup else ""))
        self.cmb.blockSignals(True)
        self.cmb.clear()
        for g in res.groups:
            self.cmb.addItem(g.label + (f"  — #{g.rank}" if g.rank else ""))
        self.cmb.blockSignals(False)
        self.table.set_findings(res.findings)
        self.show_group(0)
        self.findings_changed.emit()

    def show_group(self, idx):
        self.fig.clear()
        if not self.result or not (0 <= idx < len(self.result.groups)):
            self.canvas.draw()
            return
        g = self.result.groups[idx]
        info = []
        if g.rank:
            info.append(f"Classement actuel : #{g.rank}")
        if g.wr_time:
            info.append(f"Record du monde : {fmt_time(g.wr_time)} ({g.board[0][1]})")
        if g.pbs:
            info.append(f"PB : {fmt_time(g.pbs[-1].time_s)}")
        self.lbl_group.setText(" — ".join(info))
        self.runs.setRowCount(len(g.runs))
        self._links = []
        for r, run in enumerate(g.runs):
            self.runs.setItem(r, 0, QTableWidgetItem(run.date.strftime("%d/%m/%Y") if run.date else "?"))
            self.runs.setItem(r, 1, QTableWidgetItem(fmt_time(run.time_s)))
            self.runs.setItem(r, 2, QTableWidgetItem(STATUS.get(run.status, run.status)))
            self.runs.setItem(r, 3, QTableWidgetItem(run.video or "—"))
            self._links.append(run.video or run.weblink)
        ax = self.fig.add_subplot(111)
        pts = [(r.date, r.time_s / 60) for r in g.runs if r.date and r.status != "rejected" and r.time_s > 0]
        if pts:
            ax.plot([p[0] for p in pts], [p[1] for p in pts], "o", color="#90a4ae", ms=4, label="Runs")
        pb = [(r.date, r.time_s / 60) for r in g.pbs if r.date]
        if pb:
            ax.step([p[0] for p in pb] + [date.today()], [p[1] for p in pb] + [pb[-1][1]], where="post",
                    color="#1565c0", lw=2, label="PB")
        if g.wr_time:
            ax.axhline(g.wr_time / 60, color="#c62828", ls="--", lw=1, label="Record actuel")
        ax.set_ylabel("minutes")
        ax.set_title("Progression des PB", fontsize=10)
        ax.grid(alpha=0.3)
        if pts or pb:
            ax.legend(fontsize=8)
        self.fig.autofmt_xdate()
        self.canvas.draw()

    def _open_link(self, row, _c):
        if 0 <= row < len(self._links) and self._links[row]:
            QDesktopServices.openUrl(QUrl(self._links[row]))

    def all_findings(self):
        return list(self.result.findings) if self.result else []

    def meta(self):
        if not self.result:
            return {}
        return {"Runner (speedrun.com)": self.result.user,
                "Catégories Gen 1 suivies": str(len(self.result.groups))}
