"""Headless integration tests with real CDR, storage plugins and a ROS subscriber."""
import os
import time
import uuid
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE']='LOCALHOST'
os.environ.pop('ROS_LOCALHOST_ONLY',None)
os.environ.pop('ROS_STATIC_PEERS',None)
os.environ.pop('ROS_DISCOVERY_SERVER',None)

import pytest
import rclpy
import rosbag2_py as rb
from PyQt5 import QtWidgets as W,QtCore as Q
from rclpy.serialization import serialize_message
from rclpy.qos import QoSProfile,DurabilityPolicy
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import Imu, NavSatFix, PointCloud2, Image
from tf2_msgs.msg import TFMessage

from bagflow.app import Window
from bagflow.storage import Recording,identify
from bagflow.widgets import parse_time,clock
from bagflow.worker import Player

EPOCH=1700000000000000000
MS=1000000
DOMAIN=192
PREFIX='/bagflow_test_'+uuid.uuid4().hex[:8]
TYPES={PREFIX+'/imu':Imu,PREFIX+'/image':Image,PREFIX+'/fix':NavSatFix,PREFIX+'/cloud':PointCloud2,
       '/tf_static':TFMessage}


def create(path,storage,split=False):
    w=rb.SequentialWriter()
    w.open(rb.StorageOptions(uri=str(path),storage_id=storage),rb.ConverterOptions('',''))
    for i,(name,cls) in enumerate(TYPES.items()):
        module=cls.__module__.split('.')[0]
        w.create_topic(rb.TopicMetadata(id=i+1,name=name,type=f'{module}/msg/{cls.__name__}',serialization_format='cdr'))
    w.write('/tf_static',serialize_message(TFMessage()),EPOCH)
    for i in range(1,121):
        if split and i==61:w.split_bagfile()
        name=list(TYPES)[(i-1)%4]
        msg=TYPES[name]()
        msg.header.frame_id=f'test_{i}'
        w.write(name,serialize_message(msg),EPOCH+i*20*MS)
    w.close()
    return path


@pytest.fixture(scope='session')
def application(tmp_path_factory):
    os.environ['XDG_CONFIG_HOME']=str(tmp_path_factory.mktemp('settings'))
    app=W.QApplication.instance() or W.QApplication([])
    app.setStyle('Fusion')
    return app


def wait(app,condition,timeout=6,node=None):
    limit=time.monotonic()+timeout
    while time.monotonic()<limit:
        app.processEvents()
        if node:rclpy.spin_once(node,timeout_sec=.005)
        if condition():return
        time.sleep(.005)
    raise AssertionError('timed out')


@pytest.mark.parametrize('storage,ext',[('sqlite3','db3'),('mcap','mcap')])
def test_formats(tmp_path,storage,ext):
    path=create(tmp_path/'录包 case',storage)
    raw=next(path.glob('*.'+ext))
    for uri in [path,path/'metadata.yaml',raw]:
        rec=Recording(uri)
        assert rec.duration==2400*MS and rec.info['count']==121
        assert len(rec.types)==5 and rec.info['storage']==storage
        rec.select([PREFIX+'/image'])
        rec.seek(500*MS)
        assert rec.read()[2]==520*MS
        rec.seek(0)
        assert rec.read()[2]==40*MS
        rec.close()


@pytest.mark.parametrize('storage',['sqlite3','mcap'])
def test_split_and_backward(tmp_path,storage):
    rec=Recording(create(tmp_path/'split',storage,True))
    assert rec.info['parts']==2
    rec.select([PREFIX+'/imu'])
    for t in [20, 1540, 180, 2020, 100]:
        rec.seek(t*MS)
        assert rec.read()[2]==t*MS
    rec.close()


def test_errors_and_time(tmp_path):
    p=tmp_path/'bad.mcap'
    p.write_bytes(b'not a bag')
    with pytest.raises(ValueError):identify(p)
    with pytest.raises(ValueError):identify(tmp_path/'missing')
    for x in ['-1','1:61','hello','inf','00:-1:21']:
        with pytest.raises(ValueError):parse_time(x)
    assert clock(parse_time('206.7'))=='00:03:26.700'
    assert parse_time('00:03:26.700')==parse_time('03:26.7')


class MockOut:
    def __init__(self,rec,names,*_):
        self.pubs={name:self for name in names}
        self.messages=[]
        self.clock=False
    def publish(self,raw):self.messages.append(raw)
    def close(self):pass


def test_interval_and_stop(tmp_path):
    rec=Recording(create(tmp_path/'loop','mcap'))
    now=[0]
    p=Player(rec,MockOut,lambda:now[0])
    p.command(dict(action='loop',enabled=True,a=500*MS,b=700*MS))
    p.command(dict(action='rate',rate=2.))
    config=dict(topics=[PREFIX+'/imu'],domain=DOMAIN,local=True,clock=False)
    p.command(dict(action='play',**config))
    now[0]=750*MS
    # Three in-range IMU samples, then the rewind. The next tick belongs to cycle two.
    for _ in range(4):p.tick()
    assert p.cycles==1 and p.count==3 and p.position==500*MS
    p.command(dict(action='pause'))
    now[0]+=1200*MS
    p.tick()
    assert p.count==3
    p.command(dict(action='step',**config))
    p.tick()
    assert p.count==4 and p.position==500*MS
    p.command(dict(action='stop'))
    assert p.position==500*MS and p.count==0
    rec.close()


@pytest.mark.parametrize('storage',['sqlite3','mcap'])
def test_desktop_and_ros(application,tmp_path,storage):
    app=application
    w=Window()
    w.show()
    w.domain.setValue(DOMAIN)
    w.local.setChecked(True)
    w.use_clock.setChecked(True)
    path=create(tmp_path/'测试录包',storage)
    rclpy.init(args=[],domain_id=DOMAIN)
    node=rclpy.create_node('bagflow_test_listener')
    messages={k:[] for k in TYPES}
    clock_samples=[]
    for topic,kind in TYPES.items():
        qos=QoSProfile(depth=30)
        if topic=='/tf_static':qos.durability=DurabilityPolicy.TRANSIENT_LOCAL
        node.create_subscription(kind,topic,messages[topic].append,qos)
    node.create_subscription(Clock,'/clock',clock_samples.append,50)
    try:
        w.open_path(str(path))
        wait(app,lambda:w.loaded)
        assert w.state=='paused' and len(w.selected())==5
        w.topics[PREFIX+'/fix'][0].setChecked(False)
        w.seek(400*MS)
        w.bound('a')
        w.seek(1600*MS)
        w.bound('b')
        w.seek(400*MS)
        w.set_rate(1.5)
        w.toggle()
        wait(app,lambda:w.cycles>=1 and bool(messages[PREFIX+'/image']),node=node)
        w.toggle()
        wait(app,lambda:not w.playing,node=node)
        assert messages['/tf_static'] and messages[PREFIX+'/cloud'] and messages[PREFIX+'/imu']
        assert not messages[PREFIX+'/fix'] and clock_samples
        assert all(20<=int(m.header.frame_id.split('_')[-1])<=80
                   for key,items in messages.items() if key!='/tf_static' for m in items)
        w.stop()
        wait(app,lambda:w.count==0 and w.pos==400*MS)
        w.clear_bounds()
        w.seek(0)
        w.step()
        wait(app,lambda:w.count==1 and not w.playing)
        w.switch_mini()
        app.processEvents()
        assert w.height()<100
        w.switch_mini()
        w.switch_theme()
        w.seek(300*MS)
        wait(app,lambda:w.pos==300*MS)
        w.save()
        w.open_path(str(path))
        wait(app,lambda:w.loaded)
        assert w.pos==300*MS and len(w.selected())==4
    finally:
        w.close()
        node.destroy_node()
        rclpy.shutdown()


def test_shortcuts_and_marks(application,tmp_path,monkeypatch):
    from PyQt5.QtTest import QTest
    w=Window()
    w.show()
    w.activateWindow()
    path=create(tmp_path/'shortcut','sqlite3')
    w.open_path(str(path))
    wait(application,lambda:w.loaded)
    w.seek(600*MS)
    QTest.keyClick(w,Q.Qt.Key_A)
    assert w.a==600*MS
    w.seek(1500*MS)
    QTest.keyClick(w,Q.Qt.Key_B)
    assert w.b==1500*MS and w.loop.isChecked()
    monkeypatch.setattr(W.QInputDialog,'getText',lambda *_a,**_kw:('测试',True))
    QTest.keyClick(w,Q.Qt.Key_M)
    assert w.marks==[dict(name='测试',pos=1500*MS)]
    w.seek(100*MS)
    assert not w.loop.isChecked()
    QTest.keyClick(w,Q.Qt.Key_Tab)
    assert w.mini
    w.switch_mini()
    w.open_path(str(path))
    wait(application,lambda:w.loaded)
    assert w.marks[0]['pos']==1500*MS and not w.a and not w.b
    w.open_path(str(tmp_path/'absent.mcap'))
    wait(application,lambda:w.state=='error')
    assert not w.play.isEnabled()
    w.close()


def test_end_and_reverse(tmp_path):
    rec=Recording(create(tmp_path/'eof','sqlite3'))
    now=[0]
    p=Player(rec,MockOut,lambda:now[0])
    config=dict(topics=[PREFIX+'/cloud'],domain=DOMAIN,local=True,clock=False)
    p.command(dict(action='play',**config))
    now[0]=4*10**9
    for _ in range(35):
        if p.tick() is None:break
    assert p.count==30 and p.state=='ended'
    p.command(dict(action='seek',pos=1600*MS))
    p.command(dict(action='step',**config))
    p.tick()
    assert p.count==31 and p.position==1600*MS
    rec.close()
