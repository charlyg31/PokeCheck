"""Affichage d'une image de la vidéo avec dessin des zones à la souris."""
from __future__ import annotations

import cv2
from PySide6.QtCore import Qt, QRect, QPoint, Signal
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QPixmap
from PySide6.QtWidgets import QWidget, QSizePolicy

ZONE_COLORS = {"game": QColor(0, 200, 0), "webcam": QColor(0, 150, 255),
               "timer": QColor(255, 200, 0), "overlay": QColor(255, 60, 200)}
ZONE_NAMES = {"game": "Jeu", "webcam": "Webcam", "timer": "Timer", "overlay": "Overlay"}


class FrameView(QWidget):
    rect_drawn = Signal(str, tuple)   # (type de zone, (x, y, w, h) en pixels vidéo)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 270)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pix = None
        self._vw = self._vh = 1
        self.mode = None
        self.zones = {}        # nom -> rect ou liste de rects (overlay)
        self._drag = None
        self._cur = None
        self.setMouseTracking(True)

    def set_frame(self, bgr):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        self._vw, self._vh = w, h
        img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self._pix = QPixmap.fromImage(img)
        self.update()

    def _target(self) -> QRect:
        if not self._pix:
            return QRect(0, 0, self.width(), self.height())
        s = min(self.width() / self._vw, self.height() / self._vh)
        w, h = int(self._vw * s), int(self._vh * s)
        return QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)

    def _to_video(self, p: QPoint):
        t = self._target()
        x = (p.x() - t.x()) * self._vw / max(1, t.width())
        y = (p.y() - t.y()) * self._vh / max(1, t.height())
        return max(0, min(self._vw, x)), max(0, min(self._vh, y))

    def _to_widget(self, r):
        t = self._target()
        sx, sy = t.width() / self._vw, t.height() / self._vh
        x, y, w, h = r
        return QRect(int(t.x() + x * sx), int(t.y() + y * sy), int(w * sx), int(h * sy))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(20, 20, 24))
        if self._pix:
            p.drawPixmap(self._target(), self._pix)
        for name, val in self.zones.items():
            rects = val if isinstance(val, list) else ([val] if val else [])
            for k, r in enumerate(rects):
                pen = QPen(ZONE_COLORS[name], 2)
                p.setPen(pen)
                wr = self._to_widget(r)
                p.drawRect(wr)
                label = ZONE_NAMES[name] + (f" {k + 1}" if name == "overlay" else "")
                p.fillRect(wr.x(), wr.y() - 16, 8 * len(label) + 8, 16, ZONE_COLORS[name])
                p.setPen(QColor(0, 0, 0))
                p.drawText(wr.x() + 4, wr.y() - 4, label)
        if self._drag and self._cur and self.mode:
            p.setPen(QPen(ZONE_COLORS[self.mode], 2, Qt.DashLine))
            p.drawRect(QRect(self._drag, self._cur).normalized())
        if not self._pix:
            p.setPen(QColor(180, 180, 180))
            p.drawText(self.rect(), Qt.AlignCenter, "Ouvre une vidéo de run pour commencer")

    def mousePressEvent(self, e):
        if self.mode and self._pix and e.button() == Qt.LeftButton:
            self._drag = e.position().toPoint()
            self._cur = self._drag

    def mouseMoveEvent(self, e):
        if self._drag:
            self._cur = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and self.mode:
            x0, y0 = self._to_video(self._drag)
            x1, y1 = self._to_video(e.position().toPoint())
            r = (int(min(x0, x1)), int(min(y0, y1)), int(abs(x1 - x0)), int(abs(y1 - y0)))
            self._drag = self._cur = None
            if r[2] >= 8 and r[3] >= 8:
                self.rect_drawn.emit(self.mode, r)
            self.update()
