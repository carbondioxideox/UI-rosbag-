#!/bin/bash
# Register this checkout for the current Linux account only.
set -euo pipefail
root=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || true)
mkdir -p "$apps"
target="$apps/bagflow.desktop"
if [[ -f "$target" ]] && ! grep -Fxq 'X-BagFlow-Launcher=true' "$target"; then
    echo "已有其他启动器，未覆盖 $target" >&2
    exit 1
fi
cat > "$target" <<EOF
[Desktop Entry]
Type=Application
Name=BagFlow
GenericName=ROS 2 Bag Player
GenericName[zh_CN]=ROS 2 录包播放器
Comment=Play ROS 2 SQLite3 and MCAP recordings
Comment[zh_CN]=打开、选择话题与回放 ROS 2 录包
Exec="$root/bagflow.sh" %f
Icon=$root/assets/bagflow.svg
Terminal=false
Categories=Development;
StartupNotify=false
StartupWMClass=BagFlow
X-BagFlow-Launcher=true
EOF
if command -v desktop-file-validate >/dev/null;then desktop-file-validate "$target";fi
echo "$target"
if [[ -n $desktop && -d "$desktop" && $desktop != "$HOME" ]]; then
    dest="$desktop/BagFlow.desktop"
    if [[ ! -f $dest ]] || grep -Fxq 'X-BagFlow-Launcher=true' "$dest"; then
        install -m 755 "$target" "$dest"
        gio set "$dest" metadata::trusted true || echo '请右键桌面图标，选择「允许启动」。'
        echo "$dest"
    else
        echo "保留已有启动器 $dest"
    fi
fi
