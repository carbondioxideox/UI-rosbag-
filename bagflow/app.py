import json
import os
from pathlib import Path
import sys

from PyQt5 import QtCore as Q, QtGui as G, QtWidgets as W

from .theme import stylesheet
from .widgets import DARK, LIGHT, SPEEDS, Timeline, clock, icon, parse_time, size_text

ROOT = Path(__file__).resolve().parents[1]
NSEC = 10**9


def label(text='', role=''):
    out = W.QLabel(text)
    out.setTextFormat(Q.Qt.PlainText)
    out.setObjectName(role)
    return out


def line():
    rule = W.QFrame()
    rule.setObjectName('rule')
    rule.setFixedHeight(1)
    return rule


def row(parent, gap=9):
    box = W.QHBoxLayout()
    box.setSpacing(gap)
    parent.addLayout(box)
    return box


def card(parent, weight, margin):
    frame = W.QFrame()
    frame.setObjectName('card')
    parent.addWidget(frame, weight)
    layout = W.QVBoxLayout(frame)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(12)
    return layout


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        if item.layout():
            clear(item.layout())


class Window(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName('root')
        self.setWindowTitle('BagFlow · ROS 2 录包播放器')
        self.setWindowIcon(G.QIcon(str(ROOT/'assets/bagflow.svg')))
        self.setAcceptDrops(True)
        self.settings = Q.QSettings('BagFlow', 'Player')
        self.recent = json.loads(self.settings.value('recent', '[]'))
        self.light = self.settings.value('theme', 'dark') == 'light'
        self.colors = LIGHT if self.light else DARK
        self.mini = self.loaded = self.playing = False
        self.process, self.buffer, self.stderr = None, b'', ''
        self.path, self.pos, self.duration = '', 0, 0
        self.a = self.b = None
        self.marks, self.topics, self.speeds, self.controls = [], {}, [], []
        self.rate = self.settings.value('rate', 1., type=float)
        self.rate = self.rate if self.rate in SPEEDS else 1.
        self.state = 'empty'
        self.count = self.cycles = 0
        self.resize(1120, 675)
        self.setMinimumSize(990,630)
        self.stack = W.QStackedLayout(self)
        self.stack.setContentsMargins(0,0,0,0)
        self.normal = W.QWidget()
        self.compact = W.QWidget()
        self.stack.addWidget(self.normal)
        self.stack.addWidget(self.compact)
        self.build_main()
        self.build_mini()
        self.apply_theme()
        self.enable(False)
        self.update_time(0)
        self.set_rate(self.rate)
        self.refresh_marks()
        self.update_state('empty')
        self.save_timer = Q.QTimer(self)
        self.save_timer.timeout.connect(self.save)
        self.save_timer.start(5000)
        W.QApplication.instance().installEventFilter(self)

    def button(self, text, callback, glyph='', tip='', role='', size=18, controlled=False):
        b = W.QPushButton(text)
        b.setCursor(Q.Qt.PointingHandCursor)
        b.setObjectName(role)
        b.setToolTip(tip)
        b.setAccessibleName(tip or text)
        b.setProperty('glyph', glyph)
        b.setIconSize(Q.QSize(size,size))
        b.clicked.connect(lambda _:callback())
        if not text:
            b.setFixedSize(36,36)
            b.setStyleSheet('padding:0px;')
        if controlled: self.controls.append(b)
        return b

    def build_main(self):
        layout = W.QVBoxLayout(self.normal)
        layout.setContentsMargins(24,18,24,16)
        layout.setSpacing(15)
        top = row(layout,10)
        logo = label()
        logo.setPixmap(self.windowIcon().pixmap(37,37))
        top.addWidget(logo)
        top.addWidget(label('BagFlow','brand'))
        top.addSpacing(5)
        top.addWidget(label('ROS 2  /  录包播放器','sub'))
        top.addStretch()
        top.addWidget(self.button('最近打开',self.history,'history',role='quiet'))
        top.addWidget(self.button('',self.keys,'keys','快捷键','quiet'))
        self.theme_button = self.button('',self.switch_theme,'sun','切换深浅主题','quiet')
        top.addWidget(self.theme_button)
        top.addWidget(self.button('迷你模式',self.switch_mini,'mini','迷你悬浮条 · Tab'))
        path = row(layout)
        self.path_input = W.QLineEdit()
        self.path_input.setPlaceholderText('粘贴路径后回车，或将录包文件、目录拖到这里')
        self.path_input.setClearButtonEnabled(True)
        self.path_input.setAcceptDrops(False)
        self.path_input.returnPressed.connect(lambda:self.open_path(self.path_input.text()))
        path.addWidget(self.path_input,1)
        path.addWidget(self.button('打开文件',self.choose_file,'file','DB3 / MCAP · Ctrl+O'))
        path.addWidget(self.button('打开目录',self.choose_dir,'folder','包含 metadata.yaml 的目录','main'))
        center = row(layout,16)
        layout.setStretchFactor(center,1)
        body = card(center, 19, 23)
        side = card(center, 10, 17)
        head = row(body)
        self.title = label('选择一份录包','title')
        self.title.setMinimumWidth(100)
        self.title.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        self.status = label('', 'status')
        head.addWidget(self.title,1)
        head.addWidget(self.status)
        self.meta = label('支持 ROS 2 录包目录、SQLite3 (.db3) 和 MCAP (.mcap)','sub')
        self.meta.setWordWrap(True)
        body.addWidget(self.meta)
        body.addWidget(line())
        body.addStretch()
        mid = row(body)
        mid.addStretch()
        self.time = label('','time')
        self.time.setToolTip('点击输入要跳转的时间 · Ctrl+T')
        self.time.mousePressEvent = lambda _: self.jump()
        self.time.setCursor(Q.Qt.PointingHandCursor)
        mid.addWidget(self.time)
        self.end = label('/ 00:00:00.000','end')
        mid.addWidget(self.end)
        mid.addStretch()
        self.track = self.timeline(False)
        body.addWidget(self.track)
        transport = row(body,15)
        transport.addStretch()
        transport.addWidget(self.button('',self.stop,'stop','停止并回到起点',size=23,controlled=True))
        transport.addWidget(self.button('5 s',lambda:self.skip(-5),'back','后退 5 秒 · ←','quiet',22,True))
        self.play = self.button('',self.toggle,'play','播放或暂停 · 空格','play',30,True)
        self.play.setFixedSize(64,64)
        transport.addWidget(self.play)
        transport.addWidget(self.button('5 s',lambda:self.skip(5),'next','前进 5 秒 · →','quiet',22,True))
        transport.addWidget(self.button('',self.step,'step','暂停并播放下一条选中消息 · N',size=23,controlled=True))
        transport.addStretch()
        rate = row(body,6)
        rate.addStretch()
        for value in SPEEDS:
            btn = self.button(f'{value:g}×',lambda v=value:self.set_rate(v),role='quiet')
            btn.setCheckable(True)
            self.speeds.append(btn)
            rate.addWidget(btn)
        rate.addStretch()
        body.addStretch()
        body.addWidget(line())
        ab = row(body,7)
        self.left = self.button('设 A 点',lambda:self.bound('a'),tip='设置区间起点 · A',controlled=True)
        self.right = self.button('设 B 点',lambda:self.bound('b'),tip='设置区间终点 · B',controlled=True)
        self.loop = self.button('循环', self.change_loop,'repeat','整包或 A–B 区间循环 · L',controlled=True)
        self.loop.setCheckable(True)
        ab.addWidget(self.left)
        ab.addWidget(self.right)
        ab.addWidget(self.button('',self.clear_bounds,'close','清除 A/B','quiet',16,True))
        ab.addStretch()
        ab.addWidget(self.loop)
        ab.addWidget(self.button('书签',self.add_mark,'mark','标记当前位置 · M',controlled=True))
        self.hint = label('先打开录包，再选话题。只有播放或单步才会发布。','note')
        self.hint.setWordWrap(True)
        body.addWidget(self.hint)
        tabs = row(side,6)
        self.tabs = []
        for i,name in enumerate(['播放话题','时间书签']):
            b = self.button(name,lambda k=i:self.switch_tab(k))
            b.setCheckable(True)
            self.tabs.append(b)
            tabs.addWidget(b,1)
        self.pages = W.QStackedWidget()
        side.addWidget(self.pages,1)
        for idx in range(2):
            area = W.QWidget()
            self.pages.addWidget(area)
            stack = W.QVBoxLayout(area)
            stack.setContentsMargins(0,0,0,0)
            if idx==0:
                self.search = W.QLineEdit()
                self.search.setPlaceholderText('搜索话题或消息类型')
                self.search.setClearButtonEnabled(True)
                self.search.textChanged.connect(self.filter_topics)
                stack.addWidget(self.search)
                select = row(stack,4)
                self.selection = label('已选 0 / 0','note')
                select.addWidget(self.selection)
                select.addStretch()
                select.addWidget(self.button('全选',lambda:self.select_all(True),role='quiet',tip='全选搜索结果'))
                select.addWidget(self.button('清空',lambda:self.select_all(False),role='quiet',tip='清空搜索结果'))
            scroll = W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Q.Qt.ScrollBarAlwaysOff)
            holder = W.QWidget()
            scroll.setWidget(holder)
            stack.addWidget(scroll,1)
            contents = W.QVBoxLayout(holder)
            contents.setContentsMargins(0,0,5,0)
            contents.setAlignment(Q.Qt.AlignTop)
            contents.setSpacing(8)
            if idx==0:
                self.topic_list = contents
                self.topic_list.addWidget(label('打开录包后显示可用话题','sub'))
            else:
                self.mark_list = contents
        self.switch_tab(0)
        foot = row(layout,12)
        self.domain = W.QSpinBox()
        self.domain.setRange(0,232)
        self.domain.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
        self.domain.setFixedWidth(66)
        default = os.getenv('ROS_DOMAIN_ID','0')
        self.domain.setValue(self.settings.value('domain', int(default) if default.isdigit() else 0,type=int))
        self.domain.setToolTip('与订阅程序使用相同的 ROS_DOMAIN_ID')
        foot.addWidget(label('ROS Domain','sub'))
        foot.addWidget(self.domain)
        self.local = W.QCheckBox('仅本机')
        self.local.setChecked(self.settings.value('local',True,type=bool))
        self.local.setToolTip('关闭后允许 ROS 子网发现。容器还需要兼容的网络和 DDS 配置。')
        self.use_clock = W.QCheckBox('发布 /clock')
        self.use_clock.setChecked(self.settings.value('clock',False,type=bool))
        self.use_clock.setToolTip('按录包时间生成约 30 Hz 的 /clock，不重复发布原始时钟')
        foot.addWidget(self.local)
        foot.addWidget(self.use_clock)
        self.use_clock.toggled.connect(self.config_changed)
        self.local.toggled.connect(self.config_changed)
        self.domain.valueChanged.connect(self.config_changed)
        foot.addStretch()
        self.counter = label('','sub')
        foot.addWidget(self.counter)
        foot.addWidget(self.button('精确跳转',self.jump,'go','输入秒数或时分秒 · Ctrl+T','quiet',18,True))

    def timeline(self, mini):
        w = Timeline(mini)
        w.preview.connect(self.update_time)
        w.seek.connect(self.seek)
        return w

    def build_mini(self):
        bar = W.QHBoxLayout(self.compact)
        bar.setContentsMargins(10,4,10,4)
        bar.setSpacing(6)
        self.mini_play = self.button('',self.toggle,'play','播放或暂停','main',19,True)
        bar.addWidget(self.mini_play)
        for glyph,d in [('back',-5),('next',5)]:
            bar.addWidget(self.button('',lambda d=d:self.skip(d),glyph,f'{d:+d} 秒','quiet',18,True))
        self.mini_time = label('','end')
        bar.addWidget(self.mini_time)
        self.mini_track = self.timeline(True)
        bar.addWidget(self.mini_track,1)
        self.mini_rate = W.QComboBox()
        self.mini_rate.addItems([f'{x:g}×' for x in SPEEDS])
        self.mini_rate.activated.connect(lambda i:self.set_rate(SPEEDS[i]))
        bar.addWidget(self.mini_rate)
        self.mini_loop = self.button('',self.loop_click,'repeat','循环播放','quiet',18,True)
        self.mini_loop.setCheckable(True)
        bar.addWidget(self.mini_loop)
        bar.addWidget(self.button('',self.switch_mini,'expand','恢复完整窗口 · Tab','quiet'))

    def switch_mini(self):
        if not self.mini:
            self.saved_geometry = self.saveGeometry()
        self.mini = not self.mini
        self.stack.setCurrentIndex(int(self.mini))
        self.normal.setMinimumSize(0,0)
        self.normal.setSizePolicy(*([W.QSizePolicy.Ignored if self.mini else W.QSizePolicy.Preferred]*2))
        self.setWindowFlag(Q.Qt.WindowStaysOnTopHint,self.mini)
        if self.mini:
            self.setMinimumSize(550,48)
            self.resize(735,52)
        else:
            self.setMinimumSize(990,630)
            self.restoreGeometry(self.saved_geometry)
        self.show()

    def switch_theme(self):
        self.light = not self.light
        self.colors = LIGHT if self.light else DARK
        self.apply_theme()

    def apply_theme(self):
        self.setStyleSheet(stylesheet(dict(self.colors,check=str(ROOT/'assets/check.svg'))))
        self.theme_button.setProperty('glyph','moon' if self.light else 'sun')
        for w in (self.track,self.mini_track):
            w.colors = self.colors
            w.update()
        for b in self.findChildren(W.QPushButton):
            self.decorate(b)

    def decorate(self,b):
        glyph = b.property('glyph')
        if glyph:
            color = '#082e31' if b.objectName() in ('play','main') else self.colors['ink']
            b.setIcon(icon(glyph,color))

    def switch_tab(self,k):
        self.pages.setCurrentIndex(k)
        for idx,b in enumerate(self.tabs):
            b.setChecked(idx==k)

    def enable(self,enabled):
        self.loaded = enabled
        for b in self.controls:
            b.setEnabled(enabled)

    def notice(self,text,error=False):
        self.hint.setText(text)
        self.hint.setToolTip(text)
        self.hint.setStyleSheet('color:'+self.colors['danger']+';' if error else '')

    def update_state(self,state):
        self.state = state
        self.playing = state in ('playing','stepping')
        self.status.setText({'playing':'●  播放中','stepping':'单步','paused':'已暂停',
                             'ended':'播放结束','loading':'读取中','empty':'待打开','error':'打开失败'}[state])
        for btn in (self.play,self.mini_play):
            btn.setProperty('glyph','pause' if self.playing else 'play')
            self.decorate(btn)

    def choose_file(self):
        path,_ = W.QFileDialog.getOpenFileName(self,'打开录包',self.browse_dir(),
                  'ROS 2 录包 (*.db3 *.mcap *.DB3 *.MCAP metadata.yaml);;所有文件 (*)')
        if path:self.open_path(path)

    def browse_dir(self):
        return str(Path(self.recent[0]['path']).parent if self.recent else Path.home())

    def choose_dir(self):
        path = W.QFileDialog.getExistingDirectory(self,'选择录包目录',self.browse_dir())
        if path:self.open_path(path)

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self,event):
        self.open_path(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()

    def history(self):
        menu = W.QMenu(self)
        if not self.recent:menu.addAction('暂无历史记录').setEnabled(False)
        for item in self.recent:
            a = menu.addAction(clock(item['pos'],False)+'    '+item['path'])
            a.triggered.connect(lambda _,p=item['path']:self.open_path(p))
        menu.exec_(G.QCursor.pos())

    def save(self):
        if self.loaded:
            item = dict(path=self.path, pos=self.pos, marks=self.marks, topics=self.selected())
            self.recent = [item] + [r for r in self.recent if r['path']!=self.path][:11]
            self.settings.setValue('recent', json.dumps(self.recent,ensure_ascii=False))
        for key,val in [('theme','light' if self.light else 'dark'),('domain',self.domain.value()),
                        ('clock',self.use_clock.isChecked()),('local',self.local.isChecked()),('rate',self.rate)]:
            self.settings.setValue(key,val)
        self.settings.sync()

    def shutdown(self):
        if self.process:
            p,self.process = self.process,None
            if p.state()!=Q.QProcess.NotRunning:
                p.write(b'{"action":"quit"}\n')
                p.closeWriteChannel()
                if not p.waitForFinished(1200):
                    p.terminate()
                    if not p.waitForFinished(500):
                        p.kill()
                        p.waitForFinished(500)
            p.deleteLater()

    def closeEvent(self,event):
        self.save()
        self.shutdown()
        event.accept()

    def open_path(self,path):
        path = path.strip().strip('"').strip("'")
        if not path:return
        self.save()
        self.shutdown()
        self.enable(False)
        self.update_state('loading')
        if self.mini:self.switch_mini()
        self.title.setText('正在读取录包…')
        self.meta.setText('检查文件与消息类型')
        self.path_input.setText(path)
        self.setFocus()
        self.notice('正在读取录包索引…')
        self.path = ''
        self.buffer,self.stderr = b'',''
        self.duration = self.pos = self.count = self.cycles = 0
        self.a = self.b = None
        self.marks = []
        self.loop.setChecked(False)
        self.show_bounds()
        self.mini_loop.setChecked(False)
        self.update_time(0)
        self.end.setText('/ 00:00:00.000')
        self.counter.clear()
        self.search.clear()
        self.populate([])
        self.refresh_marks()
        self.switch_tab(0)
        p = self.process = Q.QProcess(self)
        p.setWorkingDirectory(str(ROOT))
        p.readyReadStandardOutput.connect(lambda:self.receive(p))
        p.readyReadStandardError.connect(lambda:self.log(p))
        p.finished.connect(lambda *_:self.exited(p))
        p.errorOccurred.connect(lambda err:self.start_failed(p,err))
        p.start(sys.executable,['-u','-m','bagflow.worker',str(Path(path).expanduser().absolute())])

    def start_failed(self,p,err):
        if p is self.process and err==Q.QProcess.FailedToStart:self.fail(p.errorString())

    def fail(self,text):
        self.enable(False)
        self.update_state('error')
        self.title.setText('无法播放这份录包')
        self.meta.setText('请检查录包路径、存储插件和消息类型。')
        self.notice(text[:200],True)
        self.hint.setToolTip(text)

    def exited(self,p):
        if p is not self.process:return
        self.receive(p)
        self.log(p)
        if self.state!='error':
            self.fail(self.stderr[-300:] or '播放进程意外退出，请重新打开录包')

    def log(self,p):
        if p is self.process:
            self.stderr=(self.stderr+bytes(p.readAllStandardError()).decode(errors='replace'))[-2000:]

    def receive(self,p):
        if p is not self.process:return
        self.buffer += bytes(p.readAllStandardOutput())
        while b'\n' in self.buffer:
            line,self.buffer = self.buffer.split(b'\n',1)
            try:
                obj=json.loads(line)
            except (ValueError,UnicodeError):
                continue
            if not isinstance(obj,dict):continue
            event=obj.get('event')
            if event=='loaded':
                self.on_loaded(obj)
            elif event=='state':
                if self.state!=obj['state']:self.update_state(obj['state'])
                self.count,self.cycles=obj['count'],obj['cycles']
                self.counter.setText(f'已发 {self.count:,} 条   ·   循环 {self.cycles} 次')
                if not self.track.drag and not self.mini_track.drag:
                    self.update_time(obj['position'])
            elif event=='error':
                if self.loaded:self.notice(obj['message'][:180],True)
                else:self.fail(obj['message'])

    def on_loaded(self,obj):
        self.path,self.duration = obj['path'],obj['duration']
        self.path_input.setText(self.path)
        self.path_input.setCursorPosition(len(self.path))
        self.title.setText(Path(self.path).name)
        self.title.setToolTip(self.path)
        fmt = 'SQLite3  /  DB3' if obj['storage']=='sqlite3' else 'MCAP'
        self.meta.setText(f"{fmt}    ·    {size_text(obj['size'])}    ·    {obj['count']:,} 条消息    ·    {obj['parts']} 个文件")
        self.end.setText('/ '+clock(self.duration))
        history = next((r for r in self.recent if r['path']==self.path),{})
        self.marks = [m for m in history.get('marks',[]) if 0<=m['pos']<=self.duration]
        self.populate(obj['topics'],history.get('topics'))
        self.refresh_marks()
        self.enable(True)
        self.update_state('paused')
        self.set_rate(self.rate)
        pos = history.get('pos',0)
        self.seek(pos if 0<=pos<self.duration else 0)
        missing = sum(bool(t['error']) for t in obj['topics'] if t['name']!='/clock')
        self.notice(f'{missing} 个话题不可用，悬停查看原因。其余话题可以单独回放。' if missing else
                    '空格 播放 / 暂停     ← → 跳转 5 秒     A、B 设置区间     M 添加书签',bool(missing))
        self.save()
        self.setFocus()

    def send(self,action,**extra):
        if self.loaded and self.process and self.process.state()==Q.QProcess.Running:
            self.process.write((json.dumps(dict(action=action,**extra))+'\n').encode())

    def populate(self,topics,chosen=None):
        clear(self.topic_list)
        self.topics = {}
        for item in topics:
            name,kind = item['name'],item['type']
            box = W.QWidget()
            box.setToolTip(item['error'] or name+'\n'+kind)
            layout = W.QVBoxLayout(box)
            layout.setContentsMargins(0,4,0,4)
            layout.setSpacing(2)
            line1 = row(layout,6)
            check = W.QCheckBox(name)
            check.setToolTip(box.toolTip())
            check.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
            check.setEnabled(not item['error'])
            check.setChecked(check.isEnabled() and (chosen is None or name in chosen))
            check.toggled.connect(self.topics_changed)
            line1.addWidget(check,1)
            line1.addWidget(label(f"{item['count']:,}",'note'))
            caption = label('      '+(kind.split('/')[-1] if not item['error'] else '不可选  ·  '+kind.split('/')[-1]),'note')
            caption.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
            layout.addWidget(caption)
            self.topic_list.addWidget(box)
            self.topics[name]=(check,box,kind)
        self.update_selection()

    def selected(self):
        return [k for k,(b,_,_) in self.topics.items() if b.isChecked()]

    def filter_topics(self,query):
        for name,(_,box,kind) in self.topics.items():
            box.setVisible(query.lower() in (name+' '+kind).lower())

    def select_all(self,selected):
        for check,box,_ in self.topics.values():
            if check.isEnabled() and not box.isHidden():
                check.blockSignals(True)
                check.setChecked(selected)
                check.blockSignals(False)
        self.topics_changed()

    def update_selection(self):
        self.selection.setText(f'已选 {len(self.selected())} / {len(self.topics)}')

    def topics_changed(self):
        self.update_selection()
        self.config_changed()

    def config_changed(self):
        if not self.loaded:return
        self.send('release')
        self.update_state('paused')
        self.notice('发布配置已更新，按播放从当前位置继续。')

    def start(self,action):
        names=self.selected()
        if not self.loaded:return
        if not names:
            if self.mini:self.switch_mini()
            self.switch_tab(0)
            self.notice('请至少勾选一个可用的播放话题。',True)
            return
        self.send(action,topics=names,domain=self.domain.value(),local=self.local.isChecked(),
                  clock=self.use_clock.isChecked())
        self.update_state('playing' if action=='play' else 'stepping')
        self.notice('正在向本机发布。接收程序需要使用相同的 ROS Domain。' if self.local.isChecked()
                    else '已允许子网发现，请确保当前 ROS Domain 仅用于回放。')

    def toggle(self):
        if self.playing:
            self.send('pause')
            self.update_state('paused')
            self.notice('已暂停，可以拖动进度条或按 N 单步发布下一条消息。')
        else:
            self.start('play')

    def step(self):
        self.start('step')

    def stop(self):
        self.send('stop')
        self.update_state('paused')
        self.notice('已停止发布。')

    def update_time(self,pos):
        self.pos = pos
        self.time.setText(clock(pos))
        self.mini_time.setText(clock(pos,False))
        for w in (self.track,self.mini_track):
            w.pos,w.duration,w.marks,w.a,w.b = pos,self.duration,self.marks,self.a,self.b
            w.update()

    def seek(self,pos):
        if not self.loaded:return
        pos = max(0,min(self.duration,pos))
        if self.loop.isChecked() and self.a is not None and self.b is not None:
            if not self.a<=pos<=self.b:
                self.loop.setChecked(False)
                self.change_loop()
                self.notice('已跳出 A–B 区间，区间标记保留。')
        self.update_time(pos)
        self.send('seek',pos=pos)

    def skip(self,d):
        self.seek(self.pos + d*NSEC)

    def jump(self):
        if not self.loaded:return
        s,ok = W.QInputDialog.getText(self,'精确跳转','输入秒数或 HH:MM:SS.mmm',text=clock(self.pos))
        if ok:
            try:
                pos=parse_time(s)
                if pos>self.duration:raise ValueError
                self.seek(pos)
            except (ValueError,OverflowError):
                self.notice('时间无效，请输入录包内的时间，例如 12.5 或 00:00:12.500。',True)

    def set_rate(self,value):
        self.rate=value
        for speed,btn in zip(SPEEDS,self.speeds):btn.setChecked(value==speed)
        self.mini_rate.setCurrentIndex(SPEEDS.index(value))
        self.send('rate',rate=value)

    def loop_click(self):
        self.loop.click()

    def change_loop(self):
        active = self.loop.isChecked()
        ab = self.a is not None and self.b is not None
        self.loop.setText('区间循环' if ab else '整包循环')
        self.mini_loop.setChecked(active)
        self.send('loop',enabled=active,a=self.a if active and ab else 0,
                  b=self.b if active and ab else self.duration)
        self.update_time(self.pos)

    def bound(self,which):
        if not self.loaded:return
        if which=='a':
            if self.pos>=self.duration:
                self.notice('A 点需要早于录包结尾。',True)
                return
            if self.b is not None and self.pos>=self.b:self.b=None
            self.a=self.pos
        else:
            if self.pos<=(self.a or 0):
                self.notice('B 点需要晚于 A 点。',True)
                return
            if self.a is None:self.a=0
            self.b=self.pos
        both=self.a is not None and self.b is not None
        self.loop.setChecked(both)
        self.show_bounds()
        self.notice('已开启区间循环，跳转到区间外可退出循环。' if both else '起点已设置，请移到结束位置再按 B。')

    def show_bounds(self):
        for btn,key,pos in [(self.left,'A',self.a),(self.right,'B',self.b)]:
            btn.setText('设 '+key+' 点' if pos is None else key+' '+clock(pos)[3:] if pos<3600*NSEC else key+' '+clock(pos))
        self.change_loop()

    def clear_bounds(self):
        self.a=self.b=None
        self.loop.setChecked(False)
        self.show_bounds()

    def add_mark(self):
        if not self.loaded:return
        pos = self.pos
        name,ok=W.QInputDialog.getText(self,'添加书签',clock(pos)+'  ·  书签名称',text=f'标记 {len(self.marks)+1}')
        if ok:
            self.marks.append(dict(pos=pos,name=name.strip() or clock(pos)))
            self.marks.sort(key=lambda x:x['pos'])
            self.refresh_marks()
            self.switch_tab(1)
            self.save()

    def remove_mark(self,mark):
        self.marks.remove(mark)
        self.refresh_marks()
        self.save()

    def refresh_marks(self):
        clear(self.mark_list)
        if not self.marks:self.mark_list.addWidget(label('按 M 标记当前时间，点击书签跳转。','sub'))
        for m in self.marks:
            box=row(self.mark_list,4)
            btn=self.button(clock(m['pos'])+'   '+m['name'],lambda p=m['pos']:self.seek(p),tip=m['name'])
            btn.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
            btn.setStyleSheet('text-align:left;')
            box.addWidget(btn,1)
            x=self.button('',lambda m=m:self.remove_mark(m),'close','移除此书签','quiet',16)
            self.decorate(x)
            box.addWidget(x)
        self.update_time(self.pos)

    def keys(self):
        W.QMessageBox.information(self,'快捷键',
            'Ctrl+O    打开文件        Ctrl+T    时间跳转\n'
            'Space     播放 / 暂停       N          下一条消息\n'
            '←  →        前后 5 秒          ↑  ↓       调整倍速\n'
            'A / B       区间起止          L           循环开关\n'
            'M            添加书签          Tab       迷你模式\n\n'
            '在播放器窗口中生效。输入文字时按 Esc 返回播放器。')

    def eventFilter(self,obj,event):
        if event.type()!=Q.QEvent.KeyPress or W.QApplication.activeWindow() is not self:
            return False
        if W.QApplication.activePopupWidget() or W.QApplication.activeModalWidget():return False
        key = event.key()
        if event.modifiers()==Q.Qt.ControlModifier:
            if key==Q.Qt.Key_O:self.choose_file();return True
            if key==Q.Qt.Key_T:self.jump();return True
        if key==Q.Qt.Key_Escape:
            self.setFocus()
            return True
        if isinstance(self.focusWidget(),(W.QLineEdit,W.QSpinBox)) or event.modifiers()!=Q.Qt.NoModifier:
            return False
        actions={Q.Qt.Key_Space:self.toggle,Q.Qt.Key_Left:lambda:self.skip(-5),Q.Qt.Key_Right:lambda:self.skip(5),
                 Q.Qt.Key_Up:lambda:self.set_rate(SPEEDS[min(len(SPEEDS)-1,SPEEDS.index(self.rate)+1)]),
                 Q.Qt.Key_Down:lambda:self.set_rate(SPEEDS[max(0,SPEEDS.index(self.rate)-1)]),
                 Q.Qt.Key_A:lambda:self.bound('a'),Q.Qt.Key_B:lambda:self.bound('b'),Q.Qt.Key_L:self.loop_click,
                 Q.Qt.Key_M:self.add_mark,Q.Qt.Key_N:self.step,Q.Qt.Key_Tab:self.switch_mini}
        if key not in actions:return False
        if not event.isAutoRepeat() or key in (Q.Qt.Key_Left,Q.Qt.Key_Right):actions[key]()
        return True
