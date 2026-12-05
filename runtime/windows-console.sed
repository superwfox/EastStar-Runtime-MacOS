s/configPath = Path.Combine(directory,/configPath = Path.Combine(Environment.GetEnvironmentVariable("EASTSTAR_TUI_STATE") ?? directory,/
/start[.]Arguments = "-dedicated -multiple -eaststar-tui -port "/a\
            start.Arguments += " +fps_max 60";
/SupportsLogColor = GetConsoleMode(outputHandle, out originalOutputMode) &&/{
    N
    s/SupportsLogColor =.*/SupportsLogColor = GetConsoleMode(outputHandle, out originalOutputMode);/
}
/Console.Write(text + DefaultLogColor + new string(/c\
        ConsoleLauncher.DrawLogColors(text, Math.Max(0, cells - width));
/if (!GetNumberOfConsoleInputEvents(handle, out available)/i\
        ConsoleLauncher.ReadHostEvents(onKey, onScroll);
