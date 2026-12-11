#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source /opt/ros/jazzy/setup.bash
export QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -m pytest tests -q "$@"
