def stylesheet(c):
    return """
    QWidget {background:transparent; color:%(ink)s; font:14px "Noto Sans CJK SC";}
    QWidget#root,QDialog,QMessageBox {background:%(bg)s;}
    QFrame#card {background:%(panel)s; border:1px solid %(line)s; border-radius:15px;}
    QLabel#brand {font:bold 23px "DejaVu Sans"; letter-spacing:-1px;}
    QLabel#title {font:600 20px "Noto Sans CJK SC";}
    QLabel#sub {font-size:13px; color:%(muted)s;}
    QLabel#kicker {font:600 12px "DejaVu Sans";color:%(muted)s;letter-spacing:1px;}
    QLabel#status {font-size:13px;font-weight:bold;color:%(accent)s;background:%(tint)s;border-radius:11px;padding:4px 11px;}
    QLabel#note {color:%(muted)s;font-size:12px;}
    QLabel#time {font:bold 38px "DejaVu Sans Mono";letter-spacing:-1px;}
    QLabel#end {font:15px "DejaVu Sans Mono"; color:%(muted)s;}
    QLineEdit,QSpinBox,QComboBox {background:%(field)s; border:1px solid %(line)s; border-radius:7px;padding:6px 9px;selection-background-color:#1c8279;}
    QLineEdit:focus,QSpinBox:focus {border:1px solid %(accent)s;}
    QPushButton {background:%(raised)s;border:1px solid transparent;border-radius:7px;padding:6px 11px;font-weight:500;}
    QPushButton#quiet {background:transparent;color:%(muted)s;}
    QPushButton:hover {background:%(line)s;color:%(ink)s;}
    QPushButton:pressed {background:%(tint)s;}
    QPushButton:checked {background:%(tint)s;color:%(accent)s;border:1px solid %(accent)s;}
    QPushButton#main {background:#52e0c0;color:#082e31;font-weight:bold;}
    QPushButton#main:hover {background:#82eed8;}
    QPushButton#play {background:#52e0c0;border-radius:32px;}
    QPushButton#play:hover {background:#8df6dd;}
    QPushButton#play:pressed {background:#32b79d;}
    QPushButton:disabled,QCheckBox:disabled,QToolButton:disabled{color:%(muted)s;}
    QPushButton#play:disabled {background:%(line)s;}
    QCheckBox {spacing:7px;}
    QCheckBox::indicator {width:15px;height:15px;border-radius:4px;border:1px solid %(muted)s;background:%(field)s;}
    QCheckBox::indicator:checked {background:#52e0c0;image:url(%(check)s);border-color:#52e0c0;}
    QCheckBox::indicator:disabled {border-color:%(line)s;background:%(line)s;}
    QScrollArea,QScrollArea>QWidget>QWidget,QListWidget {border:none;background:transparent;}
    QScrollBar:vertical{background:transparent;width:7px;} QScrollBar::handle:vertical {background:%(line)s;border-radius:3px;min-height:26px;}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
    QMenu, QComboBox QAbstractItemView {background:%(panel)s; border:1px solid %(line)s;padding:5px;selection-background-color:%(tint)s;}
    QMenu::item {padding:7px 17px;border-radius:5px;} QMenu::item:selected {background:%(tint)s;color:%(accent)s;}
    QToolTip {color:%(ink)s;background:%(raised)s;border:1px solid %(line)s;padding:4px;}
    QFrame#rule {background:%(line)s;}
    QDialogButtonBox QPushButton {min-width:66px;}
    """ % c
