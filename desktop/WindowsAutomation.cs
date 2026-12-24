// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Line-delimited bounded requests from the Studio worker. No global input hooks or clipboard.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;

internal static partial class WindowsAutomation
{
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 4 * 1024 * 1024 };
    static readonly Dictionary<string, object> Reply = new Dictionary<string, object>();
    static string stage = "Reading request";
    static IntPtr window;
    static int pid;
    static string app;
    static readonly HashSet<string> BlockedHostProcs = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "antigravity", "codex"
    };

    delegate bool EnumProc(IntPtr w, IntPtr unused);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc proc, IntPtr unused);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr w);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w, out int p);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr w);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr w, int cmd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr w);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr w, out RECT r);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr w);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr ctx);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr w, IntPtr dc, uint flags);
    [DllImport("user32.dll", SetLastError = true)] static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr FindWindowEx(IntPtr w, IntPtr after, string cls, string title);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr w, StringBuilder title, int size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr SendMessageTimeout(IntPtr w, int msg, IntPtr wp, IntPtr lp, uint flags, int timeout, out IntPtr result);
    [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int n);
    [DllImport("kernel32.dll")] static extern bool SetHandleInformation(IntPtr h, uint mask, uint flags);

    [StructLayout(LayoutKind.Sequential)] struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] struct INPUT { public uint type; public INPUTUNION U; }
    [StructLayout(LayoutKind.Explicit)]
    struct INPUTUNION
    {
        [FieldOffset(0)] public MOUSEINPUT mi;
        [FieldOffset(0)] public KEYBDINPUT ki;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct MOUSEINPUT { public int dx, dy; public uint mouseData, dwFlags, time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Sequential)]
    struct KEYBDINPUT { public ushort wVk, wScan; public uint dwFlags, time; public IntPtr dwExtraInfo; }

    static void EnablePerMonitorDpi()
    {
        try
        {
            // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            if (SetProcessDpiAwarenessContext(new IntPtr(-4))) return;
        }
        catch (EntryPointNotFoundException ex) { Trace.WriteLine(ex.Message); }
        catch (DllNotFoundException ex) { Trace.WriteLine(ex.Message); }
        try { SetProcessDPIAware(); }
        catch (EntryPointNotFoundException ex) { Trace.WriteLine(ex.Message); }
    }

    static double DpiScaleForWindow(IntPtr w)
    {
        try
        {
            uint dpi = GetDpiForWindow(w);
            if (dpi >= 72 && dpi <= 480) return Math.Round(dpi / 96.0, 3);
        }
        catch (EntryPointNotFoundException ex) { Trace.WriteLine(ex.Message); }
        catch (DllNotFoundException ex) { Trace.WriteLine(ex.Message); }
        try
        {
            using (var g = Graphics.FromHwnd(w))
            {
                return Math.Round(g.DpiX / 96.0, 3);
            }
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); return 1.0; }
    }

    static void AttachWindowMetrics(IntPtr w)
    {
        if (w == IntPtr.Zero) return;
        RECT r;
        if (GetWindowRect(w, out r))
        {
            Reply["window_rect"] = new Dictionary<string, object> {
                { "x", r.Left }, { "y", r.Top },
                { "width", Math.Max(0, r.Right - r.Left) },
                { "height", Math.Max(0, r.Bottom - r.Top) }
            };
        }
        Reply["dpi_scale"] = DpiScaleForWindow(w);
        Reply["title"] = Title(w);
    }

    static void Require(bool ok, string reason)
    {
        if (!ok) throw new InvalidOperationException(reason);
    }

    static void Until(Func<bool> ready, string reason)
    {
        Until(ready, reason, 6500);
    }

    static void Until(Func<bool> ready, string reason, int timeoutMs)
    {
        var sw = Stopwatch.StartNew();
        while (sw.ElapsedMilliseconds < timeoutMs)
        {
            if (ready()) return;
            Thread.Sleep(15);
        }
        Require(ready(), reason);
    }

    static int Owner(IntPtr w)
    {
        int p;
        GetWindowThreadProcessId(w, out p);
        return p;
    }

    static string Title(IntPtr w)
    {
        var text = new StringBuilder(300);
        GetWindowText(w, text, text.Capacity);
        return text.ToString();
    }

    static string ProcessName(int id)
    {
        try { using (var p = Process.GetProcessById(id)) return p.ProcessName.ToLowerInvariant(); }
        catch (ArgumentException) { return ""; }
        catch (InvalidOperationException) { return ""; }
    }

    static string Identify(IntPtr w)
    {
        if (w == IntPtr.Zero || Owner(w) <= 0) return "";
        string process = ProcessName(Owner(w));
        if (process == "applicationframehost")
        {
            string t = Title(w);
            if (t == "Calculator" || t == "Máy tính")
            {
                var child = FindWindowEx(w, IntPtr.Zero, "Windows.UI.Core.CoreWindow", null);
                if (child != IntPtr.Zero && ProcessName(Owner(child)) == "calculatorapp") return "calculatorapp";
            }
            var inner = FindWindowEx(w, IntPtr.Zero, "Windows.UI.Core.CoreWindow", null);
            if (inner != IntPtr.Zero)
            {
                string childProc = ProcessName(Owner(inner));
                if (childProc.Length > 0) return childProc;
            }
        }
        return process;
    }

    static HashSet<IntPtr> SnapshotWindows()
    {
        var existing = new HashSet<IntPtr>();
        Require(EnumWindows(delegate(IntPtr w, IntPtr ignored) {
            if (IsWindowVisible(w)) existing.Add(w);
            return true;
        }, IntPtr.Zero), "Could not enumerate existing windows.");
        return existing;
    }

    static IntPtr FindApp(string expected, int requiredPid, string titlePart, HashSet<IntPtr> existing)
    {
        IntPtr found = IntPtr.Zero;
        EnumWindows(delegate(IntPtr w, IntPtr ignored) {
            if (existing.Contains(w) || !IsWindowVisible(w) || (requiredPid != 0 && Owner(w) != requiredPid)) return true;
            string title = Title(w);
            if (title.Length == 0) return true;
            if (!String.IsNullOrEmpty(titlePart) && title.IndexOf(titlePart, StringComparison.OrdinalIgnoreCase) < 0) return true;
            string id = Identify(w);
            if (BlockedHostProcs.Contains(id) && !BlockedHostProcs.Contains(expected)) return true;
            if (id != expected) return true;
            if (found != IntPtr.Zero)
            {
                found = IntPtr.Zero;
                return false;
            }
            found = w;
            return true;
        }, IntPtr.Zero);
        return found;
    }

    static void CheckWindow()
    {
        Require(window != IntPtr.Zero && IsWindowVisible(window) && pid > 0 && Owner(window) == pid
                && app == Identify(window), "The original application window is no longer available.");
        Require(!BlockedHostProcs.Contains(app), "Control of the active AI host IDE window is blocked.");
    }

    static void EnsureForeground()
    {
        CheckWindow();
        if (IsIconic(window)) ShowWindow(window, 9);
        if (GetForegroundWindow() != window)
        {
            SetForegroundWindow(window);
            Thread.Sleep(40);
        }
    }

    static void Bind(string exe, string path, bool focus, string titlePart)
    {
        stage = "Locating the requested window";
        string lowerExe = exe.ToLowerInvariant();
        Require(Path.IsPathRooted(path) && Path.GetFileName(path).ToLowerInvariant() == lowerExe && File.Exists(path),
                "Application path was not verified.");
        switch (lowerExe)
        {
            case "notepad.exe": app = "notepad"; break;
            case "wordpad.exe": app = "wordpad"; break;
            case "calc.exe": app = "calculatorapp"; break;
            case "mspaint.exe": app = "mspaint"; break;
            case "explorer.exe": app = "explorer"; break;
            case "scalc.exe": app = "soffice.bin"; titlePart = "Calc"; break;
            case "swriter.exe": app = "soffice.bin"; titlePart = "Writer"; break;
            case "simpress.exe": app = "soffice.bin"; titlePart = "Impress"; break;
            case "soffice.exe": app = "soffice.bin"; break;
            case "chrome.exe": app = "chrome"; break;
            case "msedge.exe": app = "msedge"; break;
            case "code.exe": app = "code"; break;
            default: app = Path.GetFileNameWithoutExtension(lowerExe).ToLowerInvariant(); break;
        }
        Require(!BlockedHostProcs.Contains(app), "Control of the active AI host IDE window is blocked.");
        ClearElementCache();
        var existing = focus ? new HashSet<IntPtr>() : SnapshotWindows();
        int requiredPid = 0;
        if (!focus)
        {
            using (var launched = Process.Start(new ProcessStartInfo(path) {
                WorkingDirectory = Path.GetDirectoryName(path), UseShellExecute = true }))
            {
                if (app != "calculatorapp" && app != "soffice.bin" && app != "explorer" && app != "chrome" && app != "msedge")
                {
                    Require(launched != null, "Windows did not return an application process.");
                    requiredPid = launched.Id;
                }
            }
        }
        Until(delegate {
            window = FindApp(app, requiredPid, titlePart, existing);
            if (window == IntPtr.Zero && requiredPid != 0 && !focus)
            {
                // Some modern Windows apps (e.g., Win11 Notepad / UWP stubs) spawn a child process.
                window = FindApp(app, 0, titlePart, existing);
            }
            return window != IntPtr.Zero;
        }, "No matching application window appeared.");
        pid = Owner(window);
        CheckWindow();
        if (focus)
        {
            EnsureForeground();
        }
        SafeIndicate(window, 48, 26, "Bound");
    }

    static IntPtr Send(IntPtr w, int msg, long wp, long lp)
    {
        CheckWindow();
        Require(Owner(w) == pid, "The editor changed.");
        IntPtr result;
        Require(SendMessageTimeout(w, msg, new IntPtr(wp), new IntPtr(lp), 2, 1200, out result) != IntPtr.Zero,
                "Editor did not respond.");
        return result;
    }

    static string Contents(AutomationElement editor)
    {
        object pattern;
        if (editor.TryGetCurrentPattern(ValuePattern.Pattern, out pattern))
            return ((ValuePattern)pattern).Current.Value ?? "";
        if (editor.TryGetCurrentPattern(TextPattern.Pattern, out pattern))
            return ((TextPattern)pattern).DocumentRange.GetText(32768) ?? "";
        return "";
    }

    static IntPtr FindClassicEdit(IntPtr root)
    {
        IntPtr hwnd = FindWindowEx(root, IntPtr.Zero, "Edit", null);
        if (hwnd != IntPtr.Zero) return hwnd;
        hwnd = FindWindowEx(root, IntPtr.Zero, "RICHEDIT50W", null);
        if (hwnd != IntPtr.Zero) return hwnd;
        hwnd = FindWindowEx(root, IntPtr.Zero, "RichEditD2DPT", null);
        return hwnd;
    }

    static void SendUnicodeText(string text)
    {
        var inputs = new List<INPUT>(text.Length * 2);
        for (int i = 0; i < text.Length; i++)
        {
            ushort ch = text[i];
            inputs.Add(new INPUT { type = 1, U = new INPUTUNION { ki = new KEYBDINPUT { wScan = ch, dwFlags = 0x0004 } } });
            inputs.Add(new INPUT { type = 1, U = new INPUTUNION { ki = new KEYBDINPUT { wScan = ch, dwFlags = 0x0004 | 0x0002 } } });
        }
        if (inputs.Count == 0) return;
        uint sent = SendInput((uint)inputs.Count, inputs.ToArray(), Marshal.SizeOf(typeof(INPUT)));
        Require(sent == (uint)inputs.Count, "SendInput could not deliver Unicode text.");
    }

    static ushort MapVirtualKeyName(string key)
    {
        switch (key)
        {
            case "enter": case "return": return 0x0D;
            case "tab": return 0x09;
            case "space": return 0x20;
            case "backspace": return 0x08;
            case "delete": case "del": return 0x2E;
            case "escape": case "esc": return 0x1B;
            case "home": return 0x24;
            case "end": return 0x23;
            case "pageup": case "pgup": return 0x21;
            case "pagedown": case "pgdn": return 0x22;
            case "left": return 0x25;
            case "up": return 0x26;
            case "right": return 0x27;
            case "down": return 0x28;
            case "insert": case "ins": return 0x2D;
            case "+": case "plus": return 0xBB;
            case "-": case "minus": return 0xBD;
            case "=": return 0xBB;
            case ".": return 0xBE;
            case ",": return 0xBC;
            case "/": return 0xBF;
            case "*": return 0x6A;
        }
        if (key.Length == 1)
        {
            char c = char.ToUpperInvariant(key[0]);
            if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) return (ushort)c;
        }
        if (key.StartsWith("f") && key.Length <= 3)
        {
            int fn;
            if (int.TryParse(key.Substring(1), out fn) && fn >= 1 && fn <= 12) return (ushort)(0x6F + fn);
        }
        return 0;
    }

    static ushort MapModifierVk(string mod)
    {
        switch (mod)
        {
            case "ctrl": case "control": return 0x11;
            case "alt": case "opt": case "option": return 0x12;
            case "shift": return 0x10;
            case "win": case "meta": case "cmd": case "command": return 0x5B;
            default: return 0;
        }
    }

    static void SendKeyCombo(string spec)
    {
        EnsureForeground();
        CheckWindow();
        var focused = AutomationElement.FocusedElement;
        if (focused != null)
        {
            Require(!focused.Current.IsPassword, "Keyboard input into a password field is blocked.");
        }
        string cleaned = (spec ?? "").Trim().ToLowerInvariant();
        Require(cleaned.Length > 0 && cleaned.Length <= 64, "Invalid key specification.");
        string[] parts = cleaned.Split('+').Select(p => p.Trim()).Where(p => p.Length > 0).ToArray();
        Require(parts.Length >= 1 && parts.Length <= 4, "Invalid shortcut combination.");
        var mods = new List<ushort>();
        for (int i = 0; i < parts.Length - 1; i++)
        {
            ushort mvk = MapModifierVk(parts[i]);
            Require(mvk != 0, "Unsupported modifier key: " + parts[i]);
            if (!mods.Contains(mvk)) mods.Add(mvk);
        }
        ushort vk = MapVirtualKeyName(parts[parts.Length - 1]);
        Require(vk != 0, "Unsupported key: " + parts[parts.Length - 1]);

        var inputs = new List<INPUT>();
        foreach (ushort m in mods)
            inputs.Add(new INPUT { type = 1, U = new INPUTUNION { ki = new KEYBDINPUT { wVk = m, dwFlags = 0 } } });
        inputs.Add(new INPUT { type = 1, U = new INPUTUNION { ki = new KEYBDINPUT { wVk = vk, dwFlags = 0 } } });
        inputs.Add(new INPUT { type = 1, U = new INPUTUNION { ki = new KEYBDINPUT { wVk = vk, dwFlags = 0x0002 } } });
        for (int i = mods.Count - 1; i >= 0; i--)
            inputs.Add(new INPUT { type = 1, U = new INPUTUNION { ki = new KEYBDINPUT { wVk = mods[i], dwFlags = 0x0002 } } });

        uint sent = SendInput((uint)inputs.Count, inputs.ToArray(), Marshal.SizeOf(typeof(INPUT)));
        Require(sent == (uint)inputs.Count, "SendInput could not dispatch key combo.");
        Thread.Sleep(25);
        Reply["detail"] = app + " · key " + cleaned;
    }

    static void Edit(string action, string text)
    {
        stage = "Checking the bound editor";
        Require(app == "notepad", "This operation requires a Notepad document.");
        IntPtr hwnd = FindClassicEdit(window);
        if (hwnd == IntPtr.Zero)
        {
            // Fallback for modern Win11 Notepad / rich controls without classic Edit child.
            if (action == "type" || action == "fill") TypeInFocusedEditor(text, false);
            else if (action == "scroll") ScrollView(text);
            else SendKeyCombo(text);
            return;
        }
        Require(Owner(hwnd) == pid, "Notepad editor was not found.");
        SafeIndicate(hwnd, 18, 12, action);
        var editor = AutomationElement.FromHandle(hwnd);
        Require(!editor.Current.IsPassword && editor.Current.IsEnabled, "Protected editor.");
        if (action == "type" || action == "fill")
        {
            Require(text.Length > 0 && text.Length <= 8192 && !text.Any(c => char.IsControl(c) && c != '\n' && c != '\r' && c != '\t'),
                    "Invalid editor text.");
            string before = Contents(editor);
            stage = "Writing to Notepad";
            string normalized = text.Replace("\r\n", "\n").Replace("\n", "\r\n");
            var input = Marshal.StringToHGlobalUni(normalized);
            try { Send(hwnd, 0x00C2, 1, input.ToInt64()); } // EM_REPLACESEL, undoable
            finally { Marshal.FreeHGlobal(input); }
            if (before.Length == 0)
            {
                Until(() => Contents(editor) == normalized, "Notepad text did not match.", 2500);
            }
            else
            {
                Until(() => Contents(editor).Contains(normalized), "Notepad text update was not verified.", 2500);
            }
            Reply["detail"] = "Notepad · " + text.Length + " characters";
        }
        else if (action == "scroll")
        {
            Require(text == "up" || text == "down", "Invalid scroll direction.");
            var before = Send(hwnd, 0x00CE, 0, 0);
            Send(hwnd, 0x0115, text == "up" ? 2 : 3, 0);
            Require(Send(hwnd, 0x00CE, 0, 0) != before, "The document did not scroll.");
        }
        else
        {
            string lower = text.ToLowerInvariant();
            if (lower == "ctrl+a" || lower == "control+a" || lower == "ctrl+home" || lower == "ctrl+end")
            {
                int length = Contents(editor).Length;
                int start = 0, end = 0;
                if (lower == "ctrl+a" || lower == "control+a") end = length;
                else if (lower == "ctrl+end") { start = end = length; }
                Require(length > 0 && length < 32768, "No selectable text in the document.");
                Send(hwnd, 0x00B1, start, end);
                Require(Send(hwnd, 0x00B0, 0, 0).ToInt64() == ((end << 16) | start), "Selection was not verified.");
            }
            else
            {
                SendKeyCombo(text);
            }
        }
    }

    static AutomationElement ById(string id)
    {
        CheckWindow();
        return AutomationElement.FromHandle(window).FindFirst(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.AutomationIdProperty, id));
    }

    static readonly HashSet<string> AllowedCalcButtons = new HashSet<string>(StringComparer.Ordinal) {
        "num0Button", "num1Button", "num2Button", "num3Button", "num4Button",
        "num5Button", "num6Button", "num7Button", "num8Button", "num9Button",
        "plusButton", "minusButton", "multiplyButton", "divideButton",
        "decimalSeparatorButton", "equalButton", "clearButton", "clearEntryButton", "backSpaceButton"
    };

    static void Click(string id)
    {
        Require(app == "calculatorapp" && AllowedCalcButtons.Contains(id),
                "Only supported Calculator buttons may be invoked.");
        var button = ById(id);
        Require(button != null && button.Current.IsEnabled && !button.Current.IsPassword, "Calculator button unavailable.");
        SafePointToElement(button, "Click");
        ((InvokePattern)button.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
    }

    static void Calculate(string expression)
    {
        stage = "Locating Calculator controls";
        var parts = Regex.Match(expression, @"^([0-9]{1,7}(?:\.[0-9]{1,4})?)([+\-*/])([0-9]{1,7}(?:\.[0-9]{1,4})?)$");
        Require(parts.Success, "Invalid calculation.");
        double a = double.Parse(parts.Groups[1].Value, CultureInfo.InvariantCulture);
        double b = double.Parse(parts.Groups[3].Value, CultureInfo.InvariantCulture);
        string op = parts.Groups[2].Value;
        Require(!(op == "/" && b == 0.0), "Division by zero is invalid.");
        double expected = op == "+" ? a + b : op == "-" ? a - b : op == "*" ? a * b : a / b;
        Until(() => ById("clearButton") != null, "Use Calculator in Standard mode.");
        Click("clearButton");
        foreach (char c in expression)
        {
            string id = c == '+' ? "plus" : c == '-' ? "minus" : c == '*' ? "multiply" :
                        c == '/' ? "divide" : c == '.' ? "decimalSeparator" : "num" + c;
            Click(id + "Button");
        }
        Click("equalButton");
        Until(delegate {
            var output = ById("CalculatorResults");
            if (output == null) return false;
            string value = output.Current.Name.Replace('−', '-').Replace(",", "");
            string cleaned = Regex.Replace(value, "[^0-9.-]", "");
            double actual;
            return double.TryParse(cleaned, NumberStyles.Float, CultureInfo.InvariantCulture, out actual)
                   && Math.Abs(actual - expected) < 0.0005;
        }, "Calculator did not display the expected value.");
        Reply["detail"] = expression + " = " + expected.ToString("0.####", CultureInfo.InvariantCulture);
    }

    static void MouseAction(string action, string target, string value)
    {
        stage = "Performing mouse action";
        EnsureForeground();
        CheckWindow();
        RECT wr;
        Require(GetWindowRect(window, out wr), "Cannot read target window bounds.");
        if (action == "mouse_click")
        {
            string[] xy = (target ?? "").Split(',');
            Require(xy.Length == 2, "mouse_click expects target 'x,y'.");
            int rx = int.Parse(xy[0].Trim(), CultureInfo.InvariantCulture);
            int ry = int.Parse(xy[1].Trim(), CultureInfo.InvariantCulture);
            int sx = wr.Left + rx;
            int sy = wr.Top + ry;
            Require(sx >= wr.Left && sx <= wr.Right && sy >= wr.Top && sy <= wr.Bottom, "Click coordinates outside bound window.");
            string btn = (value ?? "left").Trim().ToLowerInvariant();
            SafeShowClick(sx, sy, btn);
            SetCursorPos(sx, sy);
            Thread.Sleep(15);
            if (btn == "right")
            {
                SendInput(2, new INPUT[] {
                    new INPUT { type = 0, U = new INPUTUNION { mi = new MOUSEINPUT { dwFlags = 0x0008 } } },
                    new INPUT { type = 0, U = new INPUTUNION { mi = new MOUSEINPUT { dwFlags = 0x0010 } } }
                }, Marshal.SizeOf(typeof(INPUT)));
            }
            else
            {
                int clicks = btn == "double" ? 2 : 1;
                for (int c = 0; c < clicks; c++)
                {
                    SendInput(2, new INPUT[] {
                        new INPUT { type = 0, U = new INPUTUNION { mi = new MOUSEINPUT { dwFlags = 0x0002 } } },
                        new INPUT { type = 0, U = new INPUTUNION { mi = new MOUSEINPUT { dwFlags = 0x0004 } } }
                    }, Marshal.SizeOf(typeof(INPUT)));
                    if (c + 1 < clicks) Thread.Sleep(40);
                }
            }
            Reply["detail"] = app + " · mouse_click " + rx + "," + ry + " (" + btn + ")";
        }
        else if (action == "mouse_drag")
        {
            string[] pair = (value ?? "").Split('>');
            Require(pair.Length == 2, "mouse_drag expects value 'x1,y1>x2,y2'.");
            string[] p1 = pair[0].Split(',');
            string[] p2 = pair[1].Split(',');
            Require(p1.Length == 2 && p2.Length == 2, "Invalid drag coordinates.");
            int sx1 = wr.Left + int.Parse(p1[0].Trim(), CultureInfo.InvariantCulture);
            int sy1 = wr.Top + int.Parse(p1[1].Trim(), CultureInfo.InvariantCulture);
            int sx2 = wr.Left + int.Parse(p2[0].Trim(), CultureInfo.InvariantCulture);
            int sy2 = wr.Top + int.Parse(p2[1].Trim(), CultureInfo.InvariantCulture);
            Require(sx1 >= wr.Left && sx1 <= wr.Right && sy1 >= wr.Top && sy1 <= wr.Bottom &&
                    sx2 >= wr.Left && sx2 <= wr.Right && sy2 >= wr.Top && sy2 <= wr.Bottom,
                    "Drag coordinates outside bound window.");
            SafeShowDrag(sx1, sy1, sx2, sy2);
            SetCursorPos(sx1, sy1);
            Thread.Sleep(20);
            SendInput(1, new INPUT[] {
                new INPUT { type = 0, U = new INPUTUNION { mi = new MOUSEINPUT { dwFlags = 0x0002 } } }
            }, Marshal.SizeOf(typeof(INPUT)));
            try
            {
                int steps = 12;
                int lastX = sx1, lastY = sy1;
                for (int i = 1; i <= steps; i++)
                {
                    POINT actual;
                    if (GetCursorPos(out actual))
                    {
                        if (Math.Abs(actual.X - lastX) > 35 || Math.Abs(actual.Y - lastY) > 35)
                        {
                            Reply["human_interference"] = true;
                            throw new InvalidOperationException("Paused: user mouse movement detected.");
                        }
                    }
                    int nx = sx1 + (sx2 - sx1) * i / steps;
                    int ny = sy1 + (sy2 - sy1) * i / steps;
                    SetCursorPos(nx, ny);
                    lastX = nx; lastY = ny;
                    Thread.Sleep(12);
                }
            }
            finally
            {
                SendInput(1, new INPUT[] {
                    new INPUT { type = 0, U = new INPUTUNION { mi = new MOUSEINPUT { dwFlags = 0x0004 } } }
                }, Marshal.SizeOf(typeof(INPUT)));
            }
            Reply["detail"] = app + " · mouse_drag completed";
        }
        else throw new InvalidOperationException("Unsupported mouse action.");
    }

    static void CaptureRegion(string destPath)
    {
        stage = "Capturing window screenshot";
        CheckWindow();
        RECT wr;
        Require(GetWindowRect(window, out wr), "Cannot read window bounds.");
        int w = Math.Max(1, Math.Min(3840, wr.Right - wr.Left));
        int h = Math.Max(1, Math.Min(2160, wr.Bottom - wr.Top));
        string file = String.IsNullOrEmpty(destPath)
            ? Path.Combine(Path.GetTempPath(), "Synapse-shot-" + Guid.NewGuid().ToString("N").Substring(0, 12) + ".png")
            : destPath;
        string dir = Path.GetDirectoryName(file);
        if (!String.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        using (var bmp = new Bitmap(w, h))
        {
            bool captured = false;
            using (var g = Graphics.FromImage(bmp))
            {
                IntPtr hdc = g.GetHdc();
                try
                {
                    captured = PrintWindow(window, hdc, 2); // PW_RENDERFULLCONTENT
                }
                finally { g.ReleaseHdc(hdc); }
                if (!captured)
                {
                    g.CopyFromScreen(wr.Left, wr.Top, 0, 0, new Size(w, h), CopyPixelOperation.SourceCopy);
                }
            }
            bmp.Save(file, ImageFormat.Png);
        }
        byte[] bytes = File.ReadAllBytes(file);
        using (var sha = SHA256.Create())
        {
            Reply["screenshot_path"] = file;
            Reply["width"] = w;
            Reply["height"] = h;
            Reply["image_sha256"] = BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
            Reply["detail"] = app + " · screenshot " + w + "x" + h;
        }
    }

    // UNO exposes IDispatch but does not implement the type information queried by dynamic.
    static object Call(object instance, string name, params object[] args)
    {
        stage = "LibreOffice · " + name;
        return instance.GetType().InvokeMember(name, BindingFlags.InvokeMethod, null, instance, args,
                                                CultureInfo.InvariantCulture);
    }

    static void Property(object instance, string name, object value)
    {
        stage = "LibreOffice · " + name;
        instance.GetType().InvokeMember(name, BindingFlags.SetProperty, null, instance, new object[] { value });
    }

    static void Spreadsheet(string task)
    {
        bool save = task.StartsWith("sample-file:", StringComparison.Ordinal);
        Require(save || task.StartsWith("sample:", StringComparison.Ordinal), "Unknown spreadsheet request.");
        string header = task.Substring(task.IndexOf(':') + 1);
        Require(header.Length > 0 && header.Length <= 100 && !header.Any(char.IsControl), "Invalid header.");
        var existing = SnapshotWindows();
        stage = "Connecting to LibreOffice";
        var type = Type.GetTypeFromProgID("com.sun.star.ServiceManager", true);
        object manager = Activator.CreateInstance(type);
        object desktop = Call(manager, "createInstance", "com.sun.star.frame.Desktop");
        stage = "Creating a new Calc workbook";
        object book = Call(desktop, "loadComponentFromURL", "private:factory/scalc", "_blank", 0, new object[0]);
        object sheet = Call(Call(book, "getSheets"), "getByIndex", 0);
        string[,] rows = { { header, "Quantity", "Unit price", "Total" }, { "Notebook", "3", "12", "36" },
                           { "Pen", "5", "4", "20" }, { "Folder", "2", "8", "16" } };
        stage = "Verifying Calc cells";
        for (int r = 0; r < rows.GetLength(0); r++)
            for (int c = 0; c < rows.GetLength(1); c++)
            {
                object cell = Call(sheet, "getCellByPosition", c, r);
                if (r == 0 || c == 0)
                {
                    Call(cell, "setString", rows[r, c]);
                    Require((string)Call(cell, "getString") == rows[r, c], "Calc text did not match.");
                }
                else
                {
                    double number = double.Parse(rows[r, c], CultureInfo.InvariantCulture);
                    if (c == 3) Call(cell, "setFormula", "=B" + (r + 1) + "*C" + (r + 1));
                    else Call(cell, "setValue", number);
                    Require((double)Call(cell, "getValue") == number, "Calc value did not match.");
                }
            }
        stage = "Formatting the sample table";
        Call(Call(sheet, "getCellRangeByName", "A1:D1"), "setPropertyValue", "CellBackColor", 0x11675C);
        Call(Call(sheet, "getCellRangeByName", "A1:D1"), "setPropertyValue", "CharColor", 0xFFFFFF);
        Call(Call(Call(sheet, "getColumns"), "getByIndex", 0), "setPropertyValue", "Width", Math.Min(18000, Math.Max(4200, header.Length * 250)));
        Reply["detail"] = "LibreOffice Calc · A1:D4";
        if (save)
        {
            stage = "Exporting the new Excel workbook";
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            Require(!String.IsNullOrEmpty(local) && Path.IsPathRooted(local), "Local profile unavailable.");
            string dir = Path.GetFullPath(Path.Combine(local, "Synapse Studio", "Exports"));
            Directory.CreateDirectory(dir);
            string path = Path.Combine(dir, "Sample-" + Guid.NewGuid().ToString("N").Substring(0, 12) + ".xlsx");
            Require(!File.Exists(path), "File already exists.");
            object filter = Call(manager, "Bridge_GetStruct", "com.sun.star.beans.PropertyValue");
            Property(filter, "Name", "FilterName");
            Property(filter, "Value", "Calc MS Excel 2007 XML");
            Call(book, "storeAsURL", new Uri(path).AbsoluteUri, new object[] { filter });
            Require(File.Exists(path) && new FileInfo(path).Length > 0, "Workbook was not saved.");
            Reply["detail"] = path;
        }
        stage = "Locating the Calc window";
        app = "soffice.bin";
        Until(() => (window = FindApp(app, 0, "Calc", existing)) != IntPtr.Zero, "Calc window unavailable.");
        pid = Owner(window);
    }

    static void SafePointToElement(AutomationElement element, string label)
    {
        try { PointToElement(element); }
        catch (Exception ex) { Trace.WriteLine(ex.Message); /* Overlay is strictly visual; never fail a valid UIA control action on GDI glitches. */ }
    }

    static void SafeIndicate(IntPtr w, int x, int y, string label)
    {
        try { Indicate(w, x, y); }
        catch (Exception ex) { Trace.WriteLine(ex.Message); /* Visual indicator only. */ }
    }

    static void SafeShowClick(int x, int y, string label)
    {
        try { ShowOverlayClick(x, y, label); }
        catch (Exception ex) { Trace.WriteLine(ex.Message); /* Visual indicator only. */ }
    }

    static void SafeShowDrag(int x1, int y1, int x2, int y2)
    {
        try { ShowOverlayDrag(x1, y1, x2, y2); }
        catch (Exception ex) { Trace.WriteLine(ex.Message); /* Visual indicator only. */ }
    }

    static void SafeHideOverlay()
    {
        try { HideOverlay(); }
        catch (Exception ex) { Trace.WriteLine(ex.Message); }
    }

    static void Run(Dictionary<string, object> input)
    {
        string action = (string)input["action"];
        if (action == "ping")
        {
            Reply["ok"] = Reply["verified"] = true;
            Reply["pong"] = true;
            return;
        }
        if (action == "clear_overlay")
        {
            SafeHideOverlay();
            Reply["ok"] = Reply["verified"] = true;
            return;
        }
        string target = input.ContainsKey("target") ? (string)input["target"] : "";
        string value = input.ContainsKey("value") ? (string)input["value"] : "";
        if (action == "open_app" || action == "focus_app")
        {
            if (action == "open_app" && target == "mspaint.exe" && value.StartsWith("draw:scene:"))
                RenderScene(value.Substring(11), (string)input["path"]);
            else if (target == "scalc.exe" && value != "" && action == "open_app")
                Spreadsheet(value);
            else
            {
                bool paint = target == "mspaint.exe" && action == "open_app" && value.StartsWith("draw:");
                Require(paint || value == "" || (action == "open_app" && target == "calc.exe" && value.StartsWith("calculate:")),
                        "Invalid task.");
                Bind(target, (string)input["path"], action == "focus_app", "");
                if (paint) Draw(value.Substring(5), (string)input["path"]);
                else if (value != "") Calculate(value.Substring(10));
            }
        }
        else
        {
            window = new IntPtr(Convert.ToInt64(input["hwnd"]));
            pid = Convert.ToInt32(input["pid"]);
            app = Identify(window);
            CheckWindow();
            Require(app.Length > 0 && pid != Process.GetCurrentProcess().Id, "Invalid application process.");
            if (action == "observe")
            {
                int count = String.IsNullOrEmpty(value) ? 180 : Math.Min(250, int.Parse(value, CultureInfo.InvariantCulture));
                Observe(count, target == "window" ? "" : target);
            }
            else if (action == "screenshot")
            {
                CaptureRegion(value);
            }
            else if (action == "mouse_click" || action == "mouse_drag")
            {
                MouseAction(action, target, value);
            }
            else if (action == "draw_strokes")
            {
                DrawStrokes(value);
            }
            else if ((action == "click" || action == "double_click" || action == "right_click" || action == "type" || action == "fill") && target.StartsWith("@win"))
            {
                ActOnControl(action, target, value, input.ContainsKey("label") ? (string)input["label"] : "");
            }
            else if ((action == "type" || action == "fill") && target == "focused" && app != "notepad")
            {
                TypeInFocusedEditor(value, false);
            }
            else if (action == "scroll" && app != "notepad")
            {
                ScrollView(String.IsNullOrEmpty(value) ? target : value);
            }
            else if (action == "click")
            {
                Click(target);
            }
            else if (action == "type" || action == "fill" || action == "scroll" || action == "press" || action == "shortcut")
            {
                if (action == "type" || action == "fill")
                {
                    Require(target == "focused" && value.Length > 0, "A focused editor and text are required.");
                }
                if ((action == "press" || action == "shortcut") && app != "notepad")
                {
                    SendKeyCombo(String.IsNullOrEmpty(value) ? target : value);
                }
                else
                {
                    Edit(action, String.IsNullOrEmpty(value) ? target : value);
                }
            }
            else throw new InvalidOperationException("Unknown action: " + action);
        }
        CheckWindow();
        AttachWindowMetrics(window);
        Reply["hwnd"] = window.ToInt64();
        Reply["pid"] = pid;
        Reply["ok"] = Reply["verified"] = true;
    }

    [STAThread]
    static void Main()
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            // Keep child apps from inheriting worker stdio pipes.
            foreach (int n in new[] { -10, -11 })
                Require(SetHandleInformation(GetStdHandle(n), 1, 0), "Could not isolate worker pipes.");
            EnablePerMonitorDpi();
            string line = Console.ReadLine();
            while (line != null)
            {
                Reply.Clear();
                window = IntPtr.Zero;
                pid = 0;
                app = "";
                stage = "Reading request";
                try
                {
                    Require(line.Length < 131072, "Input exceeds Windows command limit.");
                    Run(Json.Deserialize<Dictionary<string, object>>(line));
                }
                catch (Exception e)
                {
                    e = e.GetBaseException();
                    Reply.Clear();
                    Reply["ok"] = false;
                    Reply["error"] = stage + " · " + (e is InvalidOperationException
                        ? e.Message
                        : e.GetType().Name + " 0x" + e.HResult.ToString("X8"));
                }
                Console.WriteLine(Json.Serialize(Reply));
                Console.Out.Flush();
                // Read next request immediately with zero artificial 420ms stall.
                line = Console.ReadLine();
            }
        }
        finally
        {
            SafeHideOverlay();
            DisposeOverlay();
        }
    }
}
