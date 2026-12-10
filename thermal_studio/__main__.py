import argparse
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from . import APP_NAME
from .window import Studio


def main():
    parser = argparse.ArgumentParser(description=f"{APP_NAME} prepares images for the Epson TM-T70II.")
    parser.add_argument("image", nargs="?", help="optional image to open")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("local-bumblebee-thermal-studio")
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setPalette(app.style().standardPalette())
    app.setFont(QFont("Roboto", 11))
    app.setStyleSheet(Path(__file__).with_name("studio.qss").read_text())
    window = Studio(args.image)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
