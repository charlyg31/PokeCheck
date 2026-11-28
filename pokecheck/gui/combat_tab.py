"""Onglet Combats & DV : solveur de DV, rencontres, dégâts."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QGroupBox, QFormLayout, QComboBox,
                               QSpinBox, QPushButton, QLabel, QTableWidget, QTableWidgetItem, QHeaderView,
                               QCheckBox, QLineEdit, QMessageBox, QCompleter, QGridLayout, QAbstractItemView,
                               QRadioButton, QButtonGroup)

from ..core import gen1 as g
from ..core.models import Finding, fmt_time
from .common import FindingsTable


class SpeciesCombo(QComboBox):
    def __init__(self, default="NIDORAN_M"):
        super().__init__()
        self.setEditable(True)
        for key, label in g.species_list():
            self.addItem(label, key)
        comp = self.completer()
        comp.setFilterMode(Qt.MatchContains)
        comp.setCompletionMode(QCompleter.PopupCompletion)
        i = self.findData(default)
        if i >= 0:
            self.setCurrentIndex(i)

    def key(self):
        i = self.findText(self.currentText())
        return self.itemData(i if i >= 0 else self.currentIndex())


class MoveCombo(QComboBox):
    def __init__(self):
        super().__init__()
        self.setEditable(True)
        mv = g.data()["moves"]
        for key, name in g.move_list():
            if mv[key]["power"] > 1:
                self.addItem(f"{name} ({g.data()['types_fr'].get(mv[key]['type'], mv[key]['type'])}, "
                             f"{mv[key]['power']})", key)
        self.completer().setFilterMode(Qt.MatchContains)

    def key(self):
        i = self.findText(self.currentText())
        return self.itemData(i if i >= 0 else self.currentIndex())


def spin(lo, hi, val=0):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(val)
    return s


class CombatTab(QWidget):
    findings_changed = Signal()

    def __init__(self, video_tab=None, luck_tab=None):
        super().__init__()
        self.video_tab = video_tab
        self.luck_tab = luck_tab
        self.journal = []          # ("ko", espèce, partage) | ("lvl", niveau, stats) | ("vit", indice)
        self.dv_findings = []
        self.enc_findings = []
        self.dmg_findings = []
        self.dv_result = None
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_dv(), "🧬 Solveur de DV")
        tabs.addTab(self._build_enc(), "🌿 Rencontres")
        tabs.addTab(self._build_dmg(), "⚔️ Dégâts")
        tabs.addTab(self._build_screen(), "📜 Lu à l'écran")
        tabs.addTab(self._build_crits(), "📈 Critiques")
        self.tabs = tabs
        root.addWidget(tabs, 2)
        root.addWidget(QLabel("Résultats :"))
        self.table = FindingsTable()
        if video_tab:
            self.table.seek.connect(video_tab.seek_time)
        root.addWidget(self.table, 1)

    def _now(self):
        if self.video_tab and self.video_tab.path:
            return self.video_tab.current_time()
        return None

    # ------------------------------------------------------------------ DV
    def _build_dv(self):
        w = QWidget()
        v = QVBoxLayout(w)
        info = QLabel("Note les K.O. et les stats affichées à chaque level up (ou dans le résumé : les stats ne "
                      "changent qu'au level up). L'outil retrouve les DV, ou signale des stats impossibles.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#666")
        v.addWidget(info)
        top = QFormLayout()
        self.dv_species = SpeciesCombo("NIDORAN_M")
        self.dv_margin = spin(0, 20000, 0)
        self.dv_margin.setToolTip("Marge sur la stat exp si tu n'es pas sûr de tous les K.O.")
        self.dv_expected = QLineEdit()
        self.dv_expected.setPlaceholderText("optionnel, ex : 15/14/13/12 (Att/Déf/Vit/Spé)")
        top.addRow("Pokémon suivi", self.dv_species)
        top.addRow("Marge de stat exp (±)", self.dv_margin)
        top.addRow("DV attendus (manip)", self.dv_expected)
        self.dv_wild = QCheckBox("Capturé à l'état sauvage (vérifie les DV avec le RNG du jeu)")
        self.dv_wild.setChecked(True)
        self.dv_ver = QComboBox()
        for k, n in g.VERSIONS.items():
            self.dv_ver.addItem(n, k)
        top.addRow(self.dv_wild)
        top.addRow("Version", self.dv_ver)
        v.addLayout(top)

        row = QHBoxLayout()
        gk = QGroupBox("K.O.")
        fk = QFormLayout(gk)
        self.ko_species = SpeciesCombo("RATTATA")
        self.ko_share = spin(1, 6, 1)
        b = QPushButton("Ajouter le K.O.")
        b.clicked.connect(self._add_ko)
        fk.addRow("Pokémon vaincu", self.ko_species)
        fk.addRow("Pokémon ayant participé", self.ko_share)
        fk.addRow(b)
        row.addWidget(gk)
        gl = QGroupBox("Level up / stats affichées")
        fl = QGridLayout(gl)
        self.lv_level = spin(2, 100, 5)
        fl.addWidget(QLabel("Niveau"), 0, 0)
        fl.addWidget(self.lv_level, 0, 1)
        self.lv_stats = {}
        for k, st in enumerate(g.STATS):
            s = spin(0, 999, 0)
            s.setSpecialValueText("?")
            self.lv_stats[st] = s
            fl.addWidget(QLabel(g.STAT_FR[st]), 1 + k // 3, (k % 3) * 2)
            fl.addWidget(s, 1 + k // 3, (k % 3) * 2 + 1)
        b = QPushButton("Ajouter le level up")
        b.clicked.connect(self._add_lvl)
        fl.addWidget(b, 3, 0, 1, 6)
        row.addWidget(gl)
        gv = QGroupBox("Vitamine")
        fv = QFormLayout(gv)
        self.vit = QComboBox()
        self.vit.addItems(["PV Plus (PV)", "Protéine (Att)", "Fer (Déf)", "Carbone (Vit)", "Calcium (Spé)"])
        b = QPushButton("Ajouter")
        b.clicked.connect(lambda: self._add_entry(("vit", self.vit.currentIndex())))
        fv.addRow(self.vit)
        fv.addRow(b)
        row.addWidget(gv)
        v.addLayout(row)

        self.jt = QTableWidget(0, 2)
        self.jt.setHorizontalHeaderLabels(["Étape", "Détail"])
        self.jt.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.jt.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.jt.setSelectionBehavior(QAbstractItemView.SelectRows)
        v.addWidget(self.jt, 1)
        row = QHBoxLayout()
        for txt, fn in (("Supprimer", self._del_entry), ("Tout effacer", self._clear_journal),
                        ("🧮 Trouver les DV", self.solve), ("Ajouter aux calculs de chance", self._dv_to_luck)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.dv_label = QLabel("")
        self.dv_label.setWordWrap(True)
        self.dv_label.setStyleSheet("font-size:14px;padding:6px;background:#f3f3f6;border-radius:6px")
        v.addWidget(self.dv_label)
        return w

    def _add_entry(self, e):
        self.journal.append(e)
        self._refresh_journal()

    def _add_ko(self):
        self._add_entry(("ko", self.ko_species.key(), self.ko_share.value()))

    def _add_lvl(self):
        stats = {st: s.value() for st, s in self.lv_stats.items() if s.value() > 0}
        if not stats:
            QMessageBox.information(self, "Stats", "Entre au moins une stat.")
            return
        self._add_entry(("lvl", self.lv_level.value(), stats))
        self.lv_level.setValue(min(100, self.lv_level.value() + 1))
        for s in self.lv_stats.values():
            s.setValue(0)

    def _del_entry(self):
        r = self.jt.currentRow()
        if 0 <= r < len(self.journal):
            self.journal.pop(r)
            self._refresh_journal()

    def _clear_journal(self):
        self.journal = []
        self._refresh_journal()

    def _refresh_journal(self):
        self.jt.setRowCount(len(self.journal))
        vit_names = ["PV Plus", "Protéine", "Fer", "Carbone", "Calcium"]
        for r, e in enumerate(self.journal):
            if e[0] == "ko":
                a, b = "K.O.", g.sp_name(e[1]) + (f" (partagé à {e[2]})" if e[2] > 1 else "")
            elif e[0] == "lvl":
                a = f"Niveau {e[1]}"
                b = ", ".join(f"{g.STAT_FR[k]} {v}" for k, v in e[2].items())
            else:
                a, b = "Vitamine", vit_names[e[1]]
            self.jt.setItem(r, 0, QTableWidgetItem(a))
            self.jt.setItem(r, 1, QTableWidgetItem(b))

    def _observations(self):
        kos, vit, obs = [], [0] * 5, []
        for e in self.journal:
            if e[0] == "ko":
                kos.append((e[1], e[2]))
            elif e[0] == "vit":
                se = g.statexp_from_kos(kos)
                if se[e[1]] + vit[e[1]] < 25600:   # les vitamines ne marchent plus au-delà de 25600
                    vit[e[1]] += 2560
            else:
                se = g.statexp_from_kos(kos)
                se = tuple(min(65535, a + b) for a, b in zip(se, vit))
                obs.append(g.StatObservation(e[1], e[2], se, self.dv_margin.value(), f"niveau {e[1]}"))
        return obs

    def solve(self):
        obs = self._observations()
        if not obs:
            QMessageBox.information(self, "DV", "Ajoute au moins un level up avec ses stats.")
            return
        species = self.dv_species.key()
        expected = None
        if self.dv_expected.text().strip():
            try:
                expected = tuple(int(x) for x in self.dv_expected.text().replace(",", "/").split("/"))
                assert len(expected) == 4 and all(0 <= x <= 15 for x in expected)
            except (ValueError, AssertionError):
                QMessageBox.warning(self, "DV", "Format attendu : 15/14/13/12")
                return
        self.dv_result = g.solve_dvs(species, obs)
        self.dv_findings = g.dv_findings(species, self.dv_result, obs, expected)
        if self.dv_wild.isChecked():
            f, keep = g.wild_dv_finding(species, self.dv_result, (self.dv_ver.currentData(),))
            if f is None:
                self.dv_findings.append(Finding("rng", "wild_dv_na", 0, "Vérification RNG des DV non applicable",
                                                f"{g.sp_name(species)} n'apparaît dans aucune zone sauvage de cette "
                                                "version (herbes / eau)."))
            else:
                self.dv_findings.append(f)
        self.dv_label.setText("<br>".join(f"<b>{f.title}</b> — {f.detail}" for f in self.dv_findings))
        self._refresh()

    def _dv_to_luck(self):
        if not self.luck_tab or not self.dv_result or not self.dv_result.possible:
            return
        mins = [min(self.dv_result.per_stat[s]) for s in ("atk", "def", "spd", "spc")]
        p = 1.0
        for m in mins:
            p *= (16 - m) / 16
        self.luck_tab._add(f"DV de {g.sp_name(self.dv_species.key())} ≥ " + "/".join(map(str, mins)), p, 1)

    # ------------------------------------------------------------ rencontres
    def _build_enc(self):
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        self.enc_version = QComboBox()
        for k, n in g.VERSIONS.items():
            self.enc_version.addItem(n, k)
        self.enc_version.currentIndexChanged.connect(self._fill_areas)
        self.enc_area = QComboBox()
        self.enc_water = QCheckBox("Rencontre dans l'eau (Surf)")
        self.enc_species = SpeciesCombo("PIDGEY")
        self.enc_level = spin(2, 100, 3)
        self.enc_at_time = QCheckBox("Noter le moment actuel de la vidéo")
        self.enc_at_time.setChecked(True)
        f.addRow("Version", self.enc_version)
        f.addRow("Lieu", self.enc_area)
        f.addRow(self.enc_water)
        f.addRow("Pokémon rencontré", self.enc_species)
        f.addRow("Niveau", self.enc_level)
        f.addRow(self.enc_at_time)
        v.addLayout(f)
        row = QHBoxLayout()
        b = QPushButton("Vérifier et ajouter")
        b.clicked.connect(self._add_enc)
        b2 = QPushButton("Effacer les rencontres")
        b2.clicked.connect(lambda: (self.enc_findings.clear(), self._refresh()))
        row.addWidget(b)
        row.addWidget(b2)
        v.addLayout(row)
        self.enc_luck = QCheckBox("Ajouter aussi la probabilité de chaque rencontre aux calculs de chance")
        v.addWidget(self.enc_luck)
        note = QLabel("Données des rencontres extraites des désassemblages pret/pokered et pret/pokeyellow. "
                      "Pêche non prise en compte.")
        note.setStyleSheet("color:#777")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        self._fill_areas()
        return w

    def _fill_areas(self):
        self.enc_area.clear()
        self.enc_area.addItems(g.areas(self.enc_version.currentData()))

    def _add_enc(self):
        when = self._now() if self.enc_at_time.isChecked() else None
        f, p = g.encounter_finding(self.enc_version.currentData(), self.enc_area.currentText(),
                                   self.enc_species.key(), self.enc_level.value(), self.enc_water.isChecked(), when)
        self.enc_findings.append(f)
        if p and self.enc_luck.isChecked() and self.luck_tab:
            self.luck_tab._add(f"Rencontre {g.sp_name(self.enc_species.key())} niv. {self.enc_level.value()}", p, 1)
        self._refresh()

    # ------------------------------------------------------------ dégâts
    def _side_box(self, title, is_player):
        box = QGroupBox(title)
        f = QFormLayout(box)
        w = {"species": SpeciesCombo("NIDORINO" if is_player else "GEODUDE"), "level": spin(2, 100, 20)}
        f.addRow("Pokémon", w["species"])
        f.addRow("Niveau", w["level"])
        if is_player:
            for st in ("atk", "def", "spc"):
                w[st] = spin(1, 999, 50)
                f.addRow(f"{g.STAT_FR[st]} affichée", w[st])
        else:
            w["dvmode"] = QComboBox()
            w["dvmode"].addItems(["Dresseur (DV fixes 9/8/8/8)", "Sauvage (DV inconnus)", "DV précis…"])
            w["dvs"] = QLineEdit("9/8/8/8")
            f.addRow("DV", w["dvmode"])
            f.addRow("DV précis (Att/Déf/Vit/Spé)", w["dvs"])
        stg = QHBoxLayout()
        for st in ("atk", "def", "spc"):
            w["stage_" + st] = spin(-6, 6, 0)
            stg.addWidget(QLabel({"atk": "Att", "def": "Déf", "spc": "Spé"}[st]))
            stg.addWidget(w["stage_" + st])
        f.addRow("Niveaux de stat (±)", stg)
        if is_player:
            bd = QHBoxLayout()
            for st in ("atk", "def", "spc"):
                w["badge_" + st] = spin(0, 9, 0)
                bd.addWidget(QLabel({"atk": "Roche", "def": "Foudre", "spc": "Volcan"}[st]))
                bd.addWidget(w["badge_" + st])
            f.addRow("Boosts de badge (nb)", bd)
        w["reflect"] = QCheckBox("Protection")
        w["ls"] = QCheckBox("Mur Lumière")
        r = QHBoxLayout()
        r.addWidget(w["reflect"])
        r.addWidget(w["ls"])
        f.addRow(r)
        return box, w

    def _build_dmg(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        b1, self.pw = self._side_box("Pokémon du joueur", True)
        b2, self.ew = self._side_box("Pokémon adverse", False)
        row.addWidget(b1)
        row.addWidget(b2)
        v.addLayout(row)
        f = QFormLayout()
        dirrow = QHBoxLayout()
        self.dir_player = QRadioButton("Le joueur attaque")
        self.dir_enemy = QRadioButton("L'adversaire attaque")
        self.dir_player.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.dir_player)
        grp.addButton(self.dir_enemy)
        dirrow.addWidget(self.dir_player)
        dirrow.addWidget(self.dir_enemy)
        f.addRow(dirrow)
        self.dmg_move = MoveCombo()
        self.dmg_value = spin(0, 999, 10)
        self.dmg_crit = QComboBox()
        self.dmg_crit.addItems(["Pas de coup critique", "Coup critique", "Je ne sais pas"])
        self.dmg_ko = QCheckBox("Le coup met K.O. (dégâts limités aux PV restants)")
        f.addRow("Attaque utilisée", self.dmg_move)
        f.addRow("PV perdus", self.dmg_value)
        f.addRow("Critique", self.dmg_crit)
        f.addRow(self.dmg_ko)
        v.addLayout(f)
        row = QHBoxLayout()
        b = QPushButton("Vérifier et ajouter")
        b.clicked.connect(self._check_dmg)
        b2 = QPushButton("Effacer")
        b2.clicked.connect(lambda: (self.dmg_findings.clear(), self._refresh()))
        row.addWidget(b)
        row.addWidget(b2)
        v.addLayout(row)
        self.dmg_luck = QCheckBox("Ajouter la probabilité du jet aux calculs de chance")
        v.addWidget(self.dmg_luck)
        self.dmg_label = QLabel("")
        self.dmg_label.setWordWrap(True)
        v.addWidget(self.dmg_label)
        v.addStretch(1)
        return w

    def _player_side(self):
        p = self.pw
        return g.Side(p["species"].key(), p["level"].value(), p["atk"].value(), p["def"].value(), p["spc"].value(),
                      p["stage_atk"].value(), p["stage_def"].value(), p["stage_spc"].value(),
                      p["badge_atk"].value(), p["badge_def"].value(), p["badge_spc"].value(),
                      p["reflect"].isChecked(), p["ls"].isChecked())

    def _enemy_sides(self):
        e = self.ew
        sp, lv = e["species"].key(), e["level"].value()
        mode = e["dvmode"].currentIndex()
        if mode == 0:
            dv_list = [g.TRAINER_DVS]
        elif mode == 2:
            dv_list = [tuple(int(x) for x in e["dvs"].text().replace(",", "/").split("/"))]
        else:
            dv_list = [(a, d, 0, c) for a in range(16) for d in range(16) for c in range(16)]
        sides = {}
        for dvs in dv_list:
            st = g.calc_stats(sp, lv, dvs)
            key = (st["atk"], st["def"], st["spc"])
            if key not in sides:
                sides[key] = g.Side(sp, lv, *key, e["stage_atk"].value(), e["stage_def"].value(),
                                    e["stage_spc"].value(), 0, 0, 0, e["reflect"].isChecked(), e["ls"].isChecked())
        return list(sides.values())

    def _check_dmg(self):
        try:
            player = self._player_side()
            enemies = self._enemy_sides()
        except Exception:
            QMessageBox.warning(self, "Dégâts", "DV précis invalides (format 9/8/8/8).")
            return
        move = self.dmg_move.key()
        crit = {0: False, 1: True, 2: None}[self.dmg_crit.currentIndex()]
        obs = self.dmg_value.value()
        ko = self.dmg_ko.isChecked()
        found, ranges, best_p = None, [], None
        for en in enemies:
            att, dfn = (player, en) if self.dir_player.isChecked() else (en, player)
            f, p = g.damage_finding(att, dfn, move, obs, crit, 0 if ko else None, self._now())
            if f.kind != "damage_impossible":
                found = f
                best_p = p if best_p is None else max(best_p, p or 0)
                if len(enemies) == 1 or f.kind == "damage_ok":
                    break
            else:
                ranges.append(f)
        f = found or ranges[0]
        if len(enemies) > 1 and found:
            f.detail += f" (DV de l'adversaire inconnus : {len(enemies)} jeux de stats testés.)"
        if len(enemies) > 1 and not found:
            f.detail = "Aucun DV de l'adversaire ne permet ces dégâts. " + f.detail
        self.dmg_findings.append(f)
        self.dmg_label.setText(f"<b>{f.title}</b><br>{f.detail}")
        if best_p and self.dmg_luck.isChecked() and self.luck_tab:
            self.luck_tab._add(f"Jet de dégâts ({g.data()['moves'][move]['name']} : {obs})", best_p, 1)
        self._refresh()

    # ------------------------------------------------------------ lu à l'écran
    def _build_screen(self):
        w = QWidget()
        v = QVBoxLayout(w)
        info = QLabel("Ce que l'analyse vidéo a lu directement à l'écran du jeu. Double-clique une ligne pour "
                      "aller à ce moment. Tu peux envoyer les K.O. et level up d'un Pokémon au solveur de DV "
                      "pour les corriger ou les compléter.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#666")
        v.addWidget(info)
        self.st = QTableWidget(0, 2)
        self.st.setHorizontalHeaderLabels(["Moment", "Lu à l'écran"])
        self.st.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.st.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.st.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.st.cellDoubleClicked.connect(self._screen_seek)
        v.addWidget(self.st, 1)
        row = QHBoxLayout()
        self.cmb_nick = QComboBox()
        b = QPushButton("Envoyer au solveur de DV")
        b.clicked.connect(self._screen_to_dv)
        row.addWidget(QLabel("Pokémon :"))
        row.addWidget(self.cmb_nick, 1)
        row.addWidget(b)
        v.addLayout(row)
        self.screen_events, self.screen_report = [], None
        return w

    def _build_crits(self):
        from PySide6.QtWidgets import QScrollArea
        w = QWidget()
        v = QVBoxLayout(w)
        info = QLabel("Critiques obtenus (trait plein) comparés aux critiques attendus d'après les probabilités "
                      "du jeu (pointillés), au fil de la run. La zone grise est la marge normale (± 2 écarts-types) : "
                      "une courbe qui en sort durablement vers le haut à gauche (joueur) ou vers le bas à droite "
                      "(adversaires) est une chance anormale. Remplie automatiquement par l'analyse vidéo.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#666")
        v.addWidget(info)
        self.crit_img = QLabel("Lance l'analyse vidéo (lecture de l'écran activée) pour voir la courbe.")
        self.crit_img.setAlignment(Qt.AlignCenter)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.crit_img)
        v.addWidget(sc, 1)
        self.crit_txt = QLabel("")
        self.crit_txt.setWordWrap(True)
        v.addWidget(self.crit_txt)
        self.crit_png = None
        return w

    def _show_crits(self, rng):
        from PySide6.QtGui import QPixmap
        from ..core.rng_track import crit_chart_png, crit_stats
        if not rng or not rng.crits:
            return
        self.crit_png = crit_chart_png(rng.crits)
        pm = QPixmap()
        pm.loadFromData(self.crit_png, "PNG")
        self.crit_img.setPixmap(pm)
        lines = []
        for side, who in (("player", "Joueur"), ("enemy", "Adversaires")):
            st = crit_stats(rng.crits, side)
            if st["n"]:
                lines.append(f"<b>{who}</b> : {st['obs']} critique(s) sur {st['n']} coups, {st['exp']:.1f} attendu(s) "
                             f"(± {st['sd']:.1f}).")
        self.crit_txt.setText("<br>".join(lines))

    def charts(self):
        return [("Courbe des coups critiques", self.crit_png)] if self.crit_png else []

    def set_screen(self, events, report):
        from ..core.screen_analysis import match_species
        self.screen_events, self.screen_report = events, report
        self._show_crits(getattr(report, "rng", None))
        self.st.setRowCount(len(report.timeline))
        for r, (t, txt) in enumerate(report.timeline):
            self.st.setItem(r, 0, QTableWidgetItem(fmt_time(t)))
            self.st.setItem(r, 1, QTableWidgetItem(txt))
        nicks = sorted({e.data.get("name") for e in events if e.kind in ("level", "status")} - {None})
        self.cmb_nick.clear()
        self.cmb_nick.addItems(nicks)

    def _screen_seek(self, row, _c):
        if self.video_tab and self.screen_report and 0 <= row < len(self.screen_report.timeline):
            self.video_tab.seek_time(max(0.0, self.screen_report.timeline[row][0] - 0.5))

    def _screen_to_dv(self):
        from ..core.screen_analysis import match_species
        nick = self.cmb_nick.currentText()
        if not nick:
            return
        journal, pending = [], None
        species = None
        for e in self.screen_events:
            d = e.data
            if e.kind == "ko" and d.get("hud") == nick:
                sp = match_species(d["name"])
                if sp:
                    journal.append(("ko", sp, 1))
            elif e.kind == "level" and d["name"] == nick:
                pending = d["num"]
            elif e.kind == "levelup_box" and pending:
                journal.append(("lvl", pending, dict(d["stats"])))
                pending = None
            elif e.kind == "status" and d["name"] == nick:
                journal.append(("lvl", d["level"], dict(d["stats"])))
                species = next((k for k, v in g.data()["species"].items() if v["dex"] == d["dex"]), None)
        species = species or match_species(nick)
        if species:
            i = self.dv_species.findData(species)
            if i >= 0:
                self.dv_species.setCurrentIndex(i)
        self.journal = journal
        self._refresh_journal()
        self.tabs.setCurrentIndex(0)

    # ------------------------------------------------------------ commun
    def _refresh(self):
        self.table.set_findings(self.all_findings())
        self.findings_changed.emit()

    def all_findings(self):
        return list(self.dv_findings) + list(self.enc_findings) + list(self.dmg_findings)

    def meta(self):
        m = {}
        if self.dv_result is not None:
            m["Pokémon suivi (DV)"] = g.sp_name(self.dv_species.key())
        if self.enc_findings:
            m["Rencontres vérifiées"] = str(len(self.enc_findings))
        if self.dmg_findings:
            m["Coups vérifiés"] = str(len(self.dmg_findings))
        return m
