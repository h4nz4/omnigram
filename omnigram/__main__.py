import sys


def main():
    if sys.argv[1:2] == ["serve"]:  # the headless server: no Qt needed (see server.py)
        from omnigram import server
        server.main(sys.argv[2:])
        return
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        sys.exit("The desktop app needs its GUI: pip install 'omnigram[gui]'. On a server, run `omnigram serve`.")

    from omnigram import telegram, theme
    from omnigram.window import MainWindow

    telegram.start()
    app = QApplication(sys.argv)
    app.setOrganizationName("Omnigram")
    app.setApplicationName("Omnigram")
    theme.apply(app)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
