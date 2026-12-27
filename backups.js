// Which copies exist, where they end up and whether anybody tried to bring one back.
const COPIED={machine:'Whole machine',export:'Its own export',database:'Database',files:'Files'},OFTEN=[[24,'Every day'],[168,'Every week'],[12,'Twice a day'],[1,'Every hour'],[720,'Every 30 days']]
const COPYSAYS={proven:['Has a tested copy','good'],planned:['Has a copy, never tried','tag'],found:['Is copied, but no plan says how often','tag'],weak:['Has a copy with a weakness','bad'],gap:['No copy known','bad'],'on purpose':['No copy, on purpose',''],'not needed':['Needs none','']}
async function backupsView(root,inventory,opened='',note=''){
 const message=add(root,'p',note,'good'),body=add(root,'section');message.setAttribute('role','status')
 let d;try{d=await api('/backups')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();return backupsView(root,inventory,'',text)}
 const items=Object.entries(inventory.item).filter(([,o])=>o.life?.state!=='retired').map(([id,o])=>[id,o.name+' · '+inventory.class[o.category].name]).sort((a,b)=>a[1].localeCompare(b[1]))
 const alertIn=box=>{const p=add(box,'p');p.setAttribute('role','alert');return p}
 const choose=(box,label,options,value='')=>{const el=add(add(box,'label',label),'select');for(const [v,t] of options)add(el,'option',t).value=v;el.value=value;return el}
 const type=(box,label,kind,value='')=>{const el=add(add(box,'label',label),'input');el.type=kind;el.value=value??'';return el}
 const run=(box,said,work)=>async()=>{const all=[...box.querySelectorAll('button')];for(const b of all)b.disabled=true;said.textContent='';try{await work()}catch(e){said.textContent=e.message;for(const b of all)b.disabled=false}}
 const ruleSays=r=>['every '+r.every.replace(/^1 /,''),r.keep_days?'kept '+r.keep_days+' days':'',r.test_months?'tried again every '+r.test_months+' months':''].filter(Boolean).join(' · ')
 // One rule for many plans. Who follows it is shown before anything changes.
 function ruleForm(box,r){
  const name=type(box,'Name','text',r.name);name.maxLength=80;name.placeholder='Every night, 30 days'
  const often=OFTEN.some(([h])=>h===r.hours)||!r.hours?OFTEN:[...OFTEN,[r.hours,'Every '+r.every.replace(/^1 /,'')]],hours=choose(box,'How often',often,r.hours||24)
  const keep=type(box,'Kept for how many days','number',r.keep_days);keep.min=1
  const test=choose(box,'Try to bring it back',[[0,'No reminder'],[6,'Every 6 months'],[12,'Once a year'],[24,'Every 2 years']],r.test_months||0)
  const plans=r.plans||[]
  if(r.record){add(box,'p',plans.length?'This also changes '+plans.length+(plans.length===1?' plan:':' plans:'):'No plan follows it.',plans.length?'tag':'');for(const p of plans)add(box,'p',p.title)}
  const reason=type(box,'Why?','text',r.record?'':'We agreed on it');reason.maxLength=1000
  const said=alertIn(box),row=add(box,'div','','tools')
  const send=active=>run(box,said,async()=>{
   need([name,reason])
   await api('/backups/rules',{record:r.record||null,revision:r.revision||0,name:name.value,hours:+hours.value,keep_days:keep.value?+keep.value:null,test_months:+test.value,reason:reason.value,active,seen:plans.map(p=>p.record)})
   await again(active?'Saved.':'The rule has ended.')
  })
  button(row,r.record?'Save changes':'Save rule',send(true),'primary')
  if(r.record&&!plans.length)button(row,'End this rule',send(false))
 }
 // `p` is a saved plan, or what is known already about a new one.
 function form(box,p){
  if(p.job)add(box,'p',p.title+' · '+p.job.when+'. When it runs, where to and which machines it takes is changed in the job itself.')
  if(!p.record)add(box,'p','A plan makes no copy. It says what your backup tool should do, so that Rooksaga can tell you when a copy is missing.')
  const kind=choose(box,'What is copied',[['one','One CI'],['all','Everything that runs on a host']],p.group?'all':'one')
  const target=choose(box,'Which one',[['','Choose …'],...items],p.target||''),what=choose(box,'Kind of copy',Object.entries(COPIED),p.what||'machine')
  const help=add(box,'small')
  const store=choose(box,'Where the copy goes',[['','Choose …'],...items],p.store||'')
  add(box,'small','The place is a CI too. If it is missing here, add it to the inventory first. If that place is copied again, make a plan for it as well, then the way is followed.')
  const often=OFTEN.some(([h])=>h===p.hours)||!p.hours?OFTEN:[...OFTEN,[p.hours,'Every '+p.every.replace(/^1 /,'')]],hours=choose(box,'How often',often,p.hours||24)
  const rules=d.rules||[],rule=choose(box,'Rule',[['','Only for this plan'],...rules.map(r=>[r.record,r.name])],p.rule||'')
  rule.parentElement.hidden=!rules.length
  const more=add(box,'details','','invbox');add(more,'summary','More · all of it is optional')
  const keep=type(more,'Kept for how many days','number',p.keep_days);keep.min=1
  const test=choose(more,'Try to bring it back',[[0,'No reminder'],[6,'Every 6 months'],[12,'Once a year'],[24,'Every 2 years']],p.test_months||0)
  const byRule=add(box,'small');rule.parentElement.after(byRule)
  const follow=()=>{const r=rules.find(x=>x.record===rule.value);for(const el of [hours,keep,test])el.parentElement.hidden=!!r;byRule.textContent=r?ruleSays(r)+'. Change the rule to change this.':''}
  rule.onchange=follow;follow()
  const key=choose(more,'Key or password of the copy',[['','Not known'],['none','It has none'],['elsewhere','Kept somewhere else too'],['only here','Only on the CI itself']],p.key||'')
  add(more,'small','Never enter the key here, only where it is kept.')
  const docs=choose(more,'Article that explains the way back',[['','None chosen'],...(d.articles||[])],p.article||'')
  // What the job says itself is not asked again.
  if(p.job)for(const el of [kind,target,what,store,hours,rule])el.parentElement.hidden=true
  if(p.job)for(const el of box.querySelectorAll(':scope>small'))el.hidden=true
  if(p.job)more.open=true
  const left=add(box,'div'),exceptions=new Map((p.exceptions||[]).map(x=>[x.item,x.reason]))
  function group(){
   if(p.job)return
   left.replaceChildren();help.textContent=({machine:'Brings everything back as it was, on a similar host.',export:'Brings data and settings back into a fresh installation.',database:'Brings the data back. The software has to be there first.',files:'Brings single files back.'})[what.value]
   if(kind.value!=='all'||!target.value)return
   const on=Object.values(inventory.relation).filter(r=>r.active&&r.name==='runs-on'&&r.target===target.value&&inventory.item[r.subject]?.life?.state!=='retired').map(r=>r.subject)
   add(left,'p',on.length?on.length+(on.length===1?' machine runs':' machines run')+' on it. New ones are covered too.':'Nothing runs on it yet.')
   if(!on.length)return
   const box=add(left,'details','','invbox');add(box,'summary','Leave some out');box.open=exceptions.size>0
   for(const id of on){const line=add(box,'label','','tick'),tick=add(line,'input'),why=document.createElement('input');tick.type='checkbox';tick.checked=exceptions.has(id);add(line,'span',inventory.item[id].name)
    why.placeholder='Why is it not copied?';why.setAttribute('aria-label','Why '+inventory.item[id].name+' is not copied');why.value=exceptions.get(id)||'';why.hidden=!tick.checked;why.maxLength=300;box.append(why)
    tick.onchange=()=>{why.hidden=!tick.checked;if(tick.checked)exceptions.set(id,why.value);else exceptions.delete(id)};why.oninput=()=>exceptions.set(id,why.value)}
  }
  kind.onchange=target.onchange=()=>{exceptions.clear();group()};what.onchange=group;group()
  const reason=type(box,'How do you know?','text',p.record?p.job?'We agreed on it':'':'I set it up');reason.maxLength=1000
  const said=alertIn(box),row=add(box,'div','','tools')
  const send=active=>run(box,said,async()=>{
   need(active?[target,store,reason]:[reason])
   if([...exceptions.values()].some(x=>!x.trim()))throw Error('Say why each one is left out.')
   await api('/backups',{record:p.record||null,revision:p.revision||0,reason:reason.value,target:target.value,group:kind.value==='all',what:what.value,store:store.value,hours:+hours.value,keep_days:keep.value?+keep.value:null,test_months:+test.value,key:key.value,article:docs.value,rule:rule.value,exceptions:[...exceptions].map(([item,reason])=>({item,reason})),active})
   await again(active?'Saved.':'The plan has ended.')
  })
  button(row,p.record?'Save changes':'Save plan',send(true),'primary')
  if(p.record)button(row,p.job?'Do not follow this job any more':'This copy is not made any more',send(false))
  return box
 }
 // Somebody decides that a CI needs no copy. The reason stays on its page, under Use and care.
 function spare(box,g){
  const pick=choose(box,'Which one?',g.items.length>1?[['','Choose …'],...g.items.map(i=>[i,inventory.item[i]?.name])]:[[g.items[0],inventory.item[g.items[0]]?.name]],g.items.length>1?'':g.items[0])
  const why=type(box,'Why does it need none?','text');why.maxLength=300;why.placeholder='It can be set up again in ten minutes'
  const said=alertIn(box),row=add(box,'div','','tools')
  button(row,'Save',run(box,said,async()=>{
   need([pick,why]);const now=await api('/inventory'),care=now.item[pick.value]?.care||{}
   await api('/inventory',{revision:now.revision,kind:'item',action:'care',ref:pick.value,name:'',reason:why.value,care:{use:care.use||'',unique:!!care.unique,exceptions:{...care.exceptions,backup:{value:'no',reason:why.value}}}})
   await again((inventory.item[pick.value]?.name||'It')+' needs no copy.')
  }),'primary')
 }
 const count=(...s)=>d.items.filter(i=>s.includes(i.status)).length,known=count('proven','planned','weak','gap','found')
 add(body,'p',known?count('proven')+' tried and fine · '+count('planned')+' with a copy, never tried · '+(count('found')?count('found')+' copied without a plan · ':'')+''+count('weak')+' with a weakness · '+count('gap')+(d.servers.length?' without a copy':' where nothing is known'):'Nothing here needs a copy yet.',count('gap','weak')?'tag':'good')
 let open
 function start(p,make=form,title=p.record?'Change a plan':'New plan'){sidePanel(body,title,box=>make(box,p)).open()}
 // Nobody should type in what a server can tell.
 for(const o of d.offers||[]){
  const el=add(body,'article');add(el,'strong','Do you use '+o.name+'?')
  add(el,'p','Connect it once. Then Rooksaga asks it every hour which machine was copied and when, fills in the plans for you to confirm, and gives you a task when a copy is missing.')
  button(add(el,'div','','tools'),'Connect it',()=>show('App Store',o.id),'primary')
 }
 if(d.manager)button(add(body,'div','','tools'),d.servers.length?'Add a plan':'Write a plan by hand',()=>start({}),d.without.length||d.suggested.length||d.jobs?.length||d.closed?.length||d.offers?.length?'':'primary')
 // What the backup servers say. The plans below say what should be.
 const belongs=(row,said,send,text)=>run(row,said,async()=>{await api('/backups/belongs',send());await again(text)})
 if(d.servers.length)add(body,'h2','What really happened')
 for(const s of d.servers){
  const el=add(body,'article');add(el,'strong',s.title)
  add(el,'p',s.read_at?s.count+(s.count===1?' machine has':' machines have')+' a copy there · asked '+date(s.read_at):'It was not asked yet.',s.problem?'':'good')
  if(s.paused)add(el,'p','Paused. Nobody asks it at the moment.','tag');else if(s.problem)add(el,'p',s.problem+(s.read_at?' What you see here is its last answer.':''),'bad')
  if(!d.manager)continue
  const at={source:s.source,connection:s.connection},form=box=>{const pick=choose(box,'Which CI is this server?',[['','Choose …'],...items],s.item||''),said=alertIn(box),row=add(box,'div','','tools');button(row,'Save',belongs(row,said,()=>{need([pick]);return {...at,copy:'',item:pick.value}},'Saved.'))}
  if(s.item)add(el,'small','Its CI is '+(inventory.item[s.item]?.name||'')+'.');else{add(el,'p','Rooksaga does not know which CI this server is, so it cannot compare anything with your plans.','tag');form(add(el,'div'))}
 }
 // Jobs that a tool has already. A person says that they are right, and nothing is typed twice.
 const jobs=d.jobs||[],closed=d.closed||[],locked=closed.some(c=>c.commands),first=[]
 if(jobs.length||closed.length){
  add(body,'h2','Backup jobs');if(jobs.length)add(body,'p','These jobs exist already. Say once that they are right. Then Rooksaga tells you when a copy is missing, and when somebody changes a job.')
  for(const c of closed){
   const el=add(body,'article')
   if(!c.commands){add(el,'strong',c.title);add(el,'p','It did not show its backup jobs just now.'+(c.read_at?' What you see here is its answer from '+date(c.read_at)+'.':''),'tag');continue}
   add(el,'strong',c.title+' has more to tell');add(el,'p','Rooksaga may not read its backup jobs yet. If it may, you confirm them here with one press and write no plan.')
   add(el,'p','Run these two commands once in the shell of that server. They only allow reading, and no job is changed.')
   const pre=add(el,'pre',c.commands.trim(),'way'),said=alertIn(el),row=add(el,'div','','tools')
   const copy=button(row,'Copy the commands',async()=>{try{await navigator.clipboard.writeText(c.commands);copy.textContent='Copied'}catch{getSelection().selectAllChildren(pre);copy.textContent='Select the text and copy it'}},first.length?'':'primary');first.push('copy')
   button(row,'I did it, ask again',run(el,said,async()=>{await api('/backups/ask',{});await again('Asked again.')}))
  }
  for(const j of jobs){
   const el=add(body,'article'),ends=!j.on;add(el,'strong',j.title)
   if(j.changed.length){for(const c of j.changed)add(el,'p',c,'bad')}
   if(!j.gone){
    add(el,'p',[j.when,j.count+(j.count===1?' machine':' machines')+(j.everything?', new ones too':''),'to '+(j.store_name||j.place)].join(' · '))
    if(j.without.length)add(el,'p','Left out: '+j.without.join(', ')+(j.on&&!j.changed.length?'. With “This is right” you say that '+(j.without.length===1?'it needs':'they need')+' no copy.':''),'tag')
    if(j.unknown.length)add(el,'small','Not in the inventory yet, so nobody watches '+(j.unknown.length===1?'it':'them')+': '+j.unknown.join(', '))
    if(j.note)add(el,'p',j.note,'tag')
   }
   if(ends&&!j.record){add(el,'p','It is switched off, so it makes no copies.');continue}
   if(j.note)continue
   const pick=!ends&&!j.store?choose(el,'Which CI is “'+j.place+'”, where the copies go?',[['','Choose …'],...items]):null,rate=!ends&&!j.hours?choose(el,'How often does it run?',[['','Choose …'],...OFTEN]):null
   const said=alertIn(el),row=add(el,'div','','tools')
   button(row,ends?'That is right, end the plan':'This is right',run(el,said,async()=>{need([pick,rate].filter(Boolean));await api('/backups/job',{source:j.source,connection:j.connection,id:j.id,seen:j.seen,store:pick?.value||'',hours:rate?+rate.value:null});await again(ends?'The plan has ended.':'Saved. Rooksaga compares the copies with this job from now on.')}),first.length?'':'primary');first.push('job')
   if(j.record)add(el,'small','If it is not right, change the job where it was made. Rooksaga notices it within an hour.')
  }
 }
 if(d.suggested.length){
  // While the jobs can still be read instead, a plan by hand is the longer way.
  const box=locked?add(body,'details','','invbox'):body;add(box,locked?'summary':'h2',locked?'Or write it down without the jobs · '+d.suggested.length:'Suggested plans');add(box,'p','These copies are made already. With a plan Rooksaga tells you when one is missing.')
  for(const p of d.suggested){
   const el=add(box,'article');add(el,'strong',p.title);add(el,'p',[p.group?p.count+' machines are copied':'','about every '+p.every.replace(/^1 /,''),'seen on '+p.server].filter(Boolean).join(' · '))
   if(p.exceptions.length)add(el,'p','Without a copy, and left out: '+p.exceptions.map(x=>inventory.item[x.item]?.name).join(', '),'tag')
   const said=alertIn(el),row=add(el,'div','','tools')
   button(row,'This is right',run(el,said,async()=>{await api('/backups',{target:p.target,group:p.group,what:p.what,store:p.store,hours:p.hours,exceptions:p.exceptions,reason:'Confirmed from the copies that are made'});await again('Saved.')}),first.length||locked?'':'primary');first.push('plan')
   button(row,'Change it first',()=>start(p,form,'New plan'))
  }
 }
 if(d.unknown.length){
  const box=add(body,'details','','invbox');add(box,'summary','Copies of machines that are not known here · '+d.unknown.length)
  add(box,'p','Number and name of these copies fit no CI, or more than one.')
  for(const c of d.unknown){
   const el=add(box,'article');add(el,'strong',[c.name,c.number].filter(Boolean).join(' · ')||c.copy);add(el,'p','Last copy '+date(c.last)+' · '+c.server+', '+c.store)
   const pick=choose(el,'Which CI is this?',[['','Choose …'],...items],c.maybe||''),said=alertIn(el),row=add(el,'div','','tools'),at={source:c.source,connection:c.connection,copy:c.copy}
   if(c.maybe)add(el,'small','It has the same number, but another name. Is it this one?')
   button(row,'Save',belongs(row,said,()=>{need([pick]);return {...at,item:pick.value}},'Saved.'));button(row,'None of ours',belongs(row,said,()=>({...at,item:''}),'It is not shown here any more.'))
  }
 }
 const weak=d.items.filter(i=>i.status==='weak')
 if(weak.length){add(body,'h2','With a weakness');for(const i of weak){const b=button(body,'',()=>show('Inventory','Items',i.item),'item');add(b,'strong',i.name);add(b,'small',i.said[0])}}
 if(d.without.length){
  add(body,'h2',d.servers.length?'Without a copy':'Nothing known yet')
  add(body,'p',d.servers.length?'No connected server has a copy of these, and no plan names them. Programs are saved together with their machine, so they are not listed.':'Maybe these are copied already. Rooksaga only does not know it, because no backup server is connected and nobody wrote a plan.')
  for(const g of d.without){
   const el=add(body,'article');add(el,'strong',g.host?g.items.length+(g.items.length===1?' machine':' machines')+' on '+g.name:g.items.length+(g.items.length===1?' CI':' CIs'))
   add(el,'p',g.items.slice(0,8).map(i=>inventory.item[i]?.name).join(', ')+(g.items.length>8?' and '+(g.items.length-8)+' more':''))
   if(d.manager)button(add(el,'div','','tools'),g.host&&g.items.length>1?'One plan for all of them':'Add a plan',()=>start(g.host&&g.items.length>1?{target:g.host,group:true}:{target:g.items[0]}))
   if(d.manager)button(el.lastChild,'It does not need one',()=>start(g,spare,'It does not need a copy'))
  }
 }
 if(d.manager&&d.plans.length||d.rules?.length){
  const box=add(body,'details','','invbox');add(box,'summary','Rules · '+(d.rules||[]).length)
  add(box,'p','A rule says how often, how long and how often it is tried. Many plans can follow the same one.')
  for(const r of d.rules||[]){const el=add(box,'article');add(el,'strong',r.name);add(el,'p',ruleSays(r)+' · '+r.plans.length+(r.plans.length===1?' plan':' plans'));if(d.manager)button(add(el,'div','','tools'),'Change',()=>start(r,ruleForm,'Change a rule'))}
  if(d.manager)button(add(box,'div','','tools'),'Add a rule',()=>start({},ruleForm,'New rule'))
 }
 if(d.plans.length)add(body,'h2','Plans')
 for(const p of d.plans){
  const el=add(body,'article');add(el,'strong',p.title)
  add(el,'p',p.job?[p.job.when,p.members+(p.members===1?' machine':' machines'),p.keep_days?'kept '+p.keep_days+' days':'',p.job.without.length?'left out: '+p.job.without.join(', '):''].filter(Boolean).join(' · '):[p.rule_name?'Rule “'+p.rule_name+'”':'','every '+p.every.replace(/^1 /,''),p.keep_days?'kept '+p.keep_days+' days':'',p.group?p.members+(p.members===1?' machine':' machines')+(p.exceptions.length?', '+p.exceptions.length+' left out':''):''].filter(Boolean).join(' · '))
  const last=p.tests[0];add(el,'p',last?(last.worked?'Brought back on ':'Failed on ')+measure.day(last.on)+' · '+last.item+(last.minutes!=null?' · '+last.minutes+' minutes':'')+(last.note?' · '+last.note:''):'Nobody has tried to bring it back yet.',last?(last.worked?'good':'bad'):'tag')
  const row=add(el,'div','','tools');if(d.manager)button(row,'Change',()=>start(p))
  if(d.can_test)button(row,'I tried to bring it back',()=>{
   if(el.querySelector('form'))return
   const f=add(el,'form');f.onsubmit=e=>e.preventDefault()
   const members=p.items.map(i=>[i,inventory.item[i]?.name])
   const item=choose(f,'What came back',members,members[0]?.[0]),on=type(f,'When','date',measure.today()),worked=choose(f,'Did it work',[['yes','Yes'],['no','No']],'yes'),minutes=type(f,'Minutes until it was usable, if you know','number'),text=type(f,'What to remember','text');text.maxLength=1000
   const said=alertIn(f);button(f,'Save',run(f,said,async()=>{if(!on.value)throw Error('Choose the day.');await api('/backups/tested',{record:p.record,item:item.value,tested_on:on.value,worked:worked.value==='yes',minutes:minutes.value?+minutes.value:null,note:text.value});await again(worked.value==='yes'?'Thank you. This copy is proven now.':'Noted. It counts as a weakness until it works.')}),'primary');item.focus()
  })
  if(p.record===opened){open=el;el.classList.add('chosen')}
 }
 if(open)requestAnimationFrame(()=>open.scrollIntoView({block:'center'}))
}
// Copies of one item, for its page.
async function copiesOf(box,id){
 let d;try{d=await api('/backups/item/'+encodeURIComponent(id))}catch(e){add(box,'p',e.message);return}
 if(!box.isConnected||!d.status)return
 const [text,cls]=COPYSAYS[d.status];add(box,'p',text,cls)
 // What a server really holds comes first, the plan after it.
 if(d.real){const c=d.real.checked;add(box,'p','Last copy: '+date(d.real.at)+(c?c.worked?c.newest?' · checked':' · the one from '+measure.day(c.copy.slice(0,10))+' was checked':'':' · not checked yet'));add(box,'small',d.real.server+' · asked '+date(d.real.read_at)+(d.real.problem?'. It does not answer now.':''))}
 for(const s of d.said)add(box,'p',s.text,s.level==='gap'?'bad':'')
 for(const c of d.copies){const b=button(box,'',()=>show('Inventory','Items',c.store),'item');add(b,'strong',(c.again?'Copied again · ':'')+c.what+' → '+c.name);add(b,'small',(c.inside?'Inside the copy of '+c.inside+' · ':'')+'at most '+c.old+' old · '+c.helps)}
 if(d.last)add(box,'small',(d.last.worked?'Brought back':'Tried')+(d.last.same?'':', as '+d.last.item)+' on '+measure.day(d.last.on)+(d.last.minutes!=null?' in '+d.last.minutes+' minutes':''))
 if(d.manager&&d.status!=='not needed')button(box,d.status==='gap'?'Say how it is copied':'All copies',()=>show('Inventory','Backups'))
 return d.real&&d.status!=='weak'?'Last copy '+date(d.real.at):text
}
