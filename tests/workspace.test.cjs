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
assert.equal(run("count('pending')"),6);
assert.equal(run("route({b2b:true,size:100,role:'CISO',points:[25,20,15,10,10,10]})"),'pending');
assert.equal(run("route({b2b:true,size:100,role:'CISO',points:[15,15,10,10,5,10]})"),'flagged');
assert.equal(run("route({b2b:false,size:100,role:'CISO',points:[25,25,15,15,10,10]})"),'dropped');
assert.equal(run("route({b2b:true,size:30,role:'CISO',points:[25,25,15,15,10,10]})"),'flagged');
assert.equal(run("changePercent('abc','abc')"),0);
assert.equal(run("changePercent('abc','abd')"),33);
assert.equal(run("disagreement({decision:'rejected'})"),100);
run("go('review'); openCompany(1)");
assert.equal(element('review-dialog').open,true);
assert.match(element('review-dialog').innerHTML,/FinEdge/);
element('draft').value=run("state.companies[0].draft");
element('reason').value='';
run("decide('approved')");
assert.equal(run("state.companies[0].status"),'sent');
assert.equal(run("count('pending')"),5);
assert.equal(stored.size,1);
run("openCompany(2)");
element('draft').value='A revised draft.';
element('reason').value='Shortened the opening.';
run("decide('edited')");
assert.equal(run("state.logs[state.logs.length-1].decision"),'edited');
assert.equal(run("state.companies[1].sentText"),'A revised draft.');
run("openCompany(3)");
element('reason').value='Evidence needs verification.';
run("decide('rejected')");
assert.equal(run("state.companies[2].status"),'rejected');
run("go('feedback')");
assert.match(element('content').innerHTML,/Weekly disagreement by role/);
run("go('inbox')");
assert.match(element('content').innerHTML,/FinEdge/);
run(`discoveryState.data={
  config:{schedule:'Weekdays at 08:00',schedule_mode:'demo',gemini:false,hunter:false},
  selected_run:1,runs:[{id:1,started:'2026-12-18T08:00:00',mode:'demo',status:'completed',trigger:'manual',warnings:[]}],
  leads:[{id:101,name:'Demo New Company',domain:'new.example',stage:'B',segment:'B2B SaaS',
    points:[20,20,10,10,5,10],score:75,status:'qualified',contact:'Alex Lee',role:'CTO',
    email:'alex@new.example',evidence:'Enterprise audit preparation.',sources:[],demo:true}]
}`);
run("go('discovery')");
assert.match(element('content').innerHTML,/Daily Lead Records/);
run("openDiscoveryLead(101)");
assert.match(element('review-dialog').innerHTML,/Import to Workspace/);
run("importLead(101)");
assert.equal(run("state.companies.at(-1).status"),'pending');
assert.equal(run("state.companies.at(-1).domain"),'new.example');
console.log('Workspace checks passed.');
