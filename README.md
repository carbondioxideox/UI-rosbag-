# BagFlow

面向 ROS 2 Jazzy 的中文桌面录包播放器。支持 SQLite3（.db3）和 MCAP。可以直接拖入录包，勾选需要的传感器话题，按区间反复播放。RViz 和算法程序独立运行。

![BagFlow 播放器，示例数据](assets/player.png)

## 运行

适用于已安装 ROS 2 Jazzy 的 Ubuntu 24.04 桌面。若缺少依赖，安装相应的软件包。

```bash
sudo apt install python3-pyqt5 python3-pyqt5.qtsvg python3-yaml \
  ros-jazzy-rosbag2-py ros-jazzy-rosbag2-storage-sqlite3 ros-jazzy-rosbag2-storage-mcap \
  ros-jazzy-rosidl-runtime-py ros-jazzy-rclpy ros-jazzy-rosgraph-msgs \
  ros-jazzy-sensor-msgs ros-jazzy-tf2-msgs
```

在仓库目录里运行以下命令。启动脚本会加载 Jazzy 环境。

```bash
./bagflow.sh
```

也可以直接传入路径，例如 `./bagflow.sh /data/rosbags/campus_walk`。执行 `./install-desktop.sh` 会为当前用户添加应用菜单和桌面启动器。移动仓库后重新执行安装脚本。GNOME 如果询问是否允许启动，请先确认启动器指向本仓库。

## 第一次播放

1. 选择文件、目录、metadata.yaml，或粘贴路径后回车。打开后默认暂停。完整分包请选择目录，单选一个文件只播放那个分片。
2. 核对底栏 ROS Domain。默认只在本机发现其他节点。需要跨机或跨容器通信时，确认接收端的域、网络与 DDS 配置。回放前检查选中的话题，避免历史控制指令进入正在运行的设备。
3. 在右栏按话题名或类型搜索。全选和清空只作用于搜索结果。缺少消息定义时，悬停查看原因。使用自定义类型可先在终端加载对应工作空间，再启动播放器。
4. 按空格播放或暂停。可选 0.1、0.25、0.5、1、1.5、2、5 倍速。拖动时间轴后松开跳转，暂停时不会自动发出传感器数据。按 N 发布下一条已选消息。
5. 按 A 记下起点，移到终点按 B，自动开启区间循环。跳到区间外会关闭循环并保留标记。点旁边的 × 清掉起止点，再按 L 可循环整包。
6. 按 M 保存书签，点击书签跳转。最近 12 个路径、上次进度、选中话题和书签保存在当前用户的 Qt 设置中。录包本身只读。

## 快捷键

| 按键 | 动作 |
|---|---|
| Ctrl+O / Ctrl+T | 打开文件 / 按秒数或时分秒跳转 |
| Space / N | 播放或暂停 / 下一条消息 |
| ← / → | 后退或前进 5 秒 |
| ↑ / ↓ | 加速或减速 |
| A / B / L | 设置循环起点、终点、开关循环 |
| M / Tab | 添加书签 / 切换迷你置顶窗口 |
| Esc | 从输入框返回播放器 |

快捷键在播放器窗口获得焦点时有效。置顶行为由桌面窗口管理器决定。

## 播放行为

- 播放进程使用 rosbag2_py 顺序读取 CDR，通过 rclpy 原样发布序列化消息，按录制时间调度。暂停、拖动、停止和循环都保留原始消息时间戳。高倍速时实际吞吐受磁盘、CPU 和 DDS 限制。
- 选中 /tf_static 时，播放器在跳转或循环开始后补发目标时刻之前的静态消息，最多预读最早 100 条。发布采用 Reliable，静态 TF 另用 Transient Local。
- /clock 开关控制是否根据播放进度生成约 30 Hz 的仿真时钟。包内已有的 /clock 不重复发布。更改话题、域或时钟会暂停并释放旧发布者。停止后回到当前区间或录包起点。
- 单步按消息计数。包含点云、图像与高频 IMU 时，下一条消息可能是 IMU。只想逐帧看图像，可单独勾选图像话题。
- 支持 MCAP 内部压缩。暂不读取 ROS 1 .bag、rosbag2 外层压缩或非 CDR 编码，也不回放服务请求。循环或后退不会重置外部算法状态。

## 验证

安装 python3-pytest 后运行 `./test.sh`。测试使用临时生成的 DB3、MCAP 与本机 ROS 域 192，包含真实 ROS 订阅收包验证。请确保该域未用于其他任务。
