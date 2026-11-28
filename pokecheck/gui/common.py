"""Éléments partagés de l'interface."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView

from ..core.models import fmt_time

SEV_COLORS = {0: "#e0e0e0", 1: "#fdd835", 2: "#ef6c00", 3: "#c62828"}
SEV_TEXT = {0: "#000", 1: "#000", 2: "#fff", 3: "#fff"}


class Worker(QThread):
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            res = self.fn(*self.args, progress=lambda p, m: self.progress.emit(float(p), str(m)), **self.kwargs)
            self.done.emit(res)
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc(limit=3)}")


class FindingsTable(QTableWidget):
    """Tableau de résultats. Double-clic -> signal seek(temps)."""
    seek = Signal(float)

    def __init__(self, parent=None):
        super().__init__(0, 4, parent)
        self.setHorizontalHeaderLabels(["Gravité", "Moment", "Indice", "Détail"])
        h = self.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Interactive)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        self.setColumnWidth(2, 260)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setWordWrap(True)
        self.verticalHeader().setVisible(False)
        self.cellDoubleClicked.connect(self._dbl)
        self._items = []

    def set_findings(self, findings):
        self._items = sorted(findings, key=lambda f: (-f.severity, f.time_s if f.time_s is not None else -1))
        self.setRowCount(len(self._items))
        for r, f in enumerate(self._items):
            sev = QTableWidgetItem(f.severity_label)
            sev.setBackground(QColor(SEV_COLORS[f.severity]))
            sev.setForeground(QColor(SEV_TEXT[f.severity]))
            sev.setTextAlignment(Qt.AlignCenter)
            when = fmt_time(f.time_s) if f.time_s is not None else ""
            if f.end_s is not None and f.time_s is not None and f.end_s - f.time_s > 0.5:
                when += " → " + fmt_time(f.end_s)
            self.setItem(r, 0, sev)
            self.setItem(r, 1, QTableWidgetItem(when))
            self.setItem(r, 2, QTableWidgetItem(f"[{f.source}] {f.title}"))
            d = QTableWidgetItem(f.detail)
            d.setToolTip(f.detail)
            self.setItem(r, 3, d)
        self.resizeRowsToContents()

    def _dbl(self, row, _col):
        if 0 <= row < len(self._items) and self._items[row].time_s is not None:
            self.seek.emit(max(0.0, self._items[row].time_s - 1.0))
