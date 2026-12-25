// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Automation;

internal sealed class CachedControlEntry
{
    public string Ref;
    public IntPtr Hwnd;
    public int Pid;
    public string Role;
    public string Label;
    public int[] RuntimeId;
    public AutomationElement Element;
    public Rect Bounds;
}

internal static partial class WindowsAutomation
{
    static readonly Dictionary<string, CachedControlEntry> ElementCache = new Dictionary<string, CachedControlEntry>(StringComparer.Ordinal);
    static readonly HashSet<IntPtr> DirectClickWindows = new HashSet<IntPtr>();
    static IntPtr cacheHwnd;
    static int cachePid;

    static void ClearElementCache()
    {
        ElementCache.Clear();
        DirectClickWindows.Clear();
        cacheHwnd = IntPtr.Zero;
        cachePid = 0;
    }

    static CacheRequest BuildObserveCacheRequest()
    {
        var req = new CacheRequest();
        req.TreeScope = TreeScope.Element;
        req.AutomationElementMode = AutomationElementMode.Full;
        req.TreeFilter = Automation.ControlViewCondition;
        req.Add(AutomationElement.NameProperty);
        req.Add(AutomationElement.AutomationIdProperty);
        req.Add(AutomationElement.ControlTypeProperty);
        req.Add(AutomationElement.IsEnabledProperty);
        req.Add(AutomationElement.IsOffscreenProperty);
        req.Add(AutomationElement.IsPasswordProperty);
        req.Add(AutomationElement.BoundingRectangleProperty);
        req.Add(AutomationElement.RuntimeIdProperty);
        req.Add(AutomationElement.IsValuePatternAvailableProperty);
        req.Add(AutomationElement.IsSelectionItemPatternAvailableProperty);
        req.Add(AutomationElement.IsTogglePatternAvailableProperty);
        req.Add(AutomationElement.IsExpandCollapsePatternAvailableProperty);
        req.Add(AutomationElement.IsInvokePatternAvailableProperty);
        req.Add(SelectionItemPattern.IsSelectedProperty);
        req.Add(TogglePattern.ToggleStateProperty);
        req.Add(ExpandCollapsePattern.ExpandCollapseStateProperty);
        return req;
    }

    static string Fingerprint(int[] runtimeId, string role, string label)
    {
        string rid = runtimeId != null ? String.Join(".", runtimeId) : "";
        string text = window.ToInt64() + "|" + pid + "|" + rid + "|" + role + "|" + label;
        using (var hash = SHA256.Create())
            return "@win" + BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(text)), 0, 10).Replace("-", "");
    }

    static bool Sensitive(string name)
    {
        if (String.IsNullOrEmpty(name)) return false;
        return Regex.IsMatch(name, @"password|passcode|secret|access token|api key|credit card|private key|mật khẩu|one.time code",
                             RegexOptions.IgnoreCase);
    }

    static string CachedLabel(AutomationElement e)
    {
        ControlType ct = e.Cached.ControlType;
        string name = (ct == ControlType.Edit ? e.Cached.AutomationId : e.Cached.Name) ?? "";
        if (name.Length > 100 || Sensitive(name) || name.Contains("@")) return "";
        return name.Trim();
    }

    static string SafeLabel(AutomationElement e)
    {
        try
        {
            var info = e.Current;
            string name = (info.ControlType == ControlType.Edit ? info.AutomationId : info.Name) ?? "";
            if (name.Length > 100 || Sensitive(name) || name.Contains("@")) return "";
            return name.Trim();
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); return ""; }
    }

    static readonly Condition InteractiveCondition = new AndCondition(
        new PropertyCondition(AutomationElement.IsOffscreenProperty, false),
        new PropertyCondition(AutomationElement.IsPasswordProperty, false),
        new OrCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TabItem),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.MenuItem),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.CheckBox),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.RadioButton),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.ComboBox),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.ListItem),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TreeItem),
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Hyperlink)
        )
    );

    static List<AutomationElement> WalkCached(int limit)
    {
        var result = new List<AutomationElement>(Math.Min(limit, 128));
        var req = BuildObserveCacheRequest();
        using (req.Activate())
        {
            var root = AutomationElement.FromHandle(window);
            AutomationElementCollection items;
            try
            {
                items = root.FindAll(TreeScope.Descendants, InteractiveCondition);
            }
            catch (Exception ex) { Trace.WriteLine(ex.Message);
                return Elements(limit);
            }
            int count = Math.Min(items.Count, limit);
            for (int i = 0; i < count; i++)
            {
                var el = items[i];
                try
                {
                    if (el.Cached.IsOffscreen || el.Cached.IsPassword || Sensitive(el.Cached.AutomationId ?? ""))
                        continue;
                    result.Add(el);
                }
                catch (ElementNotAvailableException ex) { Trace.WriteLine(ex.Message); }
            }
        }
        return result;
    }

    static List<AutomationElement> Elements(int limit)
    {
        var root = AutomationElement.FromHandle(window);
        var walker = TreeWalker.ControlViewWalker;
        var list = new List<AutomationElement>(Math.Min(limit, 128));
        var queue = new Queue<AutomationElement>();
        queue.Enqueue(root);
        int seen = 0;
        while (queue.Count > 0 && seen < limit)
        {
            AutomationElement element = null;
            try { element = walker.GetFirstChild(queue.Dequeue()); }
            catch (Exception ex) { Trace.WriteLine(ex.Message); continue; }
            while (element != null && seen++ < limit)
            {
                try
                {
                    var info = element.Current;
                    if (!info.IsOffscreen && !info.IsPassword && !Sensitive(info.AutomationId ?? ""))
                    {
                        if (info.ControlType != ControlType.Document && info.ControlType != ControlType.Text)
                            list.Add(element);
                        if (info.ControlType != ControlType.Edit && info.ControlType != ControlType.Document)
                            queue.Enqueue(element);
                    }
                    element = walker.GetNextSibling(element);
                }
                catch (Exception ex) { Trace.WriteLine(ex.Message); break; }
            }
        }
        return list;
    }

    static string ComputeTreeHash(List<string> sigs)
    {
        sigs.Sort(StringComparer.Ordinal);
        string joined = window.ToInt64() + "|" + pid + "|" + String.Join("\n", sigs);
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(joined))).Replace("-", "").ToLowerInvariant().Substring(0, 16);
    }

    static void Observe(int count, string filter)
    {
        stage = "Reading Windows controls";
        var sw = Stopwatch.StartNew();
        bool useCache = String.IsNullOrEmpty(filter) || filter.Length > 100;
        if (cacheHwnd != window || cachePid != pid)
        {
            ClearElementCache();
            cacheHwnd = window;
            cachePid = pid;
        }
        else if (useCache)
        {
            ElementCache.Clear();
        }

        var nodes = new List<object>();
        var labels = new List<string>();
        var sigs = new List<string>();

        if (useCache)
        {
            foreach (var child in WalkCached(count))
            {
                try
                {
                    string name = CachedLabel(child);
                    if (name.Length == 0) continue;
                    ControlType ct = child.Cached.ControlType;
                    string role = ct.ProgrammaticName;
                    bool tab = ct == ControlType.TabItem;
                    bool combo = ct == ControlType.ComboBox;
                    bool enabled = child.Cached.IsEnabled;
                    int[] rid = child.GetRuntimeId();
                    Rect rect = child.Cached.BoundingRectangle;
                    string refId = Fingerprint(rid, role, name);
                    if (tab || combo || ct == ControlType.Button || ct == ControlType.MenuItem)
                        labels.Add(name);
                    bool? selected = null;
                    if (tab && (bool)child.GetCachedPropertyValue(AutomationElement.IsSelectionItemPatternAvailableProperty))
                    {
                        selected = (bool)child.GetCachedPropertyValue(SelectionItemPattern.IsSelectedProperty);
                    }
                    ElementCache[refId] = new CachedControlEntry {
                        Ref = refId, Hwnd = window, Pid = pid, Role = role,
                        Label = name, RuntimeId = rid, Element = child, Bounds = rect
                    };
                    int[] boundsArr = (!rect.IsEmpty && rect.Width > 0 && rect.Height > 0)
                        ? new[] { (int)rect.X, (int)rect.Y, (int)rect.Width, (int)rect.Height }
                        : new[] { 0, 0, 0, 0 };
                    nodes.Add(new {
                        role = role, sensitive = false, label = name, enabled = enabled,
                        navigation = tab, selected = selected, @ref = refId, bounds = boundsArr
                    });
                    sigs.Add(refId + ":" + enabled + ":" + (selected.HasValue ? selected.Value.ToString() : ""));
                }
                catch (ElementNotAvailableException ex) { Trace.WriteLine(ex.Message); }
            }
        }
        else
        {
            var root = AutomationElement.FromHandle(window);
            var query = new OrCondition(
                new PropertyCondition(AutomationElement.NameProperty, filter, PropertyConditionFlags.IgnoreCase),
                new PropertyCondition(AutomationElement.AutomationIdProperty, filter, PropertyConditionFlags.IgnoreCase));
            var items = root.FindAll(TreeScope.Descendants, query);
            foreach (AutomationElement child in items)
            {
                try
                {
                    var info = child.Current;
                    if (info.IsOffscreen || info.IsPassword || Sensitive(info.AutomationId ?? "") ||
                        info.ControlType == ControlType.Document || info.ControlType == ControlType.Text)
                        continue;
                    string name = SafeLabel(child);
                    if (name.Length == 0) continue;
                    string role = info.ControlType.ProgrammaticName;
                    bool tab = info.ControlType == ControlType.TabItem;
                    int[] rid = child.GetRuntimeId();
                    Rect rect = info.BoundingRectangle;
                    string refId = Fingerprint(rid, role, name);
                    object selection;
                    bool? selected = tab && child.TryGetCurrentPattern(SelectionItemPattern.Pattern, out selection)
                        ? (bool?)((SelectionItemPattern)selection).Current.IsSelected : null;
                    ElementCache[refId] = new CachedControlEntry {
                        Ref = refId, Hwnd = window, Pid = pid, Role = role,
                        Label = name, RuntimeId = rid, Element = child, Bounds = rect
                    };
                    nodes.Add(new {
                        role = role, sensitive = false, label = name, enabled = info.IsEnabled,
                        navigation = tab, selected = selected, @ref = refId
                    });
                    sigs.Add(refId + ":" + info.IsEnabled);
                    labels.Add(name);
                }
                catch (ElementNotAvailableException ex) { Trace.WriteLine(ex.Message); }
            }
        }

        sw.Stop();
        Reply["elements"] = nodes;
        Reply["app"] = app;
        Reply["running_apps"] = new[] { app };
        Reply["tree_hash"] = ComputeTreeHash(sigs);
        Reply["observe_ms"] = Math.Round(sw.Elapsed.TotalMilliseconds, 2);
        Reply["detail"] = app + " · " + nodes.Count + " controls · " + String.Join(", ", labels.Distinct().Take(18));
    }

    static void PointToElement(AutomationElement element)
    {
        var rect = element.Current.BoundingRectangle;
        if (!rect.IsEmpty && rect.Width > 0 && rect.Height > 0)
            PointAt((int)(rect.X + rect.Width / 2), (int)(rect.Y + rect.Height / 2));
    }

    static string QuickWindowVisualHash(int x, int y, int stripHeight)
    {
        try
        {
            RECT wr;
            if (!GetWindowRect(window, out wr)) return "";
            int w = Math.Max(1, Math.Min(1600, wr.Right - wr.Left));
            int h = Math.Max(1, Math.Min(stripHeight, wr.Bottom - wr.Top));
            using (var bmp = new System.Drawing.Bitmap(w, h))
            {
                using (var g = System.Drawing.Graphics.FromImage(bmp))
                {
                    IntPtr hdc = g.GetHdc();
                    bool ok;
                    try { ok = PrintWindow(window, hdc, 2); }
                    finally { g.ReleaseHdc(hdc); }
                    if (!ok) return "";
                }
                var sb = new StringBuilder();
                for (int py = 12; py < h; py += 12)
                    for (int px = 12; px < w; px += 24)
                        sb.Append(bmp.GetPixel(px, py).ToArgb().ToString("X8"));
                using (var sha = SHA256.Create())
                    return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(sb.ToString()))).Replace("-", "").Substring(0, 16);
            }
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); return ""; }
    }

    static string FastStateSignature()
    {
        var sb = new StringBuilder();
        sb.Append(Title(window)).Append('|').Append(GetForegroundWindow().ToInt64()).Append('|');
        try
        {
            var focused = AutomationElement.FocusedElement;
            if (focused != null)
            {
                sb.Append(focused.Current.AutomationId).Append(':').Append(SafeLabel(focused));
            }
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); }
        return sb.ToString();
    }

    static string Layout()
    {
        return String.Join("|", WalkCached(100).Select(e => {
            try { return (e.Cached.AutomationId ?? "") + ":" + CachedLabel(e); }
            catch (Exception ex) { Trace.WriteLine(ex.Message); return ""; }
        }));
    }

    static bool VerifyCachedMatch(CachedControlEntry entry)
    {
        if (entry == null || entry.Hwnd != window || entry.Pid != pid || entry.Element == null) return false;
        try
        {
            var info = entry.Element.Current;
            if (!info.IsEnabled || info.IsPassword || info.IsOffscreen) return false;
            string name = SafeLabel(entry.Element);
            return name.Length > 0 && name == entry.Label;
        }
        catch (ElementNotAvailableException) { return false; }
    }

    static AutomationElement ResolveControl(string target, string label)
    {
        // Fast path: in-process cache hit (<5ms vs 600-3000ms full rescan).
        CachedControlEntry cached;
        if (cacheHwnd == window && cachePid == pid && ElementCache.TryGetValue(target, out cached))
        {
            if (VerifyCachedMatch(cached)) return cached.Element;
            ElementCache.Remove(target);
        }
        // Fallback: single fresh filtered lookup if cache missed or element invalidated.
        var root = AutomationElement.FromHandle(window);
        if (!String.IsNullOrEmpty(label) && label.Length <= 100)
        {
            var query = new OrCondition(
                new PropertyCondition(AutomationElement.NameProperty, label, PropertyConditionFlags.IgnoreCase),
                new PropertyCondition(AutomationElement.AutomationIdProperty, label, PropertyConditionFlags.IgnoreCase));
            var items = root.FindAll(TreeScope.Descendants, query);
            var matched = new List<AutomationElement>();
            foreach (AutomationElement e in items)
            {
                try
                {
                    var info = e.Current;
                    if (info.IsOffscreen || info.IsPassword || Sensitive(info.AutomationId ?? "")) continue;
                    string nm = SafeLabel(e);
                    if (Fingerprint(e.GetRuntimeId(), info.ControlType.ProgrammaticName, nm) == target)
                        matched.Add(e);
                }
                catch (Exception ex) { Trace.WriteLine(ex.Message); }
            }
            if (matched.Count > 1)
            {
                Reply["ambiguous"] = true;
                Require(false, "Duplicate control name; re-observe required.");
            }
            if (matched.Count == 1) return matched[0];
        }
        var scanned = WalkCached(200).Where(e => {
            try { return Fingerprint(e.GetRuntimeId(), e.Cached.ControlType.ProgrammaticName, CachedLabel(e)) == target; }
            catch (Exception ex) { Trace.WriteLine(ex.Message); return false; }
        }).Take(2).ToArray();
        Require(scanned.Length == 1, "Control moved or disappeared.");
        return scanned[0];
    }

    static void ActOnControl(string action, string target, string value, string label)
    {
        stage = "Checking the observed control";
        var item = ResolveControl(target, label);
        string name = SafeLabel(item);
        Require(name.Length > 0 && item.Current.IsEnabled && !item.Current.IsPassword && !item.Current.IsOffscreen,
                "Control is unavailable.");
        CheckWindow();
        SafePointToElement(item, action);
        object p;
        if (action == "double_click" || action == "right_click")
        {
            var rect = item.Current.BoundingRectangle;
            Require(!rect.IsEmpty && rect.Width > 0 && rect.Height > 0, "Control has no clickable bounds.");
            RECT wr;
            Require(GetWindowRect(window, out wr), "Window bounds unavailable.");
            int rx = (int)(rect.X + rect.Width / 2) - wr.Left;
            int ry = (int)(rect.Y + rect.Height / 2) - wr.Top;
            MouseAction("mouse_click", rx + "," + ry, action == "double_click" ? "double" : "right");
            Reply["detail"] = app + " · " + action + " · " + name;
            return;
        }
        if (action == "fill" || action == "type")
        {
            Require(value.Length > 0 && value.Length <= 8192 && !value.Any(c => char.IsControl(c) && c != '\n' && c != '\r' && c != '\t'),
                    "Invalid editor text.");
            if (item.TryGetCurrentPattern(ValuePattern.Pattern, out p))
            {
                var field = (ValuePattern)p;
                Require(!field.Current.IsReadOnly, "Field is read-only.");
                field.SetValue(value);
                Until(() => field.Current.Value == value, "Text did not match after entry.", 2500);
                Reply["observed_value"] = value;
            }
            else
            {
                EnsureForeground();
                item.SetFocus();
                SendUnicodeText(value);
            }
        }
        else if (item.TryGetCurrentPattern(SelectionItemPattern.Pattern, out p))
        {
            var sel = (SelectionItemPattern)p;
            if (sel.Current.IsSelected)
            {
                Reply["noop"] = true;
                Reply["selected"] = true;
                Reply["detail"] = app + " · " + name + " (already selected)";
                return;
            }
            sel.Select();
            Until(() => sel.Current.IsSelected && GetForegroundWindow() == window, "Selection could not be verified.", 2500);
            Reply["selected"] = true;
            Reply["noop"] = false;
        }
        else if (item.TryGetCurrentPattern(TogglePattern.Pattern, out p))
        {
            var toggle = (TogglePattern)p;
            var before = toggle.Current.ToggleState;
            toggle.Toggle();
            Until(() => toggle.Current.ToggleState != before, "Toggle did not change.", 2500);
        }
        else if (item.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out p))
        {
            var exp = (ExpandCollapsePattern)p;
            var before = exp.Current.ExpandCollapseState;
            if (before == ExpandCollapseState.Expanded) exp.Collapse(); else exp.Expand();
            Until(() => exp.Current.ExpandCollapseState != before, "Control did not expand or collapse.", 2500);
        }
        else if (item.TryGetCurrentPattern(InvokePattern.Pattern, out p))
        {
            CheckWindow();
            string prevFast = FastStateSignature();
            string prevShotHash = QuickWindowVisualHash(0, 0, 220);
            bool invoked = false;
            if (!DirectClickWindows.Contains(window))
            {
                try
                {
                    ((InvokePattern)p).Invoke();
                    invoked = true;
                }
                catch (System.ComponentModel.Win32Exception) { DirectClickWindows.Add(window); }
                catch (ElementNotAvailableException ex) { Trace.WriteLine(ex.Message); }
                catch (System.Runtime.InteropServices.COMException) { DirectClickWindows.Add(window); }
            }

            if (!invoked)
            {
                // General fallback for MSAA/Ribbon controls whose Invoke proxy fails without real pointer click.
                var rect = item.Current.BoundingRectangle;
                Require(!rect.IsEmpty && rect.Width > 0 && rect.Height > 0, "Control click fallback has no bounds.");
                RECT wr;
                Require(GetWindowRect(window, out wr), "Window bounds unavailable.");
                int rx = (int)(rect.X + rect.Width / 2) - wr.Left;
                int ry = (int)(rect.Y + rect.Height / 2) - wr.Top;
                MouseAction("mouse_click", rx + "," + ry, "left");
            }
            Until(() => FastStateSignature() != prevFast ||
                        (!String.IsNullOrEmpty(prevShotHash) && QuickWindowVisualHash(0, 0, 220) != prevShotHash),
                  "Invocation sent, but no UI change could be verified.", 1200);
            object selPat;
            if (item.Current.ControlType == ControlType.TabItem && item.TryGetCurrentPattern(SelectionItemPattern.Pattern, out selPat))
            {
                bool isSel = ((SelectionItemPattern)selPat).Current.IsSelected;
                Reply["selected"] = isSel;
                Require(isSel, "Tab selection could not be verified.");
            }
        }
        else throw new InvalidOperationException("This control exposes no supported UI Automation action.");
        Reply["detail"] = app + " · " + name;
    }

    static void TypeInFocusedEditor(string value, bool requireEmpty)
    {
        stage = "Checking the active editor";
        Require(value.Length > 0 && value.Length <= 8192 && !value.Any(c => char.IsControl(c) && c != '\n' && c != '\r' && c != '\t'),
                "Invalid editor text.");
        EnsureForeground();
        var item = AutomationElement.FocusedElement;
        Require(item != null && item.Current.ProcessId == pid && GetForegroundWindow() == window &&
                item.Current.IsEnabled && !item.Current.IsPassword && !item.Current.IsOffscreen &&
                !Sensitive((item.Current.AutomationId ?? "") + " " + (item.Current.Name ?? "")),
                "No safe, focused editor in the selected application.");
        ControlType ct = item.Current.ControlType;
        Require(ct == ControlType.Edit || ct == ControlType.Document || ct == ControlType.ComboBox,
                "Focused control is not an editable field.");
        SafePointToElement(item, "Type");
        object vp;
        if (item.TryGetCurrentPattern(ValuePattern.Pattern, out vp))
        {
            var field = (ValuePattern)vp;
            Require(!field.Current.IsReadOnly, "Focused field is read-only.");
            if (requireEmpty) Require((field.Current.Value ?? "").Length == 0, "Only a blank editor can receive text.");
            field.SetValue(value);
            Until(() => field.Current.Value == value, "The application did not confirm the entered text.", 2500);
            Reply["observed_value"] = value;
        }
        else
        {
            Require(item.Current.HasKeyboardFocus && GetForegroundWindow() == window, "The active editor changed.");
            SendUnicodeText(value);
            object tp;
            if (item.TryGetCurrentPattern(TextPattern.Pattern, out tp))
            {
                var doc = (TextPattern)tp;
                Until(() => (doc.DocumentRange.GetText(32768) ?? "").Contains(value),
                      "The application did not confirm the entered text.", 2500);
            }
        }
        Reply["detail"] = app + " · verified text";
    }

    static void ScrollView(string direction)
    {
        Require(direction == "down" || direction == "up", "Invalid direction.");
        var panels = WalkCached(180)
            .Where(e => {
                try { return (bool)e.GetCurrentPropertyValue(AutomationElement.IsScrollPatternAvailableProperty); }
                catch (Exception ex) { Trace.WriteLine(ex.Message); return false; }
            })
            .Where(e => {
                try { return ((ScrollPattern)e.GetCurrentPattern(ScrollPattern.Pattern)).Current.VerticallyScrollable; }
                catch (Exception ex) { Trace.WriteLine(ex.Message); return false; }
            }).Take(2).ToArray();
        Require(panels.Length == 1, "No unique scrollable region.");
        var panel = (ScrollPattern)panels[0].GetCurrentPattern(ScrollPattern.Pattern);
        var before = panel.Current.VerticalScrollPercent;
        SafePointToElement(panels[0], "Scroll");
        panel.Scroll(ScrollAmount.NoAmount, direction == "up" ? ScrollAmount.LargeDecrement : ScrollAmount.LargeIncrement);
        Until(() => panel.Current.VerticalScrollPercent != before, "The scroll position did not change.", 2000);
    }
}
