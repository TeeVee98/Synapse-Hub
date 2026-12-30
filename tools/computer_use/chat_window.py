# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Offline markup for the compact Computer Use window. No server data is interpolated."""
HTML = r'''<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Synapse · Chat &amp; Browser QA</title>
<link rel="icon" href="data:,">
<script>
const capability = new URLSearchParams(location.search).get('token') || sessionStorage.getItem('ui') || '';
history.replaceState(null, '', '/');
if (capability) sessionStorage.setItem('ui',capability);
</script>
<style>
/* hub:start */
/* Synapse Hub by Thế Vị (@TeeVee98) | MIT */
:root {
  --hub-sans: -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  --hub-mono: ui-monospace,SFMono-Regular,Consolas,monospace;
  --hub-radius: 12px; --hub-control: 8px; --hub-gap: 12px; --hub-speed: 140ms;
  --hub-bg: #080D17; --hub-panel: #101D30; --hub-rail: #0A1220; --hub-card: #142336;
  --hub-text: #F8FBFF; --hub-muted: #A1B1C9; --hub-line: #2F435A; --hub-border: #678DB2;
  --hub-brand: #51F0CE; --hub-on-brand: #04201C; --hub-code: #9EDFFF;
  --hub-pass: #64E59A; --hub-fail: #FF91A0; --hub-warn: #FFD16B;
  --hub-active: #84C4FF; --hub-ai: #CBB5FF; --hub-sim: #A1B1C9;
  --hub-fail-bg: #351A29; --hub-warn-bg: #2E2415; --hub-pass-bg: #10352C;
}
svg[data-hub-icon] {
  width: 1.125em; height: 1.125em; display: inline-block; flex: none;
  vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.75;
  stroke-linecap: round; stroke-linejoin: round; pointer-events: none;
}
@media (prefers-color-scheme: light) {
  :root {
    --hub-bg: #F6F9FD; --hub-panel: #E1EBF6; --hub-rail: #D4E3F3; --hub-card: #DCE8F6;
    --hub-text: #081A30; --hub-muted: #42566F; --hub-line: #C3D4E6; --hub-border: #5C829B;
    --hub-brand: #006C6A; --hub-on-brand: #FFFFFF; --hub-code: #075878;
    --hub-pass: #00633A; --hub-fail: #AF173B; --hub-warn: #874B00;
    --hub-active: #2058BD; --hub-ai: #6035A2; --hub-sim: #42566F;
    --hub-fail-bg: #FFF0F3; --hub-warn-bg: #FFF4D8; --hub-pass-bg: #E0F6EA;
  }
}
/* hub:end */

:root{color-scheme:light dark;--base:var(--hub-bg);--panel:var(--hub-panel);--deep:var(--hub-rail);--card:var(--hub-card);
--edge:var(--hub-border);--card-edge:var(--hub-border);--muted:var(--hub-muted);--ink:var(--hub-text);--accent:var(--hub-brand);
--accent-fg:var(--hub-on-brand);--link:var(--hub-active);--code:var(--hub-code);--green:var(--hub-pass);--warn:var(--hub-warn);--red:var(--hub-fail)}
*{box-sizing:border-box}
body{margin:0;background:var(--base);font:13px/1.5 var(--hub-sans);color:var(--ink)}
#app{margin:auto;max-width:750px;height:100dvh;display:flex;flex-direction:column;min-height:430px}
svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}
button,input,select,textarea{font:inherit;color:inherit}
button,select{cursor:pointer}
button{border:0;border-radius:9px;background:none;padding:7px 10px;display:inline-flex;align-items:center;justify-content:center;gap:7px;transition:.16s}
button:hover{background:#81A8CC24}
button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
[hidden]{display:none!important}
header{padding:18px 20px 15px;border-bottom:1px solid var(--hub-line);background:var(--deep)}
.row,.brand,.control,.bar,.caption,.meta,.action,.title{display:flex;align-items:center;gap:8px}
.row{justify-content:space-between}
.brand{font-size:16px;letter-spacing:-.45px;font-weight:650}
.brand img{width:26px;height:26px}
.brand small{font-size:12px;font-weight:450;letter-spacing:0;color:var(--muted);border-left:1px solid var(--edge);padding-left:10px;margin-left:3px}
#close{color:var(--muted);font-size:12px;padding:6px}
.bar{margin-top:17px;align-items:flex-end;gap:10px}
label{min-width:0;display:block;flex:1}
label:first-child{flex:1.45}
.caption{color:var(--muted);font-size:11px;font-weight:520;margin:0 0 5px 2px}
.control{height:37px;position:relative;border-radius:9px;background:var(--panel);border:1px solid var(--edge);padding-left:10px}
.control svg{color:var(--muted);width:15px;position:absolute;pointer-events:none}
.control svg[data-hub-icon="chev"]{right:8px;width:13px}
select{width:100%;min-width:0;appearance:none;background:none;border:0;font-size:12px;font-weight:540;text-overflow:ellipsis;outline-offset:-1px;position:absolute;inset:0;padding:0 24px 0 31px}
option{background:var(--panel)}
.dot{width:7px;height:7px;border-radius:50%;background:#5E7899;display:inline-block;flex:none}
#sourceDot{margin-left:3px}
.ready{background:var(--green);box-shadow:0 0 7px #64E59A44}
.missing{background:var(--warn)}
#stop{height:37px;background:var(--hub-fail-bg);color:var(--red);border:1px solid #FF91A066;font-size:12px;font-weight:650;padding:0 13px}
#stop:hover,#stop.active{color:#FFFFFF;background:#AF173B;border-color:#FF91A0}
#stop svg{width:12px;fill:currentColor;stroke:none}
main{flex:1;min-height:0;overflow:auto;display:flex;flex-direction:column;scrollbar-width:thin;scrollbar-color:var(--edge) transparent}
#welcome{margin:auto;padding:26px 22px 34px;text-align:center;width:100%;background:radial-gradient(ellipse 220px 140px at 50% 21%,#43DAD921,transparent)}
.orbit{width:116px;height:94px;color:var(--accent);overflow:visible}
h1{font-size:24px;letter-spacing:-.85px;font-weight:580;line-height:1.25;margin:15px 0 8px}
p{margin:0}
.sub{color:var(--muted);max-width:295px;margin:auto;font-size:13px}
.samples{max-width:330px;margin:24px auto 0;display:grid;gap:8px}
.sample{padding:12px 13px;border:1px solid var(--edge);border-radius:var(--hub-radius);text-align:left;justify-content:flex-start;gap:12px;font-weight:500;background:linear-gradient(110deg,var(--panel),var(--deep))}
.sample svg:first-child{color:var(--accent)}
.sample:last-child svg:first-child{color:var(--link)}
.sample:hover{border-color:var(--card-edge);background:var(--card)}
.sample svg:last-child{margin-left:auto;width:14px;color:var(--muted)}
#feed{padding:18px 19px 5px;display:flex;gap:10px;flex-direction:column;overflow-wrap:anywhere}
#feed:empty{display:none}
.msg{max-width:88%;align-self:flex-end;background:var(--card);border:1px solid var(--card-edge);border-radius:15px 15px 4px 15px;padding:10px 14px;white-space:pre-wrap}
.card{background:var(--panel);border:1px solid var(--edge);border-radius:13px;padding:13px 14px}
.title{font-weight:600}
.meta{font-size:12px;color:var(--muted);flex-wrap:wrap;gap:5px;margin-top:4px;white-space:pre-wrap}
.good{color:var(--green)}
.bad{color:var(--red)}
.small{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums}
.step{display:flex;gap:12px;align-items:center}
.step>div{flex:1;min-width:0}
.thumb{width:84px;max-height:64px;object-fit:cover;border-radius:7px;border:1px solid var(--edge);cursor:zoom-in}
.alert{border-color:#FFD16B66;background:var(--hub-warn-bg)}
.action{margin-top:12px;flex-wrap:wrap}
.primary{background:var(--accent);color:var(--accent-fg);font-weight:650}
.primary:hover{background:var(--code)}
pre{font-size:12px;white-space:pre-wrap;word-break:break-word;color:var(--code)}
footer{padding:10px 18px 13px}
#notice{margin:0 0 8px;color:var(--red);font-size:12px}
#notice:empty{display:none}
#composer{background:var(--panel);border:1px solid var(--edge);border-radius:17px;box-shadow:0 6px 22px #02060F18}
#composer:focus-within,#composer.drag{border-color:var(--accent);box-shadow:0 0 0 3px #43DAD921}
.url{display:flex;align-items:center;color:var(--muted);gap:9px;padding:10px 14px;border-bottom:1px solid var(--hub-line)}
.url svg{width:15px}
input,textarea{border:0;outline:none;background:transparent;min-width:0;color:var(--ink)}
.url input{font-size:12px;flex:1}
input:focus-visible,textarea:focus-visible{outline:none}
::placeholder{color:var(--muted)}
textarea{resize:none;display:block;width:100%;font-size:14px;padding:13px 15px 3px;line-height:1.45;height:72px}
#tools{padding:7px 9px 9px}
#attach{color:var(--ink);font-size:12px}
#send{width:35px;height:35px;border-radius:11px}
#send svg{width:20px;height:20px;stroke-width:2}
#chip{font-size:12px;color:var(--accent);background:var(--card);border:1px solid var(--card-edge);max-width:90%;margin:10px 13px 0}
#chip span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#turns{width:42px;color:var(--ink);border:1px solid var(--edge);border-radius:6px;padding:3px 4px}
#foot{margin-top:10px;padding:0 3px}
kbd{font:11px inherit;color:var(--muted);border:1px solid var(--edge);border-radius:4px;padding:1px 4px}
dialog{padding:8px;background:var(--panel);border:1px solid var(--edge);border-radius:14px;max-width:97vw;color:var(--ink)}
dialog::backdrop{background:#080D17CC}
dialog img{max-width:90vw;max-height:82vh;display:block}
@media(max-width:420px){header{padding:12px}.bar{gap:6px}.brand small{display:none}#stop{padding:0 9px}footer{padding:8px 11px}.control select{padding-left:24px}.control{padding-left:6px}#welcome{padding:15px}.orbit{height:70px}h1{font-size:22px}}
@media(max-height:660px){.orbit{display:none}#welcome{padding-block:14px}.samples{margin-top:14px}h1{margin-top:2px}textarea{height:54px}}

[data-view=chat] .qaOnly,[data-view=qa] .chatOnly{display:none!important}
header{padding:15px 18px 13px}
#app{min-height:490px;max-width:840px}
.switch{display:flex;background:var(--base);border:1px solid var(--hub-line);border-radius:10px;padding:3px}
.switch button{flex:1;color:var(--muted);font-size:12px;padding:6px 10px}
.switch [aria-pressed=true]{background:var(--card);color:var(--accent);border:1px solid var(--card-edge);box-shadow:0 1px 4px #02060F18;border-radius:7px}
.tabs{margin-top:14px}.tabs button{font-weight:550;font-size:13px}
.tabs [aria-pressed=true] svg{color:var(--accent)}
#language button{font-size:11px;padding:4px 8px;min-height:25px}
#language [aria-pressed=true]{background:var(--card);color:var(--accent);border:1px solid var(--card-edge)}
#new,#close,#reload{color:var(--ink);font-size:12px;padding:6px;min-height:32px}
#reload{width:28px;height:36px}.bar{margin-top:11px;gap:9px}
.bar label:first-child{flex:1}.bar #modelWrap{flex:1.15}
#model,#mode{padding-left:10px}.modes{margin-top:10px;color:var(--ink);font-size:12px}
.modes .control{height:32px;flex:1;max-width:200px}
.modes label{flex:none}.modes input{height:30px}
#welcome{padding-block:14px 24px}.samples{margin-top:20px}
.orbit{height:83px}h1{margin-top:10px}.sub{max-width:320px}
#conversation{padding:20px;display:grid;gap:12px;overflow-wrap:anywhere}
#conversation:empty{display:none}
#conversation .msg{justify-self:end;font-size:14px}
.reply{font-size:14px;line-height:1.62;white-space:pre-wrap}
.reply pre{color:var(--code);background:var(--deep);border:1px solid var(--hub-line);border-radius:10px;padding:12px;overflow:auto;white-space:pre}
.copy{font-size:12px;color:var(--muted);justify-self:start;padding:4px 6px}
#tags{display:flex;gap:5px;flex-wrap:wrap;margin:9px 9px 0}#tags:empty{display:none}
#tags button{font-size:12px;color:var(--accent);background:var(--card);border:1px solid var(--card-edge);word-break:break-word;min-height:28px;padding:4px 8px}
#tools{gap:5px;justify-content:flex-start;flex-wrap:wrap}
#tools button:not(.primary):not(#stop),#effortWrap{min-height:33px;padding:5px 8px;color:var(--ink);font-size:12px;background:var(--deep);border:1px solid var(--edge)}
#tools button:not(.primary):not(#stop):hover{border-color:var(--card-edge)}
#tools button#fast[aria-pressed=true]:not(.primary):not(#stop){background:var(--card);color:var(--accent);border-color:var(--accent)}
#tools button#fast[aria-pressed=true]:not(.primary):not(#stop) svg{fill:currentColor}
#effortWrap{height:33px;flex:0 1 134px;min-width:103px}
#effort{padding-left:26px;padding-right:19px}
#send,#stop{margin-left:auto}#stop{padding:0 10px}
#picker,#reset{padding:18px;width:min(430px,94vw)}
#picker[open]{display:flex;flex-direction:column;height:min(610px,88dvh)}
#guideHint{margin:9px 0;line-height:1.5}
#search{border-radius:8px;padding:10px;background:var(--base);border:1px solid var(--edge);margin-bottom:8px;width:100%}
#search:focus-visible{outline:2px solid var(--accent)}
#list{overflow:auto;flex:1}
#list label{display:flex;align-items:center;gap:8px;padding:10px 3px;cursor:pointer;border-bottom:1px solid var(--hub-line)}
#list small{display:block;color:var(--muted);font-size:11px;margin-top:3px;overflow-wrap:anywhere}
#list input{accent-color:var(--accent);width:17px;height:17px;flex:none}
#foot>span{text-align:right}
#foot .row{min-width:0}
#state{overflow-wrap:anywhere}
#state.waiting{color:var(--accent)}
#goal{max-height:145px;height:70px;font-size:14px}
@media(max-width:460px){#tools #fast span{display:none}#tools #fast{padding:6px}#effortWrap{flex-basis:115px}#tools{gap:4px}#stop{padding-inline:8px}#stop svg{display:none}}
@media(max-width:395px){header{padding:11px}#tools #skills span{display:none}#tools{padding:7px}#effortWrap{flex-basis:104px}#tools button:not(.primary):not(#stop){padding:5px 6px}#new,#close{font-size:11px}.brand{font-size:15px}.bar{gap:5px}#reload{width:24px}.tabs button{font-size:12px}.modes{gap:5px;font-size:11px}#foot{font-size:10px}}
@media(max-height:670px){.tabs,.bar{margin-top:7px}header{padding-block:9px}#goal{height:50px}#welcome{padding-block:10px}h1{margin:2px 0 5px;font-size:20px}.sample{padding:9px}.samples{margin-top:12px}}
@media(min-width:750px){.bar{max-width:100%}.tabs{width:360px;margin-inline:auto}#welcome{padding-block:30px}}


#tools button#fast[aria-pressed=true]:not(.primary):not(#stop){color:var(--accent);background:var(--card);border-color:var(--accent)}
.switch button,#send,#fast{transition:none}
button[disabled]{cursor:default}
#goal:focus-visible,.url input:focus-visible{outline:1px solid var(--accent);outline-offset:-3px;border-radius:8px}
#app[data-view=qa] #tools{gap:4px}
@media(max-width:420px){#app[data-view=qa] #skills span{display:none}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}

.reply strong{color:var(--hub-ai)}
pre,code{font-family:var(--hub-mono)}
</style></head>
<body>
<div id="app" data-view="chat"><header>
<div class="row"><div class="brand"><!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo -->Synapse</div>
<div class="row">
<div class="switch" id="language" role="group" aria-label="Language"><button id="en" lang="en" title="English" aria-label="English">EN</button><button id="vi" lang="vi" title="Ti&#7871;ng Vi&#7879;t" aria-label="Ti&#7871;ng Vi&#7879;t">VI</button></div>
<button id="new" class="chatOnly"><svg data-hub-icon="add" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 4v16M4 12h16"/></svg><span data-t="New chat"></span></button>
<button id="close" class="qaOnly" data-t="Close browser"></button></div></div>
<div class="switch tabs"><button id="chat"><svg data-hub-icon="chat" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5"/></svg><span data-t="Chat"></span></button><button id="qa"><svg data-hub-icon="computer" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 17H3V4h18v9M6 21h4M13 11l8 5-4 1-2 5z"/></svg><span data-t="Browser QA"></span></button></div>
<div class="bar">
<label><span class="caption" data-t="AI source"></span><span class="control"><i id="sourceDot" class="dot"></i><select id="backend"></select><svg data-hub-icon="chev" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 9l6 6 6-6"/></svg></span></label>
<label id="modelWrap"><span class="caption" data-t="Model"></span><span class="control"><select id="model"></select><svg data-hub-icon="chev" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 9l6 6 6-6"/></svg></span></label>
<button id="reload"><svg data-hub-icon="refresh" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20 11a8 8 0 1 0-2 7M20 4v7h-7"/></svg></button>
</div>
<div class="row qaOnly modes"><span data-t="Safety mode"></span><span class="control"><select id="mode"><option value="dry-run" data-t="Dry run"></option><option value="drive" data-t="Drive"></option><option value="read-only" data-t="Read only"></option></select><svg data-hub-icon="chev" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 9l6 6 6-6"/></svg></span>
<label class="row small"><span data-t="Turns"></span><input type="number" min="1" max="50" value="12" id="turns" form="composer"></label></div>
</header>
<main id="timeline">
<div id="welcome">
<svg class="orbit" viewBox="0 0 116 94" aria-hidden="true">
<defs><linearGradient id="glow" x1="0" x2=".8" y1="0" y2="1"><stop stop-color="#51F0CE"/><stop offset=".55" stop-color="#5D9EFF"/><stop offset="1" stop-color="#A88BFF"/></linearGradient></defs>
<circle cx="58" cy="47" r="41" stroke="#243454" stroke-dasharray="2 6" stroke-width="1"/>
<circle cx="58" cy="47" r="31" fill="#0F172E" stroke="#80B9BF86" stroke-width="1"/>
<ellipse cx="58" cy="47" rx="54" ry="15" transform="rotate(-24 58 47)" stroke="#5D9EFF" stroke-width="1"/>
<circle cx="17" cy="55" r="3.2" fill="#51F0CE" stroke="none"/>
<path d="m46 30 31 16-13 4-5 13Z" fill="url(#glow)" stroke="#EDF5FF" stroke-width="1.25"/>
<path d="M87 8v12m-6-6h12M30 73v8m-4-4h8" stroke-width="1.5"/>
</svg>

<h1 id="intro"></h1>
<p class="sub" id="sub"></p>
<div class="samples">
<button class="sample" id="example"><svg data-hub-icon="results" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1"/></svg><span></span><svg data-hub-icon="go" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 19 19 5M7 5h12v12"/></svg></button>
<button class="sample" id="example2"><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg><span></span><svg data-hub-icon="go" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 19 19 5M7 5h12v12"/></svg></button>
</div></div>
<div id="conversation" role="log" class="chatOnly"></div><div id="feed" role="log" class="qaOnly"></div></main>
<footer>
<div id="notice" role="alert"></div>
<form id="composer">
<div class="url qaOnly"><svg data-hub-icon="link" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 14l4-4m-7 1-2 2a4.3 4.3 0 0 0 6 6l3-3m-4-8 3-3a4.3 4.3 0 0 1 6 6l-2 2"/></svg><input id="url" type="url" autocomplete="off"></div>
<div id="tags"></div>
<button type="button" hidden id="chip" class="qaOnly"><span></span> &#215;</button>
<textarea id="goal" maxlength="16000" spellcheck="false" rows="2"></textarea>
<div id="tools" class="row">
<button type="button" id="skills"><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg><span data-t="Skills"></span></button>
<input id="file" type="file" accept=".md,.xlsx" hidden><button type="button" id="attach" class="qaOnly"><svg data-hub-icon="clip" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20 11l-8 8a6 6 0 0 1-8.5-8.5l8-8a4 4 0 1 1 5.7 5.7l-8 8a2 2 0 1 1-2.8-2.8l7-7"/></svg></button>
<label id="effortWrap" class="control"><svg data-hub-icon="idea" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 18c0-4-4-4-4-9a7 7 0 1 1 14 0c0 5-4 5-4 9zM10 21h4"/></svg><select id="effort"></select><svg data-hub-icon="chev" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 9l6 6 6-6"/></svg></label>
<button type="button" id="fast" aria-pressed="false"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg><span data-t="Fast"></span></button>
<button class="primary" id="send" type="submit"><svg data-hub-icon="send" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 20V4M5 11l7-7 7 7"/></svg></button>
<button type="button" id="stop" hidden><svg data-hub-icon="stop" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 5h14v14H5z"/></svg><span data-t="STOP"></span></button>
</div></form>
<div id="foot" class="row small"><div class="row"><i class="dot" id="connected"></i><span id="state" role="status"></span></div><span id="shortcut"></span></div>
</footer></div>
<dialog id="picker" aria-labelledby="guideTitle"><div class="row"><strong id="guideTitle"></strong><button id="apply" class="primary" data-t="Done"></button></div>
<p class="small" id="guideHint"></p><input id="search" type="search" autocomplete="off"><div id="list"></div></dialog>
<dialog id="viewer"><button id="dismiss" data-t="Close preview"></button><img id="full" alt="Step screenshot"></dialog>
<dialog id="reset"><h2 data-t="Start a new chat?"></h2><p data-t="This clears chat history for all sources in this window."></p><div class="action"><button id="keep" data-t="Cancel"></button><button id="clear" class="primary" data-t="New chat"></button></div></dialog>
<script>
const $=id=>document.getElementById(id);
const vi={
  "New chat": "Chat m\u1edbi",
  "Close browser": "\u0110\u00f3ng tr\u00ecnh duy\u1ec7t",
  "Chat": "Tr\u00f2 chuy\u1ec7n",
  "Browser QA": "Ki\u1ec3m th\u1eed web",
  "AI source": "Ngu\u1ed3n AI",
  "Model": "M\u00f4 h\u00ecnh",
  "Safety mode": "Ch\u1ebf \u0111\u1ed9",
  "Dry run": "M\u00f4 ph\u1ecfng",
  "Drive": "Thao t\u00e1c th\u1eadt",
  "Read only": "Ch\u1ec9 \u0111\u1ecdc",
  "Turns": "S\u1ed1 l\u01b0\u1ee3t",
  "Skills": "K\u1ef9 n\u0103ng",
  "Fast": "Nhanh",
  "STOP": "D\u1eeaNG",
  "Done": "Xong",
  "Close preview": "\u0110\u00f3ng \u1ea3nh",
  "Start a new chat?": "B\u1eaft \u0111\u1ea7u chat m\u1edbi?",
  "This clears chat history for all sources in this window.": "Thao t\u00e1c n\u00e0y x\u00f3a l\u1ecbch s\u1eed chat c\u1ee7a m\u1ecdi ngu\u1ed3n trong c\u1eeda s\u1ed5 n\u00e0y.",
  "Cancel": "H\u1ee7y",
  "How can I help?": "M\u00ecnh c\u00f3 th\u1ec3 gi\u00fap g\u00ec?",
  "Ask a question, draft a test plan, or choose a Hub skill for a more specific answer.": "\u0110\u1eb7t c\u00e2u h\u1ecfi, l\u00ean k\u1ebf ho\u1ea1ch ki\u1ec3m th\u1eed ho\u1eb7c ch\u1ecdn k\u1ef9 n\u0103ng c\u1ee7a Hub \u0111\u1ec3 nh\u1eadn c\u00e2u tr\u1ea3 l\u1eddi s\u00e1t nhu c\u1ea7u h\u01a1n.",
  "What should we test?": "B\u1ea1n mu\u1ed1n ki\u1ec3m th\u1eed g\u00ec?",
  "Describe a task or attach test cases. Follow each step as it runs in Chrome.": "M\u00f4 t\u1ea3 y\u00eau c\u1ea7u ho\u1eb7c \u0111\u00ednh k\u00e8m ca ki\u1ec3m th\u1eed. Theo d\u00f5i t\u1eebng b\u01b0\u1edbc trong Chrome.",
  "Plan a test strategy": "L\u1eadp chi\u1ebfn l\u01b0\u1ee3c ki\u1ec3m th\u1eed",
  "Explore Hub skills": "Kh\u00e1m ph\u00e1 k\u1ef9 n\u0103ng Hub",
  "Verify text on a page": "Ki\u1ec3m tra n\u1ed9i dung tr\u00ean trang",
  "Test a checkout flow": "Ki\u1ec3m th\u1eed lu\u1ed3ng thanh to\u00e1n",
  "Build a test strategy for a mobile checkout flow. Prioritize the biggest risks.": "L\u1eadp chi\u1ebfn l\u01b0\u1ee3c ki\u1ec3m th\u1eed lu\u1ed3ng thanh to\u00e1n tr\u00ean \u0111i\u1ec7n tho\u1ea1i, \u01b0u ti\u00ean r\u1ee7i ro l\u1edbn nh\u1ea5t.",
  "Add an item to the cart and verify the order summary. Stop before payment.": "Th\u00eam m\u1ed9t s\u1ea3n ph\u1ea9m v\u00e0o gi\u1ecf r\u1ed3i ki\u1ec3m tra \u0111\u01a1n h\u00e0ng. D\u1eebng tr\u01b0\u1edbc khi thanh to\u00e1n.",
  "Target URL (optional)": "URL c\u1ea7n ki\u1ec3m th\u1eed (kh\u00f4ng b\u1eaft bu\u1ed9c)",
  "Attach tests (.md or .xlsx)": "\u0110\u00ednh k\u00e8m ca ki\u1ec3m th\u1eed (.md ho\u1eb7c .xlsx)",
  "Remove attachment": "B\u1ecf t\u1ec7p",
  "Send message": "G\u1eedi tin nh\u1eafn",
  "Run goal": "Ch\u1ea1y ki\u1ec3m th\u1eed",
  "Ask Synapse anything…": "Nh\u1eafn cho Synapse…",
  "Describe your QA goal…": "M\u00f4 t\u1ea3 m\u1ee5c ti\u00eau ki\u1ec3m th\u1eed…",
  "Refresh sources and models": "T\u1ea3i l\u1ea1i ngu\u1ed3n v\u00e0 m\u00f4 h\u00ecnh",
  "Fast mode can use more subscription quota": "Ch\u1ebf \u0111\u1ed9 nhanh c\u00f3 th\u1ec3 d\u00f9ng nhi\u1ec1u h\u1ea1n m\u1ee9c h\u01a1n",
  "Reasoning effort": "M\u1ee9c suy ngh\u0129",
  "Thinking": "Suy ngh\u0129",
  "Default": "M\u1eb7c \u0111\u1ecbnh",
  "Auto": "T\u1ef1 \u0111\u1ed9ng",
  "Missing": "Ch\u01b0a c\u00e0i",
  "Loading…": "\u0110ang t\u1ea3i…",
  "Connecting…": "\u0110ang k\u1ebft n\u1ed1i…",
  "Offline": "M\u1ea5t k\u1ebft n\u1ed1i",
  "Ready": "S\u1eb5n s\u00e0ng",
  "Working…": "\u0110ang x\u1eed l\u00fd…",
  "Running in Chrome": "\u0110ang ch\u1ea1y trong Chrome",
  "Waiting for you": "Ch\u1edd b\u1ea1n x\u00e1c nh\u1eadn",
  "Browser closed": "\u0110\u00e3 \u0111\u00f3ng tr\u00ecnh duy\u1ec7t",
  "Press Esc twice to stop": "Nh\u1ea5n Esc hai l\u1ea7n \u0111\u1ec3 d\u1eebng",
  "Shift + Enter for a new line": "Shift + Enter \u0111\u1ec3 xu\u1ed1ng d\u00f2ng",
  "Hub skills": "K\u1ef9 n\u0103ng Hub",
  "Search skills…": "T\u00ecm k\u1ef9 n\u0103ng…",
  "No matching skills": "Kh\u00f4ng t\u00ecm th\u1ea5y k\u1ef9 n\u0103ng",
  "Select up to 4 guides. The AI receives their instructions with each request. This does not run Hub commands.": "Ch\u1ecdn t\u1ed1i \u0111a 4 k\u1ef9 n\u0103ng. AI nh\u1eadn h\u01b0\u1edbng d\u1eabn k\u00e8m m\u1ed7i y\u00eau c\u1ea7u. Thao t\u00e1c n\u00e0y kh\u00f4ng ch\u1ea1y l\u1ec7nh Hub.",
  "Choose an installed source.": "Ch\u1ecdn ngu\u1ed3n \u0111\u00e3 c\u00e0i.",
  "Chat needs an AI source. Use Browser QA for offline steps.": "Chat c\u1ea7n ngu\u1ed3n AI. Ch\u1ecdn Ki\u1ec3m th\u1eed web \u0111\u1ec3 ch\u1ea1y c\u00e1c b\u01b0\u1edbc ngo\u1ea1i tuy\u1ebfn.",
  "0-Token Deterministic": "Kh\u00f4ng d\u00f9ng AI",
  "Choose an AI source to apply skills.": "Ch\u1ecdn ngu\u1ed3n AI \u0111\u1ec3 \u00e1p d\u1ee5ng k\u1ef9 n\u0103ng.",
  "Chat history stays separate for each source.": "L\u1ecbch s\u1eed chat \u0111\u01b0\u1ee3c t\u00e1ch ri\u00eang cho t\u1eebng ngu\u1ed3n.",
  "Drive performs real actions in Chrome.": "Ch\u1ebf \u0111\u1ed9 n\u00e0y th\u1ef1c hi\u1ec7n thao t\u00e1c th\u1eadt trong Chrome.",
  "Browser actions will be simulated.": "C\u00e1c thao t\u00e1c tr\u00ean tr\u00ecnh duy\u1ec7t s\u1ebd \u0111\u01b0\u1ee3c m\u00f4 ph\u1ecfng.",
  "Choose a .md or .xlsx file up to 5 MB.": "Ch\u1ecdn t\u1ec7p .md ho\u1eb7c .xlsx t\u1ed1i \u0111a 5 MB.",
  "Use Browser QA to attach test cases.": "Ch\u1ecdn Ki\u1ec3m th\u1eed web \u0111\u1ec3 \u0111\u00ednh k\u00e8m ca ki\u1ec3m th\u1eed.",
  "Open the private launch URL from the app launcher.": "M\u1edf \u0111\u01b0\u1eddng d\u1eabn ri\u00eang do \u1ee9ng d\u1ee5ng t\u1ea1o khi kh\u1edfi \u0111\u1ed9ng.",
  "Check the selected model, CLI sign-in and connection, then retry.": "Ki\u1ec3m tra m\u00f4 h\u00ecnh, \u0111\u0103ng nh\u1eadp CLI v\u00e0 k\u1ebft n\u1ed1i, r\u1ed3i th\u1eed l\u1ea1i.",
  "The source took too long to respond.": "Ngu\u1ed3n AI ph\u1ea3n h\u1ed3i qu\u00e1 ch\u1eadm.",
  "Request failed. Check the inputs and try again.": "Y\u00eau c\u1ea7u th\u1ea5t b\u1ea1i. Ki\u1ec3m tra d\u1eef li\u1ec7u r\u1ed3i th\u1eed l\u1ea1i.",
  "Remove sensitive or oversized input": "H\u00e3y x\u00f3a th\u00f4ng tin nh\u1ea1y c\u1ea3m ho\u1eb7c r\u00fat ng\u1eafn n\u1ed9i dung",
  "Use an HTTP or HTTPS URL without credentials": "D\u00f9ng URL HTTP ho\u1eb7c HTTPS kh\u00f4ng ch\u1ee9a th\u00f4ng tin \u0111\u0103ng nh\u1eadp",
  "A session is already running": "M\u1ed9t phi\u00ean \u0111ang ch\u1ea1y",
  "Invalid test case file": "T\u1ec7p ki\u1ec3m th\u1eed kh\u00f4ng h\u1ee3p l\u1ec7",
  "Copy": "Sao ch\u00e9p",
  "Copied": "\u0110\u00e3 ch\u00e9p",
  "Reply unavailable": "Ch\u01b0a nh\u1eadn \u0111\u01b0\u1ee3c c\u00e2u tr\u1ea3 l\u1eddi",
  "Turn": "L\u01b0\u1ee3t",
  "steps": "b\u01b0\u1edbc",
  "step": "b\u01b0\u1edbc",
  "elements": "ph\u1ea7n t\u1eed",
  "Passed": "\u0110\u1ea1t",
  "Simulated": "\u0110\u00e3 m\u00f4 ph\u1ecfng",
  "Failed": "Kh\u00f4ng \u0111\u1ea1t",
  "Chain verified": "B\u1eb1ng ch\u1ee9ng h\u1ee3p l\u1ec7",
  "Invalid chain": "B\u1eb1ng ch\u1ee9ng kh\u00f4ng h\u1ee3p l\u1ec7",
  "Preview expired": "\u1ea2nh h\u1ebft h\u1ea1n",
  "View screenshot": "Xem \u1ea3nh ch\u1ee5p",
  "Console errors": "L\u1ed7i b\u1ea3ng \u0111i\u1ec1u khi\u1ec3n",
  "Network errors": "L\u1ed7i m\u1ea1ng",
  "Review before submitting": "Ki\u1ec3m tra tr\u01b0\u1edbc khi g\u1eedi",
  "Your input is needed": "C\u1ea7n b\u1ea1n thao t\u00e1c",
  "Complete this in Chrome, then resume": "Ho\u00e0n t\u1ea5t trong Chrome r\u1ed3i ti\u1ebfp t\u1ee5c",
  "Resume": "Ti\u1ebfp t\u1ee5c",
  "Approve & Submit": "Duy\u1ec7t v\u00e0 g\u1eedi",
  "Run complete": "Ho\u00e0n t\u1ea5t ki\u1ec3m th\u1eed",
  "Simulation complete": "Ho\u00e0n t\u1ea5t m\u00f4 ph\u1ecfng",
  "failed": "l\u1ed7i",
  "Export Playwright (.spec.ts)": "Xu\u1ea5t Playwright (.spec.ts)",
  "Exported": "\u0110\u00e3 xu\u1ea5t",
  "Replay inputs": "D\u1eef li\u1ec7u ch\u1ea1y l\u1ea1i",
  "Verify text or a URL to enable export.": "Ki\u1ec3m tra n\u1ed9i dung ho\u1eb7c URL \u0111\u1ec3 c\u00f3 th\u1ec3 xu\u1ea5t.",
  "Run failed": "Ki\u1ec3m th\u1eed th\u1ea5t b\u1ea1i",
  "Stopped": "\u0110\u00e3 d\u1eebng",
  "User stop": "Ng\u01b0\u1eddi d\u00f9ng \u0111\u00e3 d\u1eebng",
  "Canceled": "\u0110\u00e3 h\u1ee7y",
  "Use a direct instruction or a JSON array of browser steps.": "D\u00f9ng l\u1ec7nh tr\u1ef1c ti\u1ebfp ho\u1eb7c m\u1ea3ng JSON g\u1ed3m c\u00e1c b\u01b0\u1edbc tr\u00ean tr\u00ecnh duy\u1ec7t.",
  "No verified completion. Check the steps or turn limit.": "Ch\u01b0a x\u00e1c minh \u0111\u01b0\u1ee3c k\u1ebft qu\u1ea3. Ki\u1ec3m tra c\u00e1c b\u01b0\u1edbc ho\u1eb7c gi\u1edbi h\u1ea1n s\u1ed1 l\u01b0\u1ee3t.",
  "Unable to open Chrome. Check the URL and local Playwright installation.": "Kh\u00f4ng m\u1edf \u0111\u01b0\u1ee3c Chrome. Ki\u1ec3m tra URL v\u00e0 Playwright tr\u00ean m\u00e1y.",
  "login": "\u0111\u0103ng nh\u1eadp",
  "none": "T\u1eaft",
  "minimal": "T\u1ed1i thi\u1ec3u",
  "low": "Th\u1ea5p",
  "medium": "V\u1eeba",
  "high": "Cao",
  "xhigh": "R\u1ea5t cao",
  "max": "T\u1ed1i \u0111a",
  "ultra": "Si\u00eau cao",
  "persistent": "Li\u00ean t\u1ee5c",
  "Sign in to the selected CLI, then retry.": "\u0110\u0103ng nh\u1eadp CLI \u0111\u00e3 ch\u1ecdn r\u1ed3i th\u1eed l\u1ea1i.",
  "Open Claude Code and run /login, then retry.": "M\u1edf Claude Code, ch\u1ea1y /login r\u1ed3i th\u1eed l\u1ea1i.",
  "Language": "Ng\u00f4n ng\u1eef",
  "Automatic reasoning": "T\u1ef1 ch\u1ecdn m\u1ee9c suy ngh\u0129",
  "Loading models…": "\u0110ang t\u1ea3i m\u00f4 h\u00ecnh…",
  "Choose a model to see its reasoning and speed options.": "Ch\u1ecdn m\u00f4 h\u00ecnh \u0111\u1ec3 xem c\u00e1c t\u00f9y ch\u1ecdn suy ngh\u0129 v\u00e0 t\u1ed1c \u0111\u1ed9."
};
const skillVi={
  "auth-session-and-cookie-manager": "Phi\u00ean \u0111\u0103ng nh\u1eadp v\u00e0 cookie",
  "clean-pom-crafter": "Thi\u1ebft k\u1ebf Page Object Model",
  "e2e-testing-patterns": "Ki\u1ec3m th\u1eed to\u00e0n lu\u1ed3ng (E2E)",
  "katalon-cli-runner": "Ch\u1ea1y Katalon",
  "mobile-appium-som": "Ki\u1ec3m th\u1eed \u1ee9ng d\u1ee5ng v\u1edbi Appium",
  "mobile-maestro-detox-patterns": "Ki\u1ec3m th\u1eed v\u1edbi Maestro v\u00e0 Detox",
  "playwright-live-interaction": "Ki\u1ec3m th\u1eed tr\u1ef1c ti\u1ebfp v\u1edbi Playwright",
  "web-agent-gym-benchmarking": "\u0110\u00e1nh gi\u00e1 AI thao t\u00e1c tr\u00ean web",
  "architecture-decision-records": "Ghi l\u1ea1i quy\u1ebft \u0111\u1ecbnh ki\u1ebfn tr\u00fac",
  "gherkin-to-suite": "T\u1ea1o b\u1ed9 ki\u1ec3m th\u1eed t\u1eeb Gherkin",
  "manual-qa-and-rtm-bridge": "Truy v\u1ebft y\u00eau c\u1ea7u v\u00e0 test case",
  "rbt-manual-testing": "Ki\u1ec3m th\u1eed theo r\u1ee7i ro",
  "review-spec": "R\u00e0 so\u00e1t \u0111\u1eb7c t\u1ea3",
  "tot-exploratory-testing": "Ki\u1ec3m th\u1eed kh\u00e1m ph\u00e1",
  "api-network-mocking-interception": "M\u00f4 ph\u1ecfng m\u1ea1ng v\u00e0 API",
  "api-spec-to-e2e-matrix": "Thi\u1ebft k\u1ebf test case t\u1eeb \u0111\u1eb7c t\u1ea3 API",
  "concurrency-and-payment-interop-qa": "Giao d\u1ecbch \u0111\u1ed3ng th\u1eddi v\u00e0 thanh to\u00e1n",
  "consumer-driven-contract-testing": "Ki\u1ec3m th\u1eed h\u1ee3p \u0111\u1ed3ng API",
  "graphql-and-grpc-testing": "Ki\u1ec3m th\u1eed GraphQL v\u00e0 gRPC",
  "backend-load-and-stress-patterns": "Ki\u1ec3m th\u1eed t\u1ea3i v\u00e0 qu\u00e1 t\u1ea3i",
  "observability-and-chaos-qa": "Gi\u00e1m s\u00e1t v\u00e0 m\u00f4 ph\u1ecfng s\u1ef1 c\u1ed1",
  "web-vitals-and-performance-profiler": "Hi\u1ec7u n\u0103ng trang web",
  "security-dast-sentinel": "Ki\u1ec3m th\u1eed b\u1ea3o m\u1eadt \u1ee9ng d\u1ee5ng",
  "skillspector-security-guard": "Ki\u1ec3m tra quy\u1ec1n c\u1ee7a k\u1ef9 n\u0103ng AI",
  "wcag-audit-patterns": "Ki\u1ec3m tra tr\u1ee3 n\u0103ng theo WCAG",
  "failure-autopsy-and-healing": "Ph\u00e2n t\u00edch v\u00e0 kh\u1eafc ph\u1ee5c l\u1ed7i",
  "flaky-test-sentinel-and-quarantine": "Test case kh\u00f4ng \u1ed5n \u0111\u1ecbnh",
  "systematic-debugging": "G\u1ee1 l\u1ed7i c\u00f3 h\u1ec7 th\u1ed1ng",
  "test-driven-development": "Ph\u00e1t tri\u1ec3n d\u1ef1a tr\u00ean ki\u1ec3m th\u1eed (TDD)",
  "verification-before-completion": "X\u00e1c minh tr\u01b0\u1edbc khi ho\u00e0n t\u1ea5t",
  "visual-regression-sentinel": "Ki\u1ec3m th\u1eed h\u1ed3i quy giao di\u1ec7n",
  "db-state-verifier-and-seeder": "Chu\u1ea9n b\u1ecb v\u00e0 ki\u1ec3m tra d\u1eef li\u1ec7u",
  "file-and-report-validator": "X\u00e1c minh t\u1ec7p v\u00e0 b\u00e1o c\u00e1o",
  "localization-and-i18n-qa": "B\u1ea3n \u0111\u1ecba h\u00f3a v\u00e0 \u0111a ng\u00f4n ng\u1eef",
  "synthetic-test-data-generator": "T\u1ea1o d\u1eef li\u1ec7u ki\u1ec3m th\u1eed",
  "formal-contract-verification": "Ki\u1ec3m tra r\u00e0ng bu\u1ed9c theo \u0111\u1eb7c t\u1ea3",
  "graphify-impact-analyzer": "Ph\u00e2n t\u00edch \u1ea3nh h\u01b0\u1edfng",
  "lean-code-ladder": "Tinh g\u1ecdn m\u00e3 ngu\u1ed3n",
  "repo-quality-audit": "\u0110\u00e1nh gi\u00e1 ch\u1ea5t l\u01b0\u1ee3ng kho m\u00e3",
  "senior-code-review": "R\u00e0 so\u00e1t m\u00e3 chuy\u00ean s\u00e2u",
  "ci-cd-pipeline-templates": "Quy tr\u00ecnh CI/CD",
  "actor-qa-swarm": "Ph\u1ed1i h\u1ee3p nh\u00f3m ki\u1ec3m th\u1eed",
  "agent-orchestration-multi-agent-optimize": "\u0110i\u1ec1u ph\u1ed1i nhi\u1ec1u t\u00e1c nh\u00e2n",
  "event-stream-qa-orchestrator": "Ki\u1ec3m th\u1eed lu\u1ed3ng s\u1ef1 ki\u1ec7n",
  "mcp-server-and-bridge-qa": "Ki\u1ec3m th\u1eed m\u00e1y ch\u1ee7 MCP",
  "persistent-planning-files": "L\u01b0u v\u00e0 ti\u1ebfp t\u1ee5c k\u1ebf ho\u1ea1ch",
  "qa-memory-os": "Tra c\u1ee9u l\u1ecbch s\u1eed ki\u1ec3m th\u1eed",
  "ai-rag-and-llm-eval": "\u0110\u00e1nh gi\u00e1 RAG v\u00e0 m\u00f4 h\u00ecnh AI",
  "meta-prompt-crafter": "So\u1ea1n ch\u1ec9 d\u1eabn cho AI",
  "mipro-prompt-compiler": "T\u1ed1i \u01b0u ch\u1ec9 d\u1eabn MIPRO",
  "qa-aci-interface": "C\u00f4ng c\u1ee5 thao t\u00e1c m\u00e3 ngu\u1ed3n cho AI",
  "token-and-context-optimizer": "T\u1ed1i \u01b0u token v\u00e0 ng\u1eef c\u1ea3nh",
  "cu-live": "\u0110i\u1ec1u khi\u1ec3n tr\u00ecnh duy\u1ec7t",
  "debug": "G\u1ee1 l\u1ed7i",
  "manual": "Ki\u1ec3m th\u1eed th\u1ee7 c\u00f4ng",
  "release-qa": "Ki\u1ec3m th\u1eed ph\u00e1t h\u00e0nh",
  "review": "R\u00e0 so\u00e1t",
  "ship": "Ph\u00e1t h\u00e0nh",
  "solo": "Th\u1ef1c hi\u1ec7n tu\u1ea7n t\u1ef1",
  "super-plan": "L\u1eadp k\u1ebf ho\u1ea1ch chi ti\u1ebft",
  "teamwork": "L\u00e0m vi\u1ec7c nh\u00f3m"
};
const skillEn={
  "auth-session-and-cookie-manager": "Sessions and cookies",
  "clean-pom-crafter": "Page object design",
  "e2e-testing-patterns": "End-to-end testing",
  "katalon-cli-runner": "Katalon runner",
  "mobile-appium-som": "Mobile testing with Appium",
  "mobile-maestro-detox-patterns": "Maestro and Detox",
  "playwright-live-interaction": "Live Playwright checks",
  "web-agent-gym-benchmarking": "Web agent benchmarks",
  "architecture-decision-records": "Architecture decisions",
  "gherkin-to-suite": "Gherkin suites",
  "manual-qa-and-rtm-bridge": "Manual testing and traceability",
  "rbt-manual-testing": "Risk-based testing",
  "review-spec": "Specification review",
  "tot-exploratory-testing": "Exploratory testing",
  "api-network-mocking-interception": "Network and API mocks",
  "api-spec-to-e2e-matrix": "OpenAPI test coverage",
  "concurrency-and-payment-interop-qa": "Concurrent payments",
  "consumer-driven-contract-testing": "Service contracts",
  "graphql-and-grpc-testing": "GraphQL and gRPC",
  "backend-load-and-stress-patterns": "Load and stress tests",
  "observability-and-chaos-qa": "Monitoring and recovery",
  "web-vitals-and-performance-profiler": "Web performance",
  "security-dast-sentinel": "Application security",
  "skillspector-security-guard": "Skill security",
  "wcag-audit-patterns": "WCAG accessibility",
  "failure-autopsy-and-healing": "Failure analysis",
  "flaky-test-sentinel-and-quarantine": "Flaky tests",
  "systematic-debugging": "Systematic debugging",
  "test-driven-development": "Test-driven development",
  "verification-before-completion": "Completion checks",
  "visual-regression-sentinel": "Visual regression",
  "db-state-verifier-and-seeder": "Database state",
  "file-and-report-validator": "Files and reports",
  "localization-and-i18n-qa": "Localization",
  "synthetic-test-data-generator": "Synthetic data",
  "formal-contract-verification": "Formal verification",
  "graphify-impact-analyzer": "Change impact",
  "lean-code-ladder": "Code reuse",
  "repo-quality-audit": "Repository quality",
  "senior-code-review": "Code review",
  "ci-cd-pipeline-templates": "CI/CD pipelines",
  "actor-qa-swarm": "Parallel test coordination",
  "agent-orchestration-multi-agent-optimize": "Agent orchestration",
  "event-stream-qa-orchestrator": "Event streams",
  "mcp-server-and-bridge-qa": "MCP servers",
  "persistent-planning-files": "Persistent plans",
  "qa-memory-os": "QA memory",
  "ai-rag-and-llm-eval": "RAG and AI evaluation",
  "meta-prompt-crafter": "Prompt design",
  "mipro-prompt-compiler": "MIPRO optimization",
  "qa-aci-interface": "Agent interface",
  "token-and-context-optimizer": "Context optimization",
  "cu-live": "Live interaction",
  "debug": "Debugging",
  "manual": "Manual QA",
  "release-qa": "Release QA",
  "review": "Review",
  "ship": "Release",
  "solo": "Solo verification",
  "super-plan": "Detailed planning",
  "teamwork": "Teamwork"
};
const skillDetails={
  "auth-session-and-cookie-manager": "Qu\u1ea3n l\u00fd phi\u00ean \u0111\u0103ng nh\u1eadp, cookie v\u00e0 quy\u1ec1n c\u1ee7a t\u1eebng vai tr\u00f2.",
  "clean-pom-crafter": "T\u00e1ch locator v\u00e0 thao t\u00e1c tr\u00ean trang kh\u1ecfi k\u1ecbch b\u1ea3n ki\u1ec3m th\u1eed.",
  "e2e-testing-patterns": "Ki\u1ec3m tra c\u00f9ng m\u1ed9t lu\u1ed3ng tr\u00ean nhi\u1ec1u tr\u00ecnh duy\u1ec7t.",
  "katalon-cli-runner": "Ch\u1ea1y b\u1ed9 ki\u1ec3m th\u1eed b\u1eb1ng Katalon CLI v\u00e0 \u0111\u00f3ng phi\u00ean sau khi ch\u1ea1y.",
  "mobile-appium-som": "T\u1ed5 ch\u1ee9c thao t\u00e1c theo m\u00e0n h\u00ecnh tr\u00ean iOS v\u00e0 Android.",
  "mobile-maestro-detox-patterns": "Ki\u1ec3m tra lu\u1ed3ng tr\u00ean thi\u1ebft b\u1ecb di \u0111\u1ed9ng v\u1edbi Maestro ho\u1eb7c Detox.",
  "playwright-live-interaction": "Ki\u1ec3m tra thao t\u00e1c v\u00e0 locator ngay tr\u00ean tr\u00ecnh duy\u1ec7t.",
  "web-agent-gym-benchmarking": "\u0110o \u0111\u1ed9 ch\u00ednh x\u00e1c v\u00e0 \u0111\u1ed9 tr\u1ec5 khi AI thao t\u00e1c tr\u00ean web.",
  "architecture-decision-records": "Ghi l\u1ea1i l\u1ef1a ch\u1ecdn k\u1ef9 thu\u1eadt, l\u00fd do v\u00e0 t\u00e1c \u0111\u1ed9ng.",
  "gherkin-to-suite": "T\u1ea1o test case t\u1eeb Gherkin v\u00e0 t\u00ecm c\u00e1c t\u00ecnh hu\u1ed1ng c\u00f2n thi\u1ebfu.",
  "manual-qa-and-rtm-bridge": "\u0110\u1ed1i chi\u1ebfu y\u00eau c\u1ea7u v\u1edbi test case, l\u1ed7i v\u00e0 \u0111i\u1ec1u ki\u1ec7n ph\u00e1t h\u00e0nh.",
  "rbt-manual-testing": "\u01afu ti\u00ean k\u1ecbch b\u1ea3n theo m\u1ee9c \u1ea3nh h\u01b0\u1edfng v\u00e0 kh\u1ea3 n\u0103ng x\u1ea3y ra l\u1ed7i.",
  "review-spec": "L\u00e0m r\u00f5 y\u00eau c\u1ea7u c\u00f2n m\u01a1 h\u1ed3 tr\u01b0\u1edbc khi vi\u1ebft test case.",
  "tot-exploratory-testing": "Kh\u00e1m ph\u00e1 lu\u1ed3ng ch\u00ednh, t\u00ecnh hu\u1ed1ng bi\u00ean v\u00e0 c\u00e1ch h\u1ec7 th\u1ed1ng ph\u1ee5c h\u1ed3i.",
  "api-network-mocking-interception": "M\u00f4 ph\u1ecfng ph\u1ea3n h\u1ed3i HTTP, \u0111\u1ed9 tr\u1ec5 v\u00e0 l\u1ed7i m\u1ea1ng.",
  "api-spec-to-e2e-matrix": "T\u1ea1o test case cho d\u1eef li\u1ec7u h\u1ee3p l\u1ec7, kh\u00f4ng h\u1ee3p l\u1ec7 v\u00e0 gi\u00e1 tr\u1ecb bi\u00ean t\u1eeb \u0111\u1eb7c t\u1ea3 OpenAPI.",
  "concurrency-and-payment-interop-qa": "Ki\u1ec3m tra giao d\u1ecbch \u0111\u1ed3ng th\u1eddi, g\u1eedi l\u1ea1i y\u00eau c\u1ea7u v\u00e0 thanh to\u00e1n tr\u00f9ng.",
  "consumer-driven-contract-testing": "\u0110\u1ed1i chi\u1ebfu d\u1eef li\u1ec7u gi\u1eefa d\u1ecbch v\u1ee5 cung c\u1ea5p v\u00e0 d\u1ecbch v\u1ee5 s\u1eed d\u1ee5ng.",
  "graphql-and-grpc-testing": "Ki\u1ec3m tra l\u1ed7i GraphQL, th\u1eddi h\u1ea1n gRPC v\u00e0 kh\u1ea3 n\u0103ng t\u01b0\u01a1ng th\u00edch.",
  "backend-load-and-stress-patterns": "\u0110o kh\u1ea3 n\u0103ng ch\u1ecbu t\u1ea3i v\u1edbi k6, Locust ho\u1eb7c JMeter.",
  "observability-and-chaos-qa": "\u0110\u1ed1i chi\u1ebfu c\u1ea3nh b\u00e1o v\u00e0 th\u1eddi gian ph\u1ee5c h\u1ed3i khi d\u1ecbch v\u1ee5 gi\u00e1n \u0111o\u1ea1n.",
  "web-vitals-and-performance-profiler": "\u0110o t\u1ed1c \u0111\u1ed9 hi\u1ec3n th\u1ecb, ph\u1ea3n h\u1ed3i v\u00e0 \u0111\u1ed9 \u1ed5n \u0111\u1ecbnh b\u1ed1 c\u1ee5c.",
  "security-dast-sentinel": "R\u00e0 so\u00e1t quy\u1ec1n truy c\u1eadp v\u00e0 nguy c\u01a1 l\u1ed9 th\u00f4ng tin nh\u1ea1y c\u1ea3m.",
  "skillspector-security-guard": "Ki\u1ec3m tra c\u1ea5u h\u00ecnh MCP v\u00e0 quy\u1ec1n c\u1ee7a c\u00e1c k\u1ef9 n\u0103ng AI.",
  "wcag-audit-patterns": "Ki\u1ec3m tra b\u00e0n ph\u00edm, \u0111\u1ed9 t\u01b0\u01a1ng ph\u1ea3n v\u00e0 nh\u00e3n tr\u1ee3 n\u0103ng.",
  "failure-autopsy-and-healing": "Ph\u00e2n t\u00edch b\u00e1o c\u00e1o JUnit v\u00e0 \u0111\u1ec1 xu\u1ea5t c\u00e1ch kh\u1eafc ph\u1ee5c.",
  "flaky-test-sentinel-and-quarantine": "T\u00ecm test case c\u00f3 k\u1ebft qu\u1ea3 kh\u00f4ng \u1ed5n \u0111\u1ecbnh v\u00e0 theo d\u00f5i c\u00e1c test case \u0111\u00e3 t\u00e1ch ri\u00eang.",
  "systematic-debugging": "T\u00e1i hi\u1ec7n l\u1ed7i v\u00e0 khoanh v\u00f9ng nguy\u00ean nh\u00e2n tr\u01b0\u1edbc khi s\u1eeda.",
  "test-driven-development": "Vi\u1ebft ki\u1ec3m th\u1eed tr\u01b0\u1edbc, sau \u0111\u00f3 b\u1ed5 sung m\u00e3 \u0111\u1ebfn khi ki\u1ec3m th\u1eed \u0111\u1ea1t.",
  "verification-before-completion": "\u0110\u1ed1i chi\u1ebfu b\u1eb1ng ch\u1ee9ng m\u1edbi v\u1edbi t\u1eebng ti\u00eau ch\u00ed nghi\u1ec7m thu.",
  "visual-regression-sentinel": "So s\u00e1nh \u1ea3nh ch\u1ee5p \u0111\u1ec3 t\u00ecm thay \u0111\u1ed5i ngo\u00e0i d\u1ef1 ki\u1ebfn.",
  "db-state-verifier-and-seeder": "Chu\u1ea9n b\u1ecb d\u1eef li\u1ec7u ri\u00eang v\u00e0 ki\u1ec3m tra thay \u0111\u1ed5i sau m\u1ed7i thao t\u00e1c.",
  "file-and-report-validator": "\u0110\u1ed1i chi\u1ebfu c\u1ea5u tr\u00fac v\u00e0 n\u1ed9i dung t\u1ec7p Excel, CSV ho\u1eb7c PDF.",
  "localization-and-i18n-qa": "Ki\u1ec3m tra \u0111\u1ecbnh d\u1ea1ng ng\u00e0y, ti\u1ec1n t\u1ec7 v\u00e0 b\u1ed1 c\u1ee5c khi \u0111\u1ed5i ng\u00f4n ng\u1eef.",
  "synthetic-test-data-generator": "T\u1ea1o d\u1eef li\u1ec7u h\u1ee3p l\u1ec7, kh\u00f4ng h\u1ee3p l\u1ec7 v\u00e0 d\u1eef li\u1ec7u bi\u00ean cho t\u1eebng test case.",
  "formal-contract-verification": "Ki\u1ec3m tra h\u1ec7 th\u1ed1ng c\u00f3 \u0111\u00e1p \u1ee9ng c\u00e1c \u0111i\u1ec1u ki\u1ec7n v\u00e0 r\u00e0ng bu\u1ed9c trong \u0111\u1eb7c t\u1ea3 hay kh\u00f4ng.",
  "graphify-impact-analyzer": "X\u00e1c \u0111\u1ecbnh ph\u1ea7n b\u1ecb \u1ea3nh h\u01b0\u1edfng v\u00e0 test case c\u1ea7n ch\u1ea1y l\u1ea1i.",
  "lean-code-ladder": "T\u00ecm ph\u1ea7n c\u00f3 th\u1ec3 d\u00f9ng l\u1ea1i tr\u01b0\u1edbc khi vi\u1ebft th\u00eam m\u00e3.",
  "repo-quality-audit": "R\u00e0 so\u00e1t l\u1ed7i, r\u1ee7i ro b\u1ea3o m\u1eadt v\u00e0 m\u00e3 d\u01b0 th\u1eeba trong d\u1ef1 \u00e1n.",
  "senior-code-review": "\u0110\u00e1nh gi\u00e1 thay \u0111\u1ed5i v\u1ec1 logic, hi\u1ec7u n\u0103ng v\u00e0 \u0111\u1ed9 ph\u1ee7 ki\u1ec3m th\u1eed.",
  "ci-cd-pipeline-templates": "Thi\u1ebft l\u1eadp ki\u1ec3m th\u1eed t\u1ef1 \u0111\u1ed9ng tr\u00ean GitHub, GitLab ho\u1eb7c Jenkins.",
  "actor-qa-swarm": "Chia nh\u00f3m test case \u0111\u1ec3 ch\u1ea1y \u0111\u1ed9c l\u1eadp.",
  "agent-orchestration-multi-agent-optimize": "Ph\u00e2n b\u1ed5 c\u00f4ng vi\u1ec7c v\u00e0 \u0111o hi\u1ec7u qu\u1ea3 c\u1ee7a t\u1eebng t\u00e1c nh\u00e2n AI.",
  "event-stream-qa-orchestrator": "Theo d\u00f5i th\u1ee9 t\u1ef1 s\u1ef1 ki\u1ec7n v\u00e0 truy v\u1ebft t\u1eebng thao t\u00e1c.",
  "mcp-server-and-bridge-qa": "X\u00e1c minh giao ti\u1ebfp, d\u1eef li\u1ec7u tr\u1ea3 v\u1ec1 v\u00e0 quy\u1ec1n truy c\u1eadp MCP.",
  "persistent-planning-files": "L\u01b0u k\u1ebf ho\u1ea1ch \u0111\u1ec3 l\u1ea7n sau ti\u1ebfp t\u1ee5c t\u1eeb b\u01b0\u1edbc \u0111ang l\u00e0m.",
  "qa-memory-os": "Tra c\u1ee9u k\u1ebft qu\u1ea3 v\u00e0 b\u1eb1ng ch\u1ee9ng c\u1ee7a c\u00e1c l\u1ea7n ki\u1ec3m th\u1eed tr\u01b0\u1edbc.",
  "ai-rag-and-llm-eval": "Ki\u1ec3m tra AI c\u00f3 t\u00ecm \u0111\u00fang t\u00e0i li\u1ec7u v\u00e0 tr\u1ea3 l\u1eddi s\u00e1t n\u1ed9i dung ngu\u1ed3n hay kh\u00f4ng.",
  "meta-prompt-crafter": "Chuy\u1ec3n y\u00eau c\u1ea7u th\u00e0nh ch\u1ec9 d\u1eabn r\u00f5 r\u00e0ng cho m\u00f4 h\u00ecnh AI.",
  "mipro-prompt-compiler": "Th\u1eed v\u00e0 so s\u00e1nh ch\u1ec9 d\u1eabn theo k\u1ebft qu\u1ea3 ki\u1ec3m th\u1eed.",
  "qa-aci-interface": "Xem m\u00e3 v\u00e0 ki\u1ec3m tra t\u00e1c \u0111\u1ed9ng c\u1ee7a t\u1eebng thay \u0111\u1ed5i nh\u1ecf.",
  "token-and-context-optimizer": "R\u00fat g\u1ecdn log, gi\u1eef l\u1ea1i th\u00f4ng tin c\u1ea7n cho vi\u1ec7c ph\u00e2n t\u00edch.",
  "cu-live": "\u0110i\u1ec1u khi\u1ec3n tr\u00ecnh duy\u1ec7t ho\u1eb7c \u1ee9ng d\u1ee5ng theo t\u1eebng b\u01b0\u1edbc.",
  "debug": "T\u00e1i hi\u1ec7n s\u1ef1 c\u1ed1, x\u00e1c \u0111\u1ecbnh nguy\u00ean nh\u00e2n v\u00e0 ki\u1ec3m tra b\u1ea3n s\u1eeda.",
  "manual": "Vi\u1ebft test case th\u1ee7 c\u00f4ng d\u1ef1a tr\u00ean y\u00eau c\u1ea7u.",
  "release-qa": "Ch\u1ea1y regression Playwright Python v\u00e0 smoke cu-live cho m\u1ed7i \u0111\u1ee3t l\u00ean production.",
  "review": "R\u00e0 so\u00e1t thay \u0111\u1ed5i v\u00e0 ch\u1ec9 ra r\u1ee7i ro tr\u01b0\u1edbc khi b\u00e0n giao.",
  "ship": "Ki\u1ec3m tra \u0111i\u1ec1u ki\u1ec7n v\u00e0 chu\u1ea9n b\u1ecb b\u1ea3n ph\u00e1t h\u00e0nh.",
  "solo": "Ki\u1ec3m tra tu\u1ea7n t\u1ef1 t\u1eeb t\u00e1i hi\u1ec7n l\u1ed7i \u0111\u1ebfn x\u00e1c minh k\u1ebft qu\u1ea3.",
  "super-plan": "Chia c\u00f4ng vi\u1ec7c th\u00e0nh c\u00e1c m\u1ed1c c\u00f3 ti\u00eau ch\u00ed nghi\u1ec7m thu.",
  "teamwork": "Chia c\u00f4ng vi\u1ec7c \u0111\u1ec3 c\u00e1c nh\u00f3m c\u00f3 th\u1ec3 th\u1ef1c hi\u1ec7n \u0111\u1ed9c l\u1eadp."
};
const names={auto:'Auto',agy_cli:'Antigravity',codex_cli:'ChatGPT / Codex',claude_cli:'Claude Code',ollama_local:'Ollama Local',deterministic_only:'0-Token Deterministic'};
const views={chat:{draft:'',skills:[],source:'',model:'',effort:'',fast:false},qa:{draft:'',skills:[],source:'',model:'',effort:'',fast:false}};
const modelCache=new Map();
let lang='en',view='chat',workspace,backends=[],models=[],resolved='',generation=0,loading=false;
let testcase='',running=false,cursor=0,lastEscape=-1000,pending=null,exportButton=null,uploading=false,connected=false;
let statusKey='Connecting…',notice='',qaMode='dry-run';
const current=()=>views[view], t=key=>lang==='vi'?(vi[key]||key):key;
const headers={'X-Synapse-Ui-Token':capability};
async function api(path, body){
  const opts={headers:{...headers}};
  if(body!==undefined){
    opts.method='POST';opts.body=body instanceof File?body:JSON.stringify(body);
    if(!(body instanceof File))opts.headers['Content-Type']='application/json';
  }
  const res=await fetch('/api/'+path,opts);
  if(!res.ok)throw new Error((await res.json()).error||'Request failed');
  return res;
}
const post=async(path,data={})=>(await api(path,data)).json();
const get=async path=>(await api(path)).json();
function node(tag,parent,text='',klass=''){const el=document.createElement(tag);el.className=klass;el.textContent=text;parent.append(el);return el}
function bind(el,key){el.dataset.t=key;el.textContent=t(key);return el}
function line(el,...parts){el.dataset.parts=JSON.stringify(parts);el.textContent=parts.map(t).join('');return el}
function title(el,key){el.title=t(key);el.setAttribute('aria-label',t(key))}
function state(key){statusKey=key;$('state').textContent=t(key);$('state').classList.toggle('waiting',running)}
function message(key=''){notice=key;$('notice').textContent=t(key)}
function report(err){message(vi[err.message]?err.message:'Request failed. Check the inputs and try again.')}
function action(parent,label,fn,style=''){const btn=bind(node('button',parent,'',style),label);btn.onclick=()=>fn(btn).catch(report);return btn}
function scrollEnd(){const box=$('timeline');box.scrollTop=box.scrollHeight}
function card(parent,label,detail='',kind=''){
  const el=node('div',parent,'','card '+kind);
  bind(node('div',el,'','title'),label);
  if(detail)bind(node('div',el,'','meta'),detail);return el;
}
function intro(){
  const chat=view==='chat';
  $('welcome').hidden=!!$(chat?'conversation':'feed').childElementCount;
  $('intro').textContent=t(chat?'How can I help?':'What should we test?');
  $('sub').textContent=t(chat?'Ask a question, draft a test plan, or choose a Hub skill for a more specific answer.':'Describe a task or attach test cases. Follow each step as it runs in Chrome.');
  $('example').querySelector('span').textContent=t(chat?'Plan a test strategy':'Verify text on a page');
  $('example2').querySelector('span').textContent=t(chat?'Explore Hub skills':'Test a checkout flow');
  updateSamples();
  $('goal').placeholder=t(chat?'Ask Synapse anything…':'Describe your QA goal…');
  $('goal').setAttribute('aria-label',$('goal').placeholder);
  title($('send'),chat?'Send message':'Run goal');
  $('shortcut').textContent=t(running?'Press Esc twice to stop':'Shift + Enter for a new line');
}
function localize(){
  document.documentElement.lang=lang;
  document.title='Synapse · '+t('Chat')+' & '+t('Browser QA');
  $('language').setAttribute('aria-label',t('Language'));
  for(const id of ['en','vi'])$(id).setAttribute('aria-pressed',String(id===lang));
  document.querySelectorAll('[data-t]').forEach(el=>el.textContent=t(el.dataset.t));
  document.querySelectorAll('[data-parts]').forEach(el=>line(el,...JSON.parse(el.dataset.parts)));
  for(const [id,key] of Object.entries({attach:'Attach tests (.md or .xlsx)',chip:'Remove attachment',reload:'Refresh sources and models',effort:'Reasoning effort',mode:'Safety mode',skills:'Hub skills',stop:'Press Esc twice to stop',fast:'Fast mode can use more subscription quota',url:'Target URL (optional)',search:'Search skills…'}))title($(id),key);
  $('url').placeholder=$('url').title;$('search').placeholder=$('search').title;$('full').alt=t('View screenshot');
  $('guideHint').textContent=t('Select up to 4 guides. The AI receives their instructions with each request. This does not run Hub commands.');
  intro();state(statusKey);message(notice);renderSources();renderModels();renderTags();
  if($('picker').open)renderSkills();
}
for(const code of ['en','vi'])$(code).onclick=async()=>{
  try{await post('language',{language:code});lang=code;localize()}catch(err){report(err)}
};
function option(parent,value,label){const el=node('option',parent,label);el.value=value;return el}
function renderSources(){
  const list=$('backend');list.replaceChildren();
  for(const b of backends){
    if(view==='chat'&&b.id==='deterministic_only')continue;
    const opt=option(list,b.id,t(names[b.id])+(b.installed?'':' · '+t('Missing')));
    opt.disabled=!b.installed;
  }
  list.value=current().source;
  $('sourceDot').className='dot '+(list.selectedIndex>=0&&!list.selectedOptions[0].disabled?'ready':'missing');
}
function renderModels(){
  const cfg=current(),el=$('model'),selected=models.find(m=>m.id===cfg.model);
  el.replaceChildren();
  const label=loading?'Loading…':'Default';
  option(el,'',t(label)+(cfg.source==='auto'&&resolved?' · '+names[resolved]:''));
  for(const model of models)option(el,model.id,model.label);
  el.value=selected?cfg.model:'';el.title=el.selectedOptions[0]?.textContent||'';
  const effort=$('effort');effort.replaceChildren();
  if(!selected?.grouped)option(effort,'',t('Thinking'));
  for(const level of selected?.efforts||[])option(effort,level,t(level));
  if(!loading){
    if(!selected)cfg.model='';
    cfg.effort=selected?.efforts.includes(cfg.effort)?cfg.effort:(selected?.grouped?selected.efforts[0]:'');
    cfg.fast=!!selected?.fast&&cfg.fast;
  }
  effort.value=cfg.effort;
  $('effortWrap').hidden=!selected?.efforts.length;
  $('fast').hidden=!selected?.fast;$('fast').setAttribute('aria-pressed',String(cfg.fast));
  $('modelWrap').hidden=cfg.source==='deterministic_only';
  $('skills').hidden=$('modelWrap').hidden;
  locks();
}
function cfgReason(){return current().effort?t(current().effort):t('Automatic reasoning')}
function locks(){
  const blocked=running||uploading;
  for(const id of ['qa','chat','mode','backend','close','new','attach','turns','url','chip','skills','fast','effort','reload'])$(id).disabled=blocked;
  $('url').disabled=blocked||view==='chat';
  $('model').disabled=blocked||loading||!models.length;
  $('send').hidden=running;$('stop').hidden=!running;
  $('send').disabled=blocked||!connected||!resolved||loading;
  if(!running&&connected)$('state').textContent=t(loading?'Loading models…':statusKey);
  $('model').setAttribute('aria-description',t('Choose a model to see its reasoning and speed options.'));
  $('effort').setAttribute('aria-description',cfgReason());
}
async function loadModels(){
  const id=++generation,source=current().source;
  models=[];resolved='';loading=true;renderModels();
  try{
    if(!backends.some(b=>b.id===source&&b.installed)){
      message(view==='chat'?'Chat needs an AI source. Use Browser QA for offline steps.':'Choose an installed source.');return;
    }
    if(source==='deterministic_only'){resolved='host_mcp';return}
    const result=modelCache.get(source)||await get('models?backend='+encodeURIComponent(source));
    if(id!==generation)return;
    models=result.models;resolved=result.resolved;modelCache.set(source,result);
  }catch(err){if(id===generation)report(err)}
  finally{if(id===generation){loading=false;renderModels()}}
}
async function refresh(){
  const data=await get('backends');backends=data.backends;modelCache.clear();
  for(const key of ['chat','qa']){
    const cfg=views[key];
    if(!backends.some(b=>b.id===cfg.source&&b.installed))cfg.source=key==='qa'&&!backends[0].installed?'deterministic_only':'auto';
  }
  message();renderSources();await loadModels();
}
$('reload').onclick=()=>refresh().catch(report);
$('backend').onchange=()=>{
  Object.assign(current(),{source:$('backend').value,model:'',effort:'',fast:false});
  if(current().source==='deterministic_only')current().skills=[];
  message(view==='chat'?'Chat history stays separate for each source.':'');
  renderTags();renderSources();loadModels();
};
$('model').onchange=()=>{Object.assign(current(),{model:$('model').value,effort:'',fast:false});renderModels()};
$('effort').onchange=()=>{current().effort=$('effort').value;locks()};
$('fast').onclick=()=>{current().fast=!current().fast;renderModels();message(current().fast?'Fast mode can use more subscription quota':'')};
function switchView(key){
  current().draft=$('goal').value;view=key;$('app').dataset.view=key;
  for(const id of ['qa','chat'])$(id).setAttribute('aria-pressed',String(key===id));
  $('url').disabled=key==='chat'||running;$('goal').value=current().draft;
  message();intro();renderTags();renderSources();loadModels();scrollEnd();
  if(key==='qa'&&$('mode').value==='drive')message('Drive performs real actions in Chrome.');
}
for(const id of ['qa','chat'])$(id).onclick=()=>switchView(id);
function skillName(id){return (lang==='vi'?skillVi:skillEn)[id]||id.replaceAll('-',' ')}
function skillSummary(item){return (lang==='vi'&&skillDetails[item.id])||item.summary||item.id}
function renderTags(){
  $('tags').replaceChildren();
  for(const name of current().skills){
    const tag=node('button',$('tags'),skillName(name)+' ×');tag.type='button';tag.disabled=running;
    tag.onclick=()=>{current().skills=current().skills.filter(i=>i!==name);renderTags()};
  }
}
function renderSkills(){
  const needle=$('search').value.trim().toLowerCase(),cfg=current(),list=$('list');
  $('guideTitle').textContent=t('Hub skills')+' · '+cfg.skills.length+'/4';
  list.replaceChildren();
  for(const item of workspace.skills){
    if(![item.id,item.summary,item.domain,skillName(item.id),skillSummary(item)].join(' ').toLowerCase().includes(needle))continue;
    const label=node('label',list),box=node('input',label);
    box.type='checkbox';box.checked=cfg.skills.includes(item.id);box.disabled=!box.checked&&cfg.skills.length>=4;
    const content=node('span',label,skillName(item.id));
    content.title=item.id;node('small',content,skillSummary(item));
    box.onchange=()=>{
      cfg.skills=box.checked?[...cfg.skills,item.id]:cfg.skills.filter(i=>i!==item.id);
      $('guideTitle').textContent=t('Hub skills')+' · '+cfg.skills.length+'/4';
      list.querySelectorAll('input').forEach(b=>b.disabled=!b.checked&&cfg.skills.length>=4);
      renderTags();
    };
  }
  if(!list.childElementCount)bind(node('p',list),'No matching skills');
}
$('skills').onclick=()=>{$('search').value='';renderSkills();$('picker').showModal();$('search').focus()};
$('apply').onclick=()=>$('picker').close();$('search').oninput=renderSkills;
$('new').onclick=()=>{if($('conversation').childElementCount)$('reset').showModal();else clearDraft()};
$('keep').onclick=()=>$('reset').close();
function clearDraft(){views.chat.draft='';views.chat.skills=[];if(view==='chat'){$('goal').value='';updateSamples();renderTags()}}
$('clear').onclick=async()=>{try{await post('new-chat');$('reset').close()}catch(err){report(err)}};
function busy(on){
  running=on;locks();intro();renderTags();state(on?(view==='chat'?'Working…':'Running in Chrome'):'Ready');
  if(!on&&pending){pending.remove();pending=null}
}

async function upload(file){
  if(!file||running||uploading)return;
  if(view!=='qa')return message('Use Browser QA to attach test cases.');
  if(!/\.(md|xlsx)$/i.test(file.name)||file.size>5242880)return message('Choose a .md or .xlsx file up to 5 MB.');
  uploading=true;locks();
  try{
    const saved=await post('upload-testcase?filename='+encodeURIComponent(file.name),file);
    testcase=saved.testcase_path;$('chip').querySelector('span').textContent=file.name;$('chip').hidden=false;
  }finally{uploading=false;locks()}
}
$('chip').onclick=()=>{testcase='';$('chip').hidden=true;$('file').value=''};
$('attach').onclick=()=>$('file').click();
$('file').onchange=()=>upload($('file').files[0]).catch(report);
for(const type of ['dragover','dragleave','drop'])document.addEventListener(type,e=>{
  e.preventDefault();$('composer').classList.toggle('drag',type==='dragover');
  if(type==='drop')upload(e.dataTransfer.files[0]).catch(report);
});
function updateSamples(){
  const drafting=Boolean($('goal').value);
  $('example').hidden=drafting;
  $('example2').hidden=drafting&&view!=='chat';
}
$('goal').addEventListener('input',updateSamples);
function sample(goal){
  if(!$('goal').value)$('goal').value=goal;
  updateSamples();
  $('goal').focus();
}
$('example').onclick=()=>sample(view==='chat'?t('Build a test strategy for a mobile checkout flow. Prioritize the biggest risks.'):'Verify text "Welcome"');
$('example2').onclick=()=>view==='chat'?$('skills').click():sample(t('Add an item to the cart and verify the order summary. Stop before payment.'));
$('mode').onchange=()=>message($('mode').value==='drive'?'Drive performs real actions in Chrome.':'Browser actions will be simulated.');
$('composer').onsubmit=async e=>{
  e.preventDefault();if($('send').disabled)return;
  const chat=view==='chat',goal=$('goal').value.trim();
  if((chat||!testcase)&&!goal)return $('goal').focus();
  const cfg=current(),body={goal,backend:cfg.source,model:cfg.model,effort:cfg.effort,fast:cfg.fast,skills:cfg.skills,resolved};
  if(!chat)Object.assign(body,{url:$('url').value.trim(),mode:$('mode').value,max_turns:+$('turns').value,testcase_path:testcase});
  const msg=chat?null:node('div',$('feed'),'','msg');
  const label=goal||$('chip').querySelector('span').textContent;
  busy(true);message();scrollEnd();
  try{
    await post(chat?'chat':'run',body);
    if($('goal').value.trim()===goal){$('goal').value='';updateSamples()}
    if(msg){msg.textContent=label;testcase='';$('chip').hidden=true;$('file').value=''}
  }catch(err){msg?.remove();busy(false);report(err)}
};
$('goal').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('composer').requestSubmit()}};
$('stop').onclick=()=>post('stop').catch(report);
$('close').onclick=async()=>{try{await post('close-browser');if(exportButton)exportButton.disabled=true;state('Browser closed')}catch(err){report(err)}};
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape'||e.repeat||!running)return;
  const now=performance.now();if(now-lastEscape<600){$('stop').click();lastEscape=-1000}else lastEscape=now;
},true);
$('dismiss').onclick=()=>$('viewer').close();
async function thumbnail(parent,file){
  const blob=await (await api('screenshot?file='+encodeURIComponent(file))).blob();
  const img=node('img',parent,'','thumb');img.alt=t('View screenshot');img.src=URL.createObjectURL(blob);
  img.tabIndex=0;img.setAttribute('role','button');img.onclick=()=>{$('full').src=img.src;$('viewer').showModal()};
  img.onkeydown=e=>{if(e.key==='Enter'||e.key===' ')img.click()};
}
function reply(parent,text){
  const block=node('div',parent,'','reply');
  for(const [i,part] of text.split('```').entries()){
    if(i%2){node('pre',block,part.replace(/^\w*\n/,''));continue}
    for(const [n,chunk] of part.split('**').entries())node(n%2?'strong':'span',block,chunk);
  }
  action(parent,'Copy',async button=>{await navigator.clipboard.writeText(text);bind(button,'Copied')},'copy');
}
function display(e){
  const feed=$('feed'),chat=$('conversation');
  if(e.event==='chat_reset'){
    chat.replaceChildren();clearDraft();intro();return;
  }
  if(e.event==='chat_start'){
    node('div',chat,e.text,'msg');
    node('div',chat,[names[e.backend],e.model,...e.skills].filter(Boolean).join(' · '),'meta');busy(true);
  }else if(e.event==='chat_done'){
    reply(chat,e.text);busy(false);
  }else if(e.event==='chat_error'){
    const signIn=e.backend==='claude_cli'?'Open Claude Code and run /login, then retry.':'Sign in to the selected CLI, then retry.';
    const error=e.reason==='login'?signIn:e.reason==='timeout'?'The source took too long to respond.':'Check the selected model, CLI sign-in and connection, then retry.';
    card(chat,'Reply unavailable',error,'alert');busy(false);
  }else if(e.event==='session_start'){
    if(exportButton)exportButton.disabled=true;
    $('mode').value=qaMode=e.mode;
    line(node('div',feed,'','meta'),names[e.resolved],' · ',e.mode==='drive'?'Drive':e.mode==='dry-run'?'Dry run':'Read only');busy(true);
  }else if(e.event==='observed'||e.event==='planned'){
    $('state').textContent=t('Turn')+' '+e.turn+' · '+(e.steps??e.elements)+' '+t(e.steps===undefined?'elements':'steps');
  }else if(e.event==='step_done'){
    const block=node('div',feed,'','card step'),item=node('div',block);
    node('div',item,'T'+e.turn+' · '+e.action+'  '+e.target,'title');
    line(node('div',item,'',e.ok&&e.evidence_chain_valid?'good':'bad'),e.ok?(qaMode==='drive'?'Passed':'Simulated'):'Failed',' · ',e.latency_ms,' ms · ',e.evidence_chain_valid?'Chain verified':'Invalid chain');
    if(e.screenshot)thumbnail(block,e.screenshot).catch(()=>bind(node('span',block,'','small'),'Preview expired'));
  }else if(e.event==='verified'){
    line(node('div',feed,'','meta'),'Console errors',' ',e.console_errors,' · ','Network errors',' ',e.network_errors);
  }else if(e.event==='needs_human'){
    state('Waiting for you');
    const block=card(feed,e.bug_draft?'Review before submitting':'Your input is needed','','alert');
    if(e.bug_draft)node('pre',block,e.bug_draft);
    else line(node('div',block,'','meta'),'Complete this in Chrome, then resume',' · ',e.reason);
    const buttons=node('div',block,'','action');pending=buttons;
    const decide=async approved=>{
      await post('confirm',{approved,confirmation_id:e.confirmation_id});buttons.remove();if(running&&pending===buttons)state('Running in Chrome');
    };
    action(buttons,e.bug_draft?'Approve & Submit':'Resume',()=>decide(true),'primary');
    action(buttons,'Cancel',()=>decide(false));
  }else if(e.event==='done'){
    busy(false);
    const block=card(feed,qaMode==='drive'?'Run complete':'Simulation complete');
    line(node('div',block,'','meta'),e.passed_steps,' ',e.passed_steps===1?'step':'steps',' · ',e.failed_steps,' ','failed',e.exportable?' · ':'',e.exportable?'Chain verified':'');
    if(e.exportable&&e.failed_steps===0){
      exportButton=action(node('div',block,'','action'),'Export Playwright (.spec.ts)',async btn=>{
        btn.disabled=true;
        try{
          const r=await post('export-playwright');bind(btn,'Exported');node('div',block,r.files.join('\n'),'meta');
          if(r.inputs?.length)line(node('div',block,'','meta'),'Replay inputs',' · ',r.inputs.join(', '));scrollEnd();
        }catch(err){btn.disabled=false;report(err)}
      },'primary');
    }else if(qaMode==='drive')bind(node('div',block,'','meta'),'Verify text or a URL to enable export.');
  }else if(e.event==='error'||e.event==='stopped'){
    const detail=lang==='vi'&&!vi[e.reason]&&!e.reason?.startsWith('CU_')?'Request failed. Check the inputs and try again.':e.reason;
    busy(false);card(e.chat?chat:feed,e.event==='error'?'Run failed':'Stopped',detail,'alert');
  }
  intro();scrollEnd();
}
async function events(){
  try{
    const res=await api('events?after='+cursor),reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
    connected=true;locks();$('connected').className='dot ready';if(!running)state('Ready');
    let buffer='',activeView=view;
    while(true){
      const chunk=await reader.read();if(chunk.done)break;buffer+=chunk.value;
      let sep;while((sep=buffer.indexOf('\n\n'))>=0){
        const packet=buffer.slice(0,sep);buffer=buffer.slice(sep+2);
        const match=packet.match(/^id: (\d+)\ndata: (.+)$/);
        if(match){
          const event=JSON.parse(match[2]);display(event);cursor=Number(match[1]);
          if(event.event==='session_start'||event.event==='chat_start')activeView=event.chat?'chat':'qa';
        }
      }
      if(running&&view!==activeView)switchView(activeView);
    }
  }catch(err){report(err)}
  connected=false;locks();state('Offline');$('connected').className='dot missing';
  setTimeout(events,1500);
}
async function init(){
  $('chat').setAttribute('aria-pressed','true');$('qa').setAttribute('aria-pressed','false');localize();
  if(!capability)return message('Open the private launch URL from the app launcher.');
  workspace=await get('workspace');lang=workspace.language;localize();
  $('skills').title=t('Hub skills')+' · '+workspace.skills.length;
  const initial=refresh();events();await initial;
}
init().catch(report);
</script></body></html>
'''
