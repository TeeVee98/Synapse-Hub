// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

// Separate click-through cursor. It never changes the system cursor position or takes focus.
internal sealed class StudioPointer : Form
{
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams
    {
        get {
            var cp = base.CreateParams;
            cp.ExStyle |= 0x08000000 | 0x00080000 | 0x00000020 | 0x00000080;
            return cp;
        }
    }

    internal StudioPointer()
    {
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        ClientSize = new Size(106, 49);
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
        Point[] arrow = { new Point(2,2), new Point(28,16), new Point(15,19), new Point(10,31) };
        using (var aqua = new SolidBrush(Color.FromArgb(60,236,201)))
        using (var ink = new SolidBrush(Color.FromArgb(10,39,52)))
        using (var rim = new Pen(ink, 3))
        using (var font = new Font("Segoe UI", 9, FontStyle.Bold))
        {
            g.DrawPolygon(rim, arrow);
            g.FillPolygon(aqua, arrow);
            g.FillEllipse(ink, 16,22,24,24);
            g.FillRectangle(ink,28,22,63,24);
            g.FillEllipse(ink,79,22,24,24);
            g.FillEllipse(aqua,24,31,6,6);
            g.DrawString("Synapse",font,Brushes.White,33,25);
        }
    }

    internal void PointAt(int x, int y)
    {
        Location = new Point(x-2,y-2);
        if (!Visible) Show();
        Update();
        Application.DoEvents();
    }
}

internal static partial class WindowsAutomation
{
    static StudioPointer pointer;
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, EnumProc proc, IntPtr param);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr w, StringBuilder text, int max);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr w, out Rectangle r);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr w, ref Point point);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr w);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr w, IntPtr dc);

    static void PointAt(int x, int y)
    {
        if (pointer == null) pointer = new StudioPointer();
        pointer.PointAt(x,y);
    }

    static void Indicate(IntPtr w, int x, int y)
    {
        Point p = new Point(x,y);
        if (ClientToScreen(w, ref p)) PointAt(p.X,p.Y);
    }

    static List<Point[]> Picture(string shape)
    {
        var lines = new List<Point[]>();
        Action<int[]> line = xy => lines.Add(Enumerable.Range(0,xy.Length/2)
            .Select(i=>new Point(xy[2*i],xy[2*i+1])).ToArray());
        Action<int,int,int,int> box = (x,y,w,h) => line(new[]{x,y,x+w,y,x+w,y+h,x,y+h,x,y});
        Action<int,int,int> circle = (cx,cy,r) => lines.Add(Enumerable.Range(0,49)
            .Select(i=>new Point(cx+(int)Math.Round(r*Math.Cos(Math.PI*i/24)),
                                 cy+(int)Math.Round(r*Math.Sin(Math.PI*i/24)))).ToArray());
        switch (shape)
        {
            case "house":
                line(new[]{105,194,310,43,515,194,105,194});
                line(new[]{139,194,139,376,481,376,481,194});
                line(new[]{401,110,401,63,441,63,441,139});
                circle(310,137,24);
                line(new[]{286,137,334,137});
                line(new[]{310,113,310,161});
                box(271,248,78,128);
                circle(332,316,5);
                foreach(int x in new[]{171,379}) {
                    box(x,239,70,65);
                    line(new[]{x+35,239,x+35,304});
                    line(new[]{x,271,x+70,271});
                    line(new[]{x-6,308,x+76,308});
                }
                line(new[]{58,376,562,376});
                line(new[]{271,376,242,410}); line(new[]{349,376,378,410});
                circle(100,80,29);
                for(int i=0;i<8;i++) {
                    double a=i*Math.PI/4;
                    line(new[]{100+(int)(39*Math.Cos(a)),80+(int)(39*Math.Sin(a)),
                               100+(int)(54*Math.Cos(a)),80+(int)(54*Math.Sin(a))});
                }
                break;
            case "circle": circle(310,220,170); break;
            case "square": box(150,60,320,320); break;
            case "triangle": line(new[]{310,34,100,390,520,390,310,34}); break;
            case "star":
                lines.Add(Enumerable.Range(0,11).Select(i => new Point(
                    310+(int)Math.Round((i%2==0?195:80)*Math.Sin(i*Math.PI/5)),
                    220-(int)Math.Round((i%2==0?195:80)*Math.Cos(i*Math.PI/5)))).ToArray());
                break;
            default: throw new InvalidOperationException("Unsupported drawing.");
        }
        return lines;
    }

    static IntPtr Canvas()
    {
        var handles = new List<IntPtr>();
        EnumChildWindows(window, delegate(IntPtr w, IntPtr unused) {
            if (Owner(w)!=pid || !IsWindowVisible(w)) return true;
            var name = new StringBuilder(100);
            GetClassName(w,name,100);
            Rectangle size;
            if (name.ToString()=="MSPaintView" && GetClientRect(w,out size) && size.Width>180 && size.Height>150)
                handles.Add(w);
            return true;
        }, IntPtr.Zero);
        return handles.Count==1 ? handles[0] : IntPtr.Zero;
    }

    [DllImport("gdi32.dll")] static extern bool BitBlt(IntPtr dest,int x,int y,int w,int h,IntPtr src,int sx,int sy,uint op);

    static Bitmap ReadView(IntPtr view)
    {
        Rectangle size;
        Require(GetClientRect(view,out size) && Owner(view)==pid && size.Width>0 && size.Height>0,
                "Cannot read Paint canvas size.");
        var image=new Bitmap(Math.Min(1800,size.Width),Math.Min(1200,size.Height));
        IntPtr source=GetDC(view);
        try {
            using(var target=Graphics.FromImage(image)) {
                IntPtr dc=target.GetHdc();
                try { Require(BitBlt(dc,0,0,image.Width,image.Height,source,0,0,0x00CC0020),"Paint is obscured."); }
                finally { target.ReleaseHdc(dc); }
            }
            return image;
        } catch { image.Dispose(); throw; }
        finally { ReleaseDC(view,source); }
    }

    static Rectangle Paper(IntPtr view)
    {
        using(var image=ReadView(view)) {
            Func<int,int,bool> white=(i,j)=>(image.GetPixel(i,j).ToArgb() & 0xffffff)==0xffffff;
            int x=24,y=24;
            while (x<image.Width-2 && white(x,24)) x+=2;
            while (y<image.Height-2 && white(24,y)) y+=2;
            stage="Paint "+image.Width+"x"+image.Height+" blank area "+x+"x"+y;
            if(x<175 || y<135) return Rectangle.Empty;
            for(int i=24;i<x-5;i+=8)
                for(int j=24;j<y-5;j+=8)
                    if(!white(i,j)) return Rectangle.Empty;
            return new Rectangle(24,24,x-30,y-30);
        }
    }

    static long Coords(Point point) { return (point.Y << 16) | point.X; }

    [DllImport("user32.dll")] static extern IntPtr ChildWindowFromPointEx(IntPtr w,Point p,uint flags);

    static void OpenArtwork(List<Point[]> paths,string shape,string exe)
    {
        stage="Opening the rendered drawing in Paint";
        string file=Path.Combine(Path.GetTempPath(),"Synapse-"+shape+"-"+Guid.NewGuid().ToString("N").Substring(0,12)+".png");
        using(var image=new Bitmap(620,440))
        using(var g=Graphics.FromImage(image))
        using(var outline=new Pen(Color.FromArgb(29,51,76),4))
        {
            g.Clear(Color.White);
            g.SmoothingMode=SmoothingMode.AntiAlias;
            outline.LineJoin=LineJoin.Round;
            outline.StartCap=outline.EndCap=LineCap.Round;
            if(shape=="house") {
                g.FillRectangle(Brushes.LemonChiffon,139,194,342,182);
                g.FillPolygon(Brushes.Coral,paths[0]);
                g.FillPolygon(Brushes.SandyBrown,paths[2]);
                g.FillRectangle(Brushes.Chocolate,271,248,78,128);
                g.FillEllipse(Brushes.Gold,71,51,58,58);
                g.FillEllipse(Brushes.LightSkyBlue,286,113,48,48);
                foreach(int x in new[]{171,379}) g.FillRectangle(Brushes.LightSkyBlue,x,239,70,65);
            }
            foreach(var path in paths) g.DrawLines(outline,path);
            using(var stream=new FileStream(file,FileMode.CreateNew,FileAccess.Write)) {
                image.Save(stream,System.Drawing.Imaging.ImageFormat.Png);
            }
        }
        OpenImage(file,exe,shape);
    }

    static void OpenImage(string file,string exe,string description)
    {
        var existing=SnapshotWindows();
        using(var launched=Process.Start(new ProcessStartInfo(exe,"\""+file+"\""){UseShellExecute=false})) {
            int next=launched.Id;
            Until(()=> (window=FindApp("mspaint",next,Path.GetFileNameWithoutExtension(file),existing))!=IntPtr.Zero,
                  "Paint did not confirm the drawing file.");
            pid=Owner(window);
            CheckWindow();
            Indicate(window,72,54);
        }
        Reply["detail"]="Paint · "+description+" · PNG · "+file;
    }

    static void Draw(string shape, string exe)
    {
        var paths=Picture(shape);
        stage="Reading Paint canvas";
        IntPtr view=IntPtr.Zero;
        Rectangle area=Rectangle.Empty;
        if(!SpinWait.SpinUntil(()=> (view=Canvas())!=IntPtr.Zero,1200) ||
           !SpinWait.SpinUntil(()=> !(area=Paper(view)).IsEmpty,1200)) {
            OpenArtwork(paths,shape,exe);
            return;
        }
        while(true) {
            var child=ChildWindowFromPointEx(view,new Point(40,40),7);
            if(child==view || child==IntPtr.Zero) break;
            Require(Owner(child)==pid,"Unexpected Paint canvas owner.");
            view=child;
            area=Paper(view);
            Require(!area.IsEmpty,"The drawing area is unavailable.");
        }
        double scale=Math.Min(area.Width/620.0,area.Height/440.0);
        Func<Point,Point> map=p=>new Point(area.Left+area.Width/2+(int)Math.Round((p.X-310)*scale),
                                           area.Top+area.Height/2+(int)Math.Round((p.Y-220)*scale));
        Point origin=Point.Empty;
        Require(ClientToScreen(view,ref origin),"Canvas moved.");
        var samples=new List<Point>();
        stage="Drawing in Paint";
        var clock=Stopwatch.StartNew();
        long nextFrame=0;
        foreach(var path in paths) {
            Point p=map(path[0]);
            CheckWindow();
            Point current=Point.Empty;
            Require(Owner(view)==pid && ClientToScreen(view,ref current) && current==origin,
                    "Paint moved. Run again on a new canvas.");
            PointAt(origin.X+p.X,origin.Y+p.Y);
            Send(view,0x0200,0,Coords(p));
            Send(view,0x0201,1,Coords(p));
            try {
                for(int i=1;i<path.Length;i++) {
                    Point from=p,to=map(path[i]);
                    int dx=to.X-p.X,dy=to.Y-p.Y;
                    int steps=Math.Max(1,(int)Math.Ceiling(Math.Sqrt(dx*dx+dy*dy)/28));
                    for(int k=1;k<=steps;k++) {
                        p=new Point(from.X+dx*k/steps,from.Y+dy*k/steps);
                        Require(area.Contains(p),"Calculated stroke outside canvas.");
                        if(k==steps || k==(steps+1)/2) samples.Add(p);
                        Send(view,0x0200,1,Coords(p));
                        if (clock.ElapsedMilliseconds>=nextFrame) {
                            PointAt(origin.X+p.X,origin.Y+p.Y);
                            nextFrame=clock.ElapsedMilliseconds+16;
                        }
                    }
                }
            } finally { Send(view,0x0202,0,Coords(p)); }
            if(path==paths[0]) {
                pointer.Hide();
                if(!SpinWait.SpinUntil(delegate {
                    using(var image=ReadView(view))
                        return samples.Any(q=>image.GetPixel(q.X,q.Y).GetBrightness()<0.75f);
                },350)) {
                    OpenArtwork(paths,shape,exe);
                    return;
                }
            }
        }
        pointer.Hide();
        stage="Verifying Paint strokes";
        int hits=0;
        Until(delegate {
            hits=0;
            using(var image=ReadView(view)) {
                foreach(Point p in samples) {
                    bool ink=false;
                    for(int x=p.X-2;x<=p.X+2 && !ink;x++)
                        for(int y=p.Y-2;y<=p.Y+2;y++)
                            if(image.GetPixel(x,y).GetBrightness()<0.75f) { ink=true; break; }
                    if(ink) hits++;
                }
            }
            return hits*100 >= samples.Count*88;
        },"Paint did not confirm enough stroke points.");
        Reply["detail"]="Paint · "+shape+" · "+hits+"/"+samples.Count+" points";
    }
}
