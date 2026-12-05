using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

internal static class ConsoleLauncher
{
    private static readonly string EventsFile = Path.Combine(Environment.GetEnvironmentVariable("EASTSTAR_TUI_STATE"), "wheel");
    private static readonly string StopFile = Path.Combine(Environment.GetEnvironmentVariable("EASTSTAR_TUI_STATE"), "stop");
    private static readonly StringBuilder EventLine = new StringBuilder();
    private static readonly Regex LogStyle =
        new Regex(@"\x1b\[(?:39;49|38;2;([0-9]{1,3});([0-9]{1,3});([0-9]{1,3});49)m");
    private static readonly ConsoleColor[] LogHues =
    {
        ConsoleColor.Red, ConsoleColor.Yellow, ConsoleColor.Green,
        ConsoleColor.Cyan, ConsoleColor.Blue, ConsoleColor.Magenta
    };
    private static long eventOffset;
    private static bool stopSent;

    public static int Main(string[] args)
    {
        try
        {
            SetConsoleCP(65001);
            SetConsoleOutputCP(65001);
            // Mono takes the redirected child input writer's encoding from Console.InputEncoding.
            var utf8 = new UTF8Encoding(false);
            Console.InputEncoding = utf8;
            Console.OutputEncoding = utf8;
            string directory = Directory.GetCurrentDirectory();
            int port = int.Parse(args[0], CultureInfo.InvariantCulture);
            ImportWindowsSettings(directory, port);
            return EastStarDedicatedTui.Run(Path.Combine(directory, "NorthstarLauncher.exe"),
                directory, Environment.GetEnvironmentVariable("EASTSTAR_SERVER_ID"),
                Environment.GetEnvironmentVariable("EASTSTAR_SERVER_KEY"), port);
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
    }

    private static void ImportWindowsSettings(string directory, int port)
    {
        string name = "eaststar-dedicated-" + port.ToString(CultureInfo.InvariantCulture) + ".cfg";
        string source = Path.Combine(directory, name);
        string destination = Path.Combine(Environment.GetEnvironmentVariable("EASTSTAR_TUI_STATE"), name);
        if (!File.Exists(source) || File.Exists(destination))
            return;

        var values = new List<string>();
        bool hasWindowsPassword = false;
        foreach (string raw in File.ReadLines(source))
        {
            string line = raw.Trim();
            if (line.StartsWith("password_dpapi=", StringComparison.Ordinal))
                hasWindowsPassword = line.Length > "password_dpapi=".Length;
            else if (line.Length > 0)
                values.Add(line);
        }
        if (hasWindowsPassword && values.Contains("password_enabled=1"))
        {
            Console.WriteLine("此服的 Windows 密码已启用。请输入在 Mac 上使用的密码后开服，按 Esc 取消。");
            byte[] password = ReadPassword();
            try
            {
                byte[] encrypted = ProtectedData.Protect(password, null, DataProtectionScope.CurrentUser);
                values.Add("password_dpapi=" + Convert.ToBase64String(encrypted));
            }
            finally
            {
                Array.Clear(password, 0, password.Length);
            }
        }

        string temporary = destination + ".tmp";
        try
        {
            File.WriteAllLines(temporary, values);
            File.Move(temporary, destination);
        }
        finally
        {
            File.Delete(temporary);
        }
    }

    private static byte[] ReadPassword()
    {
        var value = new StringBuilder();
        Console.Write("密码> ");
        for (;;)
        {
            bool cancelled = false;
            ReadHostEvents(keyEvent => cancelled = true, (row, direction) => { });
            if (cancelled)
                throw new OperationCanceledException("已取消开服。");
            if (!Console.KeyAvailable)
            {
                Thread.Sleep(35);
                continue;
            }
            ConsoleKeyInfo key = Console.ReadKey(true);
            if (key.Key == ConsoleKey.Escape ||
                (key.Key == ConsoleKey.C && (key.Modifiers & ConsoleModifiers.Control) != 0))
                throw new OperationCanceledException("已取消开服。");
            if (key.Key == ConsoleKey.Enter && value.Length > 0)
            {
                Console.WriteLine();
                return Encoding.UTF8.GetBytes(value.ToString());
            }
            if (key.Key == ConsoleKey.Backspace && value.Length > 0)
            {
                value.Length--;
                Console.Write("\b \b");
            }
            else if (!char.IsControl(key.KeyChar) && value.Length < 32)
            {
                value.Append(key.KeyChar);
                Console.Write('*');
            }
        }
    }

    internal static void ReadHostEvents(Action<ConsoleKeyInfo> onKey, Action<int, int> onScroll)
    {
        if (!stopSent && File.Exists(StopFile))
        {
            stopSent = true;
            onKey(new ConsoleKeyInfo((char)3, ConsoleKey.C, false, false, true));
        }

        try
        {
            var file = new FileInfo(EventsFile);
            if (!file.Exists || file.Length <= eventOffset)
                return;
            using (var stream = new FileStream(EventsFile, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            {
                stream.Position = eventOffset;
                int value;
                while ((value = stream.ReadByte()) >= 0)
                {
                    if (value == '\n')
                    {
                        DispatchHostEvent(EventLine.ToString(), onKey, onScroll);
                        EventLine.Clear();
                    }
                    else if (EventLine.Length < 20)
                        EventLine.Append((char)value);
                }
                eventOffset = stream.Position;
            }
        }
        catch (IOException)
        {
            // Retry the local event file on the next Windows console poll.
        }
    }

    private static void DispatchHostEvent(string line, Action<ConsoleKeyInfo> onKey, Action<int, int> onScroll)
    {
        if (line == "escape")
        {
            onKey(new ConsoleKeyInfo((char)0x1b, ConsoleKey.Escape, false, false, false));
            return;
        }

        string[] parts = line.Split(' ');
        if (parts.Length == 3 && parts[0] == "resize")
        {
            short columns, rows;
            if (short.TryParse(parts[1], out columns) && short.TryParse(parts[2], out rows) &&
                columns >= 5 && rows >= 2 && columns * rows <= 1000000)
                MatchTerminalSize(columns, rows);
            return;
        }

        int row, direction;
        if (parts.Length == 2 && int.TryParse(parts[0], out row) &&
            int.TryParse(parts[1], out direction) && (direction == -1 || direction == 1) &&
            row >= 1 && row <= Console.WindowHeight)
            onScroll(row - 1 + Console.WindowTop, direction * 3);
    }

    private static void MatchTerminalSize(short columns, short rows)
    {
        int bufferWidth = Console.BufferWidth;
        int bufferHeight = Console.BufferHeight;
        IntPtr output = GetStdHandle(-11);
        var buffer = new ConsoleCoord { X = columns, Y = rows };
        if (columns > bufferWidth || rows > bufferHeight)
        {
            var expanded = new ConsoleCoord
            {
                X = (short)Math.Max(bufferWidth, columns),
                Y = (short)Math.Max(bufferHeight, rows)
            };
            if (!SetConsoleScreenBufferSize(output, expanded))
                return;
        }

        if (Console.WindowWidth != columns || Console.WindowHeight != rows ||
            Console.WindowLeft != 0 || Console.WindowTop != 0)
        {
            var window = new ConsoleRect { Right = (short)(columns - 1), Bottom = (short)(rows - 1) };
            if (!SetConsoleWindowInfo(output, true, ref window))
                return;
        }
        if (Console.BufferWidth != columns || Console.BufferHeight != rows)
            SetConsoleScreenBufferSize(output, buffer);
    }

    internal static void DrawLogColors(string text, int padding)
    {
        ConsoleColor normal = Console.ForegroundColor;
        ConsoleColor current = normal;
        int offset = 0;
        try
        {
            foreach (Match style in LogStyle.Matches(text))
            {
                if (style.Index > offset)
                    Console.Write(text.Substring(offset, style.Index - offset));

                ConsoleColor next = style.Groups[1].Success ? ClosestLogHue(style) : normal;
                if (next != current)
                {
                    Console.ForegroundColor = next;
                    current = next;
                }
                offset = style.Index + style.Length;
            }
            if (offset < text.Length)
                Console.Write(text.Substring(offset));
        }
        finally
        {
            if (current != normal)
                Console.ForegroundColor = normal;
        }
        if (padding > 0)
            Console.Write(new string(' ', padding));
    }

    private static ConsoleColor ClosestLogHue(Match style)
    {
        int red = int.Parse(style.Groups[1].Value, CultureInfo.InvariantCulture);
        int green = int.Parse(style.Groups[2].Value, CultureInfo.InvariantCulture);
        int blue = int.Parse(style.Groups[3].Value, CultureInfo.InvariantCulture);
        int max = Math.Max(red, Math.Max(green, blue));
        int spread = max - Math.Min(red, Math.Min(green, blue));
        if (spread < 24)
            return max >= 160 ? ConsoleColor.Gray : ConsoleColor.DarkGray;

        double hue = max == red ? (green - blue) / (double)spread
            : max == green ? 2 + (blue - red) / (double)spread
            : 4 + (red - green) / (double)spread;
        return LogHues[(int)Math.Floor(hue + 6.5) % LogHues.Length];
    }

    [DllImport("kernel32.dll")]
    private static extern bool SetConsoleCP(uint codePage);

    [DllImport("kernel32.dll")]
    private static extern bool SetConsoleOutputCP(uint codePage);

    [StructLayout(LayoutKind.Sequential)]
    private struct ConsoleCoord
    {
        public short X, Y;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ConsoleRect
    {
        public short Left, Top, Right, Bottom;
    }

    [DllImport("kernel32.dll")]
    private static extern IntPtr GetStdHandle(int handle);

    [DllImport("kernel32.dll")]
    private static extern bool SetConsoleScreenBufferSize(IntPtr output, ConsoleCoord size);

    [DllImport("kernel32.dll")]
    private static extern bool SetConsoleWindowInfo(IntPtr output, bool absolute, ref ConsoleRect window);
}
