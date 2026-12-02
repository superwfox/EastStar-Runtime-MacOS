#!/bin/sh
set -eu

port=$1
session=/tmp/eaststar
mono=/usr/share/wine/mono/wine-mono-10.3.0
source=/game/EastStarDedicatedServerStart.cs
export EASTSTAR_TUI_STATE='Z:\wine-state\profile'
stty -echo

# Compile the Windows launcher's own source from the supplied Slim.
# Keep Wine DPAPI settings local and render the original log colors with console attributes.
# Set the frame cap explicitly for headless Wine, where automatic frame pacing can stall the server.
for anchor in 'configPath = Path.Combine(directory,' \
    'start.Arguments = "-dedicated -multiple -eaststar-tui -port "' \
    'GetNumberOfConsoleInputEvents(handle, out available)' \
    'SupportsLogColor = GetConsoleMode(outputHandle, out originalOutputMode) &&' \
    'Console.Write(text + DefaultLogColor + new string('; do
    if [ ! -f "$source" ] || [ "$(grep -Fc "$anchor" "$source" || true)" != 1 ]; then
        echo 'This Slim needs a compatible EastStarDedicatedServerStart.cs for the interactive console.' >&2
        exit 1
    fi
done
sed -e 's/configPath = Path.Combine(directory,/configPath = Path.Combine(Environment.GetEnvironmentVariable("EASTSTAR_TUI_STATE") ?? directory,/' \
    -e '/start[.]Arguments = "-dedicated -multiple -eaststar-tui -port "/a\
            start.Arguments += " +fps_max 60";
    ' \
    -e '/SupportsLogColor = GetConsoleMode(outputHandle, out originalOutputMode) &&/{
        N
        s/SupportsLogColor =.*/SupportsLogColor = GetConsoleMode(outputHandle, out originalOutputMode);/
    }' \
    -e '/Console.Write(text + DefaultLogColor + new string(/c\
        ConsoleLauncher.DrawLogColors(text, Math.Max(0, cells - width));
    ' \
    -e '/if (!GetNumberOfConsoleInputEvents(handle, out available)/i\
        ConsoleLauncher.ReadHostEvents(onKey, onScroll);
    ' "$source" >"$session/WindowsConsole.cs"

wine64 "$mono/lib/mono/4.5/mcs.exe" -platform:x64 -codepage:utf8 -r:System.Security.dll \
    '-out:Z:\tmp\eaststar\ConsoleLauncher.exe' 'Z:\usr\local\share\eaststar\ConsoleLauncher.cs' \
    'Z:\tmp\eaststar\WindowsConsole.cs' </dev/null
: >"$session/wheel"
exec 3<&0
wine64 "$session/ConsoleLauncher.exe" "$port" <&3 3<&- &
launcher=$!
shutdown() {
    touch "$session/stop"
    wait "$launcher"
    exit
}
trap shutdown TERM INT
wait "$launcher"
