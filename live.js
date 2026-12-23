// What connected tools see right now. Asked when somebody looks, and never stored.
const DOT={working:'●',warning:'▲',problem:'■',off:'○',noted:'≡',unknown:'?'}
// One box for all tools together: how it is, what is known about it, and who said so.
const WORST=['problem','warning','off','noted','working','unknown']
function liveView(box,ref){
 const head=add(box,'div','','live');add(head,'h2','Right now')
 const card=add(head,'article'),state=add(card,'div'),list=add(card,'dl','','facts'),near=add(card,'div'),foot=add(card,'small');state.setAttribute('role','status')
 let parts=[],wait=30,facts=[],unread=[]
 const from=who=>[...new Set(who)].join(', ')
 const line=(a,name)=>[DOT[a.state]+' '+(name?name+' · ':'')+a.says,a.since&&'since '+date(a.since)].filter(Boolean).join(' ')
 function fact(what,value,who,into=list){const one=add(into,'div','',String(value).length>30?'long':'');add(one,'dt',what);const dd=add(one,'dd',value);add(dd,'small',who)}
 function draw(){
  if(!card.isConnected)return
  const was=Object.fromEntries([...near.querySelectorAll('details')].map(d=>[d.dataset.box,d.open])),fold=(id,title)=>{const d=add(near,'details','','invbox');d.dataset.box=id;d.open=!!was[id];add(d,'summary',title);return d},answers=parts.filter(p=>p.answer),knows=answers.filter(p=>p.answer.item).sort((a,b)=>WORST.indexOf(a.answer.item.state)-WORST.indexOf(b.answer.item.state))
  const waiting=parts.filter(p=>!p.answer&&!p.failed&&!p.held),failed=parts.filter(p=>p.failed||p.answer?.error),held=parts.filter(p=>p.held)
  state.replaceChildren();list.replaceChildren();near.replaceChildren()
  // The worst answer leads. Words of a tool stay beside its name.
  const lead=knows[0]
  if(lead){
   // Tools that agree share a line. The one that says how long comes first.
   const says=[];for(const p of [...knows].sort((a,b)=>!!b.answer.item.readings.uptime_seconds-!!a.answer.item.readings.uptime_seconds)){const a=p.answer.item,had=says.find(x=>x.state===a.state);if(had)had.who.push(p.source.title);else says.push({state:a.state,text:line(a),who:[p.source.title]})}
   says.sort((a,b)=>WORST.indexOf(a.state)-WORST.indexOf(b.state))
   for(const x of says){const p=add(state,'p',x.text+' ','now '+x.state);add(p,'small',from(x.who))}
   for(const p of knows)for(const m of p.answer.item.messages){const q=add(state,'p','“'+m+'” ');add(q,'small',p.source.title)}
  }else add(state,'p',waiting.length?'Asking…':failed.length||held.length?'No answer yet about this CI.':'No connected tool knows this CI. That does not mean that it works.')
  for(const hint of new Set(answers.map(p=>p.answer.hint).filter(Boolean)))add(state,'p',hint,'tag')
  // The model says what a fact is called, how it is written and which ones come first. No tool and no fact is named here.
  const values=rows=>rows.map(f=>measure.shown(f.attribute,f.value)+(f.note?' ('+f.note+')':'')),MOST=12
  const together=(rows,put)=>{for(const k of new Set(rows.map(f=>f.attribute))){const same=rows.filter(f=>f.attribute===k),v=values(same);put(measure.label(k),v.slice(0,MOST).join(', ')+(v.length>MOST?' and '+(v.length-MOST)+' more':''),from(same.map(f=>f.source)))}}
  const first=facts.filter(f=>f.glance),rest=facts.filter(f=>!f.glance);together(first,fact)
  // A reading that several tools give stands once for each different value.
  const seen=new Set()
  for(const p of knows)for(const [k,v] of Object.entries(p.answer.item.readings)){const text=measure.shown(k,v);if(!seen.has(k+text)&&!(k==='uptime_seconds'&&p.answer.item.since)){seen.add(k+text);fact(measure.label(k),text,p.source.title)}}
  const notes=knows.flatMap(p=>p.answer.item.notes);if(notes.length)add(near,'p',notes.join(' · '))
  const around=new Map()
  for(const p of answers)for(const n of p.answer.around){const had=around.get(n.item);if(!had||WORST.indexOf(n.state)<WORST.indexOf(had.state))around.set(n.item,{...n,who:p.source.title})}
  if(around.size){
   const all=[...around.values()].sort((a,b)=>WORST.indexOf(a.state)-WORST.indexOf(b.state)),bad=all.filter(n=>n.state!=='working').length,more=fold('around','Around it · '+(bad?bad+' of '+all.length+' need a look':all.length===1?all[0].name+' works':'all '+all.length+' work'))
   for(const n of all)add(more,'p',line(n,n.name)+' · '+n.how+' · '+n.who)
  }
  const by=knows.filter(p=>p.answer.item.by)
  if(rest.length){const n=new Set(rest.map(f=>f.attribute)).size,box=add(fold('more','More from the tools · '+n),'dl','','facts');together(rest,(what,value,who)=>fact(what,value,who,box))}
  if(facts.length||by.length){
   const how=fold('how','How this was found')
   for(const f of facts)add(how,'p',measure.label(f.attribute)+' '+measure.shown(f.attribute,f.value)+' · '+f.source+', '+f.how)
   for(const p of by)add(how,'p',p.source.title+' recognized it by its '+({MAC:'MAC address','IP address':'IP address'}[p.answer.item.by]||'name')+(p.answer.item.by==='name or hostname'?'. That is a guess until the record is linked in Discovery':''))
   if(myRole==='administrator')add(how,'p','Read just now and not stored. What should stay with the CI is accepted in Discovery.')
  }
  const tools=add(near,'div','','tools')
  if(knows.some(p=>p.source.provider==='loki')&&myRole==='administrator')button(tools,'Read the messages',()=>{for(const old of head.querySelectorAll('.logs'))old.remove();logLines(add(head,'div','','logs'),ref)})
  for(const p of held)button(tools,'Ask '+p.source.title+(p.source.slow?' · took '+p.source.slow+' seconds':''),()=>start(p))
  for(const p of knows)if(p.slow)button(tools,'Ask '+p.source.title+' again',()=>start(p))
  for(const p of failed){const f=add(near,'p',p.failed||p.answer.error,'tag');button(f,'Try again',()=>start(p))}
  tools.hidden=!tools.children.length
  const silent=answers.filter(p=>!p.answer.error&&!p.answer.item&&!facts.some(f=>f.source===p.source.title)).map(p=>p.source.title),times=answers.map(p=>p.answer.at).sort()
  foot.textContent=[times.length&&'Seen '+date(times[0])+', not stored',waiting.length&&lead&&'Still asking '+waiting.map(p=>p.source.title).join(', '),silent.length&&'Not known to '+silent.join(', '),unread.length&&'Addresses could not be read from '+unread.join(', ')].filter(Boolean).join(' · ')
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
 }
 function start(p){p.asked=Date.now();return ask(p)}
 ;(async()=>{
  try{
   const {sources,seconds}=await api('/inventory/live/'+encodeURIComponent(ref))
   wait=seconds
   if(!sources.length){state.textContent='No connected tool can answer for this CI.';return}
   parts=sources.map(source=>({source,held:source.slow>0}))
   draw()
   for(const p of parts)if(!p.held)start(p)
   api('/inventory/dots/'+encodeURIComponent(ref)).then(d=>{facts=d.facts;unread=d.unread;draw()}).catch(()=>{unread=['the tools'];draw()})
   // Only while somebody can see it. It ends when the page or the box is left.
   const timer=setInterval(()=>{
    if(!head.isConnected)return clearInterval(timer)
    if(!document.hidden&&head.offsetParent)for(const p of parts)if(!p.slow&&p.shown&&Date.now()-p.asked>=wait*1000)start(p)
   },5000)
  }catch(e){failed(add(state,'p'),e)}
 })()
}
