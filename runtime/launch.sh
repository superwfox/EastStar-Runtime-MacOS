#!/bin/bash
set -eu
runtime=$(cd -- "$(dirname -- "$0")" && pwd -P)
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ "$(/usr/bin/uname -s)" != Darwin ] || [ "$(/usr/bin/uname -m)" != arm64 ]; then
    echo '请在 Apple Silicon Mac 上启动 EastStar。' >&2
    exit 1
fi
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    echo '需要 Python 3.9 或更新版本。请完成 macOS 命令行工具安装后，再次双击启动。' >&2
    /usr/bin/xcode-select --install || true
    exit 1
fi

exec python3 "$runtime/runtime.py" "$@"
