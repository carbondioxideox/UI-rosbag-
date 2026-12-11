#!/bin/bash
set -eo pipefail
if [[ $# -gt 0 && "$1" != /* ]]; then set -- "$PWD/$1" "${@:2}"; fi
cd "$(dirname "$(readlink -f "$0")")"
if [[ ! -f /opt/ros/jazzy/setup.bash ]]; then
    echo "BagFlow 需要 ROS 2 Jazzy" >&2
    exit 1
fi
source /opt/ros/jazzy/setup.bash
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -m bagflow "$@"
