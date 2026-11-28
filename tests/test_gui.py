import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QEventLoop, QTimer
from pokecheck.gui.main_window import MainWindow
from pokecheck.core.models import Regions
app = QApplication([])
w = MainWindow(); w.show()
w.video.open_video("tests/fake_run.mp4")
w.video.regions = Regions(game=(40,40,640,576), webcam=(920,40,320,240), timer=(920,320,320,80), overlays=[(30,622,380,72)])
w.video._sync_zones()
w.video.spin_reuse.setValue(5)
w.video.slider.setValue(600); w.video.cmb_cp.setCurrentIndex(0); w.video.ed_cp.setText("0:20"); w.video.add_checkpoint()
w.video.slider.setValue(1050); w.video.ed_cp.setText("0:40"); w.video.add_checkpoint()
w.video.run_analysis()
t0=time.time()
while w.video.worker.isRunning() and time.time()-t0 < 120:
    app.processEvents(); time.sleep(0.05)
app.processEvents(); app.processEvents()
print("status:", w.video.lbl_status.text())
w.luck._add("Critique", 0.1, 3); w.luck.sp_att.setValue(500)
w.tabs.setCurrentIndex(3); w.report.refresh()
print("score:", w.report.lbl_score.text(), w.report.lbl_label.text())
for f in w.all_findings(): print(" ", f.severity, f.kind, f.title)
w.grab().save("tests/screen_report.png")
w.tabs.setCurrentIndex(0); app.processEvents(); w.grab().save("tests/screen_video.png")
w.tabs.setCurrentIndex(2); app.processEvents(); w.grab().save("tests/screen_luck.png")
os.remove("tests/fake_run.mp4.pokecheck.json")
