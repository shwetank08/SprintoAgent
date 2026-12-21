const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const elements = new Map();
function element(id) {
  if (!elements.has(id)) elements.set(id, {
    innerHTML:'', textContent:'', style:{}, value:'',
    showModal(){this.open=true}, close(){this.open=false},
    querySelectorAll(){return []}
  });
  return elements.get(id);
}
const stored = new Map();
const context = vm.createContext({
  document:{getElementById:element,querySelectorAll:()=>[],addEventListener(){}},
  localStorage:{getItem:k=>stored.get(k),setItem:(k,v)=>stored.set(k,v)},
  window:{scrollTo(){}}, setTimeout:()=>1,clearTimeout(){},console,Date
});
vm.runInContext(fs.readFileSync('app.js','utf8'),context);
const run = code => vm.runInContext(code,context);
assert.match(element('content').innerHTML,/Outbound Overview/);
assert.match(element('content').innerHTML,/Prospect Pipeline/);
assert.match(element('content').innerHTML,/role="img"/);
// The workspace starts empty: no invented companies.
assert.equal(run("state.companies.length"),0);
assert.match(element('content').innerHTML,/Run discovery and import its qualified leads/);
assert.equal(run("route({b2b:true,size:100,role:'CISO',points:[25,20,15,10,10,10]})"),'pending');
assert.equal(run("route({b2b:true,size:100,role:'CISO',points:[15,15,10,10,5,10]})"),'flagged');
assert.equal(run("route({b2b:false,size:100,role:'CISO',points:[25,25,15,15,10,10]})"),'dropped');
assert.equal(run("route({b2b:true,size:30,role:'CISO',points:[25,25,15,15,10,10]})"),'flagged');
assert.equal(run("changePercent('abc','abc')"),0);
assert.equal(run("changePercent('abc','abd')"),33);
assert.equal(run("disagreement({decision:'rejected'})"),100);
const lead = (id,name,status,contact,role) => `{id:${id},name:'${name}',domain:'${name.toLowerCase()}.com',stage:'B',segment:'B2B SaaS',
  size:120,b2b:true,points:[25,20,15,10,10,10],score:90,status:'${status}',contact:'${contact}',role:'${role}',
  email:'${contact.split(' ')[0].toLowerCase()}@${name.toLowerCase()}.com',evidence:'${name} is hiring a compliance manager.',
  source:'https://news.example/${id}',sources:[],research_log:[{url:'https://${name.toLowerCase()}.com/',method:'plain',cached:false,words:500}]}`;
run(`discoveryState.data={
  config:{schedule:'Manual runs only',gemini:true,hunter:true,firecrawl:true},
  selected_run:3,runs:[{id:3,started:'2026-12-21T16:52:03',mode:'live',status:'completed',trigger:'manual',warnings:[]}],
  leads:[${lead(101,'InvoiceQ','qualified','Muhannad Tobal','CEO')},${lead(102,'Ledgerly','qualified','Priya Shah','Head of Compliance')},
         ${lead(103,'Fieldwork','qualified','Sam Rivera','CTO')},${lead(104,'planqc','fit_review','','')}]
}`);
run("go('discovery')");
assert.match(element('content').innerHTML,/Daily Lead Records/);
assert.match(element('content').innerHTML,/Import 3 Qualified/);
assert.doesNotMatch(element('content').innerHTML,/Run Demo/);
assert.match(element('content').innerHTML,/Monday List/);
assert.match(element('content').innerHTML,/Research List/);
assert.match(element('content').innerHTML,/scaleX\(0\.9\)/);             // bars scale instead of resizing
assert.match(run("weekLabel('2026-12-21')"),/^Week of .*2026/);              // locale-formatted week label
assert.equal(run("weekLabel('bad')"),'bad');
assert.equal(run("listSize('acme.com\\nbeta.io, acme.com')"),2);
assert.equal(run("listSize('https://www.acme.com/pricing\\nacme.com\\nACME.com.')"),1);   // matches the server's cleaning
assert.equal(run("stageText('B')"),'Series B');
assert.equal(run("stageText('unknown')"),'Stage unknown');
run("openDiscoveryLead(104)");
assert.match(element('review-dialog').innerHTML,/Pages fetched/);
run("importLead(104)");
assert.equal(run("state.companies.at(-1).status"),'flagged');
assert.match(run("state.companies.at(-1).draft"),/^Hi there,/);
run("importQualified()");
assert.equal(run("count('pending')"),3);
run("importQualified()");                       // a second click adds no duplicates
assert.equal(run("state.companies.length"),4);
run("go('overview')");
assert.match(element('content').innerHTML,/Imported from discovery/);
const id = name => run(`state.companies.find(c=>c.name==='${name}').id`);
run(`go('review'); openCompany(${id('InvoiceQ')})`);
assert.equal(element('review-dialog').open,true);
assert.match(element('review-dialog').innerHTML,/InvoiceQ/);
element('draft').value=run(`state.companies.find(c=>c.name==='InvoiceQ').draft`);
element('reason').value='';
run("decide('approved')");
assert.equal(run(`state.companies.find(c=>c.name==='InvoiceQ').status`),'sent');
assert.equal(run("count('pending')"),2);
assert.equal(stored.size,1);
run(`openCompany(${id('Ledgerly')})`);
element('draft').value='A revised draft.';
element('reason').value='Shortened the opening.';
run("decide('edited')");
assert.equal(run("state.logs[state.logs.length-1].decision"),'edited');
assert.equal(run(`state.companies.find(c=>c.name==='Ledgerly').sentText`),'A revised draft.');
run(`openCompany(${id('Fieldwork')})`);
element('reason').value='Evidence needs verification.';
run("decide('rejected')");
assert.equal(run(`state.companies.find(c=>c.name==='Fieldwork').status`),'rejected');
run("go('feedback')");
assert.match(element('content').innerHTML,/Weekly disagreement by role/);
run("go('inbox')");
assert.match(element('content').innerHTML,/InvoiceQ/);
// Weeks start on the local Monday, in any time zone (run with TZ=Asia/Kolkata to check UTC+ zones).
run(`state.logs.push({company:'X',role:'Week test',decision:'approved',original:'a',final:'a',date:new Date(2026,11,21,10,0).toISOString()},
                    {company:'Y',role:'Week test',decision:'approved',original:'a',final:'a',date:new Date(2026,11,27,23,0).toISOString()})`);
assert.equal(run("JSON.stringify(weeklyScores().filter(w=>w.role==='Week test').map(w=>[w.week,w.n]))"),'[["2026-12-21",2]]');
console.log('Workspace checks passed.');
