// The first page. What matters to the person comes first, how the application works comes last.
const VIEWS={mine:'Mine',everything:'Everything',services:'Services'}
async function overviewView(root,chosen){
 const kept='overview:'+(profile?.subject||'')
 let view=chosen||localStorage.getItem(kept)
 if(!VIEWS[view])view='mine'
 if(chosen){localStorage.setItem(kept,view);if(profile?.person?.state==='linked')api('/me/preferences',{overview:view}).catch(()=>{})}
 const status=add(root,'p','Loading…','wait');status.setAttribute('role','status')
 let d
 try{d=await api('/overview?view='+view)}catch(e){status.textContent=e.message;return}
 if(!root.isConnected)return
 status.remove()
 document.body.classList.add('wide')
 // How much waits stands in the menu and in the part below.
 const admin=isAdmin(),title=$('main>h1')
 if(title&&!d.empty)drawAt('first-question',root,title)
 const day=t=>(t.length===10?measure.day(t):measure.date(t).split(',')[0])
 // Whose things the list shows. It is chosen where the list stands, and the page stays where it is.
 function whose(box){
  const bar=add(box,'div','','views');bar.setAttribute('role','group');bar.setAttribute('aria-label','What the list shows')
  for(const [key,name] of Object.entries(VIEWS)){const b=button(bar,name,async()=>{const at=scrollY;root.replaceChildren();await overviewView(root,key);scrollTo(0,at)});b.setAttribute('aria-pressed',key===view)}
 }
 const more=(box,b,text,go)=>{if(b.total>b.rows.length)button(box,text+' · '+b.total,go)}
 function block(title,b,draw,parent=root){
  const box=add(parent,'section');add(box,'h2',title)
  if(b.failed)add(box,'p','This part could not be loaded. The others are complete.','tag')
  else draw(box,b)
  return box
 }
 function row(box,name,detail,go,flag=''){
  const b=button(box,'',go,'item');add(b,'strong',name)
  if(flag)add(b,'span',flag,'tag')
  add(b,'small',detail)
 }
 if(d.empty){
  const box=add(root,'section');add(box,'h2','Start here')
  if(!d.manager)return add(box,'p','Nothing is recorded yet. An administrator adds the first records.')
  const steps=add(box,'div','','panel')
  row(steps,'1. Add what you want to know about','A service people use, such as photos or email. One is enough to begin.',()=>show('Inventory','Services'))
  if(!isAdmin())return
  row(steps,'2. Say who looks after it','Then questions and reviews go to the right person.',()=>show('Responsibilities'))
  row(steps,'3. Connect a source','Machines and their details can come from an app instead of typing them.',()=>show('App Store'))
  return
 }

 // One column on a phone, up to four on a large screen. The order of importance stays.
 const n=innerWidth>=2100?4:innerWidth>=1500?3:innerWidth>750?2:1,grid=add(root,'div','','board n'+n),stack=Array.from({length:n},()=>add(grid,'div'))
 const at=(...places)=>stack[places[n-1]]
 // Who only uses things sees whether they work. A part without content is left out for them.
 if(!admin){const box=add(at(0,0,0,0),'section');if(!drawAt('what-you-use',box))box.remove()}
 // First what does not work. An administrator who looks after nothing yet sees all of it.
 if(admin||d.look_after.total)rightNow(add(at(0,1,0,0),'section'),view==='mine'&&!d.look_after.total?'everything':view)
 if(d.repairs)whoRepairs(add(at(0,0,0,0),'section'))
 if(!visiting()&&(d.for_you.failed||d.for_you.total||!d.for_you.person||d.for_you.others||d.manager&&d.for_you.missing?.length||view!=='mine'&&admin))block('Waits for you',d.for_you,(box,b)=>{
  incomplete(box,b.missing)
  if(!b.total)add(box,'p',b.person?b.missing.length?'Nothing else needs you right now.':'Nothing needs you right now.':d.manager?'Nothing waits for administrators. Your sign-in is not connected to a user record yet, so your own tasks are missing.':'Your sign-in is not connected to a user record yet. An administrator does that on the People page.')
  else{
   const list=add(box,'div','','panel')
   for(const t of b.rows.slice(0,3))row(list,t.title,t.ask,()=>openTask(t,d.manager),t.overdue?'due '+day(t.since):'')
   const row_=add(box,'div','','tools');button(row_,'One after another',()=>show('My tasks',{one:true}),'primary');button(row_,b.total>3?'All my tasks · '+b.total:'Open My tasks',()=>show('My tasks'))
  }
  if(b.others)add(box,'small',b.others+(b.others===1?' task is':' tasks are')+' with other people.')
 },admin?at(0,0,0,0):at(0,1,1,1))
 if(d.manager)newestWords(add(at(0,1,1,1),'section'))
 const idle=b=>!admin&&view==='mine'&&!b.failed&&!b.total
 if(!idle(d.look_after))block({mine:'What you look after',everything:'Everything in use',services:'Services'}[view],d.look_after,(box,b)=>{
  whose(box)
  if(!b.total){
   add(box,'p',view!=='mine'?'Nothing yet.':d.for_you.person===false?'This fills when your sign-in is connected to a user record.':'Nothing is assigned to you yet.')
   if(view==='mine'&&isAdmin())button(box,'Say who looks after what',()=>show('Responsibilities'))
   return
  }
  const list=add(box,'div','','panel')
  for(const x of b.rows){
   const parts=[x.kind,x.type==='article'||x.resting?x.state:'',x.now?measure.words(x.now):'',x.through?'through '+x.through:'',view==='mine'?'':x.who.length?x.who.join(', '):x.service?'nobody responsible':'',view==='services'&&!x.article?'no article':'']
   row(list,x.name,parts.filter(Boolean).join(' · '),()=>x.type==='article'?show('Knowledge',{article:x.id,latest:x.state==='Draft'}):show('Inventory',x.service?'Services':'Items',x.id),x.tasks?x.tasks+(x.tasks===1?' task':' tasks'):'')
  }
  if(view==='mine'){if(b.total>b.rows.length)button(box,'All I look after · '+b.total,()=>show('People'))}
  else more(box,b,view==='services'?'All services':'All CIs',()=>show('Inventory',view==='services'?'Services':'Items'))
 },at(0,0,1,1))
 if(!idle(d.attention)||d.soon)block('Needs attention',d.attention,(box,b)=>{
  const list=add(box,'div','','panel')
  if(d.soon)row(list,d.soon+(d.soon===1?' service':' services'),'Nobody said how long '+(d.soon===1?'it':'they')+' can be missing',()=>show('Services'))
  if(!b.total)return d.soon||add(box,'p','No gaps found.')
  const text=x=>x.what==='care'?x.text:x.what==='conflict'?'Sources disagree about '+x.fields.map(measure.label).join(', '):x.what==='nobody'?'Nobody is responsible':'No published article explains it'
  for(const x of b.rows)row(list,x.name,text(x),()=>x.article?show('Knowledge',{article:x.article}):x.what==='article'?show('Inventory','Items',x.item):x.what==='nobody'&&isAdmin()?show('Responsibilities'):show('Inventory','Items',x.item))
  if(b.total>b.rows.length)add(box,'small',(b.total-b.rows.length)+' more. They appear when these are done.')
 },at(0,1,2,2))
 if(d.sources)block('Sources',d.sources,(box,b)=>{
  if(!b.total){add(box,'p','Nothing is connected or imported yet.');return button(box,'Open App Store',()=>show('App Store'))}
  const list=add(box,'div','','panel')
  for(const s of b.rows){
   if(s.type==='app'){
    const open=s.waiting+s.missing
    row(list,sourceName(s),s.at?'Last read '+date(s.at)+' · '+s.outcome+(s.problem?' · '+s.problem:'')+(s.added?' · added '+s.added+' by itself this week':''):'Not read yet',()=>show('Sources'),open?open+' to decide':'')
   }else if(s.type==='import')row(list,s.name,'Imported '+date(s.at)+' · '+s.records+(s.records===1?' record':' records'),()=>show('Observations'))
   else row(list,'Entered by hand',s.records+(s.records===1?' CI':' CIs')+' without a source · latest '+date(s.at),()=>show('Inventory','Items'))
  }
 },at(0,0,2,3))
 if(!idle(d.changes))block('Recent changes',d.changes,(box,b)=>{
  if(!b.total)return add(box,'p','No changes yet.')
  const list=add(box,'div','','panel'),many={item:'items',relation:'connections',article:'articles'}
  for(const c of b.rows){
   const what=c.count>1?c.count+' '+many[c.kind]+' '+c.verb:c.kind==='relation'?c.name+' · connection '+c.verb:c.name+' · '+c.verb
   row(list,what,(c.you?'You':c.by||'An account without a user record')+' · '+date(c.at)+(c.count===1&&c.reason?' · '+c.reason:''),()=>c.kind==='article'?show('Knowledge',{article:c.id,latest:c.verb==='drafted'}):c.count>1?show('Inventory','Items'):show('Inventory','Items',c.id))
  }
 },at(0,1,1,3))
 if(matchMedia(ROOMY).matches)button(add(root,'div','','tools'),'Show on the wall',()=>show('Wall'))
}
// Asked once, until the rules were saved for the first time. It can be changed under Assignment rules.
async function whoRepairs(box){
 let d;try{d=await api('/assign')}catch{return}
 if(!box.isConnected||d.revision||d.rest.party)return
 add(box,'h2','Who repairs when nobody was chosen?')
 add(box,'p','An incident goes there. Somebody who was chosen for a service always comes first.')
 const pick=add(add(box,'label','Who repairs'),'select'),wrong=add(box,'p','','tag');wrong.setAttribute('role','alert');wrong.hidden=true
 for(const [v,t] of [['','Choose …'],...d.parties.map(p=>[p.id,p.name+(p.me?' · you':p.kind==='group'?' · group':'')]),['nobody','The administrators, as now']])add(pick,'option',t).value=v
 const save=button(add(box,'div','','tools'),'Save',async()=>{
  save.disabled=true
  try{await api('/assign',{revision:d.revision,first:d.first,lines:d.lines,rest:{...d.rest,party:pick.value==='nobody'?null:pick.value}});box.replaceChildren();add(box,'p','Saved. You find it under Settings, Rules.','good').setAttribute('role','status')}
  catch(e){wrong.hidden=false;wrong.textContent=e.message;save.disabled=false}
 });save.disabled=true;pick.onchange=()=>save.disabled=!pick.value
}
// The latest thing a person said, in their words.
async function newestWords(box){
 let said;try{({said}=await api('/evidence/people'))}catch{return}
 if(!box.isConnected||!said?.length)return
 const s=said.reduce((a,b)=>b.said_at>a.said_at?b:a)
 add(box,'h2','What people said');quote(box,s.words,s.name+' · '+date(s.said_at).split(',')[0]+' · '+s.who)
 button(box,'All statements',()=>show('From people'),'quiet')
}
// How everything is right now. Asked while the page is open, never stored. A slow tool waits for a click.
async function rightNow(box,view){
 let d;try{d=await api('/live/now')}catch{return}
 if(!box.isConnected||!d.sources?.length)return
 add(box,'h2','Right now')
 const services=r=>r.services.length?'affects '+r.services.join(', ')+(r.more?' and '+r.more+' more':''):''
 const parts=d.sources.map(source=>({source,box:add(box,'div','','now-part'),slow:source.slow>0}))
 function draw(p,r){
  const open=!!p.box.querySelector('details[data-calm]')?.open
  p.box.replaceChildren()
  if(r.error)return add(p.box,'p',r.title+' · '+r.error,'tag')
  const bad=r.rows.filter(x=>x.state!=='off'),off=r.rows.filter(x=>x.state==='off')
  if(!r.known)return add(p.box,'p',r.title+' knows none of these machines.')
  add(p.box,'p',r.title+' · '+(bad.length?bad.length+(bad.length===1?' needs a look · ':' need a look · '):'')+r.working+' working',bad.length?'':'good')
  if(bad.length){const list=add(p.box,'div','','panel')
   for(const x of bad){const b=button(list,'',()=>show('Inventory','Items',x.item),'item now '+x.state);add(b,'strong',DOT[x.state]+' '+x.name);add(b,'small',[measure.words(x.says),x.since&&!/ since \S+$/.test(x.says)&&'since '+date(x.since),x.work&&'somebody works on it: '+x.work,services(x),x.along?.length&&'takes along '+x.along.join(', '),...x.messages.map(m=>'“'+m+'”')].filter(Boolean).join(' · '))}}
  if(r.left)add(p.box,'small','And '+r.left+' more.')
  if(r.planned?.length){const calm=add(p.box,'details');calm.open=open;calm.dataset.calm='1';add(calm,'summary',r.expected+' expected, nothing to do');for(const x of r.planned){const b=button(calm,'',()=>show('Inventory','Items',x.item),'item');add(b,'strong',x.name);add(b,'small',measure.words(x.says))}}
  if(off.length){const more=add(p.box,'details');add(more,'summary',off.length+' switched off, although in use here');for(const x of off)button(more,x.name+(services(x)?' · '+services(x):''),()=>show('Inventory','Items',x.item),'item')}
 }
 async function ask(p){
  if(p.busy)return;p.busy=true;p.asked=Date.now()
  if(!p.shown)add(p.box,'p',p.source.title+' · asking…')
  try{const r=await api('/live/now/'+p.source.provider+'?view='+view+(p.source.connection?'&connection='+encodeURIComponent(p.source.connection):''));if(p.box.isConnected)draw(p,r)}
  catch(e){p.box.replaceChildren();add(p.box,'p',p.source.title+' · '+e.message,'tag')}
  p.shown=true;p.busy=false
  if(Date.now()-p.asked>4000)p.slow=true
  if(p.slow)button(p.box,'Load again',()=>ask(p))
 }
 for(const p of parts)if(p.slow){add(p.box,'p',p.source.title+' needed '+p.source.slow+' seconds the last time.');button(p.box,'Load now',()=>{p.box.replaceChildren();return ask(p)})}else ask(p)
 const timer=setInterval(()=>{if(!box.isConnected)return clearInterval(timer);if(!document.hidden&&box.offsetParent)for(const p of parts)if(!p.slow&&p.shown&&Date.now()-p.asked>=d.seconds*1000)ask(p)},5000)
}
