// What connected tools see right now. Asked when somebody looks, and never stored.
// Disks are sold in steps of a thousand, and the words of the tools count like that as well.
const decimal=n=>{let i=0;while(n>=999.5&&i<4){n/=1000;i++}return new Intl.NumberFormat(undefined,{maximumFractionDigits:n<10&&i?1:0}).format(n)+' '+['B','kB','MB','GB','TB'][i]}
// Disks, storage and folders of a machine. Returns the short words for the closed card, or nothing if no tool knows them.
async function drivesOf(box,id){
 const {groups,tools}=await api('/inventory/storage/'+encodeURIComponent(id));if(!box.isConnected||!tools.length)return ''
 const line=(into,r)=>{
  const el=add(into,'li'),name=add(el,'span'),said=[r.used!=null&&r.group!=='disk'&&measure.shown('memory_percent',Math.round(r.used))+' full',r.says,r.degrees!=null&&!r.says.includes('°C')&&Math.round(r.degrees)+' °C',r.free!=null&&!r.says.includes(' free')&&decimal(r.free)+' free',r.full_in!=null&&'full in about '+r.full_in+(r.full_in===1?' day':' days')].filter(Boolean)
  if(r.state==='problem'||r.state==='warning'){el.className=r.state;sign(name,r.state)}
  add(name,'strong',r.name);add(el,'small',said.join(' · ')||'No value')
  if(r.used!=null&&r.group!=='disk'){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 100 4');svg.setAttribute('preserveAspectRatio','none');svg.setAttribute('aria-hidden','true');for(const [w,c] of [[100,'all'],[r.used,'used']]){const b=document.createElementNS('http://www.w3.org/2000/svg','rect');b.setAttribute('width',w);b.setAttribute('height',4);b.setAttribute('class',c);svg.append(b)}el.append(svg)}
 }
 for(const t of tools){
  if(t.error){add(box,'p',t.error,'tag');continue}
  if(t.old)add(box,'p','The machine does not answer now. These are the last values that '+t.title+' knows.','tag')
  for(const [g,title] of Object.entries(groups)){
   const rows=t.rows.filter(r=>r.group===g);if(!rows.length)continue
   const seen=rows.filter(r=>!r.minor),rest=rows.filter(r=>r.minor)
   add(box,'h4',title);if(seen.length){const list=add(box,'ul','','drives');for(const r of seen)line(list,r)}
   if(rest.length){const more=add(box,'details');add(more,'summary',rest.length+(rest.length===1?' folder':' folders')+' with an internal name');const list=add(more,'ul','','drives');for(const r of rest)line(list,r)}
  }
  add(box,'small',t.title+' · read '+date(t.at))
  const spaces=t.rows.filter(r=>r.group==='space');if(spaces.length&&keepsRecords())button(add(box,'div','','tools'),'Write down a pool',()=>poolOf(box,id,spaces),'quiet')
 }
 const rows=tools.flatMap(t=>t.rows),bad=rows.filter(r=>r.state==='problem'||r.state==='warning').length,disks=rows.filter(r=>r.group==='disk').length,most=Math.max(...rows.filter(r=>r.group==='space'&&r.used!=null).map(r=>r.used))
 return [bad?bad+(bad===1?' needs a look':' need a look'):'',disks?disks+(disks===1?' disk':' disks'):'',most>=0?'up to '+measure.shown('memory_percent',Math.round(most))+' full':'',tools.some(t=>t.old)?'last known':'',rows.length?'':'no answer'].filter(Boolean).join(' · ')
}
// A pool that a tool names becomes a CI, so that data can lie on it and somebody can say how many disks may fail.
function poolOf(box,id,spaces){
 const panel=sidePanel(box,'Write down a pool',el=>{
  add(el,'p','A pool is a group of disks that holds data together. It becomes a part of this device.')
  const choose=(label,options)=>{const s=add(add(el,'label',label),'select');for(const [v,t] of options)add(s,'option',t).value=v;return s}
  const which=choose('Which one is it?',spaces.map(r=>[r.name,r.name+(r.free!=null?' · '+decimal(r.free)+' free':'')])),name=add(add(el,'label','How do you call it?'),'input');name.maxLength=255;name.placeholder='Pool for the backups'
  const fail=choose('How many disks may fail before its data is lost?',[['','I do not know'],['0','None'],['1','One'],['2','Two'],['3','Three']]),said=add(el,'p','','bad');said.setAttribute('role','alert')
  button(add(el,'div','','tools'),'Save',async()=>{try{need([name]);const {item}=await api('/backups/pool',{device:id,name:name.value,monitored_as:which.value,may_fail:fail.value===''?null:+fail.value});show('Inventory','Items',item)}catch(e){said.textContent=e.message}},'primary')
 });panel.open()
}
// What tools reported and what stays the same for a while. It comes from the database, so it is there at once.
// The tools are read again in the background if that was long ago, and then it is drawn once more.
const staticFacts=(()=>{
 const asked=new Map()
 const read=(ref,draw)=>{
  let one=asked.get(ref)
  if(!one||Date.now()-one.at>4000){one={at:Date.now(),first:api('/inventory/dots/'+encodeURIComponent(ref))};one.next=one.first.then(d=>d.reading?new Promise(r=>setTimeout(r,5000)).then(()=>api('/inventory/dots/'+encodeURIComponent(ref))):null);one.next.catch(()=>{});asked.set(ref,one)}
  one.first.then(draw);one.next.then(d=>d&&draw(d),()=>{});return one.first
 }
 // After a decision the old answer must not be drawn again.
 read.forget=()=>asked.clear();return read
})()
const factValues=rows=>rows.map(f=>measure.shown(f.attribute,f.value)+(f.note?' ('+f.note+')':'')+(f.state==='unseen'?' · not seen since '+date(f.last_seen):''))
// Everything the tools reported about a CI, beside the recorded attributes. Accepting a record in Discovery makes it one.
function reportedFacts(card,ref){
 const box=add(card,'div')
 staticFacts(ref,d=>{
  if(!box.isConnected)return
  const open=box.querySelector('details')?.open,rows=d.facts.filter(f=>!f.recorded);box.replaceChildren()
  if(d.unread.length)add(box,'small','No answer at the last reading from '+d.unread.join(', ')+'. What was known stays.')
  if(!rows.length)return
  card.querySelector('[data-none]')?.remove()
  add(box,'h4','Reported by your tools');const list=add(box,'dl','','factlist')
  for(const k of new Set(rows.map(f=>f.attribute))){
   const same=rows.filter(f=>f.attribute===k),last=same.map(f=>f.last_seen).sort().at(-1)
   add(list,'dt',measure.label(k));const dd=add(list,'dd',factValues(same).join(', ')),odd=same.find(f=>f.against!=null)
   if(odd)add(dd,'span','differs from the recorded '+measure.shown(k,odd.against),'tag apart')
   sure(dd,same.some(f=>f.state==='seen')?'observed':'unknown',[...new Set(same.map(f=>f.source))].join(', ')+(same.some(f=>f.state==='seen')?' · last seen '+date(last):''))
  }
  const how=add(box,'details');how.open=!!open;add(how,'summary','How this was found')
  for(const f of rows)add(how,'p',measure.label(f.attribute)+' '+measure.shown(f.attribute,f.value)+(f.said?' (it says “'+f.said+'”)':'')+' · '+f.source+', '+f.how)
 }).catch(e=>add(box,'small',e.message))
}
// One box for all tools together: how it is, what is known about it, and who said so.
// A tool writes its moments in UTC. A person reads them in their own time zone.
const inZone=text=>text.replace(/\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?Z/g,at=>date(at))
const WORST=['problem','warning','off','noted','working','unknown']
// On the page of a CI one large word leads, the facts stand beside it, and the page hears how the neighbours are.
const HOW={working:'Works',warning:'Needs a look',problem:'Does not work',off:'Switched off'}
function liveView(box,ref,neighbours=null){
 const head=add(box,'div','','live');add(head,'h2','Right now')
 const card=add(head,'article'),state=add(card,'div'),list=add(card,'dl','','facts'),near=add(card,'div'),foot=add(card,'small');state.setAttribute('role','status')
 let probably=null,parts=[],wait=30,facts=[],meant=null,window_=null,demand=[],versions=[]
 const from=who=>[...new Set(who)].join(', ')
 const line=(a,name)=>[(name?name+' · ':'')+measure.words(a.says),a.since&&'since '+date(a.since)].filter(Boolean).join(' ')
 function fact(what,value,who,into=list){const one=add(into,'div','',String(value).length>30?'long':'');add(one,'dt',what);const dd=add(one,'dd',value);add(dd,'small',who)}
 function draw(){
  if(!card.isConnected)return
  const was=Object.fromEntries([...near.querySelectorAll('details')].map(d=>[d.dataset.box,d.open])),fold=(id,title)=>{const d=add(near,'details','','invbox');d.dataset.box=id;d.open=!!was[id];add(d,'summary',title);return d},answers=parts.filter(p=>p.answer),knows=answers.filter(p=>p.answer.item).sort((a,b)=>WORST.indexOf(a.answer.item.state)-WORST.indexOf(b.answer.item.state))
  const waiting=parts.filter(p=>!p.answer&&!p.failed&&!p.held),failed=parts.filter(p=>p.failed||p.answer?.error),held=parts.filter(p=>p.held)
  state.replaceChildren();list.replaceChildren();near.replaceChildren()
  // The worst answer leads. Words of a tool stay beside its name.
  const lead=knows[0]
  if(neighbours){
   const best=knows.find(p=>HOW[p.answer.item.state])?.answer.item,rests=best?.state==='off'&&(best.planned||window_||meant&&!meant.on)
   const big=add(state,'p',best?(rests?'Resting':HOW[best.state]):probably?probably.says:waiting.length?'Asking…':'Not known','big')
   sign(big,best?rests?'off':best.state:probably?.state||'unknown',!best&&probably&&probably.sure!=='seen')
  }
  // Nobody looked at it. What it needs says something, and that is marked as a conclusion. Or a tool looks at its containers.
  if(probably&&!lead){if(!neighbours)sign(add(state,'p',probably.says,'now '+probably.state),probably.state,probably.sure!=='seen');add(state,'p',inZone(probably.why)+(probably.since?' Since '+date(probably.since)+'.':''));for(const m of probably.messages||[]){const q=add(state,'p','“'+inZone(m)+'” ');add(q,'small',probably.tool)}if(probably.sure==='seen')sure(state,'observed',probably.tool);else sure(state,'inferred','Concluded')}
  if(lead){
   // Tools that agree share a line. The one that says how long comes first.
   const says=[];for(const p of [...knows].sort((a,b)=>!!b.answer.item.readings.uptime_seconds-!!a.answer.item.readings.uptime_seconds)){const a=p.answer.item,had=says.find(x=>x.state===a.state);if(had)had.who.push(p.source.title);else says.push({state:a.state,text:line(a),who:[p.source.title]})}
   says.sort((a,b)=>WORST.indexOf(a.state)-WORST.indexOf(b.state))
   // The large sign above says it already, unless the tools do not agree.
   const alone=neighbours&&says.length===1
   for(const x of says){const p=add(state,'p',alone&&x.text===HOW[x.state]?'':x.text+' ','now '+x.state);if(!alone)sign(p,x.state);add(p,'small',from(x.who))}
   for(const p of knows)for(const m of p.answer.item.messages){const q=add(state,'p','“'+inZone(m)+'” ');add(q,'small',p.source.title)}
   for(const p of knows)for(const m of p.answer.item.settled||[]){const q=add(state,'p','“'+inZone(m)+'” ');add(q,'small',p.source.title+' · acknowledged there')}
  }else if(!probably)add(state,'p',waiting.length?'Asking…':failed.length||held.length?'No answer yet about this CI.':parts.length?'No connected tool knows this CI. That does not mean that it works.':'No connected tool can answer for this CI.')
  if(window_)add(state,'p',(lead?.answer.item.says?.startsWith('In maintenance')?'':measure.words(window_.says)+' · ')+window_.why+(window_.of.length?' · because of '+window_.of.join(', '):''),window_.running?'':'tag')
  if(demand.length)add(state,'p','Operating times · On demand'+(demand.some(x=>x.item===ref)?'':' · because of '+demand.map(x=>x.name).join(', ')))
  // When it is meant to run, and who decides that: itself, or something that it needs.
  if(meant){
   // The first line says how it is. Here stand only the times, and whose they are.
   const own=meant.by.some(b=>b.item===ref),said=lead?.answer.item.planned
   add(state,'p','Operating times · '+meant.by.map(b=>measure.shown('operating_times',b.times)+(b.item===ref?'':' · from '+b.name)).join(' and ')+(meant.week?' · '+meant.week+' hours a week':'')+(meant.starts_in?' · usable about '+measure.shown('startup_seconds',meant.starts_in)+' after switching on':''))
   if(!said&&meant.next)add(state,'p',measure.words(meant.next)+(own||meant.on?'':', together with '+meant.by.filter(b=>meant.off.includes(b.item)).map(b=>b.name).join(', ')))
  }
  // What runs and what the automation asks for are two lines, never one.
  for(const v of versions){const p=add(state,'p',v.says+' ');add(p,'small',v.by)}
  for(const hint of new Set(answers.map(p=>p.answer.hint).filter(Boolean)))add(state,'p',hint,'tag')
  // The model says what a fact is called, how it is written and which ones come first. No tool and no fact is named here.
  const first=neighbours?[]:facts.filter(f=>f.glance),MOST=12
  for(const k of new Set(first.map(f=>f.attribute))){const same=first.filter(f=>f.attribute===k),v=factValues(same);fact(measure.label(k),v.slice(0,MOST).join(', ')+(v.length>MOST?' and '+(v.length-MOST)+' more':''),from(same.map(f=>f.source)))}
  // A reading that several tools give stands once for each different value.
  const seen=new Set()
  for(const p of knows)for(const [k,v] of Object.entries(p.answer.item.readings)){const text=measure.shown(k,v);if(!seen.has(k+text)&&!(k==='uptime_seconds'&&p.answer.item.since)){seen.add(k+text);fact(measure.label(k),text,p.source.title)}}
  const notes=knows.flatMap(p=>p.answer.item.notes);if(notes.length)add(near,'p',notes.join(' · '))
  const around=new Map()
  for(const p of answers)for(const n of p.answer.around){const had=around.get(n.item);if(!had||WORST.indexOf(n.state)<WORST.indexOf(had.state))around.set(n.item,{...n,who:p.source.title})}
  neighbours?.(around)
  if(around.size){
   const all=[...around.values()].sort((a,b)=>WORST.indexOf(a.state)-WORST.indexOf(b.state)),bad=all.filter(n=>n.state!=='working').length,more=fold('around','Around it · '+(bad?bad+' of '+all.length+' need a look':all.length===1?all[0].name+' works':'all '+all.length+' work'))
   for(const n of all)sign(add(more,'p',line(n,n.name)+' · '+n.how+' · '+n.who),n.state)
  }
  const guess=knows.filter(p=>p.answer.item.by);if(guess.length)add(near,'small',guess.map(p=>p.source.title+' recognized it by its '+({MAC:'MAC address','IP address':'IP address'}[p.answer.item.by]||'name')).join(' · ')+(guess.some(p=>p.answer.item.by==='name or hostname')?'. A name is a guess until the record is linked in Discovery.':''))
  const tools=add(near,'div','','tools')
  if(knows.some(p=>p.source.messages)&&myRole==='administrator')button(tools,'Read the messages',()=>{for(const old of head.querySelectorAll('.logs'))old.remove();logLines(add(head,'div','','logs'),ref)})
  for(const p of held)button(tools,'Ask '+p.source.title+(p.source.slow?' · took '+p.source.slow+' seconds':''),()=>start(p))
  for(const p of knows)if(p.slow)button(tools,'Ask '+p.source.title+' again',()=>start(p))
  for(const p of failed){const f=add(near,'p','','failed');add(f,'span',p.failed||p.answer.error);button(f,'Try again',()=>start(p))}
  tools.hidden=!tools.children.length
  const silent=answers.filter(p=>!p.answer.error&&!p.answer.item&&!facts.some(f=>f.source===p.source.title)).map(p=>p.source.title),times=answers.map(p=>p.answer.at).sort()
  foot.textContent=[times.length&&'State read '+date(times[0]),waiting.length&&lead&&'Still asking '+waiting.map(p=>p.source.title).join(', '),silent.length&&'Not known to '+silent.join(', ')].filter(Boolean).join(' · ')
 }
 async function ask(p){
  if(p.busy)return
  p.busy=true;p.held=false
  const s=p.source
  try{p.answer=await api('/inventory/live/'+encodeURIComponent(ref)+'/'+s.provider+(s.connection?'?connection='+encodeURIComponent(s.connection):''));p.failed=''}
  catch(e){p.answer=null;p.failed=s.title+' · '+e.message}
  // One that took long is asked again only by a person. The first time also reads the addresses, so it does not count.
  p.slow=!!p.shown&&Date.now()-p.asked>4000;p.shown=true;p.busy=false
  draw()
  if(!parts.some(x=>x.busy||x.answer?.item)&&parts.some(x=>x.answer?.around.length)){const now=await api('/inventory/concluded/'+encodeURIComponent(ref)).catch(()=>null);if(JSON.stringify(now)!==JSON.stringify(probably)){probably=now;draw()}}
 }
 function start(p){p.asked=Date.now();return ask(p)}
 ;(async()=>{
  try{
   staticFacts(ref,d=>{facts=d.facts;meant=d.meant;window_=d.window;demand=d.demand||[];versions=d.versions||[];draw()}).catch(()=>{})
   const {sources,seconds,work}=await api('/inventory/live/'+encodeURIComponent(ref))
   // A service that keeps copies knows from its last runs how it is.
   wait=seconds;probably=work||null
   parts=sources.map(source=>({source,held:source.slow>0}))
   draw()
   for(const p of parts)if(!p.held)start(p)
   // Only while somebody can see it. It ends when the page or the box is left.
   const timer=setInterval(()=>{
    if(!head.isConnected)return clearInterval(timer)
    if(!document.hidden&&head.offsetParent)for(const p of parts)if(!p.slow&&p.shown&&Date.now()-p.asked>=wait*1000)start(p)
   },5000)
  }catch(e){failed(add(state,'p'),e)}
 })()
}
