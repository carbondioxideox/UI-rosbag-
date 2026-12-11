"""Qt controls for the timeline and transport."""
import math
from PyQt5 import QtCore as Q, QtGui as G, QtWidgets as W
from PyQt5.QtSvg import QSvgRenderer

DARK = dict(bg='#0e141d', panel='#161f2c', raised='#202c3c', line='#304056',
            ink='#e7eff9', muted='#97aac1', accent='#54e0c3', tint='#153d3d',
            warm='#ffba75', danger='#ff918b', field='#101924')
LIGHT = dict(bg='#f1f5fa', panel='#ffffff', raised='#e9eff6', line='#d2deea',
             ink='#152c42', muted='#526c84', accent='#027865', tint='#d8f4eb',
             warm='#ac5d0a', danger='#ae302c', field='#f5f8fc')
SPEEDS = [.1, .25, .5, 1, 1.5, 2, 5]
ICONS = {
    'play': 'M7 4L20 12L7 20Z', 'pause':'M7 5H10V19H7Z M15 5H18V19H15Z',
    'stop':'M6 6H18V18H6Z', 'step':'M5 5L16 12L5 19Z M19 5V19',
    'back':'M7 3L3 7L7 11 M3 7H14A7 7 0 1 1 8 18',
    'next':'M17 3L21 7L17 11 M21 7H10A7 7 0 1 0 16 18',
    'rewind':'M5 5V19 M19 5L8 12L19 19Z',
    'history':'M3 5V10H8 M3 10A9 9 0 1 1 5 18 M12 7V12L16 14',
    'folder':'M2 7V5Q2 4 4 4H10L13 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z M2 10H22',
    'file':'M5 3H14L19 8V21H5Z M14 3V8H19 M8 13H16 M8 17H14',
    'mark':'M6 4Q6 3 8 3H16Q18 3 18 5V21L12 17L6 21Z',
    'repeat':'M17 2L21 6L17 10 M21 6H7Q3 6 3 10V12 M7 22L3 18L7 14 M3 18H17Q21 18 21 14V12',
    'mini':'M3 4H21V20H3Z M12 12H21V20H12Z',
    'expand':'M9 4H4V9 M15 4H20V9 M4 15V20H9 M15 20H20V15',
    'sun':'M16 12A4 4 0 1 1 8 12A4 4 0 1 1 16 12 M12 2V4 M12 20V22 M2 12H4 M20 12H22 M5 5L6 6 M18 18L19 19 M5 19L6 18 M18 6L19 5',
    'moon':'M20 15A9 9 0 0 1 9 3A9 9 0 1 0 20 15Z',
    'close':'M6 6L18 18 M6 18L18 6', 'plus':'M5 12H19 M12 5V19',
    'keys':'M2 5H22V19H2Z M6 9H7 M11 9H12 M16 9H17 M6 12H7 M11 12H12 M16 12H17 M8 16H16',
    'go':'M4 12H20M14 6L20 12L14 18',
}


def icon(name, color):
    fill = color if name in {'play', 'pause', 'stop'} else 'none'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
           f'stroke-linejoin="round" fill="{fill}" d="{ICONS[name]}"/></svg>')
    pix = G.QPixmap(48, 48)
    pix.fill(Q.Qt.transparent)
    painter = G.QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return G.QIcon(pix)


def clock(ns, fraction=True):
    ms = max(0, int(ns)) // 1_000_000
    h, rest = divmod(ms, 3600000)
    m, rest = divmod(rest, 60000)
    sec, milli = divmod(rest, 1000)
    return f'{h:02}:{m:02}:{sec:02}' + (f'.{milli:03}' if fraction else '')


def parse_time(value):
    pieces = value.strip().split(':')
    if not 1 <= len(pieces) <= 3 or not all(s.isdigit() for s in pieces[:-1]):
        raise ValueError
    sec = float(pieces[-1])
    if not math.isfinite(sec) or sec < 0 or (len(pieces) > 1 and sec >= 60):
        raise ValueError
    if len(pieces) == 3 and int(pieces[1]) >= 60:
        raise ValueError
    return round((sec + sum(int(x) * 60**i for i,x in enumerate(reversed(pieces[:-1]),1))) * 1e9)


def size_text(size):
    for unit in ['B','KiB','MiB','GiB','TiB']:
        if size < 1024: break
        size /= 1024
    return f'{size:.2f} {unit}'


class Timeline(W.QWidget):
    seek = Q.pyqtSignal(object)
    preview = Q.pyqtSignal(object)
    def __init__(self, mini=False):
        super().__init__()
        self.mini = mini
        self.setCursor(Q.Qt.PointingHandCursor)
        self.setMinimumWidth(140)
        self.setFixedHeight(38 if mini else 98)
        self.setMouseTracking(True)
        self.drag = False
        self.duration = self.pos = 0
        self.marks = []
        self.a = self.b = None
        self.colors = DARK
        self.setAccessibleName('播放进度')

    def at(self, x):
        return int(max(0., min(1., (x-12) / max(1, self.width()-24))) * self.duration)

    def mousePressEvent(self, event):
        if event.button() == Q.Qt.LeftButton and self.duration:
            self.drag = True
            self.preview.emit(self.at(event.x()))

    def mouseMoveEvent(self, event):
        if not self.duration: return
        value = self.at(event.x())
        if self.drag:
            self.preview.emit(value)
        W.QToolTip.showText(event.globalPos()+Q.QPoint(0,-34), clock(value), self)

    def mouseReleaseEvent(self, event):
        if self.drag:
            self.drag = False
            self.seek.emit(self.at(event.x()))

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        c = self.colors
        width = self.width()-24
        y = 19 if self.mini else 49
        x = lambda n: 12 + round(width * n / max(1, self.duration))

        def stroke(color, thickness=1):
            p.setPen(G.QPen(G.QColor(c[color]), thickness, Q.Qt.SolidLine, Q.Qt.RoundCap))

        if not self.mini and self.duration:
            p.setFont(G.QFont('DejaVu Sans Mono', 9))
            units = max(2, min(6, width//110))
            for k in range(units*10+1):
                xx = 12 + round(width*k/(units*10))
                stroke('muted' if k%10 == 0 else 'line')
                p.drawLine(xx, y+12, xx, y+(21 if k%10==0 else 16))
                if k%10 == 0:
                    txt = clock(self.duration*k//(units*10), False)
                    if self.duration < 3600*10**9: txt = txt[3:]
                    r = p.fontMetrics().horizontalAdvance(txt)
                    p.drawText(max(1, min(xx-r//2, self.width()-r-1)), y+39, txt)
        stroke('line', 6)
        p.drawLine(12, y, width+12, y)
        if self.pos and self.duration:
            stroke('accent', 6)
            p.drawLine(12, y, x(self.pos), y)
        if self.a is not None and self.b is not None:
            p.fillRect(Q.QRect(x(self.a), y-10, x(self.b)-x(self.a),20), G.QColor(255,177,74,48))
        for mark in self.marks:
            stroke('warm', 2)
            xx = x(mark['pos'])
            p.drawLine(xx,y-14,xx,y-6)
        for txt,n in [('A',self.a),('B',self.b)]:
            if n is None: continue
            stroke('warm', 2)
            p.drawLine(x(n),y-12,x(n),y+8)
            if not self.mini:
                p.setFont(G.QFont('DejaVu Sans',10,G.QFont.Bold))
                xx=x(n)
                if self.a is not None and self.b is not None and x(self.b)-x(self.a)<30:
                    center=max(22,min(self.width()-22,(x(self.a)+x(self.b))//2))
                    xx=center+(-13 if txt=='A' else 13)
                    p.drawLine(xx,y-18,x(n),y-12)
                p.drawText(xx-5,y-21,txt)
        if self.duration:
            stroke('panel', 3)
            p.setBrush(G.QColor(c['accent']))
            p.drawEllipse(Q.QPoint(x(self.pos),y),8,8)
