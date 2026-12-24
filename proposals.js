// What agents propose for the inventory. Nothing changes until an administrator accepts it.
async function proposalsView(root,note=''){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/proposals')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();countTasks();return proposalsView(root,text)}
 function card(box,p){
  const el=add(box,'article')
  add(el,'small',personName(p.by)+' · '+date(p.recorded_at)+(p.part?' · may propose for '+p.part:''))
  add(el,'h3',p.what)
  if(p.purpose)add(el,'p','Purpose · '+p.purpose)
  if(p.place)add(el,'p','Place · '+p.place)
  for(const [k,v] of Object.entries(p.fields||{}))add(el,'p',measure.label(k)+' · '+measure.shown(k,v))
  for(const [k,v,sum] of p.rows||[])add(el,'p',k+' · '+(sum?money(sum.amount,sum.currency):v))
  if(p.article){const text=add(el,'details','','invbox');add(text,'summary','The text of the article');markdownView(text,p.article.html)}
  if(p.reason)add(el,'p','Reason · '+p.reason)
  if(p.evidence)add(el,'p','Evidence · '+p.evidence)
  for(const w of p.warn||[])add(el,'p',w,'tag')
  if(p.outcome)add(el,'p',(p.outcome==='accepted'?'Accepted':'Rejected')+' by '+personName(p.decided_by)+' · '+date(p.decided_at)+(p.answer?' · '+p.answer:''),p.outcome==='accepted'?'good':'')
  for(const s of p.similar||[])if(!p.outcome)add(el,'p','A CI with this name exists already: '+s.name+'. Is it the same?','tag')
  if(p.left?.length){add(el,'p','Still open. Accepting retires it anyway:','tag');for(const t of p.left)add(el,'p',t)}
  if(p.changed)add(el,'p','The record changed since this was proposed, so it cannot be accepted any more.','tag')
  const row=add(el,'div','','tools')
  for(const i of [...p.items,...(p.outcome?[]:p.similar)])button(row,'Open '+i.name,()=>show('Inventory','Items',i.id))
  if(p.outcome)return
  if(!d.manager)return add(el,'small','An administrator decides this.')
  const why=add(add(el,'label','Answer to the agent, needed for “Not this”'),'input');why.maxLength=500
  const said=add(el,'p');said.setAttribute('role','alert')
  const act=add(el,'div','','tools'),decide=(outcome,text)=>async()=>{
   if(outcome==='rejected'&&!why.value.trim()){said.textContent='Say why, so the agent does not propose it again.';why.focus();return}
   for(const b of act.children)b.disabled=true
   try{await api('/proposals/'+p.id,{outcome,reason:why.value});await again(text)}
   catch(e){said.textContent=e.message;for(const b of act.children)b.disabled=false}
  }
  if(!p.changed)button(act,'Accept',decide('accepted','Accepted and saved: '+p.what),'primary')
  button(act,'Not this',decide('rejected','Rejected. The agent can read your answer.'))
 }
 openHere(root,d.open.length)
 if(!d.open.length)add(body,'p','No proposal is waiting.')
 for(const p of d.open)card(body,p)
 if(d.done.length){
  const box=add(body,'details','','invbox')
  add(box,'summary','Decided · '+(d.done.length===50?'latest 50':d.done.length))
  for(const p of d.done)card(box,p)
 }
}
// Behind the link that an assistant gave: exactly one suggestion, complete, and what the person says to it.
const OPENS='rooksaga_open'
function linkOpened(){const kept=document.cookie.split('; ').find(c=>c.startsWith(OPENS+'='));if(!kept)return '';document.cookie=OPENS+'=; Max-Age=0; Path=/; Secure; SameSite=Lax';return kept.slice(OPENS.length+1)}
async function oneDecision(root,key){
 const box=add(root,'section','','invbox'),tasks=()=>button(add(box,'div','','tools'),'Open My tasks',()=>show('My tasks'))
 let d
 try{d=await api('/waiting/'+encodeURIComponent(key))}catch(e){
  add(box,'h2','Nothing to decide here');add(box,'p',e.message);add(box,'p','It was decided already, or it was suggested to somebody else. You are signed in as '+(profile?.name||'you')+'.','tag');tasks();return}
 if(!root.isConnected)return
 const care=d.kind==='care',article=d.kind==='article'
 add(box,'h2',care?d.what:article?d.title:d.what);add(box,'p',care?'You said it to your assistant.':'Your assistant suggests '+(article?(d.replaces?'a new text for this article.':'this new article.'):'this change.'))
 const facts=add(box,'dl','','factlist'),fact=(k,v)=>{if(v){add(facts,'dt',k);add(facts,'dd',v)}}
 if(care){fact('Your words','“'+d.said+'”');for(const i of d.items)fact(i.name,i.now?'Now: '+i.now:'Nobody yet')}
 else{
  for(const [k,v] of d.means||[])fact(k,v)
  fact('Reason',d.reason);fact('Evidence',d.evidence);fact('Purpose',d.purpose);fact('Place',d.place);for(const [k,v] of Object.entries(d.facts||{}))fact(measure.label(k),measure.shown(k,v))
  for(const [k,v,sum] of d.rows||[])fact(k,sum?money(sum.amount,sum.currency):v)
  if(article){fact('About',d.linked_to.map(l=>l.name).join(', '));fact('Library',d.library);fact('Responsible',d.responsible)}
 }
 if(d.same_name?.length)add(box,'p','A CI with this name exists already. Is it the same?','tag')
 for(const w of d.warn||[])add(box,'p',w,'tag')
 if(d.article&&!article){add(box,'h3','The article');markdownView(box,d.article.html)}
 if(d.changed_meanwhile)add(box,'p','The record changed since this was suggested, so it cannot be accepted any more.','tag')
 if(article){
  add(box,'h3','The text');markdownView(box,d.html)
  if(d.replaces){const old=add(box,'details','','invbox');add(old,'summary','The text until now · '+d.replaces.title);markdownView(old,d.replaces.html)}
 }
 if(!d.may){add(box,'p','An administrator decides this.','tag');tasks();return}
 // What needs more than a yes has its own page.
 const elsewhere=d.note&&(article?['Choose who is responsible',()=>show('Knowledge',{article:d.id})]:['Open Decisions',()=>show('From automation')])
 const why=care?null:add(add(box,'label','Why not, needed for “Reject”'),'input');if(why)why.maxLength=300
 const said=add(box,'p');said.setAttribute('role','alert')
 const act=add(box,'div','','tools'),decide=(outcome,text)=>async()=>{
  if(outcome==='rejected'&&why&&!why.value.trim()){said.textContent='Say why, so your assistant does not suggest it again.';why.focus();return}
  for(const b of act.children)b.disabled=true
  try{await api('/waiting/'+d.id,{outcome,seen:d.seen,reason:why?.value||''});countTasks();box.replaceChildren();const done=add(box,'p',text,'good');done.setAttribute('role','status');add(box,'p','You can go back to your assistant.');tasks()}
  catch(e){said.textContent=e.message;for(const b of act.children)b.disabled=false}
 }
 if(elsewhere){add(box,'p',article?'Nobody is responsible for this article yet. Choose somebody, and publish it there.':'Retiring is decided under Decisions. There you see what else hangs on it.','tag');button(act,...elsewhere,'primary')}
 else if(!d.changed_meanwhile)button(act,'Accept',decide('accepted','Accepted and saved.'),'primary')
 button(act,'Reject',decide('rejected','Rejected. Your assistant can read why.'))
}
