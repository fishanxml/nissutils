"""Start the ROM editor: python -m tuner [rom]. GPLv3."""

import sys

from PySide6.QtWidgets import QApplication

from .window import MainWindow


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    if len(sys.argv) > 1 and window.defs:
        window.open_rom(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
