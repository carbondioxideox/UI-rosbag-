"""Read-only rosbag2 discovery. A directory represents the entire split bag."""
from pathlib import Path

import rosbag2_py as bag
import yaml
from rosidl_runtime_py.utilities import get_message


def identify(path):
    path = Path(path).expanduser().resolve()
    if not path.exists():
        raise ValueError(f'路径不存在 · {path}')
    if path.name == 'metadata.yaml':
        path = path.parent
    if path.is_dir():
        meta = path / 'metadata.yaml'
        if meta.exists():
            info = yaml.safe_load(meta.read_text(encoding='utf-8'))['rosbag2_bagfile_information']
            storage = info['storage_identifier']
            if info.get('compression_mode'):
                raise ValueError('暂不支持 rosbag2 外层压缩，请先解压副本。MCAP 内部压缩可直接读取。')
            parts = info['relative_file_paths']
            if not parts:
                raise ValueError('录包没有任何分片')
            for part in parts:
                chunk = (path / part).resolve()
                if not chunk.is_relative_to(path) or not chunk.is_file():
                    raise ValueError(f'分片缺失或路径无效 · {part}')
        else:
            parts = [p for p in path.iterdir() if p.suffix.lower() in ('.db3', '.mcap')]
            if len(parts) != 1:
                raise ValueError('没有 metadata.yaml，请直接选择单个 .db3 或 .mcap 文件')
            return identify(parts[0])
    elif path.is_file():
        with path.open('rb') as stream:
            magic = stream.read(16)
        if magic.startswith(b'\x89MCAP0\r\n'):
            storage = 'mcap'
        elif magic == b'SQLite format 3\0':
            storage = 'sqlite3'
        else:
            raise ValueError('文件头不匹配，请选择 ROS 2 的 DB3、MCAP 或录包目录')
    else:
        raise ValueError('请选择普通录包文件或目录')
    if storage not in ('sqlite3', 'mcap') or storage not in bag.get_registered_readers():
        raise ValueError(f'缺少或不支持存储插件 · {storage}')
    return path, storage


class Recording:
    def __init__(self, uri):
        path, backend = identify(uri)
        self.options = bag.StorageOptions(uri=str(path), storage_id=backend)
        meta = bag.Info().read_metadata(str(path), backend)
        if not meta.message_count:
            raise ValueError('这个录包没有消息')
        self.start = meta.starting_time.nanoseconds
        self.duration = meta.duration.nanoseconds
        self.types = {}
        topics = []
        for item in meta.topics_with_message_count:
            t = item.topic_metadata
            issue = ''
            if t.name == '/clock':
                issue = '由底栏的 /clock 开关统一控制'
            elif t.serialization_format != 'cdr':
                issue = f'不支持的编码 {t.serialization_format}'
            elif t.name.endswith('/_service_event'):
                issue = '不回放服务事件'
            else:
                try:
                    msg = get_message(t.type)
                    if msg.__class__._TYPE_SUPPORT is None:
                        msg.__class__.__import_type_support__()
                    if msg.__class__._TYPE_SUPPORT is None:
                        raise ImportError(t.type)
                    self.types[t.name] = msg
                except (AttributeError, ImportError, ValueError, RuntimeError) as exc:
                    issue = f'请加载消息包 {t.type.split("/")[0]} · {exc}'
            topics.append(dict(name=t.name, type=t.type, count=item.message_count, error=issue))
        self.info = dict(path=str(path), storage=backend, size=meta.bag_size,
                         duration=self.duration, start=self.start, count=meta.message_count,
                         parts=len(meta.relative_file_paths), topics=sorted(topics, key=lambda x: x['name']))
        self.reader = None
        self.statics = None

    def new_reader(self, names):
        reader = bag.SequentialReader()
        reader.open(self.options, bag.ConverterOptions('', ''))
        reader.set_filter(bag.StorageFilter(topics=sorted(names)))
        return reader

    def select(self, names):
        if not names or not set(names).issubset(self.types):
            raise ValueError('请至少选择一个可用话题')
        if self.reader is not None:
            self.reader.close()
        self.reader = self.new_reader(names)
        if '/tf_static' in names and self.statics is None:
            # Only replay static frames already seen at the destination of a seek.
            reader = self.new_reader(['/tf_static'])
            self.statics = []
            try:
                while reader.has_next() and len(self.statics) < 100:
                    _, payload, stamp = reader.read_next()
                    self.statics.append((stamp - self.start, payload))
            finally:
                reader.close()

    def seek(self, offset):
        self.reader.seek(self.start + offset)

    def read(self):
        if not self.reader.has_next():
            return None
        name, payload, stamp = self.reader.read_next()
        return name, payload, stamp - self.start

    def close(self):
        if self.reader is not None:
            self.reader.close()
