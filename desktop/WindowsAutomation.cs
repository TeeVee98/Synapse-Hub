// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
// SPDX-License-Identifier: MIT
// Line-delimited bounded requests from the Studio worker. No global input hooks or clipboard.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;

internal static partial class WindowsAutomation
{
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static readonly Dictionary<string, object> Reply = new Dictionary<string, object>();
    static string stage = "Reading request";
    static IntPtr window;
    static int pid;
    static string app;
    delegate bool EnumProc(IntPtr w, IntPtr unused);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc proc, IntPtr unused);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr w);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w, out int p);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr w);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern IntPtr FindWindowEx(IntPtr w, IntPtr after, string cls, string title);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern int GetWindowText(IntPtr w, StringBuilder title, int size);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern IntPtr SendMessageTimeout(IntPtr w, int msg, IntPtr wp, IntPtr lp, uint flags, int timeout, out IntPtr result);

    static void Require(bool ok, string reason)
    {
        if (!ok) throw new InvalidOperationException(reason);
    }

    static void Until(Func<bool> ready, string reason)
    {
        Require(SpinWait.SpinUntil(ready, 6500), reason);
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
        if (process == "applicationframehost" && (Title(w) == "Calculator" || Title(w) == "Máy tính"))
        {
            var child = FindWindowEx(w, IntPtr.Zero, "Windows.UI.Core.CoreWindow", null);
            if (child != IntPtr.Zero && ProcessName(Owner(child)) == "calculatorapp") return "calculatorapp";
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
            if (title.Length == 0 || title.IndexOf(titlePart, StringComparison.OrdinalIgnoreCase) < 0) return true;
            if (Identify(w) != expected) return true;
            if (found!=IntPtr.Zero) {
                found=IntPtr.Zero;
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
    }

    static void Bind(string exe, string path, bool focus, string titlePart)
    {
        stage = "Locating the requested window";
        Require(Path.IsPathRooted(path) && Path.GetFileName(path).ToLowerInvariant() == exe && File.Exists(path),
                "Application path was not verified.");
        switch (exe)
        {
            case "notepad.exe": app = "notepad"; break;
            case "calc.exe": app = "calculatorapp"; break;
            case "mspaint.exe": app = "mspaint"; break;
            case "scalc.exe": app = "soffice.bin"; titlePart = "Calc"; break;
            case "swriter.exe": app = "soffice.bin"; titlePart = "Writer"; break;
            case "simpress.exe": app = "soffice.bin"; titlePart = "Impress"; break;
            case "soffice.exe": app = "soffice.bin"; break;
            default: app = Path.GetFileNameWithoutExtension(exe).ToLowerInvariant(); break;
        }
        var existing = focus ? new HashSet<IntPtr>() : SnapshotWindows();
        int requiredPid = 0;
        if (!focus)
        {
            using (var launched = Process.Start(new ProcessStartInfo(path) {
                WorkingDirectory = Path.GetDirectoryName(path), UseShellExecute = true }))
            {
                if (app != "calculatorapp" && app != "soffice.bin") {
                    Require(launched!=null, "Windows did not return an application process.");
                    requiredPid = launched.Id;
                }
            }
        }
        Until(delegate {
            window = FindApp(app, requiredPid, titlePart, existing);
            return window != IntPtr.Zero;
        }, "No matching application window appeared.");
        pid = Owner(window);
        CheckWindow();
        Indicate(window, 48, 26);
        if (focus) {
            SetForegroundWindow(window);
            Until(() => GetForegroundWindow() == window, "Windows did not activate the requested window.");
        }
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
            return ((ValuePattern)pattern).Current.Value;
        return ((TextPattern)editor.GetCurrentPattern(TextPattern.Pattern)).DocumentRange.GetText(32768);
    }

    static void Edit(string action, string text)
    {
        stage = "Checking the bound editor";
        Require(app == "notepad", "This operation requires a new Notepad document.");
        IntPtr hwnd = FindWindowEx(window, IntPtr.Zero, "Edit", null);
        Require(hwnd != IntPtr.Zero && Owner(hwnd) == pid, "Notepad editor was not found.");
        Indicate(hwnd, 18, 12);
        var editor = AutomationElement.FromHandle(hwnd);
        Require(!editor.Current.IsPassword && editor.Current.IsEnabled, "Protected editor.");
        if (action == "type" || action == "fill")
        {
            Require(text.Length > 0 && text.Length <= 8192 && !text.Any(char.IsControl), "Invalid single-line text.");
            Require(Contents(editor).Length == 0, "Only a blank editor can receive text.");
            stage = "Writing to Notepad";
            var input = Marshal.StringToHGlobalUni(text);
            try { Send(hwnd, 0x00C2, 1, input.ToInt64()); } // EM_REPLACESEL, undoable
            finally { Marshal.FreeHGlobal(input); }
            Until(() => Contents(editor) == text, "Notepad text did not match.");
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
            int length = Contents(editor).Length;
            int start = 0, end = 0;
            switch (text.ToLowerInvariant())
            {
                case "ctrl+a": case "control+a": end = length; break;
                case "ctrl+home": break;
                case "ctrl+end": start = end = length; break;
                default: throw new InvalidOperationException("Unsupported editor shortcut.");
            }
            Require(length > 0 && length < 32768, "No selectable text in the document.");
            Send(hwnd, 0x00B1, start, end);
            Require(Send(hwnd, 0x00B0, 0, 0).ToInt64() == ((end << 16) | start), "Selection was not verified.");
        }
    }

    static AutomationElement ById(string id)
    {
        CheckWindow();
        return AutomationElement.FromHandle(window).FindFirst(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.AutomationIdProperty, id));
    }

    static void Click(string id)
    {
        Require(app == "calculatorapp" && Regex.IsMatch(id, @"^(num[0-9]|plus|minus|multiply|equal|clear)Button$"),
                "Only supported Calculator buttons may be invoked.");
        var button = ById(id);
        Require(button != null && button.Current.IsEnabled && !button.Current.IsPassword, "Calculator button unavailable.");
        PointToElement(button);
        ((InvokePattern)button.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
    }

    static void Calculate(string expression)
    {
        stage = "Locating Calculator controls";
        var parts = Regex.Match(expression, @"^([0-9]{1,7})([+*-])([0-9]{1,7})$");
        Require(parts.Success, "Invalid calculation.");
        var a = long.Parse(parts.Groups[1].Value);
        var b = long.Parse(parts.Groups[3].Value);
        string op = parts.Groups[2].Value;
        long expected = op == "+" ? a + b : op == "-" ? a - b : a * b;
        Until(() => ById("clearButton") != null, "Use Calculator in Standard mode.");
        Click("clearButton");
        foreach (char c in expression)
            Click((c == '+' ? "plus" : c == '-' ? "minus" : c == '*' ? "multiply" : "num" + c) + "Button");
        Click("equalButton");
        Until(delegate {
            var output = ById("CalculatorResults");
            if (output == null) return false;
            string value = output.Current.Name.Replace('−','-');
            return Regex.Replace(value, "[^0-9-]", "") == expected.ToString(CultureInfo.InvariantCulture);
        }, "Calculator did not display the expected value.");
        Reply["detail"] = expression + " = " + expected;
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
        instance.GetType().InvokeMember(name, BindingFlags.SetProperty, null, instance, new object[] {value});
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
                    Call(cell, "setString", rows[r,c]);
                    Require((string)Call(cell, "getString") == rows[r,c], "Calc text did not match.");
                }
                else
                {
                    double number = double.Parse(rows[r,c], CultureInfo.InvariantCulture);
                    if (c == 3) Call(cell, "setFormula", "=B" + (r+1) + "*C" + (r+1));
                    else Call(cell, "setValue", number);
                    Require((double)Call(cell, "getValue") == number, "Calc value did not match.");
                }
            }
        stage = "Formatting the sample table";
        Call(Call(sheet, "getCellRangeByName", "A1:D1"), "setPropertyValue", "CellBackColor", 0x11675C);
        Call(Call(sheet, "getCellRangeByName", "A1:D1"), "setPropertyValue", "CharColor", 0xFFFFFF);
        Call(Call(Call(sheet, "getColumns"), "getByIndex", 0), "setPropertyValue", "Width", Math.Min(18000, Math.Max(4200, header.Length*250)));
        Reply["detail"] = "LibreOffice Calc · A1:D4";
        if (save)
        {
            stage = "Exporting the new Excel workbook";
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            Require(!String.IsNullOrEmpty(local) && Path.IsPathRooted(local), "Local profile unavailable.");
            string dir = Path.GetFullPath(Path.Combine(local, "Synapse Studio", "Exports"));
            Directory.CreateDirectory(dir);
            string path = Path.Combine(dir, "Sample-" + Guid.NewGuid().ToString("N").Substring(0,12) + ".xlsx");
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

    static void Run(Dictionary<string, object> input)
    {
        string action = (string)input["action"], target = (string)input["target"], value = (string)input["value"];
        if (action == "open_app" || action == "focus_app")
        {
            if (action=="open_app" && target=="mspaint.exe" && value.StartsWith("draw:scene:"))
                RenderScene(value.Substring(11), (string)input["path"]);
            else if (target == "scalc.exe" && value != "" && action == "open_app") Spreadsheet(value);
            else
            {
                bool paint = target == "mspaint.exe" && action == "open_app" && value.StartsWith("draw:");
                Require(paint || value == "" || (action=="open_app" && target == "calc.exe" && value.StartsWith("calculate:")), "Invalid task.");
                Bind(target, (string)input["path"], action == "focus_app", "");
                if (paint) Draw(value.Substring(5),(string)input["path"]);
                else if (value != "") Calculate(value.Substring(10));
            }
        }
        else
        {
            window = new IntPtr(Convert.ToInt64(input["hwnd"]));
            pid = Convert.ToInt32(input["pid"]);
            app = Identify(window);
            CheckWindow();
            Require(app.Length>0 && pid!=Process.GetCurrentProcess().Id, "Invalid application process.");
            if (action == "observe") Observe(value == "" ? 180 : Math.Min(200, int.Parse(value)), target=="window" ? "" : target);
            else if ((action=="click" || action=="type" || action=="fill") && target.StartsWith("@win"))
                ActOnControl(action, target, value, input.ContainsKey("label")?(string)input["label"]:"");
            else if ((action=="type" || action=="fill") && target=="focused" && app!="notepad")
                TypeInFocusedEditor(value);
            else if (action=="scroll" && app!="notepad") ScrollView(value==""?target:value);
            else if (action == "click") Click(target);
            else if (action == "type" || action == "fill" || action == "scroll" || action == "press" || action == "shortcut")
            {
                if (action == "type" || action == "fill")
                    Require(target == "focused" && value.Length > 0, "A focused blank editor and text are required.");
                Edit(action, value == "" ? target : value);
            }
            else throw new InvalidOperationException("Unknown action.");
        }
        CheckWindow();
        if (pointer==null) Indicate(window,48,26);
        Reply["hwnd"] = window.ToInt64();
        Reply["pid"] = pid;
        Reply["ok"] = Reply["verified"] = true;
    }

    [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int n);
    [DllImport("kernel32.dll")] static extern bool SetHandleInformation(IntPtr h, uint mask, uint flags);

    [STAThread]
    static void Main()
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            // The editor must never keep the worker's response pipe alive after this process exits.
            foreach (int n in new [] { -10, -11 })
                Require(SetHandleInformation(GetStdHandle(n), 1, 0), "Could not isolate worker pipes.");
            SetProcessDPIAware();
            string line;
            line=Console.ReadLine();
            while (line!=null)
            {
                Reply.Clear();
                window=IntPtr.Zero;
                pid=0;
                app="";
                stage="Reading request";
                try
                {
                    Require(line.Length<131072,"Input exceeds Windows command limit.");
                    Run(Json.Deserialize<Dictionary<string,object>>(line));
                }
                catch (Exception e)
                {
                    e=e.GetBaseException();
                    Reply.Clear();
                    Reply["ok"]=false;
                    Reply["error"]=stage+" · "+(e is InvalidOperationException ? e.Message :
                        e.GetType().Name+" 0x"+e.HResult.ToString("X8"));
                }
                Console.WriteLine(Json.Serialize(Reply));
                Console.Out.Flush();
                var pending=System.Threading.Tasks.Task.Run(()=>Console.ReadLine());
                if(pointer!=null)
                {
                    var clock=System.Diagnostics.Stopwatch.StartNew();
                    while(!pending.IsCompleted && clock.ElapsedMilliseconds<420) {
                        System.Windows.Forms.Application.DoEvents();
                        pending.Wait(12);
                    }
                    pointer.Dispose();
                    pointer=null;
                }
                line=pending.Result;
            }
        }
        finally { if(pointer!=null) pointer.Dispose(); }
    }
}
