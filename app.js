const iconPaths = {
  grid:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  layers:'<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>',
  list:'<rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  activity:'<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  mail:'<rect x="3" y="5" width="18" height="14" rx="3"/><path d="m4 7 8 6 8-6"/>',
  building:'<path d="M4 21V6l9-3v18M13 9h7v12M2 21h20M7 8h2M7 12h2M7 16h2M16 13h1M16 17h1"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  chart:'<path d="M4 19V5M4 19h16M8 15l4-5 3 2 5-7"/>',
  arrow:'<path d="M4 12h15m-6-6 6 6-6 6"/>'
};
function icon(name){return `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPaths[name]||''}</svg>`}
const signals = [
  ['Enterprise buyer pressure',25],['Active compliance intent',25],
  ['Growth momentum',15],['Certification gap',15],
  ['Security-sensitive buyers',10],['Cloud-native stack',10]
];
const colors = [['rgba(124,140,255,.18)','#b7c1ff'],['rgba(63,214,180,.16)','#6ff0cf'],['rgba(255,184,77,.16)','#ffcf85'],['rgba(176,120,255,.18)','#d2b1ff'],['rgba(90,190,255,.16)','#9fdcff']];
// Dates follow the reader's locale; week keys stay YYYY-MM-DD for grouping and tests.
const dateFormat=new Intl.DateTimeFormat(undefined,{dateStyle:'medium'});
const dateTimeFormat=new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'});
function dateTime(value){const d=new Date(value);return Number.isNaN(d.getTime())?String(value||''):dateTimeFormat.format(d)}
function weekLabel(key){const [y,m,d]=String(key).split('-').map(Number);return y&&m&&d?'Week of '+dateFormat.format(new Date(y,m-1,d)):String(key)}
const esc = s => String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const total = c => c.points.reduce((a,b)=>a+b,0);
function relatedCorrections(c,logs){
  const words=s=>new Set(s.toLowerCase().match(/[a-z]{4,}/g)||[]);
  const context=words(c.evidence);
  return logs.filter(l=>l.decision==='edited'&&l.segment===c.segment&&l.stage===c.stage)
    .map(l=>{const w=words(l.evidence), overlap=[...w].filter(x=>context.has(x)).length;
      return {log:l,score:overlap/Math.max(1,Math.sqrt(w.size*context.size))}})
    .filter(x=>x.score>=0.15).sort((a,b)=>b.score-a.score||new Date(b.log.date)-new Date(a.log.date))
    .slice(0,5).map(x=>x.log);
}
function draftFor(c,logs=[]){
  const guidance=relatedCorrections(c,logs).map(l=>l.reason.toLowerCase()).join(' ');
  const opening=guidance.includes('opening')||guidance.includes('hook')
    ? `Your team’s recent signal stood out: ${c.evidence.replace(/\.$/,'')}.`
    : `I noticed this about your team: ${c.evidence.replace(/\.$/,'')}.`;
  const ask=guidance.includes('short')||guidance.includes('cta')
    ? 'Open to a 15-minute conversation?'
    : 'Would a short conversation about your current approach be useful?';
  return `Hi ${(c.contact||'').split(' ')[0]||'there'},\n\n${opening} That can make gathering audit evidence a time-consuming process.\n\nSprinto helps SaaS teams organize compliance workflows. ${ask}\n\nBest,\nSprinto Growth`;
}
function emptyWorkspace(){return {companies:[],logs:[]}}
const storageKey='sprinto-growth-workspace-v3';   // v3: real leads only, no sample companies
let state;
try {state=JSON.parse(localStorage.getItem(storageKey))||emptyWorkspace()} catch {state=emptyWorkspace()}
let view='overview', filter='all', query='';
let discoveryState={data:null,error:'',busy:false,selected:null,listText:''};
function stageText(s){return ['A','B','C'].includes(s)?'Series '+s:s==='seed'?'Seed':s==='later'?'Series D+':s==='public'?'Public':'Stage unknown'}
function listSize(text){return new Set(String(text||'').toLowerCase().split(/[\s,;]+/).filter(Boolean).map(e=>e.replace(/^[a-z][a-z0-9+.-]*:\/\//,'').split(/[\/?#:]/)[0].replace(/^www\./,'').replace(/\.$/,''))).size}
const runLabel=r=>r.mode==='list'?'Monday list':'Funding news';
let discoveryTimer;
function save(){try{localStorage.setItem(storageKey,JSON.stringify(state))}catch{}}
function notify(message){const el=document.getElementById('toast');el.textContent=message;el.style.display='block';clearTimeout(notify.timer);notify.timer=setTimeout(()=>el.style.display='none',2800)}
const labels={pending:'Awaiting review',flagged:'Fit review',dropped:'Dropped',sent:'Test sent',rejected:'Rejected',qualified:'Qualified'};
const tagClass={pending:'warn',flagged:'blue',dropped:'bad',sent:'good',rejected:'bad',qualified:'good'};
function tag(s){return `<span class="tag ${tagClass[s]||''}">${labels[s]||esc(s)}</span>`}
function companyCell(c){const col=colors[(c.id-1)%colors.length];return `<div class="company"><span class="company-icon" style="background:${col[0]};color:${col[1]}">${esc(c.name.slice(0,2).toUpperCase())}</span><div><b>${esc(c.name)}</b><small>${esc(c.segment)} · ${stageText(c.stage)}</small></div></div>`}
function scoreCell(c){return `<span class="score">${total(c)}</span><span class="muted">/100</span><span class="score-track"><i style="transform:scaleX(${total(c)/100})"></i></span>`}
function count(s){return state.companies.filter(c=>c.status===s).length}
// Edit distance is O(n·m), so each log's score is computed once and stored on the log.
function disagreement(log){
  if(log.decision==='approved')return 0;
  if(log.decision==='rejected')return 100;
  if(typeof log.score!=='number')log.score=changePercent(log.original,log.final);
  return log.score;
}
function changePercent(a,b){
  if(a===b)return 0;
  let start=0,endA=a.length,endB=b.length;
  while(start<endA&&start<endB&&a[start]===b[start])start++;
  while(endA>start&&endB>start&&a[endA-1]===b[endB-1]){endA--;endB--}
  const x=a.slice(start,endA),y=b.slice(start,endB);
  let prev=new Uint32Array(y.length+1).map((_,i)=>i),row=new Uint32Array(y.length+1);
  for(let i=1;i<=x.length;i++){
    row[0]=i;
    for(let j=1;j<=y.length;j++)row[j]=Math.min(row[j-1]+1,prev[j]+1,prev[j-1]+(x[i-1]===y[j-1]?0:1));
    [prev,row]=[row,prev];
  }
  return Math.round(100*prev[y.length]/Math.max(a.length,b.length,1));
}
function avg(){return state.logs.length?Math.round(state.logs.reduce((s,l)=>s+disagreement(l),0)/state.logs.length):0}
function weeklyScores(){
  const groups=new Map();
  for(const l of state.logs){
    const d=new Date(l.date);d.setHours(0,0,0,0);d.setDate(d.getDate()-((d.getDay()+6)%7));
    // Local date, not toISOString(): in UTC+ time zones local midnight is still the previous day in UTC.
    const key=[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')+'|'+l.role;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(disagreement(l));
  }
  return [...groups].map(([key,values])=>{const [week,role]=key.split('|');return {week,role,n:values.length,score:Math.round(values.reduce((a,b)=>a+b,0)/values.length)}})
    .sort((a,b)=>b.week.localeCompare(a.week)||a.role.localeCompare(b.role));
}
function metric(title,value,note,iconName){
  return `<div class="card metric"><div class="metric-top"><span class="metric-icon">${icon(iconName)}</span></div><div class="metric-value">${value}</div><div class="metric-title">${title}</div><div class="metric-note">${note}</div></div>`;
}
function head(kicker,title,subtitle,action=''){return `<div class="page-head"><div><div class="eyebrow">${kicker}</div><h1>${title}</h1><p class="sub">${subtitle}</p></div>${action}</div>`}
function table(rows,mode){
  if(!state.companies.length)return emptyHint(mode==='review'?'reviewing drafts':'qualifying');
  if(!rows.length)return '<div class="empty">No matching companies.</div>';
  return `<div class="table-wrap"><table><thead><tr><th>Company</th><th>Fit score</th><th>${mode==='review'?'Contact':'Status'}</th><th></th></tr></thead><tbody>${rows.map(c=>`<tr><td>${companyCell(c)}</td><td>${scoreCell(c)}</td><td>${mode==='review'?`<b>${esc(c.contact)}</b><small>${esc(c.role)}</small>`:tag(c.status)}</td><td><button class="link-btn" data-open="${c.id}">${c.status==='pending'?'Review →':'Details →'}</button></td></tr>`).join('')}</tbody></table></div>`;
}
function overview(){
  const n=state.companies.length;
  const stages=[['Awaiting Review',count('pending'),'#6f84ff'],['Fit Review',count('flagged'),'#ffb648'],['Test Sent',count('sent'),'#3fd6b4'],['Dropped / Rejected',count('dropped')+count('rejected'),'#7d89a8'],['Qualified',count('qualified'),'#b07cff']];
  let offset=0;
  const segments=stages.filter(s=>s[1]).map(s=>{const start=offset;offset+=s[1]/n*100;return `${s[2]} ${start}% ${offset}%`}).join(',');
  const pending=state.companies.filter(c=>c.status==='pending');
  const ready=state.logs.length>=5;
  return head('Growth Operations','Outbound Overview','Track prospect fit, draft reviews and learning signals in one workspace.', `<a class="btn primary" href="#review" data-go="review">Open Review Queue ${icon('arrow')}</a>`)+
  `<div class="metrics">${metric('Companies in list',n,'Imported from discovery','building')}${metric('Awaiting review',pending.length,'Drafts need your decision','list')}${metric('Test sent',count('sent'),'Delivered to test inbox','mail')}${metric('Disagreement',ready?avg()+'/100':'—','Lower is better · '+state.logs.length+' reviews','activity')}</div>
  <div class="overview-grid"><section class="panel"><div class="panel-head"><div><h2>Prospect Pipeline</h2><p>Distribution across the current list</p></div><span class="tag blue">${n} companies</span></div>
  <div class="pipeline-visual"><div class="donut" role="img" aria-label="Prospect distribution. ${stages.map(s=>s[0]+' '+s[1]).join(', ')}" style="background:${segments?'conic-gradient('+segments+')':'rgba(255,255,255,.08)'}"><div><strong>${n}</strong><span>Total</span></div></div>
  <div class="legend">${stages.map(s=>`<div class="legend-row"><i class="dot" aria-hidden="true" style="background:${s[2]};color:${s[2]}"></i>${s[0]}<b>${s[1]}</b></div>`).join('')}</div></div></section>
  <section class="panel"><div class="panel-head"><div><h2>Review Health</h2><p>Human decisions on drafts</p></div><span class="panel-symbol">${icon('activity')}</span></div>
  ${[['Approved Untouched','approved'],['Edited','edited'],['Rejected','rejected']].map(([label,key])=>{const v=state.logs.filter(l=>l.decision===key).length;const pct=state.logs.length?Math.round(v/state.logs.length*100):0;return `<div class="status-line"><span>${label}</span><b>${pct}%</b></div><div class="progress ${key}"><i style="transform:scaleX(${pct/100})"></i></div>`}).join('')}
  <a class="link-btn" href="#feedback" data-go="feedback">Explore Feedback ${icon('arrow')}</a></section></div>
  <section class="panel"><div class="panel-head"><div><h2>Drafts Waiting for Review</h2><p>Inspect the evidence and approve, edit or reject each draft.</p></div><a class="link-btn" href="#review" data-go="review">View Queue ${icon('arrow')}</a></div>${table(pending.slice(0,5),'review')}</section>`;
}
function visibleRows(kind){
  return state.companies.filter(c=>(kind==='review'?c.status==='pending':true)&&(filter==='all'||c.status===filter)&&[c.name,c.segment,c.contact].join(' ').toLowerCase().includes(query.toLowerCase()));
}
function listView(kind){
  const rows=visibleRows(kind);
  const title=kind==='review'?'Review queue':'Company qualification';
  return head(kind==='review'?'Human Review':'Prospect Research',title,kind==='review'?'Review each draft against its company evidence before test delivery.':'Inspect the six fit signals and route prospects using the qualification thresholds.',kind==='qualification'?'<button class="btn primary" data-add>+ Add Company</button>':'')+
  `<section class="panel"><div class="toolbar"><label class="sr-only" for="search">Search companies or contacts</label><input class="field search" id="search" name="search" type="search" autocomplete="off" placeholder="Search companies or contacts…" value="${esc(query)}">${kind==='qualification'?`<label class="sr-only" for="filter">Filter by status</label><select class="field" id="filter" name="status"><option value="all">All statuses</option>${Object.keys(labels).map(s=>`<option value="${s}" ${filter===s?'selected':''}>${labels[s]}</option>`).join('')}</select>`:''}<span id="result-count" class="tag blue" aria-live="polite">${rows.length} companies</span></div><div id="results">${table(rows,kind==='review'?'review':'qualification')}</div></section>`;
}
function feedback(){
  const n=state.logs.length, edits=state.logs.filter(l=>l.decision==='edited').length, rejects=state.logs.filter(l=>l.decision==='rejected').length;
  return head('Learning signals','Feedback loop','Measure the gap between the original draft and the reviewer’s decision.')+
  `<div class="metric-grid-3">${metric('Disagreement',n>=5?avg()+'/100':'—','Minimum 5 reviews to display','activity')}${metric('Edit frequency',n>=5?Math.round(edits/n*100)+'%':'—','Edited / reviewed','list')}${metric('Rejection rate',n>=5?Math.round(rejects/n*100)+'%':'—','Rejected / reviewed','activity')}</div>
  <section class="panel"><div class="panel-head"><div><h2>Weekly disagreement by role</h2><p>Weeks begin Monday. Scores require at least 5 reviews per role.</p></div></div>
  <div class="table-wrap"><table><thead><tr><th>Week of</th><th>Contact role</th><th>Reviews</th><th>Disagreement</th></tr></thead><tbody>
  ${weeklyScores().map(w=>`<tr><td>${esc(weekLabel(w.week))}</td><td>${esc(w.role)}</td><td>${w.n}</td><td>${w.n>=5?w.score+'/100':'<span class="muted">Insufficient data</span>'}</td></tr>`).join('')}
  </tbody></table></div></section>
  <section class="panel"><div class="panel-head"><div><h2>Correction records</h2><p>Original and final text, context and reviewer rationale.</p></div><span class="tag blue">${n} records</span></div>
  ${state.logs.length?state.logs.slice().reverse().map(l=>`<details class="record"><summary>${esc(l.company)} · ${esc(l.decision)} · ${disagreement(l)}/100</summary><div class="detail-box"><b>${esc(l.segment)} · ${stageText(l.stage)} · ${esc(l.role)}</b><p>${esc(l.evidence)}</p><p class="muted">Reason · ${esc(l.reason)}</p></div><span class="label">Original draft</span><pre>${esc(l.original)}</pre><span class="label">Final version</span><pre>${esc(l.final||'Rejected without replacement')}</pre></details>`).join(''):'<div class="empty">Review a draft to capture your first correction.</div>'}
  <div class="hint">Disagreement uses 0 for untouched approvals, 100 for rejections and normalized character edit distance for edits. Metrics describe reviewer decisions and do not measure buyer response.</div></section>`;
}
function inbox(){
  const rows=state.companies.filter(c=>c.status==='sent');
  return head('Delivery preview','Test inbox','Approved drafts are stored locally here. No external email is sent.')+
  `<section class="panel"><div class="panel-head"><h2>Delivered messages</h2><span class="tag good">${rows.length} messages</span></div>${rows.length?rows.map(c=>`<details class="record"><summary>${esc(c.name)} · ${esc(c.contact)}</summary><p class="muted">To: local test inbox</p><pre>${esc(c.sentText)}</pre></details>`).join(''):'<div class="empty">No approved drafts yet.</div>'}</section>`;
}
const discoveryLabels={qualified:'ICP Qualified',fit_review:'Fit Review',needs_contact:'Needs Contact',dropped:'Dropped'};
function discoveryTag(status){
  const cls={qualified:'good',fit_review:'blue',needs_contact:'warn',dropped:'bad'}[status]||'';
  return `<span class="tag ${cls}">${esc(discoveryLabels[status]||status)}</span>`;
}
function discoveryView(){
  const d=discoveryState.data;
  const intro=head('Public-Source Pipeline','Lead Discovery','Research a Monday list of websites, or find companies in funding news. Inspect the evidence, then import qualified leads.');
  if(!d)return intro+`<section class="panel"><h2>Discovery Service</h2><p class="sub">${esc(discoveryState.error||'Loading discovery history…')}</p><div class="hint">Start the local service with <code>python server.py</code>, then open <code>http://localhost:8765</code>.</div></section>`;
  const current=d.runs.find(r=>r.id===d.selected_run);
  const running=d.runs.some(r=>r.status==='running');
  const qualified=d.leads.filter(l=>l.status==='qualified').length;
  return intro+`<div class="metric-grid-3">
  ${metric('Companies Shortlisted',d.leads.length,'Selected run','building')}
  ${metric('ICP Qualified',qualified,'With a contact record','list')}
  ${metric('Needs Review',d.leads.filter(l=>['fit_review','needs_contact'].includes(l.status)).length,'Fit or contact check','activity')}</div>
  <section class="panel"><div class="panel-head"><div><h2>Monday List</h2><p>Paste company websites, one per line. Each is researched, scored and, if it qualifies, given a contact.</p></div><span class="tag blue" id="list-count">${listSize(discoveryState.listText)} websites</span></div>
  <label class="sr-only" for="monday-list">Company websites</label>
  <textarea class="field list-box" id="monday-list" rows="6" spellcheck="false" autocomplete="off" placeholder="acme.com&#10;https://www.example.io&#10;…">${esc(discoveryState.listText)}</textarea>
  <div class="toolbar"><button class="btn primary" data-run="list" ${running||discoveryState.busy||!d.config.gemini?'disabled':''}>Research List</button>
  <span class="muted">Up to 25 websites. Hunter is only used for confirmed Series A–C fits.</span></div></section>
  <section class="panel"><div class="panel-head"><div><h2>Discovery Runs</h2><p>${esc(d.config.schedule)}</p></div></div>
  <div class="toolbar"><button class="btn" data-run="live" ${running||discoveryState.busy||!d.config.gemini?'disabled':''}>Find From Funding News</button>
  <button class="btn" data-refresh>Refresh</button>
  <label class="sr-only" for="run-select">Select discovery run</label>
  <select class="field" id="run-select" name="run" ${!d.runs.length?'disabled':''}>${d.runs.map(r=>`<option value="${r.id}" ${r.id===d.selected_run?'selected':''}>Run #${r.id} · ${esc(dateTime(r.started))} · ${runLabel(r)}</option>`).join('')}</select></div>
  <p class="muted">Gemini ${d.config.gemini?'configured':'not configured'} · Hunter ${d.config.hunter?'configured':'not configured'} · Firecrawl ${d.config.firecrawl?'configured':'not configured (JavaScript pages stay unread)'}. Live runs may use provider credits.</p>
  ${current?`<div class="hint">Run #${current.id} · ${esc(current.status)} · ${esc(current.trigger)} · ${runLabel(current)}${current.status==='running'?'<span class="run-progress" role="presentation"><i></i></span>':''}${current.warnings.length?'<ul>'+current.warnings.map(w=>'<li>'+esc(w)+'</li>').join('')+'</ul>':''}</div>`:''}</section>
  <section class="panel"><div class="panel-head"><div><h2>Daily Lead Records</h2><p>Inspect evidence and import records into the review workspace.</p></div><div class="actions"><span class="tag blue">${d.leads.length} records</span>${qualified?`<button class="btn primary" data-import-qualified>Import ${qualified} Qualified</button>`:''}</div></div>
  ${d.leads.length?`<div class="table-wrap"><table><thead><tr><th>Company</th><th>ICP Score</th><th>Status</th><th>Contact</th><th>Details</th></tr></thead><tbody>
  ${d.leads.map(l=>`<tr><td><b>${esc(l.name)}</b><small>${stageText(l.stage)} · ${esc(l.domain||'domain unknown')}</small></td><td>${scoreCell(l)}</td><td>${discoveryTag(l.status)}</td><td>${esc(l.contact||'Unassigned')}<small>${esc(l.role||'')}</small></td><td><button class="link-btn" data-lead="${l.id}">Inspect →</button></td></tr>`).join('')}
  </tbody></table></div>`:'<div class="empty">No records for this run yet.</div>'}</section>`;
}
async function loadDiscovery(run=null){
  if(!window.location||window.location.protocol==='file:'||typeof fetch!=='function')return;
  try{
    const response=await fetch('/api/discovery'+(run?'?run='+encodeURIComponent(run):''));
    if(!response.ok)throw new Error('Discovery service unavailable.');
    discoveryState.data=await response.json();discoveryState.error='';
    clearTimeout(discoveryTimer);
    if(discoveryState.data.runs.some(r=>r.status==='running')){
      discoveryTimer=setTimeout(()=>loadDiscovery(run),2000);
    }
  }catch{
    discoveryState.error='Discovery service is unavailable. Start the local server to use lead discovery.';
    discoveryState.data=null;
  }
  if(view==='discovery')render();
}
async function runDiscovery(mode){
  const list=mode==='list';
  if(list&&!listSize(discoveryState.listText)){notify('Paste at least one company website.');return}
  if(!window.confirm(list?`Research ${listSize(discoveryState.listText)} websites? This uses Gemini, Firecrawl and Hunter credits.`
    :'Find companies in funding news? This uses Gemini, Hunter and Firecrawl credits.'))return;
  discoveryState.busy=true;render();
  try{
    const body=list?{mode,domains:[discoveryState.listText]}:{mode};
    const response=await fetch('/api/discovery/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||'Could not start discovery.');
    discoveryState.selected=null;
    await loadDiscovery(data.run_id);
  }catch(error){notify(error.message||'Could not start discovery.')}
  finally{discoveryState.busy=false;if(view==='discovery')render()}
}
function sourceLink(source){
  const url=String(source.url||'');
  return /^https:\/\//i.test(url)?`<a class="source-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(source.label||url)} ↗</a>`:esc(source.label||url);
}
const fetchLabels={plain:'Direct',firecrawl:'Firecrawl',empty:'Empty after rendering',api:'Job board API',missing:'Not found',blocked:'Blocked by site',robots:'Disallowed by robots.txt',error:'Network error'};
function openDiscoveryLead(id){
  const lead=discoveryState.data?.leads.find(l=>l.id===id);
  if(!lead)return;
  selected=null;
  dialog.innerHTML=`<div class="dialog-inner"><div class="dialog-header"><div><div class="eyebrow">Discovery Record</div><h2 id="dialog-title">${esc(lead.name)}</h2></div><button class="close" data-close aria-label="Close">×</button></div>
  <div id="dialog-error" class="form-error" role="alert" hidden></div>
  <div class="actions">${discoveryTag(lead.status)}<span class="tag blue">Fit ${lead.score}/100</span><span class="tag">${stageText(lead.stage)}</span>${lead.saas===false?'<span class="tag bad">Not SaaS</span>':''}</div>
  <div class="detail-box"><span class="label">Evidence Summary</span><p>${esc(lead.evidence)}</p></div>
  <span class="label">Contact</span><p>${esc(lead.contact||'No contact found')} · ${esc(lead.role||'Role unconfirmed')}</p><small>${esc(lead.email||'Email unconfirmed')}</small>
  <div class="form-row"><span class="label">Fit Signals</span>${signals.map(([name,max],i)=>`<div class="signal"><span>${name}</span><b>${lead.points[i]}/${max}</b></div>`).join('')}</div>
  ${lead.stage_quote?`<div class="detail-box"><b>Funding stage · ${esc(stageText(lead.stage))}</b><p>“${esc(lead.stage_quote)}”</p>${sourceLink({label:'Funding source',url:lead.stage_url})}</div>`:''}
  ${(lead.signal_evidence||[]).map(e=>`<div class="detail-box"><b>${esc(e.signal)}${e.points?` · ${e.points} pts`:''}</b>${e.computed?'':`<p>“${esc(e.quote)}”</p>`}${e.reason?`<p class="muted">${esc(e.reason)}</p>`:''}${sourceLink({label:e.computed?'Page checked':'Evidence source',url:e.url})}</div>`).join('')}
  <div class="form-row"><span class="label">Sources</span><div class="actions">${(lead.sources||[]).map(sourceLink).join('')}</div></div>
  ${lead.research_log?.length?`<details class="record"><summary>Pages fetched (${lead.research_log.length})</summary>${lead.research_log.map(e=>`<div class="signal"><span>${esc(e.url)}</span><span>${esc(fetchLabels[e.method]||e.method)}${e.cached?' · cached':''}${e.needs_js?' · needs JavaScript':''} · ${e.words} words</span></div>`).join('')}</details>`:''}
  <div class="dialog-footer"><button class="btn" data-close>Close</button><button class="btn primary" data-import="${lead.id}">Import to Workspace</button></div></div>`;
  dialog.showModal();
}
function inWorkspace(l){return state.companies.some(c=>(l.domain&&c.domain===l.domain)||c.name.toLowerCase()===l.name.toLowerCase())}
function addLead(l){
  const c={...l,id:Math.max(0,...state.companies.map(x=>x.id))+1,contact:l.contact||'',role:l.role||'',email:l.email||'',
    status:l.status==='qualified'?'pending':l.status==='dropped'?'dropped':'flagged',sentText:''};
  c.draft=draftFor(c,state.logs);state.companies.push(c);
}
function importLead(id){
  const l=discoveryState.data?.leads.find(x=>x.id===id);
  if(!l)return;
  if(inWorkspace(l)){formError('This company is already in the workspace.');return}
  addLead(l);save();dialog.close();go('qualification');notify('Lead imported into the workspace.');
}
function importQualified(){
  const fresh=(discoveryState.data?.leads||[]).filter(l=>l.status==='qualified'&&!inWorkspace(l));
  fresh.forEach(addLead);
  if(fresh.length){save();go('review')}
  notify(fresh.length?`${fresh.length} qualified lead${fresh.length>1?'s':''} imported for review.`:'No new qualified leads in this run.');
}
function emptyHint(kind){
  return `<div class="empty">No companies yet. Run discovery and import its qualified leads to start ${kind}.<br><a class="link-btn" href="#discovery" data-go="discovery">Go to Lead Discovery ${icon('arrow')}</a></div>`;
}
function render(){
  const titles={overview:'Overview',discovery:'Lead Discovery',qualification:'Qualification',review:'Review Queue',feedback:'Feedback Loop',inbox:'Test Inbox'};
  document.getElementById('crumb').textContent=titles[view];
  document.getElementById('nav-count').textContent=count('pending');
  document.querySelectorAll('[data-view]').forEach(b=>{
    b.classList.toggle('active',b.dataset.view===view);
    if(b.dataset.view===view)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  document.getElementById('content').innerHTML=view==='overview'?overview():view==='discovery'?discoveryView():view==='feedback'?feedback():view==='inbox'?inbox():listView(view);
}
const views=['overview','discovery','qualification','review','feedback','inbox'];
function updateUrl(replace=false){
  if(!window.location||!window.history)return;
  const url=new URL(window.location.href);
  url.hash=view;
  if(query)url.searchParams.set('q',query);else url.searchParams.delete('q');
  if(filter!=='all')url.searchParams.set('status',filter);else url.searchParams.delete('status');
  window.history[replace?'replaceState':'pushState']({},'',url);
}
function readUrl(){
  if(!window.location)return;
  const url=new URL(window.location.href), target=url.hash.slice(1);
  if(target==='main-content')return;
  const previous=view;
  view=views.includes(target)?target:'overview';
  // Sidebar links change only the hash: fetch fresh runs when arriving on Discovery.
  if(view==='discovery'&&previous!=='discovery'&&discoveryState.data)loadDiscovery(discoveryState.selected);
  query=['review','qualification'].includes(view)?url.searchParams.get('q')||'':'';
  const status=url.searchParams.get('status');
  filter=view==='qualification'&&Object.hasOwn(labels,status)?status:'all';
  render();
}
// Animate the page in on navigation only, not on every data refresh.
function replayEntrance(){
  const el=document.getElementById('content');
  if(!el.classList)return;
  el.classList.remove('enter');void el.offsetWidth;el.classList.add('enter');
  clearTimeout(replayEntrance.timer);
  replayEntrance.timer=setTimeout(()=>el.classList.remove('enter'),900);
}
function go(v){
  if(!views.includes(v))return;
  view=v;filter='all';query='';updateUrl();
  replayEntrance();render();window.scrollTo(0,0);
  if(v==='discovery')loadDiscovery(discoveryState.selected);
}
const dialog=document.getElementById('review-dialog');
let selected=null;
let dirty=false;
function formError(message,field){
  const error=document.getElementById('dialog-error');
  if(error){error.textContent=message;error.hidden=false}
  if(field)document.getElementById(field)?.focus();
}
function requestClose(){
  if(dirty&&!window.confirm('Discard your unsaved changes?'))return;
  dirty=false;dialog.close();
}
function openCompany(id){
  const c=state.companies.find(x=>x.id===id);
  if(!c)return;
  selected=id;
  if(c.status==='pending'){openReview(c);return}
  const locked=['sent','rejected'].includes(c.status);
  dialog.innerHTML=`<div class="dialog-inner"><div class="dialog-header"><div><div class="eyebrow">Company Details</div><h2 id="dialog-title">${esc(c.name)}</h2></div><button class="close" data-close aria-label="Close">×</button></div>
  <div id="dialog-error" class="form-error" role="alert" hidden></div>
  <div class="actions">${tag(c.status)}<span class="tag blue">${stageText(c.stage)}</span></div>
  <div class="detail-box"><span class="label">Public evidence</span><p>${esc(c.evidence)}</p><small>${esc(c.source)}</small></div>
  <p><b>${esc(c.contact)}</b> · ${esc(c.role)}</p><small>${esc(c.email)}</small>
  ${locked?'':`<div class="form-row"><label class="label" for="edit-contact">Contact Name</label><input class="field" id="edit-contact" name="contact" autocomplete="off" value="${esc(c.contact)}"></div>
  <div class="form-row"><label class="label" for="edit-role">Contact Role</label><input class="field" id="edit-role" name="role" autocomplete="off" value="${esc(c.role)}"></div>
  <div class="form-row"><label class="label" for="edit-email">Contact Email</label><input class="field" id="edit-email" name="email" type="email" autocomplete="off" spellcheck="false" value="${esc(c.email)}"></div>`}
  <div class="form-row"><span class="label">Fit signals · total out of 100</span>
  ${signals.map(([s,max],i)=>`<div class="signal"><span>${s}</span><span>${locked?c.points[i]:`<input aria-label="${s}" class="field signal-input" name="signal-${i}" autocomplete="off" type="number" min="0" max="${max}" value="${c.points[i]}" style="width:60px;padding:3px 6px">`} / ${max}</span></div>`).join('')}</div>
  <div class="hint">70–100 qualifies for drafting. 40–69 needs a spot-check. Below 40 is dropped. Under 50 employees, prefer the CTO or founder.</div>
  ${locked?'':`<div class="dialog-footer"><button class="btn primary" data-save-score>Save Score & Route</button></div>`}</div>`;
  dialog.showModal();
}
function openReview(c){
  const related=relatedCorrections(c,state.logs);
  dialog.innerHTML=`<div class="dialog-inner"><div class="dialog-header"><div><div class="eyebrow">Human Review</div><h2 id="dialog-title">${esc(c.name)}</h2></div><button class="close" data-close aria-label="Close">×</button></div>
  <div id="dialog-error" class="form-error" role="alert" hidden></div>
  <div class="actions">${tag('pending')}<span class="tag blue">Fit ${total(c)}/100</span></div>
  <div class="detail-box"><span class="label">Recipient</span><b>${esc(c.contact)} · ${esc(c.role)}</b><small>${esc(c.email)}</small></div>
  <div class="detail-box"><span class="label">Evidence for the opening</span><p>${esc(c.evidence)}</p><small>${esc(c.source)}</small></div>
  ${related.length?`<details class="record"><summary>Related past corrections</summary>${related.map(l=>`<div class="detail-box"><b>${esc(l.company)}</b><p>${esc(l.reason)}</p><small>${esc(l.evidence)}</small></div>`).join('')}</details>`:''}
  <div class="form-row"><label class="label" for="draft">Draft · Edit Before Approval</label><textarea id="draft" name="draft" autocomplete="off" class="field">${esc(c.draft)}</textarea></div>
  <div class="form-row"><label class="label" for="reason">Reason for Edit or Rejection</label><input class="field" id="reason" name="reason" autocomplete="off" placeholder="Make the opening more specific…"></div>
  <p class="muted" style="font-size:12px">Approval delivers only to the local test inbox.</p>
  <div class="dialog-footer"><button class="btn danger" data-decision="rejected">Reject</button><button class="btn" data-decision="edited">Save Edit & Approve</button><button class="btn primary" data-decision="approved">Approve</button></div></div>`;
  dialog.showModal();
}
function decide(kind){
  const c=state.companies.find(x=>x.id===selected);
  if(!c||c.status!=='pending')return;
  const text=document.getElementById('draft').value.trim();
  const reason=document.getElementById('reason').value.trim();
  if(kind!=='rejected'&&!text){formError('Enter a draft before approving.','draft');return}
  if(kind==='approved'&&text!==c.draft.trim())kind='edited';
  if(kind==='edited'&&text===c.draft.trim())kind='approved';
  if(kind!=='approved'&&!reason){formError('Add a reason for the correction record.','reason');return}
  state.logs.push({id:Date.now(),company:c.name,segment:c.segment,stage:c.stage,role:c.role,evidence:c.evidence,decision:kind,original:c.draft,final:kind==='rejected'?'':text,reason:reason||'Approved as written.',date:new Date().toISOString()});
  disagreement(state.logs[state.logs.length-1]);
  c.status=kind==='rejected'?'rejected':'sent';
  c.sentText=kind==='rejected'?'':text;
  save();dirty=false;dialog.close();render();notify(kind==='rejected'?'Rejection recorded.':'Approved and added to test inbox.');
}
function saveScore(){
  const c=state.companies.find(x=>x.id===selected);
  const fields=[...dialog.querySelectorAll('.signal-input')];
  const invalid=fields.findIndex((f,i)=>f.value===''||!Number.isInteger(Number(f.value))||Number(f.value)<0||Number(f.value)>signals[i][1]);
  if(invalid!==-1){formError('Enter whole points within each signal limit.');fields[invalid].focus();return}
  const role=document.getElementById('edit-role').value.trim();
  if(!role){formError('Enter a contact role.','edit-role');return}
  const contact=document.getElementById('edit-contact').value.trim();
  const email=document.getElementById('edit-email').value.trim();
  if(!contact||!/^\S+@\S+\.\S+$/.test(email)){formError('Enter a contact name and valid email.','edit-email');return}
  c.contact=contact;c.email=email;
  c.role=role;
  c.points=fields.map(f=>Number(f.value));
  c.status=route(c);
  if(c.status==='pending')c.draft=draftFor(c,state.logs);
  save();dirty=false;dialog.close();render();notify('Score saved and prospect routed.');
}
function roleFits(c){
  const r=c.role.toLowerCase();
  return c.size<50? /\bcto\b|chief technology officer|founder|\bceo\b|chief executive officer/.test(r)
    : /head of security|\bciso\b|head of compliance|head of it|director of infrastructure|\bcto\b|chief technology officer|vp engineering|vp of engineering|founder|\bceo\b|chief executive officer/.test(r);
}
function route(c){return c.b2b===false?'dropped':total(c)>=70?(roleFits(c)?'pending':'flagged'):total(c)>=40?'flagged':'dropped'}
function newCompany(){
  selected=null;
  dialog.innerHTML=`<div class="dialog-inner"><div class="dialog-header"><div><div class="eyebrow">Prospect Research</div><h2 id="dialog-title">Add Company</h2></div><button class="close" data-close aria-label="Close">×</button></div>
  <div id="dialog-error" class="form-error" role="alert" hidden></div>
  <form id="new-form">
  ${[['name','Company Name',''],['segment','Segment','B2B SaaS'],['size','Employee Count','50'],['contact','Contact Name',''],['role','Contact Role',''],['email','Contact Email',''],['source','Public Source Reference',''],['evidence','Evidence Summary','']].map(([key,label,val])=>`<div class="form-row"><label class="label" for="new-${key}">${label}</label><input class="field" id="new-${key}" name="${key}" autocomplete="off" ${key==='email'?'spellcheck="false" inputmode="email"':''} value="${val}" required type="${key==='size'?'number':key==='email'?'email':'text'}" ${key==='size'?'min="1"':''}></div>`).join('')}
  <div class="form-row"><label class="label" for="stage">Funding stage</label><select class="field" id="stage" name="stage"><option>A</option><option>B</option><option>C</option></select></div>
  <div class="form-row"><label class="label" for="b2b">Business software fit</label><select class="field" id="b2b" name="b2b"><option value="yes">B2B software or SaaS</option><option value="no">Other</option></select></div>
  <span class="label">Fit signals</span>${signals.map(([s,max],i)=>`<div class="signal"><label for="point-${i}">${s}</label><span><input class="field" style="width:60px;padding:3px 6px" id="point-${i}" name="point${i}" type="number" inputmode="numeric" autocomplete="off" min="0" max="${max}" value="0" required> / ${max}</span></div>`).join('')}
  <div class="dialog-footer"><button class="btn primary" type="submit">Add and route</button></div></form></div>`;
  dialog.showModal();
}
document.addEventListener('submit',e=>{
  if(e.target.id!=='new-form')return;
  e.preventDefault();
  const f=new FormData(e.target), c={id:Math.max(0,...state.companies.map(x=>x.id))+1};
  for(const key of ['name','segment','stage','contact','role','email','source','evidence'])c[key]=String(f.get(key)).trim();
  c.size=Number(f.get('size'));c.b2b=f.get('b2b')==='yes';c.points=signals.map((_,i)=>Number(f.get('point'+i)));
  c.status=route(c);c.draft=draftFor(c,state.logs);c.sentText='';
  state.companies.push(c);save();dirty=false;dialog.close();go('qualification');notify('Company added and routed.');
});
document.addEventListener('click',e=>{
  const b=e.target.closest('button, a');if(!b)return;
  if(b.dataset.view||b.dataset.go){
    if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||e.button!==0)return;
    e.preventDefault();go(b.dataset.view||b.dataset.go);return;
  }
  if(b.dataset.open)openCompany(Number(b.dataset.open));
  if(b.dataset.lead)openDiscoveryLead(Number(b.dataset.lead));
  if(b.dataset.import)importLead(Number(b.dataset.import));
  if(b.dataset.importQualified!==undefined)importQualified();
  if(b.dataset.run)runDiscovery(b.dataset.run);
  if(b.hasAttribute('data-refresh'))loadDiscovery(discoveryState.selected);
  if(b.hasAttribute('data-close'))requestClose();
  if(b.dataset.decision){
    if(b.dataset.decision==='rejected'&&!window.confirm('Reject this draft? The decision will be recorded.'))return;
    decide(b.dataset.decision);
  }
  if(b.hasAttribute('data-save-score'))saveScore();
  if(b.hasAttribute('data-add'))newCompany();
});
document.addEventListener('input',e=>{
  if(e.target.closest('dialog'))dirty=true;
  if(e.target.id==='monday-list'){
    discoveryState.listText=e.target.value;
    document.getElementById('list-count').textContent=listSize(e.target.value)+' websites';
  }
  if(e.target.id==='search'){
    query=e.target.value;
    updateUrl(true);
    const rows=visibleRows(view);
    document.getElementById('results').innerHTML=table(rows,view==='review'?'review':'qualification');
    document.getElementById('result-count').textContent=rows.length+' companies';
  }
});
document.addEventListener('change',e=>{
  if(e.target.id==='filter'){filter=e.target.value;updateUrl(true);render()}
  if(e.target.id==='run-select'){
    discoveryState.selected=Number(e.target.value);
    loadDiscovery(discoveryState.selected);
  }
});
dialog.addEventListener?.('cancel',e=>{e.preventDefault();requestClose()});
dialog.addEventListener?.('close',()=>{dirty=false});
window.addEventListener?.('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
window.addEventListener?.('popstate',readUrl);
window.addEventListener?.('hashchange',readUrl);
document.querySelectorAll('[data-icon]').forEach(el=>{el.innerHTML=icon(el.dataset.icon)});
if(window.location){
  if(window.location.protocol==='file:')discoveryState.error='The local server is required for discovery.';
  else loadDiscovery();
}
if(window.location)readUrl();else render();
if(window.location&&window.location.protocol!=='file:'){
  // Background refresh only while the Discovery page is visible on screen.
  setInterval(()=>{if(view==='discovery'&&!discoveryState.busy&&!document.hidden)loadDiscovery(discoveryState.selected)},60000);
}
