import sys
from pathlib import Path

from PyQt5 import QtCore as Q, QtWidgets as W
from .app import Window

W.QApplication.setAttribute(Q.Qt.AA_EnableHighDpiScaling)
W.QApplication.setAttribute(Q.Qt.AA_UseHighDpiPixmaps)
app = W.QApplication(sys.argv)
app.setApplicationName('BagFlow')
app.setDesktopFileName('bagflow')
app.setStyle('Fusion')
window = Window()
window.show()
if len(sys.argv)>1:
    window.open_path(sys.argv[1])
sys.exit(app.exec_())
