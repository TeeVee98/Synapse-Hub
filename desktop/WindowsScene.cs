// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
// SPDX-License-Identifier: MIT
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

internal static partial class WindowsAutomation
{
    static Color Ink(string name)
    {
        Require(Regex.IsMatch(name,@"\A#[A-Fa-f0-9]{6}\z"),"Invalid color.");
        return ColorTranslator.FromHtml(name);
    }

    static int Coord(string value)
    {
        Require(Regex.IsMatch(value,@"\A[0-9]{1,3}\z"),"Invalid coordinate.");
        return Int32.Parse(value);
    }

    static void Primitive(Graphics g,string command)
    {
        string[] args=command.Split(' ');
        Require(args.Length>=5 && !command.Any(Char.IsControl),"Invalid shape.");
        string kind=args[0];
        using(var brush=new SolidBrush(Ink(args[1]))) {
            if(kind=="grid") {
                Require(args.Length==8,"Invalid grid.");
                int left=Coord(args[3]),top=Coord(args[4]),cell=Coord(args[5]),cols=Coord(args[6]),rows=Coord(args[7]);
                Require(cell>=8 && cell<=160 && cols>=1 && cols<=32 && rows>=1 && rows<=32 &&
                        left+cell*cols<=800 && top+cell*rows<=600,"Grid outside canvas.");
                using(var other=new SolidBrush(Ink(args[2])))
                    for(int r=0;r<rows;r++)
                        for(int c=0;c<cols;c++)
                            g.FillRectangle((r+c)%2==0?brush:other,left+c*cell,top+r*cell,cell,cell);
                return;
            }
            int x=Coord(args[2]),y=Coord(args[3]),size=Coord(args[4]);
            if(kind=="row" || kind=="text") {
                string label=String.Join(" ",args.Skip(5));
                bool row=kind=="row";
                Require(label.Trim().Length>0 && label.Length<=80 && size>=8 && size<=(row?160:80) &&
                        x<800 && y+size<=600 && (!row || x+size*label.Length<=800),"Invalid text.");
                using(var font=new Font(row?"Segoe UI Symbol":"Segoe UI",row?size*0.77f:size,FontStyle.Regular,GraphicsUnit.Pixel))
                using(var layout=new StringFormat{Alignment=StringAlignment.Center,LineAlignment=StringAlignment.Center}) {
                    if(row) {
                        for(int i=0;i<label.Length;i++) {
                            if(label[i]=='_') continue;
                            string symbol=label[i].ToString();
                            float cx=x+(i+0.5f)*size,cy=y+size*0.5f;
                            using(var path=new GraphicsPath()) {
                                path.AddString(symbol,font.FontFamily,0,font.Size,new PointF(cx,cy),layout);
                                var bounds=path.GetBounds();
                                using(var shift=new Matrix()) {
                                    shift.Translate(cx-bounds.Left-bounds.Width/2,cy-bounds.Top-bounds.Height/2);
                                    path.Transform(shift);
                                }
                                using(var edge=new Pen(brush.Color.GetBrightness()>0.55f ? Color.FromArgb(34,38,46) :
                                        Color.FromArgb(220,255,249,224),Math.Max(1f,size*0.032f))) {
                                    edge.LineJoin=LineJoin.Round;
                                    g.DrawPath(edge,path);
                                    g.FillPath(brush,path);
                                }
                            }
                        }
                    } else g.DrawString(label,font,brush,x,y,StringFormat.GenericTypographic);
                }
                return;
            }
            if(kind=="circle") {
                Require(args.Length==5 && size>0 && x>=size && y>=size && x+size<=800 && y+size<=600,"Invalid circle.");
                g.FillEllipse(brush,x-size,y-size,2*size,2*size);
                return;
            }
            Require(args.Length>=6,"Incomplete primitive.");
            int last=Coord(args[5]);
            if(kind=="rect") {
                Require(args.Length==6 && size>0 && last>0 && x+size<=800 && y+last<=600,"Invalid rectangle.");
                g.FillRectangle(brush,x,y,size,last);
                return;
            }
            if(kind=="line") {
                Require(args.Length==6 && x<800 && y<600 && size<800 && last<600,"Invalid line.");
                using(var pen=new Pen(brush,3)) g.DrawLine(pen,x,y,size,last);
                return;
            }
            Require(kind=="poly" && args.Length>=8 && args.Length<=34 && args.Length%2==0,"Invalid polygon.");
            var points=new Point[args.Length/2-1];
            for(int i=0;i<points.Length;i++){
                points[i]=new Point(Coord(args[2*i+2]),Coord(args[2*i+3]));
                Require(points[i].X<800 && points[i].Y<600,"Invalid polygon point.");
            }
            g.FillPolygon(brush,points);
        }
    }

    internal static void SaveScene(string data, string file)
    {
        Require(data.Length>0 && data.Length<=12000,"Invalid drawing length.");
        string[] parts=data.Split(';');
        Require(parts.Length<=120,"Too many layers.");
        using(var image=new Bitmap(800,600)) {
            using(var g=Graphics.FromImage(image)) {
                g.Clear(Color.White);
                g.SmoothingMode=SmoothingMode.AntiAlias;
                g.TextRenderingHint=TextRenderingHint.AntiAliasGridFit;
                foreach(string part in parts) Primitive(g,part);
            }
            using(var output=new FileStream(file,FileMode.CreateNew,FileAccess.Write))
                image.Save(output,ImageFormat.Png);
            using(var check=new Bitmap(file)) {
                Require(check.Width==800 && check.Height==600,"Unexpected PNG dimensions.");
                bool ink=false;
                for(int y=0;y<600;y+=3)
                    for(int x=0;x<800;x+=3) {
                        var pixel=check.GetPixel(x,y);
                        Require(image.GetPixel(x,y).ToArgb()==pixel.ToArgb(),"PNG verification failed.");
                        if(pixel.ToArgb()!=Color.White.ToArgb()) ink=true;
                    }
                Require(ink,"The drawing is blank.");
            }
        }
    }

    static void RenderScene(string data,string exe)
    {
        Require(Path.IsPathRooted(exe) && Path.GetFileName(exe).ToLowerInvariant()=="mspaint.exe" && File.Exists(exe),
                "Paint was not found.");
        stage="Rendering the requested artwork";
        app="mspaint";
        string file=Path.Combine(Path.GetTempPath(),"Synapse-"+Guid.NewGuid().ToString("N")+".png");
        SaveScene(data,file);
        stage="Verifying the drawing in Paint";
        OpenImage(file,exe,"800x600","file_render");
    }
}
