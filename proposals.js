// What agents propose for the inventory. Nothing changes until an administrator accepts it.
// One proposal: what would be saved, who proposes it and why, and the three answers. done(text, answers) after a decision.
function proposalCard(el,p,{boss,done,titled=true}){
 const inner=add(el,'div'),values=p.card&&(p.card.values.length||p.card.lines.length)?{...p.card,by:'The proposal'}:null
 function draw(change=false,refuse=false){
  inner.replaceChildren()
  if(titled)add(inner,'h3',p.what)
  for(const [k,v,sum] of p.rows||[])add(inner,'p',k+' · '+(sum?money(sum.amount,sum.currency):v))
  const read=values?valuesTable(inner,values,change?[]:undefined):()=>({})
  if(!values)for(const [k,v] of Object.entries(p.fields||{}))add(inner,'p',measure.label(k)+' · '+measure.shown(k,v))
  if(p.article){const text=add(inner,'details','','invbox');add(text,'summary','The text of the article');markdownView(text,p.article.html)}
  if(p.rule)add(inner,'p','Because of the rule '+p.rule)
  if(p.reason)add(inner,'p','Reason · '+p.reason)
  if(p.evidence)add(inner,'p','Evidence · '+p.evidence)
  add(inner,'p','Proposed by '+personName(p.by)+', '+date(p.recorded_at)+(p.part?' · may propose for '+p.part:'')+'.','who')
  for(const w of p.warn||[])add(inner,'p',w,'tag')
  for(const s of p.similar||[])if(!p.outcome)add(inner,'p','A CI with this name exists already: '+s.name+'. Is it the same?','tag')
  if(p.left?.length){add(inner,'p','Still open. Accepting retires it anyway:','tag');for(const t of p.left)add(inner,'p',t)}
  if(p.changed)add(inner,'p','The record changed since this was proposed, so it cannot be accepted any more.','tag')
  if(p.outcome)add(inner,'p',(p.outcome==='accepted'?'Accepted':'Rejected')+' by '+personName(p.decided_by)+' · '+date(p.decided_at)+(p.answer?' · '+p.answer:''),p.outcome==='accepted'?'good':'')
  const open=[...p.items,...(p.outcome?[]:p.similar)]
  if(p.outcome||!boss){
   if(!p.outcome)add(inner,'small','Whoever looks after it, or an administrator, decides this.')
   if(open.length){const row=add(inner,'div','','tools');for(const i of open)button(row,'Open '+i.name,()=>show('Inventory','Items',i.id),'quiet')}
   return
  }
  let why;if(refuse){why=add(add(inner,'label','Why not? The agent reads it and does not propose this again.'),'input');why.maxLength=500}
  const said=add(inner,'p');said.setAttribute('role','alert')
  const act=add(inner,'div','','tools'),send=(outcome,text)=>async()=>{
   if(outcome==='rejected'&&!why.value.trim()){said.textContent='Write a few words, so the agent knows.';why.focus();return}
   for(const b of act.querySelectorAll('button'))b.disabled=true
   try{const x=await api('/proposals/'+p.id,{outcome,reason:why?.value||'',...(change?{values:read()}:{})});await done(text,x.answers||[])}
   catch(e){said.textContent=e.message;for(const b of act.querySelectorAll('button'))b.disabled=false}
  }
  if(refuse){button(act,'Send my answer',send('rejected','Rejected. The agent can read your answer.'),'primary');button(act,'Back',()=>draw());why.focus();return}
  if(!p.changed)button(act,change?'Save with my changes':'Accept',send('accepted','Accepted and saved: '+p.what),'primary')
  if(change){button(act,'Back',()=>draw());return}
  if(values?.values.length&&!p.changed)button(act,'Change',()=>draw(true))
  button(act,'No',()=>draw(false,true),'quiet')
  for(const i of open)button(act,'Open '+i.name,()=>show('Inventory','Items',i.id),'quiet')
 }
 draw()
}
async function proposalsView(root,note=''){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/proposals')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();countTasks();return proposalsView(root,text)}
 openHere(root,d.open.length)
 if(!d.open.length)add(body,'p','No proposal is waiting.')
 for(const p of d.open)proposalCard(add(body,'article'),p,{boss:p.may,done:text=>again(text)})
 if(d.done.length){
  const box=add(body,'details','','invbox')
  add(box,'summary','Decided · '+(d.done.length===50?'latest 50':d.done.length))
  for(const p of d.done)proposalCard(add(box,'article'),p,{boss:d.manager})
 }
}
// Behind the link that an assistant gave: exactly one suggestion, complete, and what the person says to it.
const OPENS='rooksaga_open'
function linkOpened(){const kept=document.cookie.split('; ').find(c=>c.startsWith(OPENS+'='));if(!kept)return '';document.cookie=OPENS+'=; Max-Age=0; Path=/; Secure; SameSite=Lax';return kept.slice(OPENS.length+1)}
async function oneDecision(root,key){
 const headline=text=>{$('main>h1').textContent=text;$('main>.about')?.remove()}
 const box=add(root,'section','','invbox'),tasks=()=>button(add(box,'div','','tools'),'Open My tasks',()=>show('My tasks'))
 let d
 try{d=await api('/waiting/'+encodeURIComponent(key))}catch(e){
  // The link of an assistant can also lead to an article.
  const known=await api(docsURL).catch(()=>null);if(!root.isConnected)return
  if(known?.published.some(a=>a.article===key)){show('Knowledge',{article:key});return}
  headline('Nothing to decide here');add(box,'p',e.message);add(box,'p','It was decided already, or it was suggested to somebody else. You are signed in as '+(profile?.name||'you')+'.','tag');tasks();return}
 if(!root.isConnected)return
 const care=d.kind==='care',article=d.kind==='article'
 add(box,'h2',care?d.what:article?d.title:d.what);add(box,'p',care?'You said it to your assistant.':'Your assistant suggests '+(article?(d.rules?(d.replaces?'a new text for these rules. Every assistant that may suggest something gets them.':'these new rules. Every assistant that may suggest something gets them.'):d.replaces?'a new text for this article.':'this new article.'):'this change.'))
 const facts=add(box,'dl','','factlist'),fact=(k,v)=>{if(v){add(facts,'dt',k);add(facts,'dd',v)}}
 if(care){fact('Your words','“'+d.said+'”');for(const i of d.items)fact(i.name,i.now?'Now: '+i.now:'Nobody yet')}
 else{
  for(const [k,v] of d.means||[])fact(k,v)
  fact('Rule',d.rule);fact('Reason',d.reason);fact('Evidence',d.evidence);fact('Purpose',d.purpose);fact('Place',d.place);for(const [k,v] of Object.entries(d.facts||{}))fact(measure.label(k),measure.shown(k,v))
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
 const elsewhere=d.note&&(article?['Choose who is responsible',()=>show('Knowledge',{article:d.id})]:['Open it in My tasks',()=>show('From automation')])
 const why=care?null:add(add(box,'label','Why not, needed for “Reject”'),'input');if(why)why.maxLength=300
 const said=add(box,'p');said.setAttribute('role','alert')
 const act=add(box,'div','','tools'),decide=outcome=>async()=>{
  if(outcome==='rejected'&&why&&!why.value.trim()){said.textContent='Say why, so your assistant does not suggest it again.';why.focus();return}
  for(const b of act.children)b.disabled=true
  try{
   const made=await api('/waiting/'+d.id,{outcome,seen:d.seen,reason:why?.value||''}),yes=outcome==='accepted',left=await countTasks()
   if(!box.isConnected)return
   // The question is answered, so the page says what is true now and where it goes on. What was decided stays in sight.
   headline(yes?'Saved':'Rejected')
   for(const e of box.querySelectorAll(':scope>p,:scope>label,:scope>.tools'))e.remove()
   for(const e of facts.querySelectorAll('dt'))if(e.textContent==='It would mean')e.textContent='It means'
   const done=add(box,'p',yes?'It counts from now on. Your assistant can see that you accepted it.':'Nothing was changed. Your assistant can read why.','good');done.setAttribute('role','status')
   const next=add(box,'div','','tools')
   for(const [n,o] of (made.opens||[]).entries())button(next,'Open '+o.name,()=>o.page==='Articles'?show('Knowledge',{article:o.id}):o.page==='Responsibilities'?show(o.page):show('Inventory',o.page,o.id||undefined),n?'':'primary')
   if(left)button(next,'Open My tasks · '+left,()=>show('My tasks'))
   box.querySelector('h2').after(done,next);scrollTo(0,0)
  }
  catch(e){said.textContent=e.message;for(const b of act.children)b.disabled=false}
 }
 if(elsewhere){add(box,'p',article?'Nobody is responsible for this article yet. Choose somebody, and publish it there.':'Retiring is decided under My tasks. There you see what else hangs on it.','tag');button(act,...elsewhere,'primary')}
 else if(!d.changed_meanwhile)button(act,'Accept',decide('accepted'),'primary')
 button(act,'Reject',decide('rejected'))
}
