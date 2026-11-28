import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
from pokecheck.gui.main_window import MainWindow
from pokecheck.core.models import Regions
app = QApplication([])
w = MainWindow(); w.show()
w.video.open_video("tests/gb_run.mp4")
w.video.regions = Regions(game=(96, 64, 488, 426))
w.video.chk_self.setChecked(False)
w.video.run_analysis()
t0 = time.time()
while w.video.worker.isRunning() and time.time() - t0 < 200:
    app.processEvents(); time.sleep(0.05)
for _ in range(5): app.processEvents()
print("zone:", w.video.regions.game, "| status:", w.video.lbl_status.text())
print("lignes lues:", w.combat.st.rowCount(), "pokémon:", [w.combat.cmb_nick.itemText(i) for i in range(w.combat.cmb_nick.count())])
w.combat._screen_to_dv(); w.combat.solve(); print("DV:", w.combat.dv_label.text()[:150])
for f in w.all_findings():
    if f.severity >= 2 or f.source == "écran": print(" ", f.severity, f.kind, f.title)
w.tabs.setCurrentIndex(2); w.combat.tabs.setCurrentIndex(3); app.processEvents(); w.grab().save("tests/screen_read.png")
os.remove("tests/gb_run.mp4.pokecheck.json"); w.close()
