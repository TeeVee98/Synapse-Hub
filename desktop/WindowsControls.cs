// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Automation;

internal static partial class WindowsAutomation
{
    // Bind a label to a window, a UIA runtime identity and the exact observed name.
    // A changed tree must be re-observed, never resolved using a stale index.
    static string Fingerprint(AutomationElement element, string role, string label)
    {
        string text=window.ToInt64()+"|"+pid+"|"+String.Join(".", element.GetRuntimeId())+"|"+role+"|"+label;
        using (var hash=SHA256.Create())
            return "@win"+BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(text)),0,10).Replace("-","");
    }

    static bool Sensitive(string name)
    {
        return Regex.IsMatch(name,@"password|passcode|secret|access token|api key|credit card|private key|mật khẩu|one.time code",
                             RegexOptions.IgnoreCase);
    }

    static IEnumerable<AutomationElement> Elements(int limit)
    {
        var root=AutomationElement.FromHandle(window);
        var walker=TreeWalker.ControlViewWalker;
        var queue=new Queue<AutomationElement>();
        queue.Enqueue(root);
        int seen=0;
        while(queue.Count>0 && seen<limit)
        {
            var element=walker.GetFirstChild(queue.Dequeue());
            while(element!=null && seen++<limit)
            {
                var info=element.Current;
                if(!info.IsOffscreen && !info.IsPassword && !Sensitive(info.AutomationId??""))
                {
                    if(info.ControlType!=ControlType.Document && info.ControlType!=ControlType.Text)
                        yield return element;
                    if(info.ControlType!=ControlType.Edit && info.ControlType!=ControlType.Document)
                        queue.Enqueue(element);
                }
                element=walker.GetNextSibling(element);
            }
        }
    }

    static string Label(AutomationElement e)
    {
        var info=e.Current;
        string name=(info.ControlType==ControlType.Edit ? info.AutomationId : info.Name)??"";
        if(name.Length>100 || Sensitive(name) || name.Contains("@")) return "";
        return name.Trim();
    }

    static IEnumerable<AutomationElement> Candidates(int count, string name)
    {
        if(String.IsNullOrEmpty(name) || name.Length>100) return Elements(count);
        var root=AutomationElement.FromHandle(window);
        var query=new OrCondition(
            new PropertyCondition(AutomationElement.NameProperty,name,PropertyConditionFlags.IgnoreCase),
            new PropertyCondition(AutomationElement.AutomationIdProperty,name,PropertyConditionFlags.IgnoreCase));
        var items=root.FindAll(TreeScope.Descendants,query);
        if(items.Count==0) return Elements(count);
        return items.Cast<AutomationElement>().Where(e=>!e.Current.IsOffscreen && !e.Current.IsPassword &&
            !Sensitive(e.Current.AutomationId??"") && e.Current.ControlType!=ControlType.Document &&
            e.Current.ControlType!=ControlType.Text && Label(e).Length>0);
    }

    static void Observe(int count,string filter)
    {
        stage="Reading Windows controls";
        var nodes=new List<object>();
        var labels=new List<string>();
        foreach(var child in Candidates(count,filter))
        {
            var info=child.Current;
            string name=Label(child);
            string role=info.ControlType.ProgrammaticName;
            if(name.Length==0) continue;
            bool tab=info.ControlType==ControlType.TabItem;
            bool combo=info.ControlType==ControlType.ComboBox;
            if(tab || combo || info.ControlType==ControlType.Button || info.ControlType==ControlType.MenuItem)
                labels.Add(name);
            object selection;
            bool? selected=tab && child.TryGetCurrentPattern(SelectionItemPattern.Pattern,out selection)
                ? (bool?)((SelectionItemPattern)selection).Current.IsSelected : null;
            nodes.Add(new { role=role, sensitive=false, label=name, enabled=info.IsEnabled, navigation=tab, selected=selected,
                            @ref=Fingerprint(child,role,name) });
        }
        Reply["elements"]=nodes;
        Reply["app"]=app;
        Reply["running_apps"]=new[]{app};
        Reply["detail"]=app+" · "+nodes.Count+" controls · "+String.Join(", ",labels.Distinct().Take(18));
    }

    static void PointToElement(AutomationElement element)
    {
        var rect=element.Current.BoundingRectangle;
        if(!rect.IsEmpty && rect.Width>0 && rect.Height>0)
            PointAt((int)(rect.X+rect.Width/2),(int)(rect.Y+rect.Height/2));
    }

    static string Layout()
    {
        return String.Join("|",Elements(100).Select(e=>e.Current.AutomationId+":"+Label(e)));
    }

    static void ActOnControl(string action,string target,string value,string label)
    {
        stage="Checking the observed control";
        var matches=Candidates(180,label).Where(e=>Fingerprint(e,e.Current.ControlType.ProgrammaticName,Label(e))==target)
                                 .Take(2).ToArray();
        Require(matches.Length==1,"Control moved or disappeared.");
        var item=matches[0];
        string name=Label(item);
        Require(name.Length>0 && item.Current.IsEnabled && !item.Current.IsPassword && !item.Current.IsOffscreen,
                "Control is unavailable.");
        CheckWindow();
        PointToElement(item);
        object p;
        if(action=="fill" || action=="type")
        {
            Require(item.Current.ControlType==ControlType.Edit && value.Length>0 && value.Length<=4096 &&
                    !value.Any(char.IsControl),"Use a single line in a blank edit field.");
            var field=(ValuePattern)item.GetCurrentPattern(ValuePattern.Pattern);
            Require(!field.Current.IsReadOnly && field.Current.Value=="","Field must be empty and editable.");
            field.SetValue(value);
            Until(()=>field.Current.Value==value,"Text did not match after entry.");
        }
        else if(item.TryGetCurrentPattern(SelectionItemPattern.Pattern,out p))
        {
            var sel=(SelectionItemPattern)p;
            sel.Select();
            Until(()=>sel.Current.IsSelected,"Selection could not be verified.");
        }
        else if(item.TryGetCurrentPattern(TogglePattern.Pattern,out p))
        {
            var toggle=(TogglePattern)p;
            var before=toggle.Current.ToggleState;
            toggle.Toggle();
            Until(()=>toggle.Current.ToggleState!=before,"Toggle did not change.");
        }
        else if(item.TryGetCurrentPattern(ExpandCollapsePattern.Pattern,out p))
        {
            var exp=(ExpandCollapsePattern)p;
            var before=exp.Current.ExpandCollapseState;
            if(before==ExpandCollapseState.Expanded) exp.Collapse(); else exp.Expand();
            Until(()=>exp.Current.ExpandCollapseState!=before,"Control did not expand or collapse.");
        }
        else if(item.TryGetCurrentPattern(InvokePattern.Pattern,out p))
        {
            string previous=Layout();
            ((InvokePattern)p).Invoke();
            Until(()=>Layout()!=previous,"Invocation sent, but no UI change could be verified.");
        }
        else throw new InvalidOperationException("This control exposes no supported UI Automation action.");
        Reply["detail"]=app+" · "+name;
    }

    static void TypeInFocusedEditor(string value)
    {
        stage="Checking the active editor";
        Require(value.Length>0 && value.Length<=4096 && !value.Any(char.IsControl), "A single line is required.");
        var item=AutomationElement.FocusedElement;
        Require(item!=null && item.Current.ProcessId==pid && GetForegroundWindow()==window &&
                item.Current.ControlType==ControlType.Edit && item.Current.IsEnabled && !item.Current.IsPassword &&
                !item.Current.IsOffscreen && !Sensitive(item.Current.AutomationId+" "+item.Current.Name),
                "No safe, focused editor in the selected application.");
        var field=(ValuePattern)item.GetCurrentPattern(ValuePattern.Pattern);
        Require(!field.Current.IsReadOnly && field.Current.Value=="","Only a blank editor can receive text.");
        PointToElement(item);
        Require(item.Current.HasKeyboardFocus && GetForegroundWindow()==window,"The active editor changed.");
        field.SetValue(value);
        Until(()=>field.Current.Value==value,"The application did not confirm the entered text.");
        Reply["detail"]=app+" · verified text";
    }

    static void ScrollView(string direction)
    {
        Require(direction=="down" || direction=="up","Invalid direction.");
        var panels=Elements(180).Where(e=>(bool)e.GetCurrentPropertyValue(AutomationElement.IsScrollPatternAvailableProperty))
                  .Where(e=>((ScrollPattern)e.GetCurrentPattern(ScrollPattern.Pattern)).Current.VerticallyScrollable).Take(2).ToArray();
        Require(panels.Length==1,"No unique scrollable region.");
        var panel=(ScrollPattern)panels[0].GetCurrentPattern(ScrollPattern.Pattern);
        var before=panel.Current.VerticalScrollPercent;
        PointToElement(panels[0]);
        panel.Scroll(ScrollAmount.NoAmount,direction=="up"?ScrollAmount.LargeDecrement:ScrollAmount.LargeIncrement);
        Until(()=>panel.Current.VerticalScrollPercent!=before,"The scroll position did not change.");
    }
}
