import sys


def main():
    if "--cli" in sys.argv:
        from .cli import main as cli_main
        args = [a for a in sys.argv[1:] if a != "--cli"]
        sys.exit(cli_main(args))
    from PySide6.QtWidgets import QApplication
    from .gui.main_window import MainWindow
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
