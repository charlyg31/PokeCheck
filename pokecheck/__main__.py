import sys

from PySide6.QtWidgets import QApplication

from .gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("PokeCheck")
    app.setStyle("Fusion")
    w = MainWindow()
    if len(sys.argv) > 1:
        w.video.open_video(sys.argv[1])
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
