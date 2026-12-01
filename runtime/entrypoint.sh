#!/bin/sh
set -eu

export HOME=/tmp/eaststar USER=eaststar DISPLAY=:99
export WINEPREFIX="$HOME/wine" WINEARCH=win64 WINEDEBUG=-all
export WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe,winedbg=;d3d11=n;d3d9,d3d10,d3d12,wined3d,winevulkan='
mkdir -p "$HOME"

Xvfb "$DISPLAY" -screen 0 640x480x24 -nolisten tcp >"$HOME/xvfb.log" 2>&1 &
display_pid=$!
trap 'wineserver -k 2>/dev/null || true; kill "$display_pid" 2>/dev/null || true' EXIT
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    [ ! -S /tmp/.X11-unix/X99 ] || break
    sleep 1
done
if [ ! -S /tmp/.X11-unix/X99 ]; then
    cat "$HOME/xvfb.log" >&2
    echo 'Xvfb failed to start.' >&2
    exit 1
fi

wine64 wineboot --init
wine64 reg add 'HKCU\Software\Wine' /v Version /t REG_SZ /d win10 /f >/dev/null
wine64 reg add 'HKCU\Software\Wine\Drivers' /v Audio /t REG_SZ /d '' /f >/dev/null
wine64 reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /t REG_DWORD /d 0 /f >/dev/null
wine64 reg add 'HKLM\System\CurrentControlSet\Services\WineBus' /v DisableHidraw /t REG_DWORD /d 1 /f >/dev/null
wine64 reg add 'HKLM\System\CurrentControlSet\Services\WineBus' /v DisableInput /t REG_DWORD /d 1 /f >/dev/null
wine64 reg add 'HKLM\System\CurrentControlSet\Services\WineBus' /v 'Enable SDL' /t REG_DWORD /d 0 /f >/dev/null

# The Windows console treats EOF as quit. Keep its input open and use it to stop.
mkfifo "$HOME/console"
exec 3<>"$HOME/console"
wine64 ./NorthstarLauncher.exe -dedicated -multiple -eaststar-tui -port "$1" <&3 3>&- &
server_pid=$!
shutdown() {
    printf 'quit\n' >&3
    wait "$server_pid" || true
    exit 0
}
trap shutdown TERM INT
wait "$server_pid"
