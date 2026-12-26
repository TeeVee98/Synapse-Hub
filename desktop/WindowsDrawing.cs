// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

// Separate click-through overlay cursor running on its own STA UI thread.
// Never steals focus, never blocks user mouse input, and auto-hides when idle.
internal sealed class StudioPointer : Form
{
    internal string StatusText = "Synapse";
    internal int RippleRadius;
    internal Rectangle HighlightBounds = Rectangle.Empty;

    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams
    {
        get
        {
            var cp = base.CreateParams;
            // WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
            cp.ExStyle |= 0x08000000 | 0x00080000 | 0x00000020 | 0x00000080;
            return cp;
        }
    }

    internal StudioPointer()
    {
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        ClientSize = new Size(190, 60);
        ShowInTaskbar = false;
        TopMost = true;
        BackColor = TransparencyKey = Color.Fuchsia;
        DoubleBuffered = true;
        AutoScaleMode = AutoScaleMode.None;
        Name = "SynapsePointer";
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        if (RippleRadius > 0)
        {
            using (var ring = new Pen(Color.FromArgb(81, 240, 206), 2.5f))
            {
                int r = RippleRadius;
                g.DrawEllipse(ring, Math.Max(1, 14 - r), Math.Max(1, 14 - r), r * 2, r * 2);
            }
        }
        Point[] arrow = { new Point(2, 2), new Point(26, 15), new Point(14, 18), new Point(9, 30) };
        string label = String.IsNullOrEmpty(StatusText) ? "Synapse" : StatusText;
        if (label.Length > 20) label = label.Substring(0, 20);
        using (var aqua = new SolidBrush(Color.FromArgb(81, 240, 206)))
        using (var ink = new SolidBrush(Color.FromArgb(20, 33, 46)))
        using (var rim = new Pen(ink, 2.5f))
        using (var font = new Font("Segoe UI", 8.5f, FontStyle.Bold))
        {
            g.DrawPolygon(rim, arrow);
            g.FillPolygon(aqua, arrow);
            SizeF textSize = g.MeasureString(label, font);
            int pillW = Math.Min(156, Math.Max(70, (int)Math.Ceiling(textSize.Width) + 24));
            g.FillEllipse(ink, 15, 24, 22, 22);
            g.FillRectangle(ink, 26, 24, pillW - 22, 22);
            g.FillEllipse(ink, 15 + pillW - 22, 24, 22, 22);
            g.FillEllipse(aqua, 22, 32, 6, 6);
            g.DrawString(label, font, Brushes.White, 32, 27);
        }
    }

    internal void PointAt(int x, int y)
    {
        Location = new Point(x - 2, y - 2);
        if (!Visible) Show();
        Invalidate();
    }
}

internal sealed class HighlightForm : Form
{
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams
    {
        get
        {
            var cp = base.CreateParams;
            cp.ExStyle |= 0x08000000 | 0x00080000 | 0x00000020 | 0x00000080;
            return cp;
        }
    }

    internal HighlightForm()
    {
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        ShowInTaskbar = false;
        TopMost = true;
        BackColor = TransparencyKey = Color.Fuchsia;
        DoubleBuffered = true;
        AutoScaleMode = AutoScaleMode.None;
        Name = "SynapseHighlight";
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        using (var pen = new Pen(Color.FromArgb(81, 240, 206), 3))
        {
            e.Graphics.DrawRectangle(pen, 1, 1, Math.Max(2, ClientSize.Width - 3), Math.Max(2, ClientSize.Height - 3));
        }
    }
}

internal sealed class PointerOverlayController : IDisposable
{
    Thread thread;
    readonly ManualResetEventSlim ready = new ManualResetEventSlim(false);
    StudioPointer cursor;
    HighlightForm highlight;
    System.Windows.Forms.Timer animTimer;
    int curX, curY, targetX, targetY;
    long lastUpdateMs;
    readonly Stopwatch clock = Stopwatch.StartNew();
    volatile bool disposed;

    void EnsureStarted()
    {
        if (disposed || thread != null) return;
        lock (this)
        {
            if (disposed || thread != null) return;
            thread = new Thread(RunLoop);
            thread.IsBackground = true;
            thread.SetApartmentState(ApartmentState.STA);
            thread.Start();
        }
        ready.Wait(600);
    }

    void RunLoop()
    {
        try
        {
            cursor = new StudioPointer();
            highlight = new HighlightForm();
            var _force1 = cursor.Handle;
            var _force2 = highlight.Handle;
            animTimer = new System.Windows.Forms.Timer();
            animTimer.Interval = 16;
            animTimer.Tick += OnTick;
            animTimer.Start();
            ready.Set();
            Application.Run();
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message);
            ready.Set();
        }
        finally
        {
            if (animTimer != null) { animTimer.Stop(); animTimer.Dispose(); }
            if (highlight != null) highlight.Dispose();
            if (cursor != null) cursor.Dispose();
        }
    }

    void OnTick(object sender, EventArgs e)
    {
        if (cursor == null || cursor.IsDisposed) return;
        if (cursor.Visible)
        {
            int dx = targetX - curX;
            int dy = targetY - curY;
            if (Math.Abs(dx) > 1 || Math.Abs(dy) > 1)
            {
                curX += (int)Math.Round(dx * 0.45);
                curY += (int)Math.Round(dy * 0.45);
                cursor.Location = new Point(curX - 2, curY - 2);
            }
            if (cursor.RippleRadius > 0)
            {
                cursor.RippleRadius = cursor.RippleRadius >= 18 ? 0 : cursor.RippleRadius + 3;
                cursor.Invalidate();
            }
            if (clock.ElapsedMilliseconds - lastUpdateMs > 4000)
            {
                cursor.Hide();
                if (highlight != null && highlight.Visible) highlight.Hide();
            }
        }
    }

    void Dispatch(Action action)
    {
        EnsureStarted();
        if (disposed || cursor == null || cursor.IsDisposed || !cursor.IsHandleCreated) return;
        try { cursor.BeginInvoke(action); }
        catch (Exception ex) { Trace.WriteLine(ex.Message); }
    }

    internal void MoveTo(int x, int y, string label)
    {
        Dispatch(delegate {
            if (!cursor.Visible) { curX = x; curY = y; }
            targetX = x;
            targetY = y;
            cursor.StatusText = String.IsNullOrEmpty(label) ? "Synapse" : "Synapse · " + label;
            lastUpdateMs = clock.ElapsedMilliseconds;
            cursor.PointAt(curX, curY);
        });
    }

    internal void ShowClick(int x, int y, string label)
    {
        Dispatch(delegate {
            curX = targetX = x;
            curY = targetY = y;
            cursor.StatusText = "Synapse · " + (String.IsNullOrEmpty(label) ? "Click" : label);
            cursor.RippleRadius = 4;
            lastUpdateMs = clock.ElapsedMilliseconds;
            cursor.PointAt(x, y);
        });
    }

    internal void ShowDrag(int x1, int y1, int x2, int y2)
    {
        Dispatch(delegate {
            curX = x1; curY = y1;
            targetX = x2; targetY = y2;
            cursor.StatusText = "Synapse · Drag";
            lastUpdateMs = clock.ElapsedMilliseconds;
            cursor.PointAt(x1, y1);
        });
    }

    internal void HighlightRect(Rectangle rect)
    {
        Dispatch(delegate {
            if (highlight == null || highlight.IsDisposed) return;
            if (rect.IsEmpty || rect.Width <= 4 || rect.Height <= 4) { highlight.Hide(); return; }
            highlight.Location = rect.Location;
            highlight.ClientSize = rect.Size;
            lastUpdateMs = clock.ElapsedMilliseconds;
            if (!highlight.Visible) highlight.Show();
            highlight.Invalidate();
        });
    }

    internal void Hide()
    {
        if (thread == null || cursor == null || cursor.IsDisposed || !cursor.IsHandleCreated) return;
        try
        {
            cursor.BeginInvoke((Action)delegate {
                if (cursor != null && !cursor.IsDisposed) cursor.Hide();
                if (highlight != null && !highlight.IsDisposed) highlight.Hide();
            });
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); }
    }

    public void Dispose()
    {
        if (disposed) return;
        disposed = true;
        try
        {
            if (cursor != null && !cursor.IsDisposed && cursor.IsHandleCreated)
            {
                cursor.BeginInvoke((Action)delegate { Application.ExitThread(); });
            }
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); }
        if (thread != null) thread.Join(400);
        ready.Dispose();
    }
}

internal static partial class WindowsAutomation
{
    static PointerOverlayController overlay;
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, EnumProc proc, IntPtr param);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr w, StringBuilder text, int max);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr w, out Rectangle r);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr w, ref Point point);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr w);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr w, IntPtr dc);
    [DllImport("gdi32.dll")] static extern bool BitBlt(IntPtr dest, int x, int y, int w, int h, IntPtr src, int sx, int sy, uint op);
    [DllImport("user32.dll")] static extern IntPtr ChildWindowFromPointEx(IntPtr w, Point p, uint flags);

    static PointerOverlayController EnsureOverlay()
    {
        if (overlay == null) overlay = new PointerOverlayController();
        return overlay;
    }

    static void PointAt(int x, int y)
    {
        EnsureOverlay().MoveTo(x, y, "");
    }

    static void PointAtLabeled(int x, int y, string label)
    {
        EnsureOverlay().MoveTo(x, y, label);
    }

    static void ShowOverlayClick(int x, int y, string label)
    {
        EnsureOverlay().ShowClick(x, y, label);
    }

    static void ShowOverlayDrag(int x1, int y1, int x2, int y2)
    {
        EnsureOverlay().ShowDrag(x1, y1, x2, y2);
    }

    static void HighlightElementRect(Rectangle rect)
    {
        EnsureOverlay().HighlightRect(rect);
    }

    static void HideOverlay()
    {
        if (overlay != null) overlay.Hide();
    }

    static void DisposeOverlay()
    {
        if (overlay != null)
        {
            overlay.Dispose();
            overlay = null;
        }
    }

    static void Indicate(IntPtr w, int x, int y)
    {
        Point p = new Point(x, y);
        if (ClientToScreen(w, ref p)) PointAt(p.X, p.Y);
    }

    static List<Point[]> Picture(string shape)
    {
        var lines = new List<Point[]>();
        Action<int[]> line = xy => lines.Add(Enumerable.Range(0, xy.Length / 2)
            .Select(i => new Point(xy[2 * i], xy[2 * i + 1])).ToArray());
        Action<int, int, int, int> box = (x, y, w, h) => line(new[] { x, y, x + w, y, x + w, y + h, x, y + h, x, y });
        Action<int, int, int> circle = (cx, cy, r) => lines.Add(Enumerable.Range(0, 49)
            .Select(i => new Point(cx + (int)Math.Round(r * Math.Cos(Math.PI * i / 24)),
                                   cy + (int)Math.Round(r * Math.Sin(Math.PI * i / 24)))).ToArray());
        switch (shape)
        {
            case "house":
                line(new[] { 105, 194, 310, 43, 515, 194, 105, 194 });
                line(new[] { 139, 194, 139, 376, 481, 376, 481, 194 });
                line(new[] { 401, 110, 401, 63, 441, 63, 441, 139 });
                circle(310, 137, 24);
                line(new[] { 286, 137, 334, 137 });
                line(new[] { 310, 113, 310, 161 });
                box(271, 248, 78, 128);
                circle(332, 316, 5);
                foreach (int x in new[] { 171, 379 })
                {
                    box(x, 239, 70, 65);
                    line(new[] { x + 35, 239, x + 35, 304 });
                    line(new[] { x, 271, x + 70, 271 });
                    line(new[] { x - 6, 308, x + 76, 308 });
                }
                line(new[] { 58, 376, 562, 376 });
                line(new[] { 271, 376, 242, 410 });
                line(new[] { 349, 376, 378, 410 });
                circle(100, 80, 29);
                for (int i = 0; i < 8; i++)
                {
                    double a = i * Math.PI / 4;
                    line(new[] { 100 + (int)(39 * Math.Cos(a)), 80 + (int)(39 * Math.Sin(a)),
                                 100 + (int)(54 * Math.Cos(a)), 80 + (int)(54 * Math.Sin(a)) });
                }
                break;
            case "circle": circle(310, 220, 170); break;
            case "square": box(150, 60, 320, 320); break;
            case "triangle": line(new[] { 310, 34, 100, 390, 520, 390, 310, 34 }); break;
            case "star":
                lines.Add(Enumerable.Range(0, 11).Select(i => new Point(
                    310 + (int)Math.Round((i % 2 == 0 ? 195 : 80) * Math.Sin(i * Math.PI / 5)),
                    220 - (int)Math.Round((i % 2 == 0 ? 195 : 80) * Math.Cos(i * Math.PI / 5)))).ToArray());
                break;
            default: throw new InvalidOperationException("Unsupported drawing.");
        }
        return lines;
    }

    static IntPtr Canvas()
    {
        var handles = new List<IntPtr>();
        EnumChildWindows(window, delegate(IntPtr w, IntPtr unused) {
            if (Owner(w) != pid || !IsWindowVisible(w)) return true;
            var name = new StringBuilder(100);
            GetClassName(w, name, 100);
            Rectangle size;
            if (name.ToString() == "MSPaintView" && GetClientRect(w, out size) && size.Width > 180 && size.Height > 150)
                handles.Add(w);
            return true;
        }, IntPtr.Zero);
        return handles.Count == 1 ? handles[0] : IntPtr.Zero;
    }

    static Bitmap ReadView(IntPtr view)
    {
        Rectangle size;
        Require(GetClientRect(view, out size) && Owner(view) == pid && size.Width > 0 && size.Height > 0,
                "Cannot read canvas size.");
        var image = new Bitmap(Math.Min(1800, size.Width), Math.Min(1200, size.Height));
        IntPtr source = GetDC(view);
        try
        {
            using (var target = Graphics.FromImage(image))
            {
                IntPtr dc = target.GetHdc();
                try { Require(BitBlt(dc, 0, 0, image.Width, image.Height, source, 0, 0, 0x00CC0020), "Canvas is obscured."); }
                finally { target.ReleaseHdc(dc); }
            }
            return image;
        }
        catch (Exception ex) { Trace.WriteLine(ex.Message); image.Dispose(); throw; }
        finally { ReleaseDC(view, source); }
    }

    static Rectangle Paper(IntPtr view)
    {
        using (var image = ReadView(view))
        {
            Func<int, int, bool> white = (i, j) => (image.GetPixel(i, j).ToArgb() & 0xffffff) == 0xffffff;
            int x = 24, y = 24;
            while (x < image.Width - 2 && white(x, 24)) x += 2;
            while (y < image.Height - 2 && white(24, y)) y += 2;
            stage = "Canvas " + image.Width + "x" + image.Height + " blank area " + x + "x" + y;
            if (x < 175 || y < 135) return Rectangle.Empty;
            for (int i = 24; i < x - 5; i += 8)
                for (int j = 24; j < y - 5; j += 8)
                    if (!white(i, j)) return Rectangle.Empty;
            return new Rectangle(24, 24, x - 30, y - 30);
        }
    }

    static long Coords(Point point) { return (point.Y << 16) | point.X; }

    static bool CheckHumanMouseMoved(POINT baseline)
    {
        POINT now;
        if (!GetCursorPos(out now)) return false;
        return Math.Abs(now.X - baseline.X) > 30 || Math.Abs(now.Y - baseline.Y) > 30;
    }

    static void OpenArtwork(List<Point[]> paths, string shape, string exe)
    {
        stage = "Opening the rendered drawing in Paint";
        string file = Path.Combine(Path.GetTempPath(), "Synapse-" + shape + "-" + Guid.NewGuid().ToString("N").Substring(0, 12) + ".png");
        using (var image = new Bitmap(620, 440))
        using (var g = Graphics.FromImage(image))
        using (var outline = new Pen(Color.FromArgb(29, 51, 76), 4))
        {
            g.Clear(Color.White);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            outline.LineJoin = LineJoin.Round;
            outline.StartCap = outline.EndCap = LineCap.Round;
            if (shape == "house")
            {
                g.FillRectangle(Brushes.LemonChiffon, 139, 194, 342, 182);
                g.FillPolygon(Brushes.Coral, paths[0]);
                g.FillPolygon(Brushes.SandyBrown, paths[2]);
                g.FillRectangle(Brushes.Chocolate, 271, 248, 78, 128);
                g.FillEllipse(Brushes.Gold, 71, 51, 58, 58);
                g.FillEllipse(Brushes.LightSkyBlue, 286, 113, 48, 48);
                foreach (int x in new[] { 171, 379 }) g.FillRectangle(Brushes.LightSkyBlue, x, 239, 70, 65);
            }
            foreach (var path in paths) g.DrawLines(outline, path);
            using (var stream = new FileStream(file, FileMode.CreateNew, FileAccess.Write))
            {
                image.Save(stream, System.Drawing.Imaging.ImageFormat.Png);
            }
        }
        OpenImage(file, exe, shape, "file_render");
    }

    static void OpenImage(string file, string exe, string description, string modeLabel)
    {
        var existing = SnapshotWindows();
        using (var launched = Process.Start(new ProcessStartInfo(exe, "\"" + file + "\"") { UseShellExecute = false }))
        {
            int next = launched.Id;
            Until(() => (window = FindApp("mspaint", next, Path.GetFileNameWithoutExtension(file), existing)) != IntPtr.Zero,
                  "Paint did not confirm the drawing file.");
            pid = Owner(window);
            CheckWindow();
            Indicate(window, 72, 54);
        }
        Reply["mode"] = modeLabel;
        Reply["detail"] = "Paint · " + description + " · " + modeLabel + " · PNG · " + file;
    }

    static void DrawStrokes(string strokesJson)
    {
        stage = "Reading drawing strokes";
        var raw = Json.Deserialize<List<object>>(strokesJson);
        Require(raw != null && raw.Count >= 1 && raw.Count <= 200, "draw_strokes requires 1-200 polyline strokes.");
        IntPtr view = Canvas();
        if (view == IntPtr.Zero) view = window;
        Rectangle area = Paper(view);
        if (area.IsEmpty)
        {
            Rectangle client;
            Require(GetClientRect(view, out client) && client.Width > 120 && client.Height > 120,
                    "Canvas area is unavailable.");
            area = new Rectangle(24, 24, client.Width - 48, client.Height - 48);
        }
        else
        {
            while (true)
            {
                var child = ChildWindowFromPointEx(view, new Point(40, 40), 7);
                if (child == view || child == IntPtr.Zero) break;
                Require(Owner(child) == pid, "Unexpected canvas owner.");
                view = child;
                Rectangle inner = Paper(view);
                if (!inner.IsEmpty) area = inner;
            }
        }
        Point origin = Point.Empty;
        Require(ClientToScreen(view, ref origin), "Canvas moved.");
        POINT initialMouse;
        GetCursorPos(out initialMouse);
        var samples = new List<Point>();
        stage = "Drawing strokes on canvas";
        foreach (object entry in raw)
        {
            var ptsObj = entry as System.Collections.IList;
            if (ptsObj == null || ptsObj.Count < 2) continue;
            var pts = new List<Point>(ptsObj.Count);
            foreach (object pObj in ptsObj)
            {
                var xy = pObj as System.Collections.IList;
                Require(xy != null && xy.Count >= 2, "Each stroke point must be [x, y].");
                double nx = Math.Max(0.0, Math.Min(1000.0, Convert.ToDouble(xy[0])));
                double ny = Math.Max(0.0, Math.Min(1000.0, Convert.ToDouble(xy[1])));
                pts.Add(new Point(
                    area.Left + (int)Math.Round(nx / 1000.0 * Math.Max(1, area.Width - 1)),
                    area.Top + (int)Math.Round(ny / 1000.0 * Math.Max(1, area.Height - 1))
                ));
            }
            if (CheckHumanMouseMoved(initialMouse))
            {
                HideOverlay();
                Reply["human_interference"] = true;
                throw new InvalidOperationException("Paused: user mouse movement detected.");
            }
            Point p = pts[0];
            PointAtLabeled(origin.X + p.X, origin.Y + p.Y, "Draw");
            Send(view, 0x0200, 0, Coords(p));
            Send(view, 0x0201, 1, Coords(p));
            try
            {
                for (int i = 1; i < pts.Count; i++)
                {
                    Point from = p, to = pts[i];
                    int dx = to.X - from.X, dy = to.Y - from.Y;
                    int steps = Math.Max(1, (int)Math.Ceiling(Math.Sqrt(dx * dx + dy * dy) / 24.0));
                    for (int k = 1; k <= steps; k++)
                    {
                        if (CheckHumanMouseMoved(initialMouse))
                        {
                            HideOverlay();
                            Reply["human_interference"] = true;
                            throw new InvalidOperationException("Paused: user mouse movement detected.");
                        }
                        p = new Point(from.X + dx * k / steps, from.Y + dy * k / steps);
                        if (k == steps || k == (steps + 1) / 2) samples.Add(p);
                        Send(view, 0x0200, 1, Coords(p));
                        PointAtLabeled(origin.X + p.X, origin.Y + p.Y, "Draw");
                    }
                }
            }
            finally { Send(view, 0x0202, 0, Coords(p)); }
        }
        HideOverlay();
        Require(samples.Count > 0, "No valid drawable stroke points were provided.");
        int hits = 0;
        using (var image = ReadView(view))
        {
            foreach (Point pt in samples)
            {
                bool ink = false;
                for (int x = Math.Max(0, pt.X - 3); x <= Math.Min(image.Width - 1, pt.X + 3) && !ink; x++)
                    for (int y = Math.Max(0, pt.Y - 3); y <= Math.Min(image.Height - 1, pt.Y + 3); y++)
                        if (image.GetPixel(x, y).GetBrightness() < 0.85f) { ink = true; break; }
                if (ink) hits++;
            }
        }
        Require(hits * 100 >= samples.Count * 70, "Canvas did not confirm enough drawn stroke points (" + hits + "/" + samples.Count + ").");
        Reply["mode"] = "direct_canvas";
        Reply["hits"] = hits;
        Reply["samples"] = samples.Count;
        Reply["detail"] = app + " · direct_canvas · " + hits + "/" + samples.Count + " points";
    }

    static void Draw(string shape, string exe)
    {
        var paths = Picture(shape);
        stage = "Reading Paint canvas";
        IntPtr view = IntPtr.Zero;
        Rectangle area = Rectangle.Empty;
        if (!SpinWait.SpinUntil(() => (view = Canvas()) != IntPtr.Zero, 1200) ||
            !SpinWait.SpinUntil(() => !(area = Paper(view)).IsEmpty, 1200))
        {
            OpenArtwork(paths, shape, exe);
            return;
        }
        while (true)
        {
            var child = ChildWindowFromPointEx(view, new Point(40, 40), 7);
            if (child == view || child == IntPtr.Zero) break;
            Require(Owner(child) == pid, "Unexpected Paint canvas owner.");
            view = child;
            area = Paper(view);
            Require(!area.IsEmpty, "The drawing area is unavailable.");
        }
        double scale = Math.Min(area.Width / 620.0, area.Height / 440.0);
        Func<Point, Point> map = p => new Point(area.Left + area.Width / 2 + (int)Math.Round((p.X - 310) * scale),
                                                 area.Top + area.Height / 2 + (int)Math.Round((p.Y - 220) * scale));
        Point origin = Point.Empty;
        Require(ClientToScreen(view, ref origin), "Canvas moved.");
        POINT initialMouse;
        GetCursorPos(out initialMouse);
        var samples = new List<Point>();
        stage = "Drawing in Paint";
        var clock = Stopwatch.StartNew();
        long nextFrame = 0;
        foreach (var path in paths)
        {
            if (CheckHumanMouseMoved(initialMouse))
            {
                HideOverlay();
                Reply["human_interference"] = true;
                throw new InvalidOperationException("Paused: user mouse movement detected.");
            }
            Point p = map(path[0]);
            CheckWindow();
            Point current = Point.Empty;
            Require(Owner(view) == pid && ClientToScreen(view, ref current) && current == origin,
                    "Paint moved. Run again on a new canvas.");
            PointAtLabeled(origin.X + p.X, origin.Y + p.Y, "Draw");
            Send(view, 0x0200, 0, Coords(p));
            Send(view, 0x0201, 1, Coords(p));
            try
            {
                for (int i = 1; i < path.Length; i++)
                {
                    Point from = p, to = map(path[i]);
                    int dx = to.X - p.X, dy = to.Y - p.Y;
                    int steps = Math.Max(1, (int)Math.Ceiling(Math.Sqrt(dx * dx + dy * dy) / 28));
                    for (int k = 1; k <= steps; k++)
                    {
                        if (CheckHumanMouseMoved(initialMouse))
                        {
                            HideOverlay();
                            Reply["human_interference"] = true;
                            throw new InvalidOperationException("Paused: user mouse movement detected.");
                        }
                        p = new Point(from.X + dx * k / steps, from.Y + dy * k / steps);
                        Require(area.Contains(p), "Calculated stroke outside canvas.");
                        if (k == steps || k == (steps + 1) / 2) samples.Add(p);
                        Send(view, 0x0200, 1, Coords(p));
                        if (clock.ElapsedMilliseconds >= nextFrame)
                        {
                            PointAtLabeled(origin.X + p.X, origin.Y + p.Y, "Draw");
                            nextFrame = clock.ElapsedMilliseconds + 16;
                        }
                    }
                }
            }
            finally { Send(view, 0x0202, 0, Coords(p)); }
            if (path == paths[0])
            {
                HideOverlay();
                if (!SpinWait.SpinUntil(delegate {
                    using (var image = ReadView(view))
                        return samples.Any(q => image.GetPixel(q.X, q.Y).GetBrightness() < 0.75f);
                }, 350))
                {
                    OpenArtwork(paths, shape, exe);
                    return;
                }
            }
        }
        HideOverlay();
        stage = "Verifying Paint strokes";
        int hits = 0;
        Until(delegate {
            hits = 0;
            using (var image = ReadView(view))
            {
                foreach (Point pt in samples)
                {
                    bool ink = false;
                    for (int x = pt.X - 2; x <= pt.X + 2 && !ink; x++)
                        for (int y = pt.Y - 2; y <= pt.Y + 2; y++)
                            if (image.GetPixel(x, y).GetBrightness() < 0.75f) { ink = true; break; }
                    if (ink) hits++;
                }
            }
            return hits * 100 >= samples.Count * 88;
        }, "Paint did not confirm enough stroke points.", 1500);
        Reply["mode"] = "direct_canvas";
        Reply["detail"] = "Paint · " + shape + " · direct_canvas · " + hits + "/" + samples.Count + " points";
    }
}
