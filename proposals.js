// What agents propose for the inventory. Nothing changes until an administrator accepts it.
async function proposalsView(root,note=''){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/proposals')}catch(e){message.textContent=e.message;return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();countTasks();return proposalsView(root,text)}
 add(body,'p','Agents suggest changes to the inventory here. Nothing changes until an administrator accepts it. Suggested article texts are drafts under Knowledge.')
 function card(box,p){
  const el=add(box,'article')
  add(el,'small',personName(p.by)+' · '+date(p.recorded_at)+(p.part?' · may propose for '+p.part:''))
  add(el,'h3',p.what)
  if(p.purpose)add(el,'p','Purpose · '+p.purpose)
  if(p.place)add(el,'p','Place · '+p.place)
  for(const [k,v] of Object.entries(p.fields||{}))add(el,'p',measure.label(k)+' · '+measure.shown(k,v))
  add(el,'p','Reason · '+p.reason)
  add(el,'p','Evidence · '+p.evidence)
  if(p.outcome)add(el,'p',(p.outcome==='accepted'?'Accepted':'Rejected')+' by '+personName(p.decided_by)+' · '+date(p.decided_at)+(p.answer?' · '+p.answer:''),p.outcome==='accepted'?'good':'')
  for(const s of p.similar||[])if(!p.outcome)add(el,'p','An item with this name exists already: '+s.name+'. Is it the same?','tag')
  if(p.left?.length){add(el,'p','Still open. Accepting retires it anyway:','tag');for(const t of p.left)add(el,'p',t)}
  if(p.changed)add(el,'p','The record changed since this was proposed, so it cannot be accepted any more.','tag')
  const row=add(el,'div','','tools')
  for(const i of [...p.items,...(p.outcome?[]:p.similar)])button(row,'Open '+i.name,()=>show('Inventory','Items',i.id))
  if(p.outcome)return
  if(!d.manager)return add(el,'small','An administrator decides this.')
  const why=add(add(el,'label','Answer to the agent, needed to reject'),'input');why.maxLength=500
  const said=add(el,'p');said.setAttribute('role','alert')
  const act=add(el,'div','','tools'),decide=(outcome,text)=>async()=>{
   if(outcome==='rejected'&&!why.value.trim()){said.textContent='Say why, so the agent does not propose it again.';why.focus();return}
   for(const b of act.children)b.disabled=true
   try{await api('/proposals/'+p.id,{outcome,reason:why.value});await again(text)}
   catch(e){said.textContent=e.message;for(const b of act.children)b.disabled=false}
  }
  if(!p.changed)button(act,'Accept',decide('accepted','Accepted and saved: '+p.what),'primary')
  button(act,'Reject',decide('rejected','Rejected. The agent can read your answer.'))
 }
 if(!d.open.length)add(body,'p','No proposal is waiting.')
 for(const p of d.open)card(body,p)
 if(d.done.length){
  const box=add(body,'details','','invbox')
  add(box,'summary','Decided · '+(d.done.length===50?'latest 50':d.done.length))
  for(const p of d.done)card(box,p)
 }
}
