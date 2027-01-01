// The map as a page: the start with everything in its layer, and one CI with its whole chain. Where there is no room for a drawing, the chain is one line.
// How everything is, asked once for all CIs and kept for half a minute.
const mapNow=(()=>{
 let at=0,last=null
 return slow=>{if(!last||slow||Date.now()-at>3e4){at=Date.now();const mine=last=api('/live/states'+(slow?'?slow=true':'')).then(d=>({...d,of:new Map(Object.entries(d.states).map(([k,x])=>[k,{...x,calm:x.state==='working'||x.rests,state:x.rests?'off':x.state,says:x.sure?x.says:x.rests?'Resting':HOW[x.state]||'Not known'}]))}));mine.catch(()=>{if(last===mine)last=null})}return last}
})()
// The marks in words. Colour says how it is, and the line how sure that is.
// drawn: a chain with lines. counted: boxes with numbers.
function signs(box,drawn,counted){
 const el=add(box,'details','','signs');add(el,'summary','What the signs mean')
 for(const [state,sure,word,text] of [['working',0,'Works','A tool looks at it and says so.'],['working',1,'Should work','No tool looks at it directly, but everything it needs works.'],['warning',0,'Needs a look','It still answers, so it runs, and a tool reports something about it.'],['warning',1,'May not work','Something it needs has a problem. It can still work, for example with a reserve.'],['problem',0,'Does not work','A tool gets no answer from it, or sees that it is offline.'],['problem',1,'Probably does not work','Something it needs does not work.'],['',0,'Not known, or off','No tool can say anything about it, it is switched off, or it rests.']]){
  const row=add(el,'p','','hop');row.dataset.state=state;row.toggleAttribute('data-sure',!!sure);add(row,'strong',word);add(row,'small',text)
 }
 if(counted)for(const c of Object.values(COUNTS)){const row=add(el,'p','','means');icon(row,'',TELLS[c.sign]);add(row,'span',c.explain)}
 add(el,'p','The signs are the same on every page. A full one was measured by a tool, a dotted one is a conclusion of Rooksaga. Outages are those of the last 90 days.','hint')
 add(el,'p','With one location chosen, a paler box with a dotted edge stands elsewhere and is needed here.','hint')
 add(el,'p','An application is a program as such, an application instance is one installation with its own version and machine. “Application instance of” names the product if the instance has another name.','hint')
 add(el,'p','CDN is a content network: servers of a provider that receive the visitors first and pass them on.','hint')
 add(el,'p',counted?'A contract has a line of its own from 30 days before somebody has to decide, and when its date has passed.':'A contract stands on the CI in the middle. On another CI it appears 30 days before somebody has to decide, or when its date has passed.','hint')
 if(drawn)add(el,'p','An arrow points to what is needed. A thin grey line, and a dashed box, mean that nobody knows yet whether a fault gets through there.','hint')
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
function mapWalk(root,g,map,parts){
 const {nodes,edges,keys,name,label}=map,box=add(root,'section','','walk')
 const search=add(box,'input'),results=add(box,'div','','panel results'),notice=add(box,'p','','tag'),trail=add(box,'div','','trail'),only=add(box,'div','','atplace'),turn=add(box,'p','Turn the tablet sideways to see the map with boxes.','hint'),body=add(box,'div'),foot=add(box,'div','','asked')
 search.type='search';search.placeholder='Find a record';search.setAttribute('aria-label','Find a record');results.hidden=true;notice.setAttribute('role','status');trail.setAttribute('role','navigation');trail.setAttribute('aria-label','The way here')
 // Boxes, lines and the details beside them need a wide window. In less room names would be cut off or too small to read.
 // A tablet has a little less. Held sideways it shows the boxes, and upright the list, which is shorter. A phone held sideways is too low for boxes.
 const wide=()=>root.clientWidth>=860||root.clientWidth>=690&&innerWidth>innerHeight&&innerHeight>=560,spare=()=>root.clientWidth>=1060
 // Where the details would take the room of the boxes, they lie over them.
 const beside=()=>'explore'+(root.clientWidth<900?' over':'')
 const turnable=()=>!wide()&&innerWidth<innerHeight&&innerWidth>=600&&innerHeight>=1000&&matchMedia('(pointer:coarse)').matches
 let s,depth=0,now=null,drawer=null,roomy=wide(),rowsOf=new Map(),keep=()=>{}
 function store(push){
  mapState=s;if(push)depth++
  // Some browsers limit how often history may be written. A missed update is harmless.
  try{history[push?'pushState':'replaceState']({map:s,n:depth},'',map.address(s))}catch{}
 }
 // A new step remembers how far down the page was, so that Back returns there.
 function visit(key,way=[...s.way,s.centre],open=true){
  if(key===s.centre&&key)return choose({type:'node',id:key})
  s={...s,top:scrollY};store(false)
  s={...freshState(key,s.at),way:way.filter((k,i,all)=>k!==key&&all.lastIndexOf(k)===i).slice(-3)};if(key&&open&&spare())s.selected={type:'node',id:key}
  store(true);scrollTo(0,0);draw();$('main>h1').focus?.({preventScroll:true})
 }
 // One location instead of all. The server says which ones there are and what belongs to each, so the list comes with the map.
 function placeChoice(d){
  const held=only.contains(document.activeElement);only.replaceChildren();s.at=d.place;if(d.places.length<2&&!d.place)return
  const pick=add(add(only,'label','Location'),'select'),said=add(only,'p');said.setAttribute('role','status');add(pick,'option','All locations').value=''
  // What is chosen stays in the list, also when nothing is there any more.
  for(const p of [...d.places,...(d.place&&!d.places.some(p=>p.id===d.place)?[{id:d.place,name:nodes['place:'+d.place]?.name||'Outside',n:0}]:[])])add(pick,'option',p.name+' · '+p.n).value=p.id
  pick.value=d.place;pick.onchange=()=>{s={...s,at:pick.value,selected:null};store(false);draw()};if(held)pick.focus({preventScroll:true})
  return said
 }
 // The details of a box or a line stand beside the drawing.
 function choose(next){s={...s,selected:next};store(false);present();mark();drawer?.focus()}
 // A list beside the map holds the CIs, assets, contracts or articles that a number counted. Where there is no room beside the map, it lies over it.
 function present(){
  const x=s.selected,r=x?.type==='list'&&rowsOf.get(x.id.slice(5)),c=r&&COUNTS[x.of]
  for(const b of body.querySelectorAll('.count[aria-expanded]'))b.setAttribute('aria-expanded',String(!!c&&b.dataset.list===x.of&&b.closest('[data-key]').dataset.key===x.id))
  dim(null);if(!c)return void drawer?.open(x?.type==='list'?null:x)
  if(!drawer){drawer=panelBeside();body.prepend(body.querySelector(':scope>.detail'))}
  drawer.other('On the map',c.title(c.of(r),name(x.id)),into=>{
   const fill=rows=>{countedRows(into,x.of,rows,{name,type:k=>nodes[k]?typeName(g,nodes[k]):'',go:walkFromList});marks()}
   if(x.of!=='impact')return fill(r[x.of==='assets'?'devices':x.of])
   const wait=add(into,'p','Loading…');wait.setAttribute('role','status')
   api('/inventory/impact/'+encodeURIComponent(x.id.slice(5))).then(d=>{if(s.selected!==x||!wait.isConnected)return;wait.remove();into.querySelector('h2').textContent=c.title(d.affected.length,name(x.id));fill(d.affected);dim(new Set([x.id,...d.affected.map(a=>'item:'+a.item)]))},e=>{if(wait.isConnected)failed(wait,e)})
  })
 }
 const panelBeside=()=>detailPanel(body,g,{close,select:x=>x.type==='node'&&nodes[x.id]&&x.id!==s.centre?visit(x.id):choose(x)})
 function dim(keys){for(const b of body.querySelectorAll('.layers .box'))b.classList.toggle('dim',!!keys&&!keys.has(b.dataset.key||b.dataset.of));keep(keys)}
 // The list stays in the history, so that Back returns to it, also from the CI that stands in the middle already.
 function walkFromList(key){
  if(key!==s.centre)return visit(key)
  s={...s,top:scrollY};store(false);s={...s,selected:{type:'node',id:key}};store(true);present();mark();drawer.focus()
 }
 // One entry needs no list: the press leads to it. The number stays where it is on the screen while the list takes its room.
 async function count(of,key){
  const x=s.selected,r=rowsOf.get(key.slice(5)),at=()=>numberOf(of,key)?.getBoundingClientRect().top||0
  if(x?.type==='list'&&x.of===of&&x.id===key)return close()
  if(COUNTS[of].of(r)>1){const before=at();choose({type:'list',of,id:key});return scrollBy(0,at()-before)}
  s={...s,top:scrollY};store(false)
  if(of==='assets')return show('Inventory','Assets',r.devices[0].record)
  if(of==='contracts')return show('Inventory','Contracts',r.contracts[0].record)
  if(of==='articles')return show('Knowledge',{article:r.articles[0].article})
  try{const d=await api('/inventory/impact/'+encodeURIComponent(key.slice(5)));if(box.isConnected&&d.affected.length)visit('item:'+d.affected[0].item)}catch(e){notice.textContent=e.message}
 }
 const numberOf=(of,key)=>body.querySelector('[data-key="'+CSS.escape(key)+'"] [data-list="'+of+'"]')
 function close(){
  const was=s.selected;s={...s,selected:null};store(false);present();mark()
  ;(was?.type==='list'?numberOf(was.of,was.id):body.querySelector(was?.type==='edge'?'[data-edge="'+CSS.escape(was.id)+'"]':'.centre .press,button.centre'))?.focus({preventScroll:true})
 }
 function mark(){for(const l of body.querySelectorAll('[data-edge]'))l.setAttribute('aria-current',String(s.selected?.type==='edge'&&l.dataset.edge===s.selected.id))}
 function heading(){
  const h=$('main>h1'),about=$('main>.about');h.tabIndex=-1
  h.textContent=s.centre?'Around '+name(s.centre):titleOf('Explore')
  about.textContent=s.centre?'':'What people use stands on top, what it stands on below. Press a name, and you see what stops with it and what it needs.'
  trail.replaceChildren();trail.hidden=!s.centre
  if(s.centre)for(const [i,k] of ['',...s.way.filter(k=>k&&nodes[k])].entries())button(trail,k?name(k):'Start',()=>visit(k,i?s.way.slice(0,s.way.indexOf(k)):[]),'quiet')
 }
 const states={now:null,draw(){}}
 let told=()=>{}
 async function ask(slow){
  try{const d=await mapNow(slow);if(!box.isConnected)return;now=d.of;states.now=now;states.draw(now);told();askedNow(foot,d,ask)}catch{/* The map stays as it is. Nothing is said about how things are. */}
 }
 // The traffic light of each box. What works is only a light, and its word is there for a screen reader.
 function marks(){
  for(const b of body.querySelectorAll('[data-key]')){
   if(!now||!b.dataset.key.startsWith('item:'))continue
   const x=now.get(b.dataset.key.slice(5))||{state:'unknown',says:'Not known',calm:true}
   b.dataset.state=x.rests?'rests':x.state;b.toggleAttribute('data-sure',!!x.sure);let is=b.querySelector('.is');is||=add(b.querySelector('small'),'span');is.className='is'+((x.calm||x.state==='unknown')&&!b.matches('.counted>*')?' unseen':'');is.textContent=measure.words(x.says)
  }
 }
 // What does not work comes first.
 const rank=b=>{const x=now?.get(b.dataset.key.slice(5));return b.matches('.away')?99:!x||x.calm||x.state==='unknown'?9:['problem','warning','off'].indexOf(x.state)}
 async function start(){
  const left=add(body,'div'),wait=add(left,'p','Loading…','wait');wait.setAttribute('role','status')
  let d;try{d=await api('/inventory/landscape'+(s.at?'?place='+encodeURIComponent(s.at):''))}catch(e){return failed(wait,e)}
  if(!wait.isConnected)return
  const said=placeChoice(d),rows_=d.layers.flatMap(l=>l.rows),far=rows_.filter(r=>r.away).length,near=rows_.length-far
  if(said&&d.place)said.textContent=near+(near===1?' CI':' CIs')+(d.place==='missing'?' without a location. Open one and set it.':' here'+(far?', and '+far+' elsewhere that '+(near===1?'it needs':'they need')+', drawn paler':'')+'.')
  wait.remove();const layers=d.layers.map(l=>({...l,rows:l.rows.filter(r=>nodes['item:'+r.item])}))
  if(!d.place&&!layers.some(l=>l.group==='use')){add(left,'p','No service is recorded yet. A service is what people use, such as mail or music.');button(add(left,'div','','tools'),'Open services',()=>show('Inventory','Services'))}
  if(wide()){body.className=beside();drawer=panelBeside()}
  signs(left,false,wide());const order=layerBoxes(add(left,'div','','layers'),layers,{g,at:!d.place,most:wide()?12:4,press:k=>visit(k),count:wide()?count:null})
  rowsOf=new Map(layers.flatMap(l=>l.rows).map(r=>[r.item,r]));told=()=>{marks();if(now)order(rank)};told();if(s.selected?.type==='list')present()
 }
 // Every other link of the CI, as a sentence.
 function others(list,key,shown){
  const own=edges.filter(e=>(e.source===key||e.target===key)&&!shown.has(e.ref||edgeID(e))),kinds=['item','article','place'],at=e=>{const n=nodes[e.source===key?e.target:e.source],i=kinds.indexOf(n.kind);return i<0?9:i}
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
  const n=nodes[key],drawn=wide()&&n.kind==='item',left=add(body,'section'),right=drawn?left:add(body,'section');body.className=drawn?beside():'answers'
  if(drawn)drawer=panelBeside()
  const open=box=>button(box,'Open',()=>openRecord(n,key),'primary').setAttribute('aria-label','Open '+n.name)
  if(n.kind!=='item'){
   const me=add(add(add(left,'div','','chain'),'div','','hang me'),'i').parentElement,card=add(me,'div');add(card,'strong',n.name);add(card,'small',typeName(g,n));open(card)
   told=()=>{};return others(right,key,new Set())
  }
  const fault=add(left,'p','','fault'),ways=document.createElement('details'),line=add(left,'div');ways.className='ways';fault.hidden=true;wide()?line.before(ways):line.after(ways)
  // A line that a tool knows and nobody confirmed is not drawn. Here it waits, so that an empty picture explains itself.
  const reports=document.createElement('div');wide()?line.before(reports):line.after(reports);reportedLinks(reports,key.slice(5),g.manager,()=>show('Map',{key}))
  namesThatLead(ways,key,n.name,()=>ways.isConnected&&s.centre===key)
  told=()=>{}
  const found=wide()?await chainInLayers(line,g,key,edges,{at:s.at,places:placeChoice,most:spare()?8:6,press:k=>visit(k),count,choose:e=>choose({type:'edge',id:edgeID(e)})}):await hangsOn(line,key.slice(5),n.name,states,{go:r=>visit('item:'+r.item),
   head(me,up){const is=add(me,'small',typeName(g,n)+ofProduct(n.name,up.product||'')+(shortStatus(n)?' · '+shortStatus(n):''));me.dataset.item=key.slice(5);return is},tail:open})
  if(!found||!line.isConnected)return
  rowsOf=found.rows;keep=found.keep||keep
  // The deepest thing below that does not work is the likely cause.
  told=()=>{
   if(wide())marks()
   const bad=found.below.filter(r=>{const x=now?.get(r.item);return x&&!x.calm&&!x.sure&&['problem','off'].includes(x.state)}).at(-1);fault.hidden=!bad;fault.replaceChildren()
   if(bad){add(fault,'strong','Look here first: ');button(fault,bad.name,()=>visit('item:'+bad.item),'quiet');add(fault,'small',now.get(bad.item).says+'. '+n.name+(bad.reserve?' has others that do the same work.':' needs it.'))}
  }
  if(drawn){for(const kind of ['confirmed','observed','reported','inferred'])sure(line.querySelector('.legend')||add(line,'div','','legend'),kind);signs(line,true,true)}
  notDrawn(line,n.name,found.left,r=>visit('item:'+r.item));takeAlong(line,g,key,edges)
  told();if(drawn||s.selected?.type==='list'){present();mark()}
  others(drawn?add(left,'section'):right,key,found.links)
 }
 function draw(){
  body.replaceChildren();if(!(wide()&&nodes[s.centre]?.kind==='item')&&s.centre)only.replaceChildren();body.className='';drawer=null;rowsOf=new Map();keep=()=>{};document.body.classList.remove('sheet-open');states.draw=()=>{};told=()=>{};roomy=wide();turn.hidden=!s.centre||nodes[s.centre]?.kind!=='item'||!turnable();heading()
  if(s.centre)centre(s.centre);else start()
 }
 function restore(saved){
  notice.textContent='';s=saved?{...freshState(''),...saved,way:saved.way||[]}:{...freshState(''),way:[]}
  if(s.centre&&!nodes[s.centre]){notice.textContent='This record is no longer available.';s.centre=''}
  if(s.lost)notice.textContent='The record in this link is not available.'
  draw();if(saved?.top)scrollTo(0,saved.top)
 }
 // An address, another name or the product leads to the application behind it. The list is read when somebody starts to search.
 let addresses=null
 const known=()=>addresses||=api('/inventory/landscape').then(d=>new Map(d.layers.flatMap(l=>l.rows).map(r=>['item:'+r.item,[...webNames(r.opens),r.called,r.product].filter(Boolean)]))).then(all=>{addresses=all;if(search.value)search.oninput()},()=>{addresses=null})
 search.onfocus=known
 search.oninput=()=>{
  const words=search.value.trim().toLowerCase();results.replaceChildren();results.hidden=!words
  if(!words)return
  const at=k=>addresses instanceof Map?(addresses.get(k)||[]).find(x=>x.toLowerCase().includes(words)):'',hits=keys.filter(k=>label(k).toLowerCase().includes(words)||at(k))
  for(const k of hits.slice(0,8))button(results,label(k)+(at(k)?' · '+at(k):''),()=>{search.value='';results.hidden=true;visit(k)},'item')
  if(hits.length!==hits.slice(0,8).length||!hits.length)add(results,'div',hits.length?(hits.length-8)+' more. Keep typing to narrow the list.':'No matching records.','item')
 }
 // Another width shows the same place in the other form.
 const turned=()=>{if(!root.isConnected)removeEventListener('resize',turned);else if(wide()!==roomy)draw();else body.classList.toggle('over',body.className!=='answers'&&roomy&&root.clientWidth<900)}
 addEventListener('resize',turned)
 openSheet={alive:()=>box.isConnected&&!!drawer&&!!s.selected,close}
 mapLive={alive:()=>box.isConnected,restore(saved,n){depth=n||0;restore(saved||map.fromAddress())}}
 map.begin((centre,saved,n,push)=>{depth=n;restore(saved||{centre});store(push)})
 ask()
}
