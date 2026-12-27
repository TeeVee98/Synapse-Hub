// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
// SPDX-License-Identifier: MIT
async function request(endpoint, options) {
    const response = await fetch(getApiUrl(endpoint),{cache:'no-store',signal:AbortSignal.timeout(12000),...options});
    if(!response.ok) throw Error('HTTP '+response.status);
    const result = await response.json();
    if(!result || typeof result!=='object' || result.error) throw Error(tr('Phản hồi lỗi','Invalid response'));
    return result;
}
function setActionButtonsDisabled(disabled){
    document.querySelectorAll('.action-btn').forEach(btn=>{btn.disabled=disabled || !onlinePage;});
}
const stateLabels = {
    IDLE:['Chưa có lần chạy nào','No runs yet'],
    RUNNING:['Đang kiểm tra','Running'],
    CANCELLING:['Đang hủy','Cancelling'],
    CANCELLED:['Đã hủy','Cancelled'],
    FAILED:['Kiểm tra thất bại','Check failed'],
    PASSED:['Kiểm tra đạt','Check passed'],
    UNKNOWN:['Chưa đọc được kết quả','Results unavailable'],
    OFFLINE:['Báo cáo ngoại tuyến','Offline report'],
    LOADING:['Đang tải kết quả','Loading results']
};
let job = {status:onlinePage?'LOADING':'OFFLINE'};
let jobHistory = [];
let refreshPending=false;
function renderTrend(){
    const host=$('run-trend');
    const title=document.createElement('h3');
    title.className='panel-subhead';
    title.textContent=tr('Thời gian chạy · 12 lần gần nhất','Duration · last 12 runs');
    host.replaceChildren(title);
    if(job.history_error)host.append(tr('Không lưu được lần chạy này trên máy.','This run could not be saved locally.'));
    const rows=jobHistory.slice();
    if(!rows.length) {
        host.append(tr('Chưa có lần chạy hoàn tất.','No completed runs yet.'));
        return;
    }
    const max=Math.max(.001,...rows.map(row=>row.end_time-row.start_time));
    for(const entry of rows.reverse()){
        const row=document.createElement('div');
        row.className='trend';
        const meter=document.createElement('meter');
        meter.max=max;
        meter.value=entry.end_time-entry.start_time;
        const stamp=stampOf(entry.start_time*1000);
        const earlier=rows.slice(rows.indexOf(entry)+1).find(it=>it.command===entry.command && it.status==='PASSED');
        const change=earlier && entry.status==='PASSED'?meter.value-(earlier.end_time-earlier.start_time):null;
        const label=stamp+' · '+entry.command+' · '+tr(...stateLabels[entry.status])
            +(change===null?'':' · '+(change>0?'+':'')+change.toFixed(2)+' s '+tr('so với lần đạt trước','vs previous pass'));
        meter.setAttribute('aria-label',label);
        row.append(label,meter,meter.value.toFixed(1)+' s');
        host.append(row);
    }
}
function renderJob(){
    renderRecent();
    const active = ['RUNNING','CANCELLING'].includes(job.status);
    const bits=[];
    if(job.command && !job.start_time) bits.push(job.command);
    if(job.start_time){
        bits.push(stampOf(job.start_time*1000));
        bits.push(Math.max(0,(job.end_time || Date.now()/1000)-job.start_time).toFixed(1)+' s');
    }
    if(job.exit_code!=null) bits.push(tr('Mã thoát ','Exit code ')+job.exit_code);
    if(active && job.step) bits.push(tr('Đang ở cổng ','At gate ')+job.step);
    const archived=job.status==='IDLE' ? jobHistory.at(-1) : null;
    if(archived)bits.push(stampOf(archived.start_time*1000));
    else if(job.status==='IDLE') bits.push(tr('Bắt đầu bằng kiểm tra môi trường hoặc xem báo cáo từng cổng.','Start with an environment check or inspect the gate report.'));
    if(!bits.length) bits.push(onlinePage?tr('Kết quả mới nhất trong phiên máy chủ này.','Latest result in this server session.'):tr('Mở Portal trên máy chủ để chạy kiểm tra.','Open the live portal to run checks.'));
    const first=$('console-output').querySelector('.line-fail');
    document.querySelectorAll('.job-summary').forEach(el=>{
        const heading=document.createElement('h2');
        const taskNames = {doctor:['Kiểm tra môi trường','Environment check'],verify:['Toàn bộ','Full check'],
            'hub-verify':['Toàn bộ','Full check'],'fast-gate':['Kiểm tra nhanh','Fast check']};
        const task=archived || job;
        const name = Object.hasOwn(taskNames,task.command)?tr(...taskNames[task.command]):task.command;
        const isVerification=['verify','hub-verify','fast-gate'].includes(task.command);
        heading.textContent=isVerification && task.status==='PASSED'
            ?tr('Đã hoàn tất kiểm tra','Verification finished'):tr(...stateLabels[task.status]);
        const label=document.createElement('div');
        label.className='eyebrow';
        label.textContent=name||tr('Lần chạy gần nhất','Latest run');
        const desc=document.createElement('p');
        desc.textContent=bits.join('  ·  ');
        el.dataset.status=task.status;
        el.replaceChildren(label,heading,desc);
        if(job.status==='FAILED' && first){
            const error=document.createElement('code');
            error.textContent=first.textContent.slice(0,175);
            el.append(error);
        }
    });
    $('first-error').disabled=!first;
    const open=document.querySelector('.job-open');
    open.hidden=!onlinePage;
    open.textContent=active?tr('Theo dõi tiến độ','Follow progress'):job.status==='FAILED'&&first?tr('Xem lỗi đầu tiên','View first error'):tr('Quản lý tác vụ','Manage runs');
    const connected=portalState.connection==='online';
    for (const id of ['connection','server-status-pill']){
        const el=$(id);
        el.className=connected?'connected meta':'meta';
        el.textContent=connected?tr('Đã kết nối','Connected'):portalState.connection==='connecting'&&onlinePage?tr('Đang kết nối','Connecting'):tr('Ngoại tuyến','Offline');
    }
    $('chat-state').textContent=!onlinePage?tr('Ngoại tuyến','Offline'):chatStatus==='sending'?tr('Đang xử lý','Sending'):chatStatus==='error'?tr('Gửi thất bại','Send failed'):$('local-ai').checked?tr('Chỉ đọc','Read only'):tr('Xem trước lệnh','Command preview');
}
function showRoiHours(){
    const roi=data.roi_summary;
    $('overview-roi-hours').textContent=roi?.available?String(roi.hours_saved):
        data.deferred_roi && !roi?tr('Đang tính…','Loading…'):'—';
}
async function loadRoi(){
    const tab=$('tab-roi');
    tab.setAttribute('aria-busy','true');
    try{
        const result=await request('/api/roi');
        const panel=new DOMParser().parseFromString(result.html,'text/html').getElementById('tab-roi');
        if(!panel || !result.summary) throw Error('Invalid ROI report');
        tab.replaceChildren(...panel.childNodes);
        data.roi_summary=result.summary;
        showRoiHours();
        applyViewLanguage(document.documentElement.lang);
    }catch(error){
        data.roi_summary={available:false};
        showRoiHours();
        appendConsoleText($('console-output'),'[WARN] ROI: '+error.message,false);
    }finally{
        tab.removeAttribute('aria-busy');
    }
}
async function refreshSnapshot(){
    try{
        const response=await fetch('/',{cache:'no-store'});
        if(!response.ok) throw Error('HTTP '+response.status);
        const doc=new DOMParser().parseFromString(await response.text(),'text/html');
        const snapshot=JSON.parse(doc.querySelector('meta[name=report-snapshot]').content);
        for(const key of ['quality_gates','test_suite_summary','mutation_score','quality_series','daily','report_time','verification_scope']) data[key]=snapshot[key];
        for(const id of ['tab-kpi','tab-gates']){
            $(id).replaceChildren(...doc.getElementById(id).childNodes);
        }
        applyViewLanguage(document.documentElement.lang);
        return true;
    }catch(error){
        $('report-notice').textContent=tr('Chưa cập nhật được báo cáo.','Report refresh failed.');
        appendConsoleText($('console-output'),'[WARN] '+tr('Tải lại trang để xem báo cáo mới.','Reload to update reports.')+' '+error.message,false);
    }
}
function setJob(res,reset){
    if(!['IDLE','RUNNING','CANCELLING','PASSED','FAILED','CANCELLED'].includes(res.status)||!Array.isArray(res.lines)) throw Error('Invalid job state');
    const active=['RUNNING','CANCELLING'].includes(res.status);
    if(res.status!=='IDLE' && !res.id) throw Error('Missing job ID');
    const step=res.lines.join('').match(/\[GATE \d+\]/gi)?.at(-1)?.match(/\d+/)?.[0];
    job={...res,step:step || (reset?null:job.step)};
    if(reset && !res.id) $('console-output').replaceChildren();
    if(res.id && (reset || res.lines.length)) appendConsoleText($('console-output'),res.lines.join(''),reset);
    portalState.lastRenderedJobId=res.id;
    portalState.logOffset=res.next_offset||0;
    portalState.activeJobId=active?res.id:null;
    portalState.jobState=active?'running':'idle';
    portalState.pollRetries=0;
    if(Array.isArray(res.history)) jobHistory=res.history.filter(row=>
        ['PASSED','FAILED','CANCELLED'].includes(row?.status) && typeof row.command==='string' &&
        Number.isFinite(row.start_time) && Number.isFinite(row.end_time) && row.end_time>=row.start_time).slice(-12);
    renderTrend();
    renderJob();
    syncJobControls();
    if(!active && !reset && ['verify','hub-verify','fast-gate'].includes(res.command)) refreshSnapshot();
    if(active) portalState.pollTimer=setTimeout(()=>pollJobUpdates(res.id),800);
}
async function rehydrateLatestJob(){
    if(!onlinePage || refreshPending || portalState.activeJobId || portalState.jobState==='starting') return;
    refreshPending=true;
    const previous=portalState.lastRenderedJobId;
    try {
        const res=await request('/api/jobs/latest');
        if(portalState.jobState==='idle' && previous===portalState.lastRenderedJobId &&
            (res.id!==previous || res.status!==job.status || res.next_offset!==job.next_offset)) setJob(res,true);
    } catch(error){
        job={status:'UNKNOWN'};
        renderJob();
        console.warn(error.message);
    } finally {refreshPending=false;}
}
async function checkServerStatus(){
    try{
        const res=await request('/api/status');
        if(!['ONLINE','ok'].includes(res.status) && !Array.isArray(res.quality_gates)) throw Error('Invalid status');
        portalState.connection='online';
    }catch(error){
        portalState.connection='offline';
        console.warn(error.message);
    }
    renderJob();
}
async function pollJobUpdates(id){
    if(id!==portalState.activeJobId)return;
    try{
        const res=await request('/api/jobs/'+encodeURIComponent(id)+'?offset='+portalState.logOffset);
        if(id===portalState.activeJobId) setJob(res,false);
    } catch(error){
        if(id!==portalState.activeJobId)return;
        if(++portalState.pollRetries<=portalState.maxPollRetries){
            portalState.jobState='reconnecting';
            portalState.pollTimer=setTimeout(()=>pollJobUpdates(id),500*portalState.pollRetries);
        } else {
            portalState.activeJobId=null;
            portalState.jobState='idle';
            portalState.connection='offline';
            job={status:'UNKNOWN'};
            appendConsoleText($('console-output'),'[ERROR] '+error.message,false);
            renderJob();
            syncJobControls();
        }
    }
}
async function cancelActiveJob(){
    const id=portalState.activeJobId;
    if(!id || !confirm(tr('Hủy tác vụ đang chạy?','Cancel the active job?')))return;
    try{
        await request('/api/jobs/'+encodeURIComponent(id)+'/cancel',{method:'POST'});
    } catch(error){appendConsoleText($('console-output'),'[ERROR] '+error.message,false);}
}
async function runServerCommand(cmd){
    if(portalState.jobState!=='idle' || !onlinePage)return;
    portalState.jobState='starting';
    syncJobControls();
    try {
        const res=await request('/api/run/'+encodeURIComponent(cmd),{method:'POST'});
        if(res.status!=='STARTED'|| !res.job_id) throw Error(tr('Không thể bắt đầu','Could not start'));
        $('follow').checked=true;
        $('log-filter').value='all';
        $('console-output').dataset.filter='all';
        setJob({id:res.job_id,command:cmd,status:'RUNNING',lines:[]},true);
    } catch(error){
        portalState.jobState='idle';
        syncJobControls();
        if(error.message==='HTTP 409')await rehydrateLatestJob();
        appendConsoleText($('console-output'),'[ERROR] '+error.message,false);
        renderJob();
    }
}
function clearConsole(){
    $('console-output').replaceChildren();
    renderJob();
}
$('log-filter').onchange=e=>{$('console-output').dataset.filter=e.target.value;};
$('console-output').onscroll=({target})=>{
    if(target.scrollTop+target.clientHeight<target.scrollHeight-24) $('follow').checked=false;
};
$('follow').onchange=()=>{if($('follow').checked) $('console-output').scrollTop=$('console-output').scrollHeight;};
function jumpError(){
    $('follow').checked=false;
    $('log-filter').value='all';
    $('console-output').dataset.filter='all';
    $('console-output').querySelector('.line-fail')?.scrollIntoView({block:'center'});
}
function openLatest(){
    switchTab('tab-terminal',true);
    if(job.status==='FAILED') jumpError();
    else $('follow').onchange();
}
let chatStatus='idle', chatTopic='';
const aiContext=[];
const normalHint=$('chat-input').placeholder;
const provider=$('ai-provider');
let providerInfo={}, version=0;
function providerMessage(state){
    const messages={
        login_required:['Cần đăng nhập bằng tài khoản thuê bao trong CLI.','Sign in with your subscription in the CLI.'],
        quota_exhausted:['Đã hết hạn mức. Chờ đặt lại hoặc chọn nguồn khác.','Quota exhausted. Wait for reset or choose another provider.'],
        timeout:['Quá thời gian phản hồi.','Provider timed out.'],
        not_installed:['Chưa cài CLI trên máy chạy Hub.','CLI not installed on this Hub.'],
        busy:['Đang xử lý yêu cầu khác. Thử lại sau.','Another request is in progress. Try again shortly.'],
        ready:['Đã đăng nhập · CLI không báo % còn lại','Signed in · Remaining quota unavailable'],
        pending:['Đang kiểm tra phiên CLI…','Checking CLI session…']
    };
    return tr(...(messages[state]||['Không xác minh được phiên CLI.','Could not verify CLI session.']));
}
function displayProvider(){
    const remote=provider.value!=='apple';
    $('ai-note').textContent=remote?
        tr('Khi gửi, câu hỏi, tối đa hai lượt trò chuyện và số liệu kiểm thử sẽ chuyển đến ','Sending shares the question, up to two exchanges and test counts with ')+
        provider.selectedOptions[0].textContent+tr(' qua CLI trên máy chạy Hub. Dùng hạn mức tài khoản đã đăng nhập.',' via the Hub host CLI. Uses that signed-in account’s quota.'):
        tr('Xử lý trên máy Mac chạy Hub. Cần Apple Intelligence và Swift.','Processed on the Hub Mac. Requires Apple Intelligence and Swift.');
    const status=$('ai-status');
    $('refresh-ai').hidden=!remote;
    const pending=remote && providerInfo.state==='pending';
    const sending=chatStatus==='sending';
    $('refresh-ai').disabled=pending||sending;
    document.querySelector('#tab-chat .composer button').disabled=pending||sending||!onlinePage;
    status.replaceChildren();
    if(!remote)return;
    if(!providerInfo.limits?.length){
        status.textContent=providerMessage(providerInfo.state);
        if(providerInfo.state==='login_required'){
            status.append(node('code',' '+{codex_cli:'codex login',claude_cli:'claude auth login',agy_cli:'agy'}[provider.value]));
        }
        return;
    }
    const groups=new Map();
    for(const b of providerInfo.limits){
        const period={weekly:tr('tuần','week'),daily:tr('ngày','day'),'5h':tr('5 giờ','5h')}[b.window];
        if(!groups.has(b.group))groups.set(b.group,[]);
        groups.get(b.group).push(period+' '+b.remaining+'%');
    }
    for(const [name,items] of groups)status.append(node('div',name+tr(' còn lại · ',' remaining · ')+items.join(' · ')));
}
function providerRequest(op,fields={}){
    return request('/api/portal',{method:'POST',headers:{'Content-Type':'application/json','X-Synapse-Portal':'1'},
        signal:AbortSignal.timeout(op==='ask'?72000:16000),body:JSON.stringify({provider:provider.value,op,...fields})});
}
provider.onchange=()=>{
    aiContext.length=0;
    checkQuota();
};
$('refresh-ai').onclick=checkQuota;
async function checkQuota(){
    const current=++version;
    providerInfo={state:'pending'};
    displayProvider();
    if(provider.value==='apple')return;
    try{
        const res=await providerRequest('status');
        if(version===current)providerInfo=res;
    }catch(error){if(version===current)providerInfo={state:'unverified'}}
    displayProvider();
}
function chatMode(){
    displayProvider();
    const ai=$('local-ai').checked;
    $('ai-info').hidden=!ai;
    document.querySelector('#tab-chat .suggestions').hidden=ai;
    document.querySelector('#tab-chat .panel-subtitle').hidden=ai;
    const field=$('chat-input');
    field.placeholder=ai?tr('Hỏi về báo cáo…','Ask about this report…'):tr(field.dataset.viLabel,normalHint);
}
document.addEventListener('hub-language',chatMode);
$('local-ai').disabled=!onlinePage;
$('local-ai').onchange=()=>{
    aiContext.length=0;
    provider.value='apple';version++;
    chatMode();renderJob();
    $('chat-messages').querySelectorAll('.chat-jump-btn').forEach(el=>el.remove());
};
document.querySelectorAll('[data-task]').forEach(btn=>btn.onclick=()=>{
    $('chat-input').value=btn.dataset.task;
    $('chat-input').focus();
});
$('quick-preview').onsubmit=event=>{
    event.preventDefault();
    const input=$('quick-request');
    if(!input.value.trim() || chatStatus==='sending' || !onlinePage)return;
    switchTab('tab-chat',false);
    if($('local-ai').checked){
        $('local-ai').checked=false;
        $('local-ai').onchange();
    }
    $('chat-input').value=input.value;
    input.value='';
    $('chat-input').focus();
    sendChatMessage();
};
async function sendChatMessage(){
    const input=$('chat-input');
    const text=input.value.trim();
    if(!text || chatStatus==='sending' || !onlinePage)return;
    const box=$('chat-messages');
    const message=(kind,value)=>{
        const row=document.createElement('div');
        row.className='chat-msg-'+kind;
        row.textContent=value;
        box.append(row);
        return row;
    };
    const ai=$('local-ai').checked;
    const remote=ai && provider.value!=='apple';
    if(remote && providerInfo.state==='pending'){$('ai-status').textContent=providerMessage('pending');return}
    if(remote && text.length>900){message('agent',tr('Tối đa 900 ký tự.','Maximum 900 characters.'));return}
    provider.disabled=true;
    $('local-ai').disabled=true;
    box.querySelectorAll('.chat-jump-btn').forEach(el=>el.remove());
    chatStatus='sending';
    displayProvider();renderJob();
    try{
        const res=remote?await providerRequest('ask',{message:text,lang:isVi()?'vi':'en',preview:true,context:aiContext}):await request('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
            signal:AbortSignal.timeout(ai?27000:12000),
            body:JSON.stringify({message:text,lang:isVi()?'vi':'en',topic:chatTopic,preview:true,
                local_ai:ai,context:ai?aiContext:[]})});
        if(remote && res.state!=='ready'){
            providerInfo=res;displayProvider();
            throw Error(providerMessage(res.state));
        }
        if(res.status!=='SUCCESS'|| !res.reply_vi || !res.reply_en)throw Error(tr('Thiếu phản hồi','Missing reply'));
        chatTopic=res.topic||'';
        if(ai && res.model){
            aiContext.push(text,res.reply);
            if(aiContext.length>4)aiContext.splice(0,2);
        }
        message('user',text);
        if(input.value.trim()===text) input.value='';
        const reply=message('agent',tr(res.reply_vi,res.reply_en));
        reply.dataset.vi=res.reply_vi;
        reply.dataset.en=res.reply_en;
        const target=$('tab-btn-'+res.tab);
        if(target && !res.action){
            const link=node('button',tr('Mở ','Open ')+target.title,'btn chat-link');
            link.onclick=()=>switchTab('tab-'+res.tab,true);
            link.dataset.target=res.tab;
            box.append(link);
        }
        if(!ai && res.job?.job_status==='PREVIEW' && res.action){
            const confirmBtn=document.createElement('button');
            confirmBtn.className='btn btn-primary chat-jump-btn';
            confirmBtn.dataset.vi='Xác nhận chạy trên Hub · '+res.action;
            confirmBtn.dataset.en='Confirm run on Hub · '+res.action;
            confirmBtn.textContent=tr(confirmBtn.dataset.vi,confirmBtn.dataset.en);
            confirmBtn.disabled=portalState.jobState!=='idle';
            confirmBtn.onclick=()=>{
                if(portalState.jobState!=='idle')return;
                confirmBtn.remove();
                switchTab('tab-terminal',true);
                runServerCommand(res.action);
            };
            box.append(confirmBtn);
        }
        chatStatus='idle';
    }catch(error){
        chatStatus='error';
        message('agent',tr('Gửi thất bại. Thử lại · ','Send failed. Retry · ')+error.message);
    }
    provider.disabled=false;
    displayProvider();
    $('local-ai').disabled=false;
    renderJob();
    box.scrollTop=box.scrollHeight;
}
function reportSections(){
    const measured=(value,suffix='')=>Number.isFinite(value)?String(value)+suffix:'—';
    const roi=data.roi_summary;
    const gateRows=(data.quality_gates||[]).map(g=>{
        const status=['PASS','FAIL','SKIPPED'].includes(g.status)?g.status:'UNVERIFIED';
        return [tr('Cổng ','Gate ')+measured(g.gate),status==='UNVERIFIED' && String(g.detail).startsWith('HEURISTIC_PASS')?'HEURISTIC':status];
    });
    return [
        [tr('Lần chạy','Latest run'),[[tr('Tác vụ','Task'),['doctor','verify','hub-verify','fast-gate','security','analyze','lint','infer-lint','flaky','mutate','clean-pom','alm-status'].includes(job.command)?job.command:'—'],[tr('Kết quả','Result'),tr(...stateLabels[job.status])],[tr('Mã thoát','Exit code'),measured(job.exit_code)]]],
        ['KPI',[[tr('Ca đạt','Passed'),measured(data.test_suite_summary?.total_passed)],[tr('Phát hiện đột biến','Mutation score'),measured(data.mutation_score,'%')]]],
        ['ROI',[[tr('Commit đã quét','Commits'),measured(roi?.available?roi.commits_analyzed:null)],[tr('Giờ ước tính','Estimated hours'),measured(roi?.available?roi.hours_saved:null)]]],
        [tr('Từng cổng','Quality gates'),gateRows]
    ];
}
function updatePreview(){
    const view=$('preview');
    view.replaceChildren();
    reportSections().forEach(([title,items],i)=>{
        if(!$('export-choices').querySelectorAll('input')[i].checked)return;
        const h=document.createElement('h3');
        h.textContent=title;
        view.append(h);
        for(const [name,value] of items){
            const row=document.createElement('p');
            row.textContent=name+' · '+value;
            view.append(row);
        }
    });
    $('save-report').disabled=!view.childElementCount;
}
function previewReport(){
    document.querySelector('.menu').open=false;
    $('export-choices').replaceChildren();
    for(const [title] of reportSections()){
        const label=document.createElement('label');
        const input=document.createElement('input');
        input.type='checkbox';
        input.checked=true;
        input.onchange=updatePreview;
        label.append(input,' '+title);
        $('export-choices').append(label);
    }
    updatePreview();
    $('export-dialog').showModal();
}
function exportStaticReport(){
    const colors=getComputedStyle(document.documentElement);
    const page=document.implementation.createHTMLDocument('Synapse Hub');
    page.documentElement.lang=isVi()?'vi':'en';
    const meta=page.createElement('meta');
    meta.setAttribute('charset','utf-8');
    const style=page.createElement('style');
    style.textContent='body{max-width:720px;margin:2rem auto;padding:1rem;font:16px system-ui;background:'+
        colors.getPropertyValue('--hub-bg')+';color:'+colors.getPropertyValue('--hub-text')+
        '}h3{color:'+colors.getPropertyValue('--hub-brand')+'}';
    const viewport=page.createElement('meta');
    viewport.name='viewport';
    viewport.content='width=device-width, initial-scale=1';
    page.head.prepend(meta,viewport,style);
    const heading=page.createElement('h1');
    heading.textContent='Synapse Hub';
    page.body.append(heading,$('preview').cloneNode(true),'Synapse Hub · Thế Vị (@TeeVee98) · MIT');
    const blob=new Blob(['<!DOCTYPE html>',page.documentElement.outerHTML],{type:'text/html;charset=utf-8'});
    const link=document.createElement('a');
    link.href=URL.createObjectURL(blob);
    link.download='synapse-hub-portal.html';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}

function node(tag, text, cls){
    const el=document.createElement(tag);
    if(text!==undefined)el.textContent=text;
    if(cls)el.className=cls;
    return el;
}
function stampOf(value){
    if(!value)return '—';
    const d=new Date(value);
    if(!Number.isFinite(d.getTime()))return '—';
    const pad=n=>String(n).padStart(2,'0');
    return pad(d.getDate())+'/'+pad(d.getMonth()+1)+'/'+d.getFullYear()+' · '+pad(d.getHours())+':'+pad(d.getMinutes());
}
const totals = s=>['passed','failed','skipped'].map(k=>s?.['total_'+k]);
const countText = n=>Number.isSafeInteger(n)&&n>=0?n.toLocaleString('en-US'):'—';
function renderQuality(){
    const suite=data.test_suite_summary||{};
    const gates=data.quality_gates||[];
    const [passed,failed,skipped]=totals(suite);
    const good=gates.filter(g=>g.status==='PASS').length;
    const bad=gates.filter(g=>g.status==='FAIL').length;
    const complete=good===gates.length && good>0;
    const stamp=data.report_time||gates.find(g=>g.provenance?.generated_at)?.provenance.generated_at;
    $('report-time').textContent=stampOf(stamp);
    $('overview-gates').textContent=gates.length?good+'/'+gates.length:'—';
    $('overview-gates').style.color=complete?'var(--hub-pass)':bad?'var(--hub-fail)':'var(--hub-warn)';
    $('gate-context').textContent=complete?tr('Tất cả đều đạt','All passed'):bad?bad+tr(' cổng lỗi',' failed'):tr('Chưa đủ kết quả','Incomplete results');
    $('overview-passed').textContent=countText(passed);
    $('overview-failed').textContent=countText(failed);
    $('overview-failed').style.color=failed>0?'var(--hub-fail)':'';
    $('skip-context').textContent=countText(skipped)+tr(' bỏ qua',' skipped');
    const rows=Array.isArray(data.quality_series)?data.quality_series:[];
    const last=rows.at(-1);
    let context=data.verification_scope==='scoped'?tr('Chạy một phần','Partial run'):tr('Báo cáo mới nhất','Latest report');
    if(rows.length>=2 && last.timestamp===stamp && last.passed===passed){
        const delta=passed-rows.at(-2).passed;
        context=(delta>0?'+':'')+delta+tr(' so với lần trước',' vs previous');
    }
    $('test-context').textContent=context;
    showRoiHours();
    drawWindow();
    renderAttention(gates,suite);
}
const imports=new Map();
const dayOf=stamp=>{
    const date=new Date(stamp);
    return Date.UTC(date.getFullYear(),date.getMonth(),date.getDate())/86400000;
};
function observedDays(){
    const combined=new Map(imports);
    for(const row of data.daily||[])combined.set(dayOf(row.timestamp),row);
    return [...combined.values()].sort((a,b)=>new Date(a.timestamp)-new Date(b.timestamp));
}
async function readReport(file){
    if(file.size>4194304)return null;
    const r=JSON.parse(await file.text());
    if(r?.mode!=='HUB'||r.verification_scope!=='full'||typeof r.target!=='string')return null;
    const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(r.target));
    if(Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')!==data.workspace_id)return null;
    const {passed,failed,skipped,errors}=r.pytest_metrics||{};
    const timestamp=r.timestamp;
    if(typeof timestamp!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)?$/.test(timestamp))return null;
    const time=Date.parse(timestamp);
    if(!Number.isFinite(time)||time>Date.now()||dayOf(timestamp)<=dayOf(Date.now())-365||
       new Date(timestamp.slice(0,10)).toISOString().slice(0,10)!==timestamp.slice(0,10))return null;
    if(![passed,failed,errors,skipped].every(n=>Number.isInteger(n)&&n>=0&&n<=2147483647)||!(passed+failed+errors+skipped))return null;
    return {timestamp,passed,failed:failed+errors,skipped};
}
$('load-history').onclick=()=>$('history-files').click();
$('history-files').onchange=async event=>{
    const files=Array.from(event.target.files);
    event.target.value='';
    if(!files.length)return;
    $('load-history').disabled=true;
    const before=imports.size;
    let ignored=0;
    for(const file of files.slice(0,365)){
        try{
            const row=await readReport(file);
            if(!row){ignored++;continue}
            const day=dayOf(row.timestamp);
            if((data.daily||[]).some(r=>dayOf(r.timestamp)===day)||
               (imports.has(day)&&Date.parse(imports.get(day).timestamp)>=Date.parse(row.timestamp))){ignored++;continue}
            imports.set(day,row);
        }catch(error){ignored++}
    }
    $('load-history').disabled=false;
    $('clear-history').hidden=!imports.size;
    $('history-status').textContent=imports.size+tr(' ngày nhập · Bỏ qua ',' imported days · Ignored ')+(ignored+Math.max(0,files.length-365))+
        tr(' tệp trùng, sai dự án, quá hạn hoặc không hợp lệ.',' duplicate, mismatched, old or invalid files.');
    if(imports.size>before)$('trend-window').value='365';
    drawWindow();
};
$('clear-history').onclick=()=>{
    imports.clear();$('history-status').textContent='';$('clear-history').hidden=true;drawWindow();
};
function showClues(body,row,issues){
    const guidance={
        wheel:['Sai byte · So sánh SHA-256 của tệp trong wheel với nguồn trước và sau khi đóng gói.','Byte mismatch · Compare wheel entry hashes against source before and after packing.'],
        archive:['Lệnh tạo gói lỗi · Chạy lại riêng bước tạo kho lưu trữ và xem mã thoát.','Packaging command · Run the archive step separately and inspect its exit code.'],
        file_limit:['Số tệp lớn tăng · Đối chiếu số dòng với mốc kiểm soát.','More large files · Compare line counts with the baseline.'],
        function_limit:['Số hàm lớn tăng · Kiểm tra thay đổi độ dài hàm.','More large functions · Review function length changes.'],
        import:['Không tìm thấy mô-đun · Kiểm tra trình thông dịch đang chạy.','Missing module · Verify the active interpreter.'],
        refused:['Kết nối bị từ chối · Kiểm tra tiến trình đang nghe trên cổng.','Connection refused · Check the listening process.'],
        ambiguous:['Nhiều phần tử khớp · Thu hẹp vùng tìm và kiểm tra lại số kết quả.','Ambiguous target · Scope the locator and verify match count.'],
        waiting:['Chờ phần tử · Kiểm tra khung và trạng thái hiển thị.','Waiting for element · Check frame and visibility.'],
        process:['Tiến trình quá hạn · Xem thời lượng của bước cuối.','Process timeout · Inspect the last step duration.'],
        missing:['Thiếu nội dung kỳ vọng · Kiểm tra dữ liệu đầu vào và phiên bản đầu ra.','Missing expected content · Check inputs and output version.']
    };
    for(const [code,n] of Object.entries(row.clues||{})){
        if(!Object.hasOwn(guidance,code))continue;
        const hits=issues.filter(r=>r.clues?.[code]).length;
        body.append(node('div','↳ '+n+' × '+tr(...guidance[code])+(hits>1?' · '+hits+tr(' lần cùng dấu hiệu',' matching runs'):''),'evidence'));
    }
}
function renderChart(rows){
    const host=$('project-trend'), select=$('trend-metric');
    host.replaceChildren();
    const daily=$('trend-window').value!=='0';
    select.disabled=rows.length<2;
    const key=select.value, rate=key==='rate';
    if(rate && rows.length>=2){
        rows=rows.filter(r=>r.passed+r.failed>0);
        if(rows.length<2){
            host.append(node('p',tr('Cần hai lần có ca đã chạy để so sánh tỷ lệ.','Two runs with executed tests are required.')));
            return;
        }
    }
    if(daily && rows.length<2){
        host.append(node('p',rows.length?stampOf(rows[0].timestamp)+' · '+countText(rows[0].passed)+tr(' đạt',' passed'):tr('Chưa có dữ liệu trong kỳ','No results in this period')));
        host.append(node('small',tr('Mỗi ngày lấy lần chạy toàn bộ cuối cùng. Cần ít nhất hai ngày để so sánh.','Last full run per day. Two days are needed for a comparison.')));
        return;
    }
    if(rows.length<2){
        const counts=totals(data.test_suite_summary);
        const sum=counts.reduce((a,b)=>a+b,0);
        if(counts.every(Number.isSafeInteger) && sum>0){
            const strip=node('div',undefined,'distribution');
            const names=[tr('Đạt','Passed'),tr('Lỗi','Failed'),tr('Bỏ qua','Skipped')];
            counts.forEach((n,i)=>{
                const part=node('span');
                part.style.flex=String(n);
                part.style.background='var(--hub-'+['pass','fail','warn'][i]+')';
                strip.append(part);
            });
            host.append(node('p',tr('Phân bố lần gần nhất','Latest breakdown')),strip,
                node('div',names.map((s,i)=>s+' '+countText(counts[i])).join(' · ')));
        }
        host.append(node('p',tr('Cần hai lần kiểm thử toàn bộ để so sánh.','Two full runs are needed for a trend.'),'meta'));
        return;
    }
    const values=rows.map(r=>rate?Math.round(10000*r.passed/(r.passed+r.failed))/100:r[key]);
    const format=n=>rate?Number(n.toFixed(2))+'%':countText(n);
    const days=rows.map(r=>dayOf(r.timestamp)), span=days.at(-1)-days[0];
    const gap=i=>daily && i>0 && days[i]-days[i-1]>1;
    const high=Math.max(...values), low=Math.max(0,Math.min(...values,high-Math.ceil(high*.02)));
    const delta=Number((values.at(-1)-values.at(-2)).toFixed(2));
    const detail=node('p',undefined,'chart-readout');
    const draw=i=>detail.textContent=stampOf(rows[i].timestamp)+'  ·  '+format(values[i])+' '+select.selectedOptions[0].textContent.toLowerCase();
    draw(rows.length-1);
    const chart=node('div',undefined,'chart');
    chart.dataset.metric=key;
    const mark=node('div',undefined,'chart-points');
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 100 100');
    svg.setAttribute('preserveAspectRatio','none');
    svg.setAttribute('aria-hidden','true');
    const points=values.map((v,i)=>{
        const x=daily && span?100*(days[i]-days[0])/span:100*i/(rows.length-1), y=high===low?50:75-50*(v-low)/(high-low);
        if(rows.length>12 && !gap(i) && !gap(i+1))return x+','+y;
        const dot=node('button');
        dot.style.left=x+'%';dot.style.top=y+'%';
        dot.setAttribute('aria-label',stampOf(rows[i].timestamp)+' · '+select.selectedOptions[0].textContent+' '+v);
        dot.onfocus=dot.onmouseenter=dot.onclick=()=>draw(i);
        mark.append(dot);
        return x+','+y;
    });
    let start=0;
    for(let i=1;i<=points.length;i++){
        if(i!==points.length&&!gap(i))continue;
        const line=document.createElementNS(svg.namespaceURI,'polyline');
        line.setAttribute('points',points.slice(start,i).join(' '));
        line.setAttribute('vector-effect','non-scaling-stroke');
        svg.append(line);start=i;
    }
    mark.prepend(svg);
    chart.append(node('span',format(high)),mark,node('span',high===low?'':format(low)));
    host.append(detail,chart);
    if(rows.length>12){
        const range=node('input');
        range.type='range';range.min='0';range.max=String(rows.length-1);
        range.value=range.max;
        range.setAttribute('aria-label',tr('Chọn ngày có dữ liệu','Select observed day'));
        range.oninput=()=>{draw(+range.value);range.setAttribute('aria-valuetext',detail.textContent)};
        range.oninput();
        host.append(range);
    }
    const caption=daily?tr(' ngày có dữ liệu · Lần cuối mỗi ngày · ',' observed days · Last run per day · '):tr(' lần chạy toàn bộ · ',' full runs · ');
    host.append(node('small',rows.length+caption+(delta>0?'+':'')+delta+(rate?tr(' điểm % so với lần trước · Không tính ca bỏ qua',' pp vs previous · Skips excluded'):tr(' so với lần trước',' vs previous'))));
    if(daily){
        const imported=rows.filter(r=>imports.get(dayOf(r.timestamp))===r).length;
        const missing=span+1-rows.length;
        if(imported||missing)host.append(node('div',imported+tr(' ngày nhập · ',' imported days · ')+missing+tr(' ngày trống giữa các mốc',' missing days between observations'),'meta'));
    }
}
function drawWindow(){
    const days=+$('trend-window').value;
    const start=new Date();start.setHours(0,0,0,0);
    const end=new Date(start);end.setDate(end.getDate()+1);
    start.setDate(start.getDate()+1-days);
    const rows=days?observedDays().filter(r=>{
        const d=new Date(r.timestamp);
        return d>=start && d<end;
    }):data.quality_series||[];
    renderChart(rows);
    const issues=rows.filter(r=>r.failed>0).reverse();
    const detail=$('diagnosis'), body=detail.lastElementChild;
    detail.hidden=!issues.length;
    detail.firstElementChild.textContent=tr('Phân tích lần lỗi','Investigate failures')+' ('+issues.length+')';
    body.replaceChildren();
    const checks={
        package:['Đóng gói · So sánh tệp nguồn với bản phân phối. Kiểm tra bước tạo gói đồng thời.','Packaging · Compare source and package bytes. Check simultaneous builds.'],
        budget:['Vượt giới hạn · Xem tệp vừa tăng kích thước và tách phần độc lập.','Limit exceeded · Inspect file growth and split independent code.'],
        dependency:['Thiếu mô-đun · Kiểm tra môi trường và phiên bản phụ thuộc.','Import failure · Verify environment and dependency versions.'],
        locator:['Định vị · Kiểm tra số phần tử khớp và trạng thái hiển thị.','Locator · Check match count and visibility.'],
        network:['Kết nối · Kiểm tra dịch vụ đích và địa chỉ.','Network · Check service availability and address.'],
        timeout:['Quá thời gian · Kiểm tra sự kiện chờ và độ trễ dịch vụ.','Timeout · Inspect the awaited event and service latency.'],
        assertion:['Sai kỳ vọng · So sánh kết quả thực tế với điều kiện kiểm thử.','Assertion · Compare observed and expected values.'],
        other:['Chưa rõ · Đối chiếu báo cáo JUnit của lần này.','Unclear · Inspect the JUnit report for this run.']
    };
    if(!issues.length)return;
    body.append(node('small',tr('Dấu hiệu từ báo cáo, cần xác minh nguyên nhân.','Report signals, pending verification.')));
    const frequency={};
    for(const r of issues)for(const k of Object.keys(r.causes||{}))frequency[k]=(frequency[k]||0)+1;
    for(const row of issues){
        body.append(node('p',stampOf(row.timestamp)+' · '+row.failed+tr(' lỗi',' failed')));
        const next=rows.slice(rows.indexOf(row)+1).find(r=>!r.failed && r.passed>0);
        if(next)body.append(node('small',tr('Mốc tiếp theo không có lỗi · ','Next zero-failure result · ')+stampOf(next.timestamp)));
        for(const [key,n] of Object.entries(row.causes||{other:row.failed})){
            const repeated=frequency[key]>1 && key!=='other'?' · '+frequency[key]+tr(' lần gặp',' occurrences'):'';
            body.append(node('div',n+' × '+tr(...(checks[key]||checks.other))+repeated));
        }
        showClues(body,row,issues);
    }
}
const layoutKey='synapse_layout_v1', editor=$('layout-editor');
const grids=[$('metrics-grid'),$('panel-grid')];
const cards=grids.map(g=>Array.from(g.children));
const defaults=()=>cards.map(group=>group.map((_,id)=>({id,show:true})));
let layout=defaults();
function applyLayout(){
    layout.forEach((group,i)=>{
        const grid=grids[i];
        for(const item of group){
            const el=cards[i][item.id];
            el.hidden=!item.show;
            grid.append(el);
        }
        grid.dataset.count=group.filter(item=>item.show).length;
        grid.style.setProperty('--count',grid.dataset.count);
        for(const el of cards[i])el.classList.remove('full-row');
        if(i && grid.dataset.count!=='2')grid.querySelectorAll(':scope > :not([hidden])')[grid.dataset.count-1].classList.add('full-row');
    });
}
const configNow=()=>({layout,metric:$('trend-metric').value,days:$('trend-window').value});
const hint=$('layout-hint'), linkFile=$('link-layout');
let shared=null, queue=Promise.resolve();
function validateProfile(config){
    const option=(id,val)=>Array.from($(id).options).some(o=>o.value===val);
    if(!config||Object.keys(config).sort().join()!=='days,layout,metric'||!option('trend-metric',config.metric)||
       !option('trend-window',config.days)||!Array.isArray(config.layout)||config.layout.length!==cards.length||
       !config.layout.every((g,i)=>Array.isArray(g)&&g.length===cards[i].length&&
       g.every(t=>Number.isInteger(t?.id)&&cards[i][t.id]&&typeof t.show==='boolean'&&Object.keys(t).length===2)&&
       new Set(g.map(t=>t.id)).size===g.length&&g.some(t=>t.show)))throw Error('Invalid profile');
    return config;
}
function useProfile(config){
    layout=config.layout;
    $('trend-metric').value=config.metric;
    $('trend-window').value=config.days;
    applyLayout();drawWindow();
}
function cacheLayout(){
    try{localStorage.setItem(layoutKey,JSON.stringify(configNow()))}
    catch(error){$('report-notice').textContent=tr('Chỉ áp dụng trong phiên này.','Applied for this session only.')}
}
function storeLayout(){
    cacheLayout();
    if(shared)syncProfile(shared,JSON.stringify(configNow()));
}
try{
    const saved=localStorage.getItem(layoutKey);
    if(saved)useProfile(validateProfile(JSON.parse(saved)));
}catch(error){console.debug(error.name)}
applyLayout();
function detach(){
    shared=null;
    linkFile.textContent=tr('Liên kết tệp','Link file');
    $('load-layout').disabled=false;
    hint.textContent='';
}
function syncProfile(session,next){
    queue=queue.then(async()=>{
        if(shared!==session)return;
        const source=await readProfile(await session.handle.getFile());
        if(shared!==session)return;
        if(source.text!==session.text){
            if(next||editor.open)throw Error('Concurrent edit');
            useProfile(source.config);cacheLayout();session.text=source.text;
            $('report-notice').textContent=tr('Đã nhận bố cục từ tệp.','Layout updated from file.');
        }else if(next && next!==session.text){
            const stream=await session.handle.createWritable({mode:'exclusive'});
            if(shared!==session||(await readProfile(await session.handle.getFile())).text!==session.text){
                await stream.abort();throw Error('Concurrent edit');
            }
            await stream.write(next);
            await stream.close();session.text=next;
        }
    }).catch(error=>{
        if(shared!==session)return;
        detach();
        $('report-notice').textContent=hint.textContent=tr('Đã ngắt liên kết vì tệp thay đổi hoặc không truy cập được. Giữ bố cục trên máy.','File changed or inaccessible. Unlinked and kept local layout.');
    });
}
async function readProfile(file){
    if(!file||file.size>4096)throw Error('Invalid file size');
    const text=await file.text();
    return {text,config:validateProfile(JSON.parse(text))};
}
$('share-layout').onclick=()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify(configNow())],{type:'application/json'}));
    const a=node('a');a.href=url;a.download='synapse-layout.json';a.click();
    requestAnimationFrame(()=>URL.revokeObjectURL(url));
};
$('load-layout').onclick=()=>$('layout-file').click();
$('layout-file').onchange=async event=>{
    const file=event.target.files[0];event.target.value='';
    if(!file)return;
    try{
        const {config}=await readProfile(file);
        draft=config.layout;draftPrefs=config;resetView=false;editLayout();
        hint.textContent=tr('Đã nhập. Bấm Lưu bố cục để áp dụng.','Imported. Save layout to apply.');
    }catch(error){hint.textContent=tr('Tệp bố cục không hợp lệ.','Invalid layout file.')}
};
linkFile.hidden=!onlinePage||!window.showOpenFilePicker;
linkFile.onclick=async()=>{
    if(shared){detach();return}
    try{
        const [handle]=await window.showOpenFilePicker({types:[{description:'Synapse Hub',accept:{'application/json':['.json']}}]});
        const source=await readProfile(await handle.getFile());
        if(await handle.requestPermission({mode:'readwrite'})!=='granted')throw Error('Permission denied');
        shared={handle,text:source.text};
        linkFile.textContent=tr('Ngắt liên kết','Unlink');
        $('load-layout').disabled=true;
        useProfile(source.config);cacheLayout();
        editor.close('linked');
        $('report-notice').textContent=tr('Đã liên kết bố cục trong thẻ này.','Layout file linked in this tab.');
    }catch(error){if(error.name!=='AbortError')hint.textContent=tr('Cần tệp bố cục hợp lệ và quyền ghi.','Choose a valid layout file with write permission.')}
};
window.addEventListener('focus',()=>{if(shared&&!editor.open)syncProfile(shared)});
let draftPrefs=null;

let draft, resetView;
function editLayout(){
    const list=$('layout-list');
    list.replaceChildren();
    draft.forEach((group,i)=>{
        list.append(node('h3',i?tr('Các bảng','Panels'):tr('Chỉ số','Metrics')));
        group.forEach((item,j)=>{
            const title=cards[i][item.id].querySelector(i?'h3':'span').textContent;
            const row=node('div'), label=node('label'), box=node('input');
            box.type='checkbox';box.checked=item.show;
            box.disabled=item.show && group.filter(t=>t.show).length===1;
            box.onchange=()=>{
                item.show=box.checked;editLayout();
                const current=$(box.id);
                (current.disabled?current.closest('div').querySelector('button:enabled'):current).focus();
            };
            box.id='visible-'+i+'-'+item.id;
            label.append(box,title);row.append(label);
            for(const step of [-1,1]){
                const b=node('button',step<0?'↑':'↓','btn');
                b.type='button';b.id=box.id+'-'+step;
                b.disabled=!group[j+step];
                b.setAttribute('aria-label',title+(step<0?tr(' lên',' up'):tr(' xuống',' down')));
                b.onclick=()=>{
                    group.splice(j,1);group.splice(j+step,0,item);
                    editLayout();
                    const next=$(b.id);
                    (next.disabled?$(box.id):next).focus();
                };
                row.append(b);
            }
            list.append(row);
        });
    });
}
$('change-layout').onclick=()=>{
    draftPrefs=null;
    hint.textContent=shared?tr('Đang đồng bộ với tệp liên kết.','Linked for this tab.'):linkFile.hidden?'':tr('Chọn tệp đã xuất trong thư mục đồng bộ. Áp dụng ngay, ghi khi lưu và đọc lại khi quay về thẻ này.','Link an exported file in a synced folder. Applies immediately, writes on save and reads on tab focus.');
    draft=structuredClone(layout);resetView=false;editLayout();
    editor.returnValue='';editor.showModal();
};
$('defaults').onclick=()=>{draft=defaults();resetView=true;editLayout()};
editor.onclose=()=>{
    if(editor.returnValue!=='save')return;
    layout=draft;
    if(draftPrefs&&!resetView){$('trend-metric').value=draftPrefs.metric;$('trend-window').value=draftPrefs.days}
    if(resetView){$('trend-metric').value='passed';$('trend-window').value='0'}
    applyLayout();drawWindow();storeLayout();
};
function renderAttention(gates,s){
    const box=$('attention');
    box.replaceChildren();
    function note(label,help,tab,tone='warn'){
        const link=node('button');
        const title=node('b',label);
        title.style.color='var(--hub-'+tone+')';
        link.append(title,node('span',help));
        link.onclick=()=>switchTab('tab-'+tab,true);
        box.append(link);
    }
    const broken=gates.filter(g=>g.status==='FAIL').map(g=>g.gate);
    if(broken.length)note(tr('Cổng lỗi ','Failed gates ')+broken.join(', '),tr('Xem nguyên nhân và lệnh kiểm tra','Inspect checks and commands'),'gates','fail');
    if(s.total_failed>0)note(countText(s.total_failed)+tr(' kiểm thử lỗi',' tests failed'),tr('Đối chiếu kết quả hồi quy','Review regression results'),'kpi','fail');
    if(!gates.length || gates.some(g=>!['PASS','FAIL'].includes(g.status)))note(tr('Cổng chưa xác minh','Unverified gates'),tr('Xem phạm vi báo cáo','Check report coverage'),'gates');
    if(s.total_passed==null)note(tr('Chưa có kết quả kiểm thử','No test results'),tr('Mở điều hành để chạy kiểm thử','Open controls to run a check'),'terminal');
    if(s.sla_p95_ms>s.p95_limit_ms && s.p95_limit_ms>0)note(tr('P95 vượt ngưỡng','P95 above target'),s.sla_p95_ms+' ms / '+s.p95_limit_ms+' ms','kpi','fail');
    if(s.total_skipped>0){
        const reasons=Object.entries(s.skip_groups||{}).map(([key,n])=>(key==='other'?tr('Khác','Other'):key)+' × '+n);
        note(countText(s.total_skipped)+tr(' ca bị bỏ qua',' tests skipped'),
            reasons.join(' · ')||tr('Xem tóm tắt kiểm thử','See test summary'),'kpi');
    }
    if(data.mutation_score==null)note(tr('Chưa đo đột biến trên toàn dự án','No full mutation score'),tr('Xem phạm vi đo và cách chạy','Review scope and how to run'),'kpi','active');
    else if(data.mutation_score<80)note(tr('Điểm đột biến dưới 80%','Mutation score below 80%'),tr('Rà soát khả năng phát hiện lỗi','Review detection coverage'),'kpi');
    if(!box.childElementCount)note(tr('Chưa phát hiện vấn đề','No issues detected'),tr('Xem chi tiết từng cổng','Review individual gates'),'gates','pass');
}
function renderRecent(){
    const box=$('recent-runs');
    box.replaceChildren();
    const rows=jobHistory.slice().reverse();
    if(rows[0] && (job.status==='IDLE'||(rows[0].start_time===job.start_time && rows[0].command===job.command)))rows.shift();
    for(const row of rows.slice(0,4)){
        const line=node('div',undefined,'past-run');
        line.dataset.status=row.status;
        line.append(node('b',row.command),node('span',tr(...stateLabels[row.status])),node('time',stampOf(row.start_time*1000)));
        box.append(line);
    }
}

$('find-btn').querySelector('kbd').textContent=/Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K';
const finder=$('global-search'), query=$('hub-query'), results=$('hub-results');
function listMatches(){
    const key=searchKey(query.value);
    const matches=[];
    function add(label,group,extra,go){
        const name=searchKey(label);
        if(name.includes(key)||searchKey(extra).includes(key)){
            const rank=!key?0:name===key?0:name.startsWith(key)?1:name.includes(key)?2:3;
            matches.push({label,group,go,rank});
        }
    }
    for(const btn of $('navigation').querySelectorAll('[role=tab]')){
        const id=btn.getAttribute('aria-controls');
        add(btn.title,tr('Trang','Page'),id+' '+(btn.querySelector('span')?.dataset.en||'')+' '+(btn.querySelector('span')?.dataset.vi||''),()=>switchTab(id,true));
    }
    if(key){
        for(const task of document.querySelectorAll('.action-btn[data-command]')){
            const label=task.querySelector('span');
            add(task.dataset.command+' · '+task.textContent.trim(),tr('Tác vụ','Task'),[label?.dataset.vi,label?.dataset.en].join(' '),()=>{
                switchTab('tab-terminal',true);
                task.scrollIntoView({block:'center'});
                task.focus();
            });
        }
        for(const card of document.querySelectorAll('.gate-card')){
            const name=card.querySelector('.gate-name');
            const number=card.querySelector('.gate-num').textContent;
            add(number+' · '+name.textContent,tr('Cổng','Gate'),[name.dataset.en,name.dataset.vi].join(' '),()=>{
                switchTab('tab-gates',true);card.open=true;
                card.querySelector('summary').focus();card.scrollIntoView({block:'center'});
            });
        }
        for(const s of skillsList){
            add(skillLabel(s.id),tr('Kỹ năng','Skill'),[s.id,s.summary,skillDetails[s.id],s.stack_triggers].join(' '),()=>{
                domainSelect.value='ALL';$('skills-search').value=s.id;filterSkills();switchTab('tab-skills',true);$('skills-search').focus();
            });
        }
        for(const t of toolsList){
            add(t.name||t.command,tr('Công cụ','Tool'),[t.command,t.description,toolDetails[t.command]].join(' '),()=>{
                catSelect.value='ALL';$('tools-search').value=t.command;filterTools();switchTab('tab-tools',true);$('tools-search').focus();
            });
        }
    }
    results.replaceChildren();
    matches.sort((a,b)=>a.rank-b.rank);
    for(const item of matches){
        const button=node('button');
        button.append(node('span',item.label),node('small',item.group));
        button.onclick=()=>{finder.close();item.go();};
        results.append(button);
    }
    $('result-count').textContent=matches.length?matches.length+tr(' kết quả',' results'):tr('Không tìm thấy. Thử tên lệnh hoặc từ khóa khác.','No results. Try another name or command.');
    results.scrollTop=0;
}
function openSearch(){
    if(document.querySelector('dialog[open]'))return;
    query.value='';
    listMatches();
    finder.showModal();
    query.focus();
}
$('find-btn').onclick=openSearch;
query.oninput=listMatches;
finder.addEventListener('keydown',event=>{
    if(event.key==='Escape'){
        event.preventDefault();event.stopPropagation();finder.close();return;
    }
    if(event.target===query && event.key==='Enter' && !event.isComposing){
        event.preventDefault();results.firstElementChild?.click();return;
    }
    if(!['ArrowUp','ArrowDown'].includes(event.key))return;
    event.preventDefault();
    const step=event.key==='ArrowDown'?1:-1;
    const options=[query,...results.children];
    options[(options.indexOf(event.target)+step+options.length)%options.length].focus();
});
document.addEventListener('keydown',event=>{
    if((event.ctrlKey||event.metaKey) && !event.altKey && event.key.toLowerCase()==='k'){
        event.preventDefault();openSearch();
    }
});
$('trend-window').onchange=$('trend-metric').onchange=()=>{drawWindow();storeLayout()};
$('refresh-report').hidden=!onlinePage;
$('refresh-report').onclick=async()=>{
    $('refresh-report').disabled=true;
    $('report-notice').textContent=tr('Đang cập nhật…','Refreshing…');
    try{
        if(!await refreshSnapshot())throw Error("Refresh unavailable");
        await rehydrateLatestJob();
        if(data.deferred_roi)await loadRoi();
        $('report-notice').textContent=tr('Đã cập nhật báo cáo','Report refreshed');
    }catch(error){
        $('report-notice').textContent=tr('Chưa cập nhật được. Kiểm tra kết nối.','Could not refresh. Check the connection.');
    }finally{$('refresh-report').disabled=false;}
};
