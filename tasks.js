// My tasks: what waits for the person who is signed in, and why it is theirs.
async function countTasks(list){
 try{
  const open=(list||(await api('/tasks')).tasks||[]).filter(t=>t.mine&&!t.later).length
  const tab=menuAreas().find(b=>b.dataset.area==='Today')
  if(tab){if(open)tab.dataset.count=open;else delete tab.dataset.count}
  return open
 }catch{return 0}
}
// Somebody may have done the work elsewhere, such as in a talk with an assistant. Who comes back sees the list as it is now.
// What a person has begun is never redrawn. Then a line offers the new list.
// What features add, each from its own script. A kind of task: {id,name,row(row,t,act)}, its name and what stands in the row of its task.
const taskKinds=[]
// A part that could not be read is named. Without that, its tasks would look as if they were done.
function incomplete(box,names){if(names?.length)return add(box,'p','Not everything could be read just now. Missing here: '+names.join(', ')+'.','tag')}
const freshTasks={root:null,seen:'',draw:null,left:0,asking:false,answering:0}
addEventListener('input',e=>{const r=freshTasks.root;if(r?.contains(e.target))r.dataset.begun='1'},true)
async function tasksAgain(){
 const f=freshTasks
 if(document.hidden||f.asking||f.answering)return
 if(!f.root?.isConnected)return countTasks()
 f.asking=true
 try{
  const drawn=f.draw,{tasks:now,missing}=await api('/tasks'),root=f.root
  // An answer that is on its way says itself what became of it. A new list now would take that away.
  // The same for a list that was asked for before the answer and arrives after it: the page is newer than that list.
  if(!root?.isConnected||f.answering||f.draw!==drawn||JSON.stringify([now,missing])===f.seen)return
  countTasks(now)
  if(!root.dataset.begun&&!document.querySelector('dialog[open]')){const at=scrollY;await f.draw();scrollTo(0,at);return}
  if(!root.querySelector('.newer')){const line=document.createElement('p');line.className='newer tag';root.prepend(line);line.append('The list changed meanwhile. ');button(line,'Show the new list',()=>f.draw(),'quiet')}
 }catch{/* The next look comes by itself. */}finally{f.asking=false}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)freshTasks.left=Date.now();else if(Date.now()-freshTasks.left>3000)tasksAgain()})
setInterval(()=>{if(freshTasks.root?.isConnected)tasksAgain()},60000)
function openTask(t,boss){
 if(t.kind==='incident')return show('Incidents',{record:t.record})
 if(t.article)return show('Knowledge',{article:t.article,latest:t.kind==='approve'})
 if(boss&&t.discovery&&isAdmin())return show('Inventory','Discovery',t.discovery)
 if(t.kind==='lesson')return show('Knowledge',{library:'rooksaga',lesson:t.lesson})
 if(t.item)return show('Inventory','Items',t.item)
 if(t.kind==='mail')return t.record?show('Inventory','Contracts',t.record):show('App Store',t.source)
 if(t.kind==='owned'||t.kind==='lookup')return show('Inventory',t.page,t.record)
 if(t.key==='same:graph'||t.page==='Graph')return show('Duplicates')
 if(t.page)return show(t.page)
}
// Tasks whose decision has a list of its own, by the key of the task. A feature adds the list of its task here.
const taskLists={applications:box=>applicationsView(box),'same:evidence':async box=>{const pairs=await api('/identity');rows=await api('/observations');showMatches(box,rows,pairs)},'same:twice':box=>doubles(box)}
async function tasksView(root,note='',choice={}){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/tasks')}catch(e){failed(message,e);return}
 // What agents propose stands on the card too, so it is read once for all of them.
 const asked={}
 if(d.tasks.some(t=>t.kind==='proposal'))try{for(const p of (await api('/proposals')).open)asked['proposal:'+p.id]=p}catch{}
 if(!root.isConnected)return
 countTasks(d.tasks)
 const again=(text,next=choice)=>{root.replaceChildren();return tasksView(root,text,next)}
 delete root.dataset.begun;Object.assign(freshTasks,{root,seen:JSON.stringify([d.tasks,d.missing]),draw:()=>again('')})
 const day=t=>measure.day(t)
 const names={incident:'Incidents',source:'Connected tools',backup:'Backup of Rooksaga',question:'Questions',care:'Will you look after it',lesson:'Rooksaga library',copied:'Backups',...Object.fromEntries(taskKinds.map(k=>[k.id,k.name])),mail:'Mail domains',lookup:'Updates of devices',approve:'Drafts',owned:'Assets and contracts',feedback:'Feedback',proposal:'Proposals',review:'Articles to check',finding:'From your tools',connection:'Relationships',missing:'No longer returned',state:'Look again',identity:'Duplicates','sign-in':'Sign-ins'}
 const own=d.tasks.filter(t=>t.mine),pool=choice.everyone?d.tasks:own
 const now=pool.filter(t=>!t.later),later=pool.filter(t=>t.later)
 const kinds=Object.keys(names).filter(k=>k!=='question'&&now.some(t=>t.kind===k))
 // Questions are answered in a form of their own on this page.
 const shown=now.filter(t=>t.kind!=='question'&&(!choice.kind||t.kind===choice.kind))
 if(!d.person)add(body,'p',d.manager?'Your sign-in is not connected to a user record yet, so you see only what administrators get.':'Your sign-in is not connected to a user record yet. An administrator does this on the People page. Until then no task can reach you.','guidance')
 incomplete(body,d.missing)
 const tools=add(body,'div','','tools')
 if(shown.length>1)button(tools,'One after another',()=>again('',{one:true}))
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
 if(!shown.length)add(body,'p',later.length||d.missing.length||now.some(t=>t.kind==='question')?'Nothing else waits for you right now.':'Nothing waits for you.')
 if(shown.length&&!d.can_write)add(body,'p','Your role can read. You can look at each task, but someone else has to save the decision.')

 function card(box,t){
  const el=add(box,'article')
  add(el,'small',names[t.kind]+(t.since?(t.overdue?' · due ':' · since ')+day(t.since):'')+(t.services?' · affects '+t.services+(t.services===1?' service':' services'):''),t.overdue?'bad':'')
  add(el,'h2',t.title,'small')
  if(t.cards&&(t.cards.length>1||!d.manager||t.offer))add(el,'p',t.ask)
  else if(!t.cards)add(el,'p',t.ask)
  if(t.note)add(el,'p','Note · '+t.note)
  if(t.offer)add(el,'p',t.offer.by+' thinks that this is yours'+(t.offer.lasting?', from now on':'')+(t.offer.note?': '+t.offer.note:'.'),'tag')
  if(t.refused)add(el,'p',t.refused+'.','tag')
  if(!t.offer&&!t.cards&&!asked[t.key]&&!taskLists[t.key])add(el,'small',(t.mine?'Why you: ':'Goes to '+t.for+': ')+t.why+'.')
  if(t.taken)add(el,'p',t.you_took?'You work on this.':t.taken_name+' works on this.','good')
  const said=add(el,'p');said.setAttribute('role','alert')
  if(t.cards)return decide(el,t,said)
  if(t.kind==='proposal'&&asked[t.key])return proposed(el,t,said)
  if(taskLists[t.key])return inside(el,t,said)
  const row=add(el,'div','','tools')
  rest(el,t,said,row)
 }
 // Everything about who does it, and when, is one line below the answers.
 function others(t){
  const extra=document.createElement('details');extra.className='other'
  add(extra,'summary',t.mine?'Not now, or not me':'Goes to '+t.for);add(extra,'p',(t.mine?'Why you: ':'')+t.why+'.','who')
  return [extra,add(extra,'div','','tools')]
 }
 function proposed(el,t,said){
  const [extra,other]=others(t)
  proposalCard(el,asked[t.key],{boss:asked[t.key].may,titled:false,done:async(text,answers)=>{if(choice.one)return next(text,answers);savedLine(el,text,answers,again);await countTasks()}})
  el.append(extra);rest(extra,t,said,other)
 }
 // Kinds with a list of their own. It opens inside of the task, and the task goes when the list is empty.
 function inside(el,t,said){
  const [extra,other]=others(t),box=add(el,'details','','cards'),body=add(box,'div','','decide');box.prepend(add(document.createElement('div'),'summary','Decide here'))
  body.tell=n=>{if(n===0&&box.dataset.read)countTasks()}
  box.ontoggle=()=>{if(box.open&&!box.dataset.read){box.dataset.read='1';taskLists[t.key](body)}}
  if(choice.one)box.open=true
  if(!d.manager&&t.key!=='same:evidence')box.remove(),add(el,'small','An administrator decides this.')
  el.append(extra);rest(extra,t,said,other)
 }
 // The decision itself, on the card. Many of one kind stand in one list, each one opens where it is.
 function decide(el,t,said){
  const one=t.cards.length===1,[extra,other]=others(t)
  let left=t.cards.length
  // The others of this list still wait, so the task is a new version of itself.
  const saved=async(at,text,answers,made)=>{
   if(choice.one)return next(text,answers,made)
   savedLine(at,text,answers,again,made)
   if(--left<=0)extra.remove()
   try{const now=(await api('/tasks')).tasks;countTasks(now);t.version=now.find(x=>x.key===t.key)?.version||t.version}catch{}
  }
  if(one){decisionCard(el,t.cards[0],{task:t.key,boss:d.manager,done:(text,answers,made)=>saved(el,text,answers,made)});el.append(extra);return rest(extra,t,said,other)}
  const clear=t.cards.filter(c=>c.sure),top=add(el,'div','','tools')
  if(d.manager&&clear.length>1){
   const all=button(top,clear.length===t.cards.length?'Accept all '+clear.length:'Accept the '+clear.length+' clear ones',async()=>{
    all.disabled=true
    try{const x=await api('/tasks/answer',{task:t.key,replies:clear.map(c=>({card:c.id,version:c.version,answer:'accept'}))})
     if(clear.length===t.cards.length)saved(el,x.said,x.answers,x.made),left=0,extra.remove()
     else await again(x.said)
    }catch(e){await again(e.message)}
   },'primary')
  }
  if(d.manager)button(top,t.key==='connections'?'Look at them as a list':'Decide in a list',()=>t.key==='connections'?show(t.page):openTask(t,true))
  const list=add(el,'div','','cards')
  for(const c of t.cards){
   const box=add(list,'details');add(box,'summary',c.question.replace(/ Is that right\?$/,''))
   const inside=add(box,'div')
   box.ontoggle=()=>{if(box.open&&!inside.childElementCount)decisionCard(inside,c,{task:t.key,boss:d.manager,first:false,done:(text,answers,made)=>{const line=add(document.createElement('div'),'article');box.replaceWith(line);top.querySelector('.primary')?.remove();saved(line,text,answers,made)}})}
  }
  el.append(extra);rest(extra,t,said,other)
 }
 // A connected source that tells nothing yet. One press reads it, and says how it goes on.
 function readSource(row,t,said){
  const s=t.source,where='/inventory/schedule',every=s.minutes===1440?'once a day':s.minutes===60?'every hour':'every '+s.minutes/60+' hours'
  const go=(text,work,main)=>button(row,text,async()=>{
   for(const b of row.querySelectorAll('button'))b.disabled=true
   said.textContent='';const wait=add(row,'small','Reading '+s.name+' …');wait.setAttribute('role','status')
   try{await again(await work())}catch(e){said.textContent=e.message;wait.remove();for(const b of row.querySelectorAll('button'))b.disabled=false}
  },main)
  const read=async()=>{const r=await api('/inventory/discover?provider='+encodeURIComponent(s.provider)+(s.connection?'&connection='+encodeURIComponent(s.connection):''),{});if(r.outcome!=='complete')throw Error('Not everything could be read. '+r.problem);return s.name+' was read. What needs a decision stands here.'}
  const plan=async(action)=>{const now=await api(where+'?provider='+encodeURIComponent(s.provider)+(s.connection?'&connection='+encodeURIComponent(s.connection):''));await api(where,{provider:s.provider,connection:s.connection,action,minutes:s.minutes,revision:now.revision})}
  go('Read it now and '+every,async()=>{const text=await read();await plan('on');return text+' It is read '+every+' from now on.'},'primary')
  if(s.new)go('Only now',read);else go('Leave it off',async()=>{await plan('pause');return s.name+' stays off. You can turn it on again under Settings, App Store, Sources.'})
 }
 // What every task can: take it over, pass it on, put it off.
 function rest(el,t,said,row){
  const act=(text,work)=>async()=>{
   for(const b of row.querySelectorAll('button'))b.disabled=true
   try{await work();await again(text)}
   catch(e){said.textContent=e.message;for(const b of row.querySelectorAll('button'))b.disabled=false}
  }
  if(t.kind==='care'){
   const all=t.items.length>3?add(row,'details'):row;if(all!==row)add(all,'summary','All '+t.items.length+' of them')
   for(const i of t.items)button(all,'Look at '+i.name,()=>show('Inventory','Items',i.id))
   if(t.mine&&d.person)handoverAnswer(add(el,'div','','tools'),t.care,t.yes,again,said)
   return
  }
  const can=!t.discovery&&!t.page&&t.kind!=='approve'||d.manager||t.keeps||['feedback','owned','incident'].includes(t.kind)
  if(t.cards||t.kind==='proposal'&&asked[t.key]||taskLists[t.key]);
  else if(t.kind==='source')readSource(row,t,said)
  else if(t.kind==='owned'&&t.goes_on&&isAdmin()){
   button(row,t.goes_on,act('“'+t.title+'” goes on. Nothing was renewed or paid from here.',()=>api('/owned/contracts/'+t.record+'/keep',{revision:t.revision})),'primary')
   button(row,'Open it',()=>openTask(t,d.manager))
  }else if(can)button(row,t.kind==='incident'?'Open the incident':t.kind==='feedback'?'Open the feedback':t.kind==='owned'?'Open it':t.kind==='approve'?'Read the draft':t.kind==='review'?'Read the article':t.item&&!(d.manager&&t.discovery)?'Open the CI':t.kind==='mail'?t.record?'Open the contract':'Open the app':'Decide',()=>openTask(t,d.manager),'primary')
  else if(t.item)button(row,'Open the CI',()=>openTask({item:t.item},d.manager))
  else add(row,'small',t.kind==='approve'?'Only editors and administrators can open drafts.':'An administrator decides this.')
  if(!t.mine||!d.can_write)return
  for(const k of taskKinds)if(k.id===t.kind)k.row(row,t,act)
  if(t.kind==='mail')button(row,'This is intended',act('You are not asked about this again.',()=>api('/tasks/mail',{key:t.key,version:t.version})))
  if(t.kind==='review'&&!t.expired){
   if(t.keeps){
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
  if(!['sign-in','identity','lookup','source'].includes(t.kind))button(row,'Not me',()=>handoverForm(el,{task:t,done:again}))
  const wait=add(row,'select');wait.setAttribute('aria-label','Later')
  for(const [text,days] of [['Later …',0],['Tomorrow',1],['In a week',7],['In a month',30]])add(wait,'option',text).value=days
  wait.onchange=()=>{if(+wait.value)act('Hidden until then. A due date does not move.',()=>send('later',measure.dayIn(+wait.value)))()}
 }
 // One after another. Each decision leads to the next one, and the last one can be taken back.
 function next(text,answers,made){return again('',{...choice,saved:{text,answers,made}})}
 if(choice.one)return oneByOne()
 function oneByOne(){
  // Of a task with many answers each answer is a step of its own.
  const steps=now.filter(t=>t.kind!=='question').flatMap(t=>t.cards?t.cards.map(c=>[t.key+'|'+c.id,{...t,cards:[c],title:c.question.replace(/ Is that right\?$/,'')}]):[[t.key,t]])
  const past=choice.past||[],left=steps.filter(([k])=>!past.includes(k)),asked=now.some(t=>t.kind==='question'),heading=$('main>h1')
  body.replaceChildren();body.className='oneway';for(const x of document.querySelectorAll('main>.about,main>.pages,main>.sides'))x.remove()
  if(heading)heading.textContent=left.length?left.length===1?'The last one':left.length+' to go':past.length&&steps.length?'That was the last one':asked?'Some questions for you':d.missing.length?'Nothing else waits for you':'Nothing waits for you'
  incomplete(body,d.missing)
  if(choice.saved)savedLine(add(body,'article'),choice.saved.text,choice.saved.answers,text=>again(text,{...choice,saved:null}),choice.saved.made)
  if(left.length){
   const [key,t]=left[0];card(body,t)
   const row=add(body,'div','','tools');button(row,taskLists[t.key]?'Next':'Skip',()=>again('',{...choice,saved:null,past:[...past,key]}));button(row,'All as a list',()=>show('My tasks'),'quiet')
   return scrollTo(0,0)
  }
  const skipped=steps.length;if(skipped)add(body,'p',skipped===1?'You skipped one. It still waits.':'You skipped '+skipped+'. They still wait.')
  questionsBox(add(body,'section'),text=>{message.textContent=text;return countTasks()})
  const row=add(body,'div','','tools');if(skipped)button(row,'Look at '+(skipped===1?'it':'them')+' again',()=>again('',{one:true}));button(row,'Back to Today',()=>show('Today'),skipped?'':'primary')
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
 latelyList(body,d.lately,again)
 if(isAdmin())button(body,'Who gets a task when nobody was chosen',()=>show('Tasks'),'quiet')
}
