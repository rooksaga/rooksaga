// My tasks: what waits for the person who is signed in, and why it is theirs.
async function countTasks(list){
 try{
  const open=(list||(await api('/tasks')).tasks||[]).filter(t=>t.mine&&!t.later).length
  const tab=menuAreas().find(b=>b.dataset.area==='My tasks')
  if(tab){if(open)tab.dataset.count=open;else delete tab.dataset.count}
  return open
 }catch{return 0}
}
function openTask(t,boss){
 if(t.article)return show('Knowledge',{article:t.article,latest:t.kind==='approve'})
 if(boss&&t.discovery)return show('Inventory','Discovery',t.discovery)
 if(t.kind==='lesson')return show('Knowledge',{library:'rooksaga',lesson:t.lesson})
 if(t.item)return show('Inventory','Items',t.item)
 if(t.kind==='restore')return show('Inventory','Backups',t.record)
 if(t.kind==='owned'||t.kind==='lookup')return show('Inventory',t.page,t.record)
 if(t.page==='Graph')return show('Graph',{page:'Reconciliation'})
 if(t.page)return show(t.page)
}
// What a source says now and did not say before. What is new for many stands in one line, a changed value with both.
function changesOf(el,changes){
 const list=add(el,'ul','','plain'),more={},moved=[]
 for(const c of changes)for(const v of c.values){if(v.before==null)(more[v.attribute]||=[]).push([c,v]);else moved.push([c,v])}
 const say=([c,v],named)=>(named?c.name+' · ':'')+measure.label(v.attribute)+' '+(v.before==null?measure.shown(v.attribute,v.after)+' (new)':measure.shown(v.attribute,v.before)+' → '+(v.after==null?'no longer reported':measure.shown(v.attribute,v.after)))
 const lines=[...Object.entries(more).map(([k,rows])=>rows.length===1?say(rows[0],changes.length>1):measure.label(k)+' · new for '+rows.length+' CIs'),...moved.slice(0,4).map(x=>say(x,changes.length>1)),...(moved.length>4?['and '+(moved.length-4)+' more']:[])]
 for(const line of lines)add(list,'li',line)
 if(changes.length>1){const all=add(el,'details');add(all,'summary','Show all '+changes.length);const rows=add(all,'ul','','plain');for(const c of changes)add(rows,'li',c.name+' · '+c.values.map(v=>say([c,v])).join(', '))}
}
async function tasksView(root,note='',choice={}){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/tasks')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 countTasks(d.tasks)
 const again=(text,next=choice)=>{root.replaceChildren();return tasksView(root,text,next)}
 const day=t=>measure.day(t)
 const names={question:'Questions',care:'Will you look after it',lesson:'Rooksaga library',restore:'Try a copy',alerts:'Alerts that are expected',lookup:'Updates of devices',approve:'Drafts',owned:'Assets and contracts',feedback:'Feedback',proposal:'Proposals',review:'Articles to check',finding:'Discovery',connection:'Suggested relationships',missing:'No longer returned',state:'Look again',identity:'Duplicates','sign-in':'Sign-ins'}
 const own=d.tasks.filter(t=>t.mine),pool=choice.everyone?d.tasks:own
 const now=pool.filter(t=>!t.later),later=pool.filter(t=>t.later)
 const kinds=Object.keys(names).filter(k=>k!=='question'&&now.some(t=>t.kind===k))
 // Questions are answered in a form of their own on this page.
 const shown=now.filter(t=>t.kind!=='question'&&(!choice.kind||t.kind===choice.kind))
 if(!d.person)add(body,'p',d.manager?'Your sign-in is not connected to a user record yet, so you see only what administrators get.':'Your sign-in is not connected to a user record yet. An administrator does this on the People page. Until then no task can reach you.','guidance')
 const tools=add(body,'div','','tools')
 if(kinds.length>1){
  const pick=add(add(tools,'label','Show'),'select')
  add(pick,'option','Everything · '+now.length).value=''
  for(const k of kinds)add(pick,'option',names[k]+' · '+now.filter(t=>t.kind===k).length).value=k
  pick.value=choice.kind&&kinds.includes(choice.kind)?choice.kind:''
  pick.onchange=()=>again('',{...choice,kind:pick.value,all:false})
 }
 if(d.manager){
  const line=add(tools,'label','Also tasks of others '),box=add(line,'input')
  box.type='checkbox';box.checked=!!choice.everyone
  box.onchange=()=>again('',{everyone:box.checked})
 }
 questionsBox(add(body,'section'),text=>{message.textContent=text;return countTasks()})
 if(!shown.length)add(body,'p',later.length||now.some(t=>t.kind==='question')?'Nothing else waits for you right now.':'Nothing waits for you.')
 if(shown.length&&!d.can_write)add(body,'p','Your role can read. You can look at each task, but someone else has to save the decision.')

 function card(box,t){
  const el=add(box,'article')
  add(el,'small',names[t.kind]+(t.since?(t.overdue?' · due ':' · since ')+day(t.since):'')+(t.services?' · affects '+t.services+(t.services===1?' service':' services'):''),t.overdue?'bad':'')
  add(el,'h2',t.title,'small')
  add(el,'p',t.ask)
  if(t.note)add(el,'p','Note · '+t.note)
  if(t.changes?.some(c=>c.values.length))changesOf(el,t.changes)
  if(t.offer)add(el,'p',t.offer.by+' thinks that this is yours'+(t.offer.lasting?', from now on':'')+(t.offer.note?': '+t.offer.note:'.'),'tag')
  if(t.refused)add(el,'p',t.refused+'.','tag')
  if(!t.offer)add(el,'small',(t.mine?'Why you: ':'Goes to '+t.for+': ')+t.why+'.')
  if(t.taken)add(el,'p',t.you_took?'You work on this.':t.taken_name+' works on this.','good')
  const said=add(el,'p');said.setAttribute('role','alert')
  const row=add(el,'div','','tools')
  const act=(text,work)=>async()=>{
   for(const b of row.querySelectorAll('button'))b.disabled=true
   try{await work();await again(text)}
   catch(e){said.textContent=e.message;for(const b of row.querySelectorAll('button'))b.disabled=false}
  }
  if(t.kind==='care'){
   for(const i of t.items)button(row,'Look at '+i.name,()=>show('Inventory','Items',i.id))
   if(t.mine&&d.person)handoverAnswer(add(el,'div','','tools'),t.care,'Yes, I look after '+(t.items.length===1?'it':'them'),again,said)
   return
  }
  const can=!t.discovery&&!t.page&&t.kind!=='approve'||d.manager||['feedback','owned','restore'].includes(t.kind)
  if(t.details&&d.manager)button(row,t.count===1?'Accept':'Accept all '+t.count,act('Saved.',()=>api('/inventory/details',{...t.details,version:t.version})),'primary')
  if(can)button(row,t.kind==='feedback'?'Open the feedback':['owned','restore'].includes(t.kind)?'Open it':t.kind==='approve'?'Read the draft':t.kind==='review'?'Read the article':t.item&&!(d.manager&&t.discovery)?'Open the CI':t.details?'Look at each':'Decide',()=>openTask(t,d.manager),t.details?'':'primary')
  else if(t.item)button(row,'Open the CI',()=>openTask({item:t.item},d.manager))
  else add(row,'small',t.kind==='approve'?'Only administrators can open drafts for now.':'An administrator decides this.')
  if(!t.mine||!d.can_write)return
  if(t.kind==='alerts')button(row,'Leave it so',act('You are not asked about this again.',()=>api('/tasks/alerts',{key:t.key})))
  if(t.kind==='review'&&!t.expired){
   if(d.manager){
    const start=measure.dayIn(365)
    let next
    if(!t.cadence){next=add(add(row,'label','Check again on'),'input');next.type='date';next.value=start}
    button(row,'Still correct',act('“'+t.title+'” is confirmed.',()=>api('/tasks/still-correct',{article:t.article,revision:t.revision,review_on:next?.value||null})))
   }else if(d.person)button(row,'Still correct',act('Thank you. An administrator saves this.',()=>api('/tasks',{key:t.key,version:t.version,action:'agree'})))
  }
  if(!d.person)return
  if(t.offer)return handoverAnswer(add(el,'div','','tools'),t.offer.id,t.offer.lasting?'Yes, from now on':'Yes, I do this',again,said)
  const send=(action,until)=>api('/tasks',{key:t.key,version:t.version,action,...(until?{until}:{})})
  if(t.shared&&!t.taken)button(row,'I do this',act('The others see that you work on it.',()=>send('take')))
  if(t.taken)button(row,t.you_took?'Give it back':'Free it for others',act('Open for everyone again.',()=>send('release')))
  if(!['sign-in','identity','lookup'].includes(t.kind))button(row,'Not me',()=>handoverForm(el,{task:t,done:again}))
  const wait=add(row,'select');wait.setAttribute('aria-label','Later')
  for(const [text,days] of [['Later …',0],['Tomorrow',1],['In a week',7],['In a month',30]])add(wait,'option',text).value=days
  wait.onchange=()=>{if(+wait.value)act('Hidden until then. A due date does not move.',()=>send('later',measure.dayIn(+wait.value)))()}
 }
 for(const t of shown.slice(0,choice.all?undefined:10))card(body,t)
 if(shown.length>10&&!choice.all)button(body,'Show all '+shown.length,()=>again('',{...choice,all:true}))
 if(later.length){
  const box=add(body,'details','','invbox')
  add(box,'summary','For later · '+later.length)
  for(const t of later){
   if(!t.passed){button(box,t.title+' · back on '+day(t.later),()=>openTask(t,d.manager),'item');continue}
   const line=add(box,'div','','tools');add(line,'span',t.title+' · '+t.passed.to+' is asked · without an answer back on '+day(t.later))
   button(line,'Take it back',async()=>{try{await api('/handover/'+t.passed.id,{answer:'withdrawn'});await again('It is with you again.')}catch(e){message.textContent=e.message}})
  }
 }
 if(d.manager)button(body,'Who gets tasks that belong to nobody',()=>show('Tasks'),'quiet')
}
// Settings: the group that gets tasks without a responsible person.
async function fallbackView(root,note=''){
 const message=add(root,'p',note,'good')
 message.setAttribute('role','status')
 try{
  const [d,docs]=await Promise.all([api('/tasks'),api(docsURL)])
  if(!root.isConnected)return
  add(root,'h2','Who gets tasks that belong to nobody')
  add(root,'p','Choose a group. It needs at least one active person who can sign in. Without a group, administrators get these tasks.')
  const pick=add(add(root,'label','Fallback group'),'select'),said=add(root,'p')
  said.setAttribute('role','alert')
  add(pick,'option','Administrators').value=''
  for(const g of Object.values(docs.directory).filter(x=>x.kind==='group'&&x.active&&x.revision!==0&&!x.role))add(pick,'option',g.name).value=g.id
  pick.value=d.fallback||''
  button(root,'Save',async()=>{try{await api('/tasks/fallback',{group:pick.value||null});root.replaceChildren();await fallbackView(root,'Saved.')}catch(e){said.textContent=e.message}},'primary')
 }catch(e){message.textContent=e.message}
}
