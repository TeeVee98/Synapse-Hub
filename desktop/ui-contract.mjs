// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
import {chromium} from "playwright-core";
import assert from "node:assert/strict";
const browser = await chromium.launch({channel:"chrome", headless:true});
try {
 const page=await browser.newPage({viewport:{width:1150,height:776}});
 page.setDefaultTimeout(3000);
 const errors=[];
 page.on("pageerror",e=>errors.push(e.message));
 const requests=[];
 page.on("request",r=>{if(!r.url().startsWith("file:")) requests.push(r.url())});
 await page.addInitScript(()=>{
  const records=Array.from({length:67},(_,i)=>({id:"sample."+i,day:20800,source:i%2+1,origin:i%2?"local":"ci",
   token:"00000"+i,attempt:1,duration:1335,position:i,outcome:"fail",occurrences:3,retry:i%2?null:"pass",version:0,label:"pending",
   detail:{title:["TC_031 • Verify checkout summary after adding two items to the cart","TC_047 • Apply a discount code to a booking","TC_082 • Change guest information","TC_103 • Verify the shopping cart total"][i%4],
    message:"Error: Expected checkout summary to be visible.\nExpected: 2 items\nReceived: 1 item\n\nCall log:\n  - waiting for cart summary <img src=x onerror=alert(1)>"}}));
  window.calls=[];
  window.__TAURI__={core:{invoke:async(action,{input}={})=>{
    if(action==="choose")return "/sample/QA";
    window.calls.push(input.op);
    if(input.op==="preview")return {hints:["Playwright"],formats:["XML"],folders:["/sample/QA/reports"]};
    if(input.op==="set"){
      let r=records.find(r=>r.id===input.id); assertVersion(r,input);r.label=input.label;r.version++;
    }
    function assertVersion(r,input){if(!r||r.version!==input.version)throw "stale";}
    const rows=records.filter(r=>(!input.source||input.source===r.source)&&
      (input.filter==="all"||(input.filter==="reviewed"?r.label!=="pending":r.label===(input.filter||"pending"))));
    const pending=records.filter(r=>r.label==="pending").length;
    const queue={rows,sources:[1,2],total:67,page_size:100,page:0,classified:67-pending,pending,matches:rows.length,used:39400000};
    if(["list","set"].includes(input.op))return structuredClone(queue);
    return structuredClone({enabled:true,level:"ok",used:39400000,limit:268435456,observations:276590,archives:131,
      projects:{"1":"Shop Demo","2":"Hotel Demo"},queue,recent:records,reports:[{framework:"k6",format:"JSON",requests:50,failures:1,source:2,day:20800,origin:"local",avg:30,p95:70}],
      entries:[{id:"1",scope:1,name:"42 / playwright-report",ci:true,kind:"playwright",at:1780000000},
       {id:"2",scope:2,name:"/sample/Hotel Demo/allure-results",kind:"allure",at:0}]});
  }}};
 });
 await page.goto(new URL("ui/index.html",import.meta.url).href);
 await page.locator("#tab-review").waitFor();
 const click=selector=>page.locator(selector).click();
 const capture=async name=>{if(process.env.PREVIEW) await page.screenshot({path:process.env.PREVIEW+"/"+name+".png"})};
 const pixels=async()=>page.evaluate(()=>({width:document.body.scrollWidth,height:document.body.scrollHeight,view:[innerWidth,innerHeight]}));
 await click("#tab-review");
 await page.locator("#caseTitle").waitFor();
 assert.equal(await page.locator("#save").isDisabled(),true);
 assert.equal(await page.locator("img[src=x]").count(),0);
 await capture("review");
 await click("#expand");
 assert.match(await page.locator("dialog[open]").innerText(),/Received: 1 item/);
 await page.keyboard.press("Escape");
 await page.locator("#query").fill("Received: 1 item");
 assert.equal(await page.locator("#queue button").count(),67);
 await page.locator("#query").fill("missing text");
 assert.equal(await page.locator("#queue button").count(),0);
 await page.locator("#query").fill("");
 await click("#skip");
 assert.match(await page.locator("#caseTitle").innerText(),/TC_047/);
 await page.keyboard.press("2");
 assert.equal(await page.locator("#save").isEnabled(),true);
 const perf=await page.evaluate(async()=>{
  const times=[];
  for(let i=0;i<48;i++){
    const target=["sources","results","reports","review"][i%4];
    const start=performance.now();
    document.querySelector("#tab-"+target).click();
    if(!document.getElementById(target).getClientRects().length) throw Error(target);
    times.push(performance.now()-start);
    await new Promise(r=>requestAnimationFrame(r));
  }
  return {p95:times.sort((a,b)=>a-b)[45],max:Math.max(...times),calls:window.calls};
 });
 assert.deepEqual(perf.calls,["view"]);
 assert.equal(await page.locator("#save").isEnabled(),true);
 await page.keyboard.press("Control+Enter");
 await page.waitForFunction(()=>window.calls.includes("set"));
 await page.locator("#filter").selectOption("reviewed");
 await page.waitForFunction(()=>document.querySelector("#reopen")?.getClientRects().length);
 await click("#reopen");
 await page.waitForFunction(()=>window.calls.filter(c=>c==="set").length===2);
 await page.locator("#filter").selectOption("pending");
 await page.setViewportSize({width:840,height:610});
 await capture("small");
 assert.ok(await page.locator("#save").evaluate(b=>b.getBoundingClientRect().bottom<innerHeight));
 await page.locator("#tab-review").focus();
 await page.keyboard.press("ArrowRight");
 assert.equal(await page.locator("#tab-results").getAttribute("aria-selected"),"true");
 const layout=await pixels();
 assert.ok(layout.width<=840 && layout.height<=610,JSON.stringify(layout));
 for(const tab of ["results","reports","sources"]){
   await click("#tab-"+tab);
   assert.ok((await page.locator("#"+tab).innerText()).includes("Demo"));
 }
 await page.setViewportSize({width:1150,height:776});
 await capture("sources");
 await click("#add");
 await click("#detect");
 await page.locator("dialog[open] input[type=checkbox]").waitFor();
 assert.equal(await page.locator("dialog[open] input[type=checkbox]").isChecked(),false);
 await page.keyboard.press("Escape");
 await page.emulateMedia({colorScheme:"dark",reducedMotion:"reduce"});
 await click("#tab-review");
 await capture("dark");
 assert.deepEqual(errors,[]);
 assert.deepEqual(requests,[]);
 console.log(JSON.stringify({tabSwitchStyleAndLayoutMs:perf,layout,externalRequests:requests.length}));
}finally{await browser.close()}
