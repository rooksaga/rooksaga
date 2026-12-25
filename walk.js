// The start of the map, and the map where there is no room for a drawing: one line that scrolls like any page, and each name leads on.
// It never works out impact itself.
// How everything is, asked once for all CIs and kept for half a minute, for the line and for the drawing.
const mapNow=(()=>{
 let at=0,last=null
 return slow=>{if(!last||slow||Date.now()-at>3e4){at=Date.now();const mine=last=api('/live/states'+(slow?'?slow=true':'')).then(d=>({...d,of:new Map(Object.entries(d.states).map(([k,x])=>[k,{...x,calm:x.state==='working'||x.rests,state:x.rests?'off':x.state,says:x.sure?x.says:x.rests?'Resting':HOW[x.state]||'Not known'}]))}));mine.catch(()=>{if(last===mine)last=null})}return last}
})()
// The marks in words. Colour says how it is, and the line how sure that is.
function signs(box){
 const el=add(box,'details','','signs');add(el,'summary','What the signs mean')
 for(const [state,sure,word,text] of [['working',0,'Works','A tool looks at it and says so.'],['working',1,'Should work','No tool looks at it directly, but everything it needs works.'],['warning',0,'Needs a look','It runs, and a tool reports something about it.'],['problem',0,'Does not work','A tool says so.'],['problem',1,'Probably does not work','Something it needs does not work.'],['',0,'Not known, or off','No tool can say anything about it, it is switched off, or it rests.']]){
  const row=add(el,'p','','hop');row.dataset.state=state;row.toggleAttribute('data-sure',!!sure);add(row,'strong',word);add(row,'small',text)
 }
 add(el,'p','A full sign was measured by a tool. A dotted one is a conclusion of Rooksaga.','hint')
 return el
}
// What was asked, when, and which tool waits for a press.
function askedNow(box,d,again){
 box.replaceChildren()
 if(!d.tools)return
 add(box,'small','How things are, read '+date(d.at)+(d.failed.length?' · No answer from '+d.failed.join(', '):''))
 if(d.held.length)button(box,'Ask '+d.held.join(', ')+' too',()=>again(true),'quiet').title='It took long the last time.'
}
// A name is no CI, so it is no box. But who looks at a machine wants to know which names lead to it.
function namesThatLead(box,key,name,alive){
 box.hidden=true;box.open=false;box.replaceChildren()
 if(!key.startsWith('item:'))return
 staticFacts(key.slice(5),d=>{
  if(!alive())return
  const rows=d.facts.filter(f=>f.state==='seen'&&measure.leadsHere(f.attribute)),n=new Set(rows.map(f=>f.value)).size
  box.replaceChildren();box.hidden=!n;add(box,'summary',(n===1?'1 name leads':n+' names lead')+' to '+name);const list=add(box,'dl','','factlist')
  for(const k of new Set(rows.map(f=>f.attribute))){
   const same=rows.filter(f=>f.attribute===k);add(list,'dt',measure.label(k));const dd=add(list,'dd'),names=add(dd,'ul','','plain')
   for(const f of same)add(names,'li',measure.shown(k,f.value))
   add(dd,'small',[...new Set(same.map(f=>f.source))].join(', '))
  }
 }).catch(()=>{})
}
// The page of a record that stands in the middle.
function openRecord(n,key){
 if(n.kind==='item')show('Inventory',n.service?'Services':'Items',key.slice(5))
 else if(n.kind==='article')show('Knowledge',{article:key.slice(8)})
 else if(n.kind==='place')show('Inventory','Locations')
 else if(key.startsWith('directory:'))show('People')
 else show('Graph',{page:n.kind==='Agent'?'Agents':'Organization'})
}
// map: what the drawing knows, too, so that a link and the way back work the same in both.
function mapWalk(root,g,map,parts){
 const {nodes,edges,keys,name,label,tokens}=map,box=add(root,'section','','walk')
 const search=add(box,'input'),results=add(box,'div','','panel results'),notice=add(box,'p','','tag'),trail=add(box,'div','','trail'),body=add(box,'div'),foot=add(box,'div','','asked')
 search.type='search';search.placeholder='Find a record';search.setAttribute('aria-label','Find a record');results.hidden=true;notice.setAttribute('role','status');trail.setAttribute('role','navigation');trail.setAttribute('aria-label','The way here')
 let s,depth=0,now=null
 const address=()=>'#map='+(s.centre?tokens.node(s.centre):'start')
 function store(push){
  mapState=s;if(push)depth++
  try{history[push?'pushState':'replaceState']({map:s,n:depth},'',address())}catch{}
 }
 // A new step remembers how far down the page was, so that Back returns there.
 function visit(key,way=[...s.way,s.centre]){
  s={...s,top:scrollY};store(false)
  s={...tokens.fresh(key),way:way.filter((k,i,all)=>k!==key&&all.lastIndexOf(k)===i).slice(-3)};store(true);scrollTo(0,0);if(key&&!map.line)return map.again();draw();$('main>h1').focus?.({preventScroll:true})
 }
 function heading(){
  const h=$('main>h1'),about=$('main>.about');h.tabIndex=-1
  h.textContent=s.centre?'Around '+name(s.centre):titleOf('Explore')
  about.textContent=s.centre?'':'Press a name. You see what stops with it, and what it needs.'
  trail.replaceChildren();trail.hidden=!s.centre
  if(s.centre)for(const [i,k] of ['',...s.way.filter(k=>k&&nodes[k])].entries())button(trail,k?name(k):'Start',()=>visit(k,i?s.way.slice(0,s.way.indexOf(k)):[]),'quiet')
 }
 const states={now:null,draw(){}}
 let told=()=>{}
 async function ask(slow){
  try{const d=await mapNow(slow);if(!box.isConnected)return;now=d.of;states.now=now;states.draw(now);told();askedNow(foot,d,ask)}catch{/* The line stays as it is. Nothing is said about how things are. */}
 }
 // One row that leads on, with its mark.
 function lead(list,key,small){
  const b=button(list,'',()=>visit(key),'item hop');b.dataset.key=key;add(b,'strong',name(key));add(b,'small',small);return b
 }
 function marks(){
  for(const b of body.querySelectorAll('[data-key]')){
   if(!now||!b.dataset.key.startsWith('item:'))continue
   const x=now.get(b.dataset.key.slice(5))||{state:'unknown',says:'Not known'}
   b.dataset.state=x.rests?'rests':x.state;b.toggleAttribute('data-sure',!!x.sure);let is=b.querySelector('.is');is||=add(b.querySelector('small'),'span','','is');is.textContent=' · '+x.says
  }
 }
 function start(){
  const services=keys.filter(k=>nodes[k].service&&!nodes[k].parent_service&&nodes[k].active!==false).sort((a,b)=>name(a).localeCompare(name(b)))
  const left=add(body,'section'),right=add(body,'section');body.className='answers'
  if(services.length){add(left,'h2','Services');signs(left);const list=add(left,'div','','leads');for(const k of services)lead(list,k,typeName(g,nodes[k]))
   // What does not work comes first.
   told=()=>{marks();const rank=b=>{const x=now?.get(b.dataset.key.slice(5));return !x||x.calm||x.state==='unknown'?9:['problem','warning','off'].indexOf(x.state)};list.append(...[...list.children].sort((a,b)=>rank(a)-rank(b)))}}
  else{told=marks;add(left,'p','No service is recorded yet. A service is what people use, such as mail or music.');button(left,'Open services',()=>show('Inventory','Services'))}
  api('/inventory/pillars').then(rows=>{
   if(!right.isConnected||!rows.length)return
   add(right,'h2','Most hangs on these');const list=add(right,'div','','leads')
   for(const r of rows)if(nodes['item:'+r.item])lead(list,'item:'+r.item,r.count+' CIs stop with it')
   told()
  }).catch(()=>{})
  told()
 }
 // Every other link of the CI, as a sentence.
 function others(list,key,shown){
  const own=edges.filter(e=>(e.source===key||e.target===key)&&!shown.has(e.ref)),kinds=['item','article','place'],at=e=>{const n=nodes[e.source===key?e.target:e.source],i=kinds.indexOf(n.kind);return i<0?9:i}
  own.sort((a,b)=>at(a)-at(b)||a.relation.localeCompare(b.relation));list.replaceChildren();if(!own.length)return
  add(list,'h2','Other links · '+own.length)
  let count=0;const rows=add(list,'div'),more=button(list,'',()=>page())
  function page(){
   for(const e of own.slice(count,count+=8)){
    const other=e.source===key?e.target:e.source,row=add(rows,'div','','otherlink'),how=edgeSure(e)
    button(row,name(other),()=>visit(other),'quiet');add(row,'small',sentence(g,e))
    if(how&&how!=='confirmed')sure(row,how)
    parts.review(row,e)
   }
   more.hidden=count>=own.length;more.textContent='Show '+(own.length-count)+' more'
  }
  page()
 }
 async function centre(key){
  const n=nodes[key],left=add(body,'section'),right=add(body,'section');body.className='answers'
  const open=box=>button(box,'Open',()=>openRecord(n,key),'primary').setAttribute('aria-label','Open '+n.name)
  if(n.kind!=='item'){
   const me=add(add(add(left,'div','','chain'),'div','','hang me'),'i').parentElement,card=add(me,'div');add(card,'strong',n.name);add(card,'small',typeName(g,n));open(card)
   told=()=>{};return others(right,key,new Set())
  }
  const fault=add(left,'p','','fault'),line=add(left,'div'),ways=add(left,'details','','ways');fault.hidden=true
  namesThatLead(ways,key,n.name,()=>ways.isConnected&&s.centre===key)
  told=()=>{}
  const found=await hangsOn(line,key.slice(5),n.name,states,{go:r=>visit('item:'+r.item),
   head(me){const is=add(me,'small',typeName(g,n)+(shortStatus(n)?' · '+shortStatus(n):''));me.dataset.item=key.slice(5);return is},tail:open})
  if(!found||!line.isConnected)return
  // The deepest thing below that does not work is the likely cause.
  told=()=>{
   const bad=found.below.filter(r=>{const x=now?.get(r.item);return x&&!x.calm&&!x.sure&&['problem','off'].includes(x.state)}).at(-1);fault.hidden=!bad;fault.replaceChildren()
   if(bad){add(fault,'strong','Look here first: ');button(fault,bad.name,()=>visit('item:'+bad.item),'quiet');add(fault,'small',now.get(bad.item).says+'. '+n.name+' needs it.')}
  }
  told();others(right,key,found.links)
 }
 function draw(){
  body.replaceChildren();states.draw=()=>{};heading()
  if(s.centre)centre(s.centre);else start()
 }
 function restore(saved){
  notice.textContent='';s=saved?{...saved,way:saved.way||[]}:null
  if(s?.centre&&!nodes[s.centre]){notice.textContent='This record is no longer available.';s.centre=''}
  if(s?.lost)notice.textContent='The record in this link is not available.'
  if(s?.centre&&!map.line)return map.again()
  draw();if(saved?.top)scrollTo(0,saved.top)
 }
 search.oninput=()=>{
  const words=search.value.trim().toLowerCase();results.replaceChildren();results.hidden=!words
  if(!words)return
  const hits=keys.filter(k=>label(k).toLowerCase().includes(words))
  for(const k of hits.slice(0,8))button(results,label(k),()=>{search.value='';results.hidden=true;visit(k)},'item')
  if(hits.length!==hits.slice(0,8).length||!hits.length)add(results,'div',hits.length?(hits.length-8)+' more. Keep typing to narrow the list.':'No matching records.','item')
 }
 mapLive={alive:()=>box.isConnected,restore(saved,n){depth=n||0;restore(saved||map.fromAddress()||{...tokens.fresh('')})}}
 map.begin((centre,saved,n,push)=>{depth=n;s={...(saved||tokens.fresh(centre)),way:saved?.way||[]};if(s.centre&&!nodes[s.centre])s.centre='';store(push);restore(s)},'')
 ask()
}
