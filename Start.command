#!/bin/bash
set -eu
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
exec /bin/bash "$root/runtime/launch.sh" start
