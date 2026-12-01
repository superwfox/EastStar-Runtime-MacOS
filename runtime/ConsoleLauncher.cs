using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

internal static class ConsoleLauncher
{
    private const string EventsFile = @"Z:\tmp\eaststar\wheel";
    private const string StopFile = @"Z:\tmp\eaststar\stop";
    private static readonly StringBuilder EventLine = new StringBuilder();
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

        int row, direction;
        string[] parts = line.Split(' ');
        if (parts.Length == 2 && int.TryParse(parts[0], out row) &&
            int.TryParse(parts[1], out direction) && (direction == -1 || direction == 1) &&
            row >= 1 && row <= Console.WindowHeight)
            onScroll(row - 1 + Console.WindowTop, direction * 3);
    }

    [DllImport("kernel32.dll")]
    private static extern bool SetConsoleCP(uint codePage);

    [DllImport("kernel32.dll")]
    private static extern bool SetConsoleOutputCP(uint codePage);

}
