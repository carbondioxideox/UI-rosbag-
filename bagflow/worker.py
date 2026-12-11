"""One process owns the reader and ROS context. JSON lines carry only controls/status."""
import json
import os
import sys
import threading
import time
from queue import Empty, Queue

from rclpy.context import Context
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from rosgraph_msgs.msg import Clock

from .storage import Recording

NSEC = 1_000_000_000


def emit(event, **data):
    print(json.dumps(dict(event=event, **data), ensure_ascii=False), flush=True)


class Output:
    def __init__(self, recording, topics, domain, local, clock):
        self.ctx = Context()
        self.node = None
        self.pubs = {}
        self.clock = None
        os.environ.pop('ROS_LOCALHOST_ONLY', None)
        os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE'] = 'LOCALHOST' if local else 'SUBNET'
        if local:
            os.environ.pop('ROS_STATIC_PEERS', None)
            os.environ.pop('ROS_DISCOVERY_SERVER', None)
        self.ctx.init(args=[], domain_id=domain)
        try:
            self.node = Node(f'bagflow_{os.getpid()}', context=self.ctx,
                             enable_rosout=False, start_parameter_services=False)
            for name in topics:
                qos = QoSProfile(depth=10)
                if name == '/tf_static':
                    qos = QoSProfile(depth=100, durability=DurabilityPolicy.TRANSIENT_LOCAL)
                self.pubs[name] = self.node.create_publisher(recording.types[name], name, qos)
            if clock:
                self.clock = self.node.create_publisher(Clock, '/clock', 5)
        except Exception:
            self.close()
            raise

    def send_clock(self, stamp):
        if self.clock:
            msg = Clock()
            msg.clock.sec, msg.clock.nanosec = divmod(stamp, NSEC)
            self.clock.publish(msg)

    def close(self):
        if self.node:
            self.node.destroy_node()
        self.ctx.try_shutdown()


class Player:
    def __init__(self, rec, output=Output, now=time.monotonic_ns):
        self.rec, self.output, self.now = rec, output, now
        self.sink = self.key = self.next = None
        self.position = self.anchor = self.origin = self.ready = 0
        self.left, self.right = 0, rec.duration
        self.rate, self.loop = 1.0, False
        self.state, self.count, self.cycles = 'paused', 0, 0
        self.last_status = self.last_clock = 0
        self.restore_tf = False

    def status(self):
        self.last_status = self.now()
        emit('state', position=self.position, state=self.state, count=self.count, cycles=self.cycles)

    def reset_anchor(self):
        self.origin = self.position
        self.anchor = max(self.now(), self.ready)

    def move(self, pos):
        self.position = max(0, min(self.rec.duration, int(pos)))
        if self.sink:
            self.rec.seek(self.position)
        self.next = None
        self.restore_tf = True
        self.last_clock = 0
        self.reset_anchor()

    def disconnect(self):
        if self.sink:
            self.sink.close()
        self.sink = self.key = self.next = None
        self.ready = 0

    def prepare(self, cmd):
        names = tuple(sorted(cmd['topics']))
        key = names, cmd['domain'], cmd['local'], cmd['clock']
        if key != self.key:
            self.disconnect()
            self.rec.select(names)
            self.sink = self.output(self.rec, *key)
            self.key = key
            self.ready = self.now() + 650_000_000
            self.move(self.position)
        if self.position < self.left or self.position >= self.right:
            self.move(self.left)
        self.reset_anchor()

    def command(self, cmd):
        action = cmd['action']
        if action in ('play', 'step'):
            self.prepare(cmd)
            self.state = 'playing' if action == 'play' else 'stepping'
        elif action == 'pause':
            self.state = 'paused'
        elif action == 'stop':
            self.disconnect()
            self.state = 'paused'
            self.count = self.cycles = 0
            self.move(self.left)
        elif action == 'seek':
            self.move(max(self.left, min(cmd['pos'], self.right)))
            if self.state != 'playing':
                self.state = 'paused'
        elif action == 'rate':
            self.rate = max(.1, min(5., float(cmd['rate'])))
            self.reset_anchor()
        elif action == 'loop':
            a, b = cmd['a'], cmd['b']
            if not 0 <= a <= b <= self.rec.duration or (a == b and self.rec.duration):
                raise ValueError('循环范围无效')
            self.left, self.right, self.loop = a, b, cmd['enabled']
            if self.position < a or self.position > b:
                self.move(a)
        elif action == 'release':
            self.disconnect()
            self.state = 'paused'
        self.status()

    def tick(self):
        if self.state not in ('playing', 'stepping'):
            return None
        now = self.now()
        if now < self.ready:
            return min(.03, (self.ready - now) / NSEC)
        if self.restore_tf:
            if '/tf_static' in self.sink.pubs:
                for offset, raw in self.rec.statics or []:
                    if offset < self.position:
                        self.sink.pubs['/tf_static'].publish(raw)
            self.restore_tf = False
        step = self.state == 'stepping'
        target = min(self.right, self.origin + int((now - self.anchor) * self.rate))
        if self.next is None:
            self.next = self.rec.read() or (None, None, self.rec.duration + 1)
        name, raw, stamp = self.next
        if step:
            target = min(stamp, self.right)
        # A short batch keeps pause/seek responsive even at high message rates.
        self.position = max(self.position, min(stamp, target))
        if self.sink.clock and (step or now - self.last_clock >= 33_333_333):
            self.sink.send_clock(self.rec.start + self.position)
            self.last_clock = now
        if name and stamp <= target:
            self.sink.pubs[name].publish(raw)
            self.count += 1
            self.next = None
            if step:
                self.state = 'paused'
                self.status()
                return None
            if now - self.last_status >= 50_000_000:
                self.status()
            return 0
        if target >= self.right:
            if self.loop and not step and self.right > self.left:
                self.cycles += 1
                self.move(self.left)
            else:
                self.state = 'ended'
                self.position = self.right
            self.status()
            return 0
        if now - self.last_status >= 50_000_000:
            self.status()
        return min(.016, max(0, min(stamp, self.right) - target) / self.rate / NSEC)


def main():
    commands = Queue()

    def receive():
        try:
            for line in sys.stdin:
                commands.put(json.loads(line))
        finally:
            commands.put({'action': 'quit'})

    threading.Thread(target=receive, daemon=True).start()
    rec = Recording(sys.argv[1])
    player = Player(rec)
    emit('loaded', **rec.info)
    timeout = None
    try:
        while True:
            try:
                cmd = commands.get(timeout=timeout)
            except Empty:
                cmd = None
            if cmd and cmd['action'] == 'quit':
                break
            try:
                if cmd:
                    player.command(cmd)
                timeout = player.tick()
            except Exception as exc:
                player.disconnect()
                player.state = 'paused'
                timeout = None
                player.status()
                emit('error', message=str(exc))
    finally:
        player.disconnect()
        rec.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        emit('error', message=str(exc))
        sys.exit(1)
