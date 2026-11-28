"""Onglet Vidéo : zones, points de contrôle, analyse."""
from __future__ import annotations

import json
import os
import shutil
import tempfile

import cv2
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel, QSlider, QGroupBox,
                               QGridLayout, QCheckBox, QLineEdit, QComboBox, QListWidget, QProgressBar,
                               QFileDialog, QMessageBox, QSplitter, QInputDialog, QButtonGroup, QScrollArea,
                               QDoubleSpinBox, QFormLayout)

from ..core.models import Regions, Finding, fmt_time, parse_time
from ..core.video import VideoAnalyzer, auto_detect_regions
from ..core.checkpoints import Checkpoint, analyze_checkpoints
from ..core.compare import fingerprint, find_reuse, reuse_findings
from ..core import timer_ocr, gbscreen
from ..core.screen_analysis import analyze_events
from .common import Worker, FindingsTable
from .frame_view import FrameView

CATEGORIES = ["Any% Glitchless", "Any% Glitchless (Classic)", "Any% No Save Corruption", "Any%",
              "Any% No Out of Bounds", "Catch 'Em All", "151", "Any% Glitchless No Its/Ms",
              "Low% / Any% Glitchless Low", "Autre catégorie"]


def download_video(url: str, folder: str, progress=None):
    try:
        import yt_dlp
    except ImportError as e:
        raise RuntimeError("yt-dlp n'est pas installé (pip install yt-dlp)") from e
    from ..core.audio import ffmpeg_exe
    progress = progress or (lambda p, m: None)

    def hook(d):
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            progress(d.get("downloaded_bytes", 0) / tot if tot else 0, "Téléchargement…")
    opts = {"outtmpl": os.path.join(folder, "%(title).80s [%(id)s].%(ext)s"),
            "format": "bv*[height<=1080]+ba/b[height<=1080]/b", "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg_exe(), "progress_hooks": [hook], "quiet": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
        path = y.prepare_filename(info)
    base = os.path.splitext(path)[0]
    for ext in (".mp4", ".mkv", ".webm", os.path.splitext(path)[1]):
        if os.path.exists(base + ext):
            return base + ext
    return path


class VideoTab(QWidget):
    findings_changed = Signal()
    screen_read = Signal(object, object)    # (événements, rapport)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = None
        self.cap = None
        self.fps = 30.0
        self.nframes = 0
        self.regions = Regions()
        self.checkpoints = []
        self.result = None
        self.reuse = []
        self.cp_findings = []
        self.other_path = None
        self.worker = None
        self.analyzer = None
        self.temp_dir = None
        self._build()

    # ------------------------------------------------------------------ UI
    def _build(self):
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        b_open = QPushButton("📂 Ouvrir une vidéo…")
        b_open.clicked.connect(self.open_dialog)
        b_dl = QPushButton("🌐 Analyser un lien YouTube / Twitch…")
        b_dl.clicked.connect(self.download_dialog)
        self.lbl_path = QLabel("Aucune vidéo")
        self.lbl_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top.addWidget(b_open)
        top.addWidget(b_dl)
        top.addWidget(self.lbl_path, 1)
        root.addLayout(top)

        split = QSplitter(Qt.Vertical)
        upper = QSplitter(Qt.Horizontal)

        # lecteur
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.view = FrameView()
        self.view.rect_drawn.connect(self._on_rect)
        lv.addWidget(self.view, 1)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self._show_frame)
        lv.addWidget(self.slider)
        nav = QHBoxLayout()
        for txt, d in (("−10 s", -10), ("−1 s", -1), ("−1 img", "f-"), ("+1 img", "f+"), ("+1 s", 1), ("+10 s", 10)):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, d=d: self._step(d))
            nav.addWidget(b)
        self.lbl_time = QLabel("0:00.00")
        self.lbl_time.setMinimumWidth(170)
        nav.addWidget(self.lbl_time)
        b_go = QPushButton("Aller à…")
        b_go.clicked.connect(self._goto_dialog)
        nav.addWidget(b_go)
        lv.addLayout(nav)
        upper.addWidget(left)

        # panneau de droite
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        pv = QVBoxLayout(panel)

        gz = QGroupBox("1. Zones de l'image")
        gzl = QGridLayout(gz)
        gzl.addWidget(QLabel("Choisis un type puis dessine un rectangle sur l'image :"), 0, 0, 1, 2)
        self.zone_group = QButtonGroup(self)
        self.zone_group.setExclusive(True)
        for k, (key, txt) in enumerate((("game", "🟩 Écran de jeu"), ("webcam", "🟦 Webcam"),
                                         ("timer", "🟨 Timer LiveSplit"), ("overlay", "🟪 Partie fixe de l'overlay"))):
            b = QPushButton(txt)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, key=key: setattr(self.view, "mode", key))
            self.zone_group.addButton(b)
            gzl.addWidget(b, 1 + k // 2, k % 2)
        b_auto = QPushButton("✨ Détection automatique")
        b_auto.clicked.connect(self.auto_regions)
        b_clear = QPushButton("Effacer les zones")
        b_clear.clicked.connect(self.clear_regions)
        gzl.addWidget(b_auto, 3, 0)
        gzl.addWidget(b_clear, 3, 1)
        tip = QLabel("Overlay : prends un logo, un cadre ou une image de fond qui ne bouge jamais "
                     "(pas les splits). Tu peux en mettre plusieurs.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#777")
        gzl.addWidget(tip, 4, 0, 1, 2)
        pv.addWidget(gz)

        gi = QGroupBox("2. Infos de la run")
        gil = QFormLayout(gi)
        self.cmb_cat = QComboBox()
        self.cmb_cat.setEditable(True)
        self.cmb_cat.addItems(CATEGORIES)
        self.cmb_game = QComboBox()
        self.cmb_game.addItems(["Pokémon Rouge / Bleu", "Pokémon Jaune", "Pokémon Vert (JP)"])
        self.ed_claimed = QLineEdit()
        self.ed_claimed.setPlaceholderText("ex : 1:43:52")
        gil.addRow("Jeu", self.cmb_game)
        gil.addRow("Catégorie", self.cmb_cat)
        gil.addRow("Temps annoncé", self.ed_claimed)
        pv.addWidget(gi)

        gc = QGroupBox("3. Points de contrôle (timer / IGT)")
        gcl = QVBoxLayout(gc)
        help_cp = QLabel("Va à un moment où le timer ou l'IGT (menu, carte dresseur, sauvegarde) est lisible, "
                         "puis note la valeur affichée. Il en faut au moins 2 du même type.")
        help_cp.setWordWrap(True)
        help_cp.setStyleSheet("color:#777")
        gcl.addWidget(help_cp)
        row = QHBoxLayout()
        self.cmb_cp = QComboBox()
        self.cmb_cp.addItems(["Timer LiveSplit", "IGT du jeu (h:mm)"])
        self.ed_cp = QLineEdit()
        self.ed_cp.setPlaceholderText("valeur lue")
        self.ed_cp.returnPressed.connect(self.add_checkpoint)
        b_cp = QPushButton("Ajouter ici")
        b_cp.clicked.connect(self.add_checkpoint)
        row.addWidget(self.cmb_cp)
        row.addWidget(self.ed_cp)
        row.addWidget(b_cp)
        gcl.addLayout(row)
        self.lst_cp = QListWidget()
        self.lst_cp.setMaximumHeight(110)
        gcl.addWidget(self.lst_cp)
        b_rm = QPushButton("Supprimer le point sélectionné")
        b_rm.clicked.connect(self.remove_checkpoint)
        gcl.addWidget(b_rm)
        pv.addWidget(gc)

        ga = QGroupBox("4. Analyse")
        gal = QVBoxLayout(ga)
        self.chk_audio = QCheckBox("Analyser l'audio")
        self.chk_audio.setChecked(True)
        self.chk_self = QCheckBox("Chercher des passages copiés-collés dans la vidéo")
        self.chk_self.setChecked(True)
        self.chk_ocr = QCheckBox("Lire le timer automatiquement (zone timer + 1 point de contrôle timer)")
        self.chk_ocr.setChecked(True)
        self.chk_screen = QCheckBox("Lire l'écran du jeu (rencontres, K.O., level up, résumé, IGT)")
        self.chk_screen.setChecked(True)
        gal.addWidget(self.chk_audio)
        gal.addWidget(self.chk_screen)
        gal.addWidget(self.chk_ocr)
        gal.addWidget(self.chk_self)
        orow = QHBoxLayout()
        self.lbl_other = QLabel("Comparer avec une autre run : aucune")
        self.lbl_other.setWordWrap(True)
        b_other = QPushButton("Choisir…")
        b_other.clicked.connect(self.choose_other)
        b_other_x = QPushButton("✕")
        b_other_x.setMaximumWidth(30)
        b_other_x.clicked.connect(lambda: self._set_other(None))
        orow.addWidget(self.lbl_other, 1)
        orow.addWidget(b_other)
        orow.addWidget(b_other_x)
        gal.addLayout(orow)
        mrow = QHBoxLayout()
        mrow.addWidget(QLabel("Durée mini d'un passage copié (s)"))
        self.spin_reuse = QDoubleSpinBox()
        self.spin_reuse.setRange(3, 120)
        self.spin_reuse.setValue(10)
        mrow.addWidget(self.spin_reuse)
        gal.addLayout(mrow)
        brow = QHBoxLayout()
        self.b_run = QPushButton("▶ Lancer l'analyse")
        self.b_run.setStyleSheet("font-weight:bold;padding:6px")
        self.b_run.clicked.connect(self.run_analysis)
        self.b_cancel = QPushButton("Annuler")
        self.b_cancel.setEnabled(False)
        self.b_cancel.clicked.connect(self.cancel)
        brow.addWidget(self.b_run, 1)
        brow.addWidget(self.b_cancel)
        gal.addLayout(brow)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        gal.addWidget(self.progress)
        gal.addWidget(self.lbl_status)
        pv.addWidget(ga)
        pv.addStretch(1)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(380)
        upper.addWidget(scroll)
        upper.setStretchFactor(0, 3)
        upper.setStretchFactor(1, 1)
        split.addWidget(upper)

        self.table = FindingsTable()
        self.table.seek.connect(self.seek_time)
        split.addWidget(self.table)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)

    # ------------------------------------------------------------ vidéo
    def open_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Ouvrir une vidéo", "",
                                           "Vidéos (*.mp4 *.mkv *.mov *.avi *.flv *.webm *.ts);;Tous (*)")
        if p:
            self.open_video(p)

    def open_video(self, path: str, temp_dir: str = None):
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            QMessageBox.warning(self, "Erreur", "Impossible d'ouvrir cette vidéo.")
            return
        if self.temp_dir and self.temp_dir != temp_dir:
            self.cleanup()
        if self.cap:
            self.cap.release()
        self.temp_dir = temp_dir
        self.cap = cap
        self.path = path
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        self.lbl_path.setText(f"{os.path.basename(path)} — {self.fps:.2f} img/s — "
                              f"{fmt_time(self.nframes / self.fps)}" +
                              (" — téléchargée temporairement" if temp_dir else ""))
        self.result, self.reuse, self.cp_findings = None, [], []
        self.checkpoints = []
        self.lst_cp.clear()
        self.regions = Regions()
        self._load_sidecar()
        self._sync_zones()
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, self.nframes - 1))
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self._show_frame(0)
        self.table.set_findings([])
        self.findings_changed.emit()

    def _sidecar(self):
        return self.path + ".pokecheck.json" if self.path else None

    def _save_sidecar(self):
        try:
            with open(self._sidecar(), "w", encoding="utf-8") as f:
                json.dump({"regions": self.regions.to_dict(),
                           "checkpoints": [cp.__dict__ for cp in self.checkpoints]}, f)
        except OSError:
            pass

    def _load_sidecar(self):
        p = self._sidecar()
        if p and os.path.exists(p):
            try:
                d = json.load(open(p, encoding="utf-8"))
                self.regions = Regions.from_dict(d.get("regions", {}))
                self.checkpoints = [Checkpoint(**c) for c in d.get("checkpoints", [])]
                self._refresh_cp_list()
            except Exception:
                pass

    def _show_frame(self, idx):
        if not self.cap:
            return
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, f = self.cap.read()
        if ok:
            self.view.set_frame(f)
        self.lbl_time.setText(f"{fmt_time(idx / self.fps)}  (img {idx})")

    def current_time(self) -> float:
        return self.slider.value() / self.fps

    def seek_time(self, t: float):
        self.slider.setValue(int(round(t * self.fps)))

    def _step(self, d):
        v = self.slider.value()
        if d == "f-":
            v -= 1
        elif d == "f+":
            v += 1
        else:
            v += int(round(d * self.fps))
        self.slider.setValue(max(0, min(self.nframes - 1, v)))

    def _goto_dialog(self):
        txt, ok = QInputDialog.getText(self, "Aller à", "Temps dans la vidéo (ex : 1:02:30) :")
        if ok and txt:
            try:
                self.seek_time(parse_time(txt))
            except ValueError as e:
                QMessageBox.warning(self, "Erreur", str(e))

    def download_dialog(self):
        url, ok = QInputDialog.getText(self, "Analyser un lien",
                                       "Lien de la vidéo (YouTube, VOD Twitch…).\nElle est téléchargée dans un "
                                       "dossier temporaire et supprimée quand tu ouvres une autre vidéo ou "
                                       "fermes PokeCheck :")
        if not ok or not url.strip():
            return
        folder = tempfile.mkdtemp(prefix="pokecheck_")

        def done(path):
            self.open_video(path, temp_dir=folder)
            self.auto_regions()

        def job(url, folder, progress=None):
            try:
                return download_video(url, folder, progress)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        self._start(Worker(job, url.strip(), folder), done)

    def cleanup(self):
        """Supprime la vidéo téléchargée temporairement."""
        if self.cap:
            self.cap.release()
            self.cap = None
        if self.temp_dir:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None

    # ------------------------------------------------------------ zones
    def _on_rect(self, mode, r):
        if mode == "overlay":
            self.regions.overlays.append(r)
        else:
            setattr(self.regions, mode, r)
        self._sync_zones()
        self._save_sidecar()

    def _sync_zones(self):
        self.view.zones = {"game": self.regions.game, "webcam": self.regions.webcam,
                           "timer": self.regions.timer, "overlay": list(self.regions.overlays)}
        self.view.update()

    def clear_regions(self):
        self.regions = Regions()
        self._sync_zones()
        self._save_sidecar()

    def auto_regions(self):
        if not self.path:
            return
        self.lbl_status.setText("Détection des zones…")

        def job(path, progress=None):
            return auto_detect_regions(path)

        def done(r):
            if self.regions.timer and not r.timer:
                r.timer = self.regions.timer
            self.regions = r
            self._sync_zones()
            self._save_sidecar()
            missing = [n for n, v in (("jeu", r.game), ("webcam", r.webcam), ("timer", r.timer),
                                      ("overlay", r.overlays)) if not v]
            self.lbl_status.setText("Zones détectées. Vérifie-les" +
                                    (f" et dessine à la main : {', '.join(missing)}." if missing else "."))
        self._start(Worker(job, self.path), done)

    # ------------------------------------------------------------ points de contrôle
    def add_checkpoint(self):
        if not self.path:
            return
        try:
            val = parse_time(self.ed_cp.text())
        except ValueError:
            QMessageBox.warning(self, "Erreur", "Valeur invalide. Exemples : 1:02:33.45 ou 1:02 pour l'IGT.")
            return
        kind = "timer" if self.cmb_cp.currentIndex() == 0 else "igt"
        if kind == "igt" and self.ed_cp.text().count(":") == 1:
            val *= 60    # IGT « h:mm » -> secondes
        self.checkpoints.append(Checkpoint(self.current_time(), kind, val))
        self.ed_cp.clear()
        self._refresh_cp_list()
        self._save_sidecar()
        self._update_cp_findings()

    def remove_checkpoint(self):
        row = self.lst_cp.currentRow()
        if 0 <= row < len(self.checkpoints):
            self.checkpoints.pop(row)
            self._refresh_cp_list()
            self._save_sidecar()
            self._update_cp_findings()

    def _refresh_cp_list(self):
        self.checkpoints.sort(key=lambda c: (c.kind, c.video_t))
        self.lst_cp.clear()
        for c in self.checkpoints:
            v = fmt_time(c.value) if c.kind == "timer" else f"{int(c.value // 3600)}:{int(c.value % 3600 // 60):02d}"
            self.lst_cp.addItem(f"{'Timer' if c.kind == 'timer' else 'IGT'} {v}  à  {fmt_time(c.video_t)}")

    def _update_cp_findings(self):
        claimed = 0.0
        try:
            if self.ed_claimed.text().strip():
                claimed = parse_time(self.ed_claimed.text())
        except ValueError:
            pass
        dur = self.result.duration if self.result else (self.nframes / self.fps if self.path else 0)
        self.cp_findings = analyze_checkpoints(self.checkpoints, dur, claimed)
        self._refresh_table()

    # ------------------------------------------------------------ comparaison
    def choose_other(self):
        p, _ = QFileDialog.getOpenFileName(self, "Autre run à comparer", "",
                                           "Vidéos (*.mp4 *.mkv *.mov *.avi *.flv *.webm *.ts);;Tous (*)")
        if p:
            self._set_other(p)

    def _set_other(self, p):
        self.other_path = p
        self.lbl_other.setText("Comparer avec une autre run : " + (os.path.basename(p) if p else "aucune"))

    # ------------------------------------------------------------ analyse
    def run_analysis(self):
        if not self.path:
            QMessageBox.information(self, "PokeCheck", "Ouvre d'abord une vidéo.")
            return
        r = self.regions
        if not (r.game or r.webcam or r.overlays or r.timer):
            if QMessageBox.question(self, "Zones", "Aucune zone définie. Lancer la détection automatique "
                                    "d'abord ?") == QMessageBox.Yes:
                self.auto_regions()
                return
        self.analyzer = VideoAnalyzer(self.path, self.regions, self.chk_audio.isChecked())
        self_reuse = self.chk_self.isChecked()
        other = self.other_path
        min_s = self.spin_reuse.value()
        analyzer = self.analyzer
        game = self.regions.game
        timer_rect = self.regions.timer
        timer_cps = [c for c in self.checkpoints if c.kind == "timer"]
        do_ocr = self.chk_ocr.isChecked()
        do_screen = self.chk_screen.isChecked() and game is not None
        versions = {0: ("red", "blue"), 1: ("yellow",), 2: ("red", "blue")}[self.cmb_game.currentIndex()]
        screen_out = {}
        claimed = 0.0
        try:
            if self.ed_claimed.text().strip():
                claimed = parse_time(self.ed_claimed.text())
        except ValueError:
            pass

        def job(progress=None):
            res = analyzer.run(lambda p, m: progress(p * 0.6, m))
            reuse = []
            if analyzer._cancel:
                return res, reuse
            if do_ocr:
                if not timer_rect or not timer_cps:
                    res.findings.append(Finding("timer", "ocr_off", 0, "Lecture automatique du timer non faite",
                                                "Il faut une zone timer et au moins un point de contrôle timer."))
                else:
                    try:
                        progress(0.6, "Apprentissage des chiffres du timer…")
                        cp = timer_cps[0]
                        model = timer_ocr.calibrate(self.path, timer_rect, cp.video_t, cp.value)
                        reads = timer_ocr.read_timer(self.path, timer_rect, model,
                                                     progress=lambda p, m: progress(0.62 + 0.1 * p, m),
                                                     cancel=lambda: analyzer._cancel)
                        res.findings.extend(timer_ocr.analyze_readings(reads, claimed=claimed))
                    except Exception as e:
                        res.findings.append(Finding("timer", "ocr_error", 0, "Lecture automatique du timer impossible",
                                                    str(e)))
            if do_screen and not analyzer._cancel:
                try:
                    progress(0.73, "Alignement sur la grille de l'écran Game Boy…")
                    rect = gbscreen.refine_rect(self.path, game)
                    screen_out["rect"] = rect
                    smp = []
                    ev = gbscreen.scan_video(self.path, rect, progress=lambda p, m: progress(0.74 + 0.1 * p, m),
                                             cancel=lambda: analyzer._cancel, samples=smp)
                    rep = analyze_events(ev, versions, res.duration, smp)
                    screen_out["events"], screen_out["report"] = ev, rep
                    res.findings.extend(rep.findings)
                except Exception as e:
                    res.findings.append(Finding("écran", "screen_error", 0, "Lecture de l'écran impossible", str(e)))
            if not (self_reuse or other):
                progress(1.0, "Terminé")
                return res, reuse
            if self_reuse or other:
                progress(0.85, "Empreinte de la vidéo…")
                fa = fingerprint(self.path, game, lambda p, m: progress(0.85 + 0.07 * p, m))
                if self_reuse:
                    reuse += reuse_findings(find_reuse(fa, fa, same=True, min_seconds=min_s), "", True)
                if other:
                    progress(0.92, "Empreinte de l'autre run…")
                    og = auto_detect_regions(other).game
                    fb = fingerprint(other, og, lambda p, m: progress(0.92 + 0.07 * p, m))
                    reuse += reuse_findings(find_reuse(fa, fb, min_seconds=min_s), os.path.basename(other), False)
            progress(1.0, "Terminé")
            return res, reuse

        def done(out):
            self.result, self.reuse = out
            if screen_out.get("rect") and tuple(screen_out["rect"]) != tuple(self.regions.game or ()):
                self.regions.game = tuple(screen_out["rect"])
                self._sync_zones()
                self._save_sidecar()
            if "report" in screen_out:
                self.screen_read.emit(screen_out["events"], screen_out["report"])
            self._update_cp_findings()
            n = len([f for f in self.all_findings() if f.severity >= 2])
            self.lbl_status.setText(("Analyse annulée. " if self.result.cancelled else "Analyse terminée. ") +
                                    f"{n} indice(s) moyen(s) ou fort(s). Double-clique une ligne pour y aller.")
        self._start(Worker(job), done)

    def cancel(self):
        if self.analyzer:
            self.analyzer.cancel()

    def _start(self, worker, on_done):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "PokeCheck", "Une tâche est déjà en cours.")
            return
        self.worker = worker
        self.b_run.setEnabled(False)
        self.b_cancel.setEnabled(True)
        worker.progress.connect(lambda p, m: (self.progress.setValue(int(p * 1000)), self.lbl_status.setText(m)))

        def fin(res):
            self.b_run.setEnabled(True)
            self.b_cancel.setEnabled(False)
            on_done(res)

        def fail(msg):
            self.b_run.setEnabled(True)
            self.b_cancel.setEnabled(False)
            self.lbl_status.setText("Erreur")
            QMessageBox.critical(self, "Erreur", msg)
        worker.done.connect(fin)
        worker.failed.connect(fail)
        worker.start()

    # ------------------------------------------------------------ résultats
    def all_findings(self):
        out = list(self.cp_findings) + list(self.reuse)
        if self.result:
            out += self.result.findings
        return out

    def _refresh_table(self):
        self.table.set_findings(self.all_findings())
        self.findings_changed.emit()

    def meta(self) -> dict:
        m = {}
        if self.path:
            m["Vidéo"] = os.path.basename(self.path)
            m["Jeu"] = self.cmb_game.currentText()
            m["Catégorie"] = self.cmb_cat.currentText()
            if self.ed_claimed.text().strip():
                m["Temps annoncé"] = self.ed_claimed.text().strip()
            if self.result:
                m["Durée de la vidéo"] = fmt_time(self.result.duration)
                m["Images analysées"] = f"{self.result.frame_count} à {self.result.fps:.2f} img/s"
            zones = [n for n, v in (("jeu", self.regions.game), ("webcam", self.regions.webcam),
                                    ("timer", self.regions.timer)) if v]
            if self.regions.overlays:
                zones.append(f"{len(self.regions.overlays)} overlay(s)")
            m["Zones analysées"] = ", ".join(zones) or "aucune"
            if self.checkpoints:
                m["Points de contrôle"] = str(len(self.checkpoints))
        return m
