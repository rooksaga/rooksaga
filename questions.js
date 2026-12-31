// One question for many services: a line for each, and one press is one answer.
taskKinds.push({id:'question',name:'Questions',apart:{title:'Some questions for you',draw:(box,tell)=>questionsBox(box,tell)}})
async function howLongList(root){
 let d;try{d=await api('/questions/soon')}catch{return}
 if(!root.isConnected||!d.services.length)return
 const box=add(root,'details','','invbox'),head=add(box,'summary'),said={},open=()=>{const n=d.services.filter(s=>!said[s.item]).length;head.textContent=n?'How long can each be missing? · '+n+' open':'How long each can be missing · all answered'}
 open();add(box,'p',d.changes);const list=add(box,'ul','','howlong')
 for(const s of d.services){
  const line=add(list,'li');add(line,'strong',s.name);const row=add(line,'div','','spans'),wrong=add(line,'small','','tag');row.setAttribute('role','group');row.setAttribute('aria-label','How long can '+s.name+' be missing?');wrong.setAttribute('role','alert');wrong.hidden=true
  for(const [value,text] of Object.entries(d.choices)){
   const b=button(row,text,async()=>{
    for(const x of row.children)x.disabled=true
    try{await api('/questions',{question:'',seen:0,item:s.item,revision:s.revision,key:d.key,said:'',facts:{[d.key]:value},action:'save'});said[s.item]=value;wrong.hidden=true;for(const x of row.children)x.setAttribute('aria-pressed',x===b);open()}
    catch(e){wrong.hidden=false;wrong.textContent=e.message}
    for(const x of row.children)x.disabled=false;b.focus()
   });b.setAttribute('aria-pressed','false')
  }
 }
}
// A few plain questions. Asked only if the answer changes something, and never twice.
async function questionsBox(root,after=()=>{}){
 let d
 try{d=await api('/questions')}catch{return}
 if(!root.isConnected)return
 root.replaceChildren()
 if(!d.asked?.length&&!d.useful?.length&&!d.talks?.length&&!d.sent?.length)return
 function card(box,q){
  const el=add(box,'article')
  add(el,'small',q.name+(q.by?' · asked by '+personName(q.by):''))
  add(el,'h3',q.text)
  if(q.before)add(el,'p','Said on '+date(q.before.at)+': '+q.before.shown+'. Is it still like this?')
  add(el,'p','Why it matters: '+q.why)
  if(q.changed)add(el,'p','The record changed after this was asked.','tag')
  if(q.state==='suggested'&&q.said)add(el,'p','You said: “'+q.said+'”')
  const said=document.createElement('p');said.setAttribute('role','alert')
  if(!d.can_write){add(el,'p','Your role can read. Someone else has to save the answer.');return}
  const picks={}
  for(const f of q.fields){
   if(f.kind==='choice'){
    const set=add(el,'fieldset');add(set,'legend',q.key?'Your answer':f.label)
    for(const [k,text] of Object.entries(f.choices)){const line=add(set,'label','','tick'),c=add(line,'input');c.type='radio';c.name=(q.question||q.item)+f.key;c.value=k;c.checked=(q.facts?.[f.key]||q.before?.value)===k;add(line,'span',text)}
    picks[f.key]=()=>set.querySelector('input:checked')?.value||''
   }else{
    const t=add(add(el,'label',q.key?'Your answer':f.label),'textarea');t.rows=2;t.maxLength=500;t.placeholder=f.example?'For example: '+f.example:'';t.value=q.facts?.[f.key]||q.before?.value||''
    picks[f.key]=()=>t.value.trim()
   }
  }
  // An agent asked in its own words, so the answer is given in own words too.
  let words
  if(q.question&&q.state==='open'){words=document.createElement('textarea');words.rows=3;words.maxLength=2000;const l=document.createElement('label');l.textContent='In your own words';l.append(words);el.insertBefore(l,el.querySelector('fieldset,label'));if(q.fields.length)l.after(Object.assign(document.createElement('small'),{textContent:'You can fill in the fields yourself, or leave them. Then the assistant suggests them and you check.'}))}
  add(el,'small','Please no passwords and no private details. Naming somebody makes nobody responsible.')
  el.append(said)
  const row=add(el,'div','','tools')
  const send=(action,text)=>async()=>{
   const facts=action==='save'?Object.fromEntries(Object.entries(picks).map(([k,f])=>[k,f()]).filter(([,v])=>v)):{}
   if(action==='save'&&!Object.keys(facts).length&&!words?.value.trim()){said.textContent='Give an answer, or choose “I don’t know”.';return}
   for(const b of row.children)b.disabled=true
   try{await api('/questions',{question:q.question||'',seen:q.seen||0,item:q.item,revision:q.revision,key:q.key||'',said:words?.value||'',facts,action});await after(text);await questionsBox(root,after)}
   catch(e){said.textContent=e.message;for(const b of row.children)b.disabled=false}
  }
  button(row,q.state==='suggested'?'This is right':'Save',send('save','Thank you. Saved.'),'primary')
  button(row,'I don’t know',send('unknown','Noted as not known. You are not asked again.'))
  button(row,'This helps nobody',send('useless','Thank you. This is not asked again.'))
  button(row,'Open the CI',()=>show('Inventory','Items',q.item))
 }
 if(d.asked.length||d.talks?.some(q=>q.you))add(root,'h2','Questions for you')
 for(const q of d.asked)card(root,q)
 talks(root,d,async text=>{await after(text);await questionsBox(root,after)})
 if(d.useful.length){
  const box=add(root,'details','','invbox')
  add(box,'summary',d.useful.length===1?'One question that helps':d.useful.length+' questions that help most')
  add(box,'p','Only a person can know this. Answer when you have time. '+(d.more?d.more+' more wait until these are done.':'There are no more after these.'))
  for(const q of d.useful)card(box,q)
 }
}
// What people said about one item, on its page.
async function toldBox(root,item,done){
 let d
 try{d=await api('/questions/item/'+encodeURIComponent(item))}catch{return}
 if(!root.isConnected||!d.known?.length&&!d.notes?.length&&!d.gaps?.length)return
 add(root,'h3','What people told us')
 for(const k of d.known){add(root,'p',k.label+' · '+k.shown);add(root,'small',(k.said&&k.said!==k.shown?'“'+k.said+'” · ':'')+personName(k.by)+' · '+date(k.at)+(k.key==='help'?' · A hint, not a responsibility':''))}
 const last={};for(const n of d.notes)if(n.question)last[n.question]=n
 for(const n of d.notes){add(root,'p',n.asked);quote(root,n.said,(n.about&&n.about!==item?n.name+' · ':'')+personName(n.by)+' · '+date(n.at)+(n.differs?' · People say different things':''));lookedUp(root,n.where)
  if(last[n.question]===n&&!n.differs&&keepsRecords()){if(!(d.ai&&drawAt('follow-up',root,n.question,done)))button(root,'Write an article about it',()=>show('Knowledge',{page:'Articles',write:n.asked}),'quiet')}}
 for(const g of d.gaps||[])add(root,'p',(g.about!==item?g.name+' · ':'')+g.asked+' · '+(g.status==='unknown'?'Nobody asked so far knows it':'Not answered yet'),'tag')
}
