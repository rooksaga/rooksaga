// What connected tools see right now. Asked when somebody looks, and never stored.
const DOT={working:'●',warning:'▲',problem:'■',off:'○',noted:'≡',unknown:'?'}
function liveView(box,ref){
 const head=add(box,'div','','live')
 add(head,'h2','Right now')
 const list=add(head,'div','','livegrid'),foot=add(head,'p')
 foot.setAttribute('role','status')
 const readings=a=>Object.entries(a.readings).map(([k,v])=>measure.label(k)+' '+measure.shown(k,v))
 const line=(a,name)=>[DOT[a.state]+' '+(name?name+' · ':'')+a.says,a.since&&'since '+date(a.since)].filter(Boolean).join(' ')
 function show(part,r){
  part.replaceChildren()
  add(part,'strong',r.title)
  if(r.error){add(part,'p',r.error,'tag');return}
  const a=r.item
  if(a){
   add(part,'p',line(a),'now '+a.state)
   const more=[...readings(a),...a.notes]
   if(more.length)add(part,'p',more.join(' · '))
   for(const m of a.messages)add(part,'p','“'+m+'”')
   if(a.by)add(part,'small','Recognized by its '+(a.by==='MAC'?'MAC address':a.by==='IP address'?'IP address':'name')+', not confirmed. To confirm it, link the record in Discovery.')
  }else add(part,'p',r.around.length?'Does not know this item itself.':'Does not know this item. That does not mean that it works.')
  if(a&&r.provider==='loki'&&myRole==='administrator')button(add(part,'div','','tools'),'Read the messages',()=>{for(const old of head.querySelectorAll('.logs'))old.remove();logLines(add(head,'div','','logs'),ref)})
  if(r.hint)add(part,'p',r.hint,'tag')
  if(r.around.length){
   const bad=r.around.filter(n=>n.state!=='working'),near=add(part,'details','','invbox')
   add(near,'summary','Around it · '+(bad.length?bad.length+' of '+r.around.length+' need a look':'all '+r.around.length+' working'))
   for(const n of [...bad,...r.around.filter(n=>n.state==='working')])add(near,'p',line(n,n.name)+' · '+n.how)
  }
  add(part,'small','Seen '+date(r.at))
 }
 let parts=[],wait=30
 async function ask(p){
  if(p.busy)return
  p.busy=true
  const s=p.source,late=setTimeout(()=>{if(p.busy&&p.box.isConnected&&!p.shown)p.box.lastElementChild.textContent='Still asking. The rest of the page does not wait for it.'},3000)
  try{const r=await api('/inventory/live/'+encodeURIComponent(ref)+'/'+s.provider+(s.connection?'?connection='+encodeURIComponent(s.connection):''));if(p.box.isConnected)show(p.box,r)}
  catch(e){p.box.replaceChildren();add(p.box,'strong',s.title);add(p.box,'p',e.message,'tag')}
  clearTimeout(late);p.shown=true;p.busy=false
  // One that took long is asked again only by a person.
  if(Date.now()-p.asked>4000)p.slow=true
  if(p.slow)button(p.box,'Load again',()=>start(p))
 }
 function start(p){
  p.asked=Date.now()
  if(!p.shown){p.box.replaceChildren();add(p.box,'strong',p.source.title);add(p.box,'p','Asking…')}
  return ask(p)
 }
 ;(async()=>{
  try{
   const {sources,seconds}=await api('/inventory/live/'+encodeURIComponent(ref))
   wait=seconds
   if(!sources.length){foot.textContent='No connected tool can answer for this item.';return}
   parts=sources.map(source=>({source,box:add(list,'article'),slow:source.slow>0}))
   foot.textContent='Asked while this is open, and not stored.'
   for(const p of parts){
    if(!p.slow){start(p);continue}
    add(p.box,'strong',p.source.title);add(p.box,'p','It needed '+p.source.slow+' seconds the last time.')
    button(p.box,'Load now',()=>start(p))
   }
   // Only while somebody can see it. It ends when the page or the box is left.
   const timer=setInterval(()=>{
    if(!head.isConnected)return clearInterval(timer)
    if(!document.hidden&&head.offsetParent)for(const p of parts)if(!p.slow&&p.shown&&Date.now()-p.asked>=wait*1000)start(p)
   },5000)
  }catch(e){foot.textContent=e.message}
 })()
}
