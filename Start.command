#!/bin/bash
set -eu
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
exec /usr/bin/python3 -B "$root/runtime/runtime.py" start
