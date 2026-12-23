// Ideas, problems, questions and thanks about any record. Feedback changes no record.
const FEEDBACK={idea:'Idea',problem:'Problem',question:'Question',thanks:'Thanks'}
// A button on a record. It opens a small form in the same place.
function feedbackButton(parent,kind,ref,revision,{text:label='Ideas or thanks',only='',words=''}={}){
 let form
 const b=button(parent,label,()=>{
  if(form?.isConnected){form.remove();b.setAttribute('aria-expanded','false');return}
  const box=document.createElement('article');form=box;b.setAttribute('aria-expanded','true')
  const after=parent.classList.contains('tools')?parent:b;after.after(box)
  const what=add(add(box,'label','What is it'),'select')
  for(const [k,v] of Object.entries(FEEDBACK))if(!only||k===only)add(what,'option',v).value=k
  what.parentElement.hidden=!!only
  const text=add(add(box,'label','Your words'),'textarea');text.maxLength=2000;text.rows=3;text.value=typeof words==='function'?words():words
  add(box,'small','This changes nothing on the record. The team reads it, and you see the answer under Evidence, Feedback.')
  const said=add(box,'p');said.setAttribute('role','alert')
  const row=add(box,'div','','tools')
  const send=button(row,'Send',async()=>{
   if(what.value!=='thanks'&&!text.value.trim()){said.textContent='Write a sentence, so others understand it.';text.focus();return}
   send.disabled=true
   try{
    await api('/feedback',{kind:what.value,target_kind:kind,target:ref,revision,text:text.value})
    box.replaceChildren();add(box,'p',what.value==='thanks'?'Thank you! The team sees it.':'Thank you. It is received.','good').setAttribute('role','status')
    button(box,'See your feedback',()=>show('Feedback'))
   }catch(e){said.textContent=e.message;send.disabled=false}
  },'primary')
  button(row,'Cancel',()=>{box.remove();b.setAttribute('aria-expanded','false');b.focus()})
  ;(only?text:what).focus()
 })
 b.setAttribute('aria-expanded','false')
 return b
}
async function feedbackView(root,note='',choice={}){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/feedback')}catch(e){message.textContent=e.message;return}
 if(!root.isConnected)return
 const again=(text,next=choice)=>{root.replaceChildren();countTasks();return feedbackView(root,text,next)}
 const CLOSED=['applied','declined','duplicate'],closed=f=>CLOSED.includes(f.stage)||f.kind==='thanks'&&f.stage==='acknowledged'
 const word=s=>s[0].toUpperCase()+s.slice(1)
 add(body,'p',d.team?'What people say about records. It is what somebody said, not a checked fact, and it changes nothing by itself.':'What you sent, and what became of it. Use “Ideas or thanks” on any record to send more.')
 const tools=add(body,'div','','tools'),pick=add(add(tools,'label','Kind'),'select')
 for(const [k,v] of [['','All kinds'],...Object.entries(FEEDBACK)])add(pick,'option',v).value=k
 pick.value=choice.kind||'';pick.onchange=()=>again('',{...choice,kind:pick.value})
 const rows=d.feedback.filter(f=>!choice.kind||f.kind===choice.kind),open=rows.filter(f=>!closed(f)),done=rows.filter(closed)
 const at={item:'Items',article:'',relation:'',class:'Classes',place:'Locations'}
 function card(box,f){
  const el=add(box,'article'),old=!f.steps.length&&Date.now()-Date.parse(f.recorded_at)>14*864e5&&f.kind!=='thanks'
  add(el,'small',FEEDBACK[f.kind]+' · '+(f.you?'you':personName(f.by))+' · '+date(f.recorded_at)+(old&&d.team?' · waits for more than two weeks':''),old&&d.team?'bad':'')
  add(el,'h3',f.name&&f.target_kind==='library'?'Asked in “'+f.name+'”':f.name||'A record that is not there any more')
  if(f.text)add(el,'p',f.text)
  else if(f.kind!=='thanks')add(el,'p','The words of a guest are removed after 12 months.')
  if(f.earlier)add(el,'small','Said about an earlier version of the record.','tag')
  add(el,'strong',d.team&&!f.you?word(f.stage)+(f.stage==='duplicate'?' · '+f.says:''):f.says,closed(f)?'good':'')
  for(const s of f.steps)if(s.said||d.team)add(el,'p',word(s.stage)+(s.you?' · you':s.by?' · '+personName(s.by):'')+' · '+date(s.recorded_at)+(s.said?' · '+s.said:''))
  const first=d.feedback.find(x=>x.id===f.same_as)
  if(first)add(el,'p','First report · '+FEEDBACK[first.kind]+' · '+(first.text||first.name).slice(0,120))
  const row=add(el,'div','','tools')
  if(f.name&&f.target_kind==='library'&&myRole==='administrator')button(row,'Write an article about it',()=>show('Knowledge',{page:'Articles',write:f.text}))
  else if(f.name&&!['relation','library'].includes(f.target_kind))button(row,'Open the record',()=>f.target_kind==='article'?show('Knowledge',{article:f.target}):show('Inventory',at[f.target_kind],f.target))
  const said=add(el,'p');said.setAttribute('role','alert')
  const run=(work,text)=>async()=>{for(const b of el.querySelectorAll('button'))b.disabled=true
   try{await work();await again(text)}catch(e){said.textContent=e.message;for(const b of el.querySelectorAll('button'))b.disabled=false}}
  if(f.you&&['needs info','applied'].includes(f.stage)){
   const t=add(add(el,'label',f.stage==='applied'?'Does it still not work? Say what happens':'Your answer'),'input');t.maxLength=1000
   button(add(el,'div','','tools'),f.stage==='applied'?'Open it again':'Send answer',()=>{if(!t.value.trim()){said.textContent='Write a sentence.';t.focus();return}
    return run(()=>api('/feedback/'+f.id+'/answer',{seen:f.seen,said:t.value}),'Sent.')()})
  }
  const last=f.steps.at(-1)
  if(f.you&&last?.agent){
   const t=add(add(el,'label','An assistant answered. Do you want a person to look? Say why'),'input');t.maxLength=1000
   button(add(el,'div','','tools'),'Ask for a person',()=>{if(!t.value.trim()){said.textContent='Write a sentence.';t.focus();return}
    return run(()=>api('/feedback/'+f.id+'/answer',{seen:f.seen,said:t.value,person:true}),'A person will look at it.')()})
  }
  if(!d.team)return
  saidMark(row,el,f,run,said)
  const step=(stage,extra={})=>api('/feedback/'+f.id+'/stage',{seen:f.seen,stage,...extra})
  if(closed(f)&&f.kind!=='thanks')return button(row,'Open again',run(()=>step('acknowledged'),'It is open again.'))
  if(f.kind==='thanks')return f.stage==='new'?button(row,'Seen',run(()=>step('acknowledged'),'Marked as seen.')):0
  const next=add(add(el,'label','Next step'),'select')
  for(const [k,v] of [['','Choose …'],['acknowledged','Acknowledged: we have seen this'],['needs info','Needs info: ask the sender'],['planned','Planned: we will change this'],['applied','Applied: it is done'],['declined','Declined: not planned, with a reason'],['duplicate','Duplicate: already reported']])if(k!==f.stage)add(next,'option',v).value=k
  const words=add(add(el,'label','Words for the sender'),'input');words.maxLength=1000
  const others=d.feedback.filter(x=>x.id!==f.id&&x.stage!=='duplicate'&&x.kind!=='thanks'),near=[...others.filter(x=>x.target===f.target),...others.filter(x=>x.target!==f.target)]
  const label=add(el,'label','First report'),same=add(label,'select');label.hidden=true
  for(const x of near)add(same,'option',(x.name||'')+' · '+x.text.slice(0,80)).value=x.id
  const wait=add(el,'label','Done by itself when this proposal is accepted'),by=add(wait,'select');wait.hidden=true;add(by,'option','No proposal').value=''
  for(const x of d.proposals||[])add(by,'option',x.title).value=x.id
  next.onchange=()=>{label.hidden=next.value!=='duplicate';wait.hidden=next.value!=='planned'||!d.proposals?.length}
  button(add(el,'div','','tools'),'Save',()=>{
   if(!next.value){said.textContent='Choose the next step.';next.focus();return}
   if(['declined','needs info'].includes(next.value)&&!words.value.trim()){said.textContent=next.value==='declined'?'Give the reason in friendly, plain words.':'Write the question for the sender.';words.focus();return}
   if(next.value==='duplicate'&&!same.value){said.textContent='There is no other report to choose.';return}
   return run(()=>step(next.value,{said:words.value,...(next.value==='duplicate'?{same_as:same.value}:{}),...(next.value==='planned'&&by.value?{proposal:by.value}:{})}),'Saved. The sender sees it.')()
  },'primary')
 }
 if(d.agents?.closed)add(body,'p','Closed by agents · '+d.agents.closed+' · opened again · '+d.agents.again)
 if(!open.length)add(body,'p','Nothing is open.')
 for(const f of open)card(body,f)
 if(done.length){const box=add(body,'details','','invbox');add(box,'summary','Closed · '+done.length);for(const f of done)card(box,f)}
}
