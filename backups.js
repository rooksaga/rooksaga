// Three questions: is everything backed up, is there a second copy elsewhere, and can we bring something back?
const OFTEN=[[24,'Every day'],[168,'Every week'],[720,'Every 30 days'],[12,'Twice a day'],[1,'Every hour']]
const BACKUPSAYS={ok:['Backed up','good'],noted:['A copy is written down','tag'],waiting:['Waits for the next backup','tag'],failed:['The last backup failed','bad'],late:['The last backup is too old','bad'],weak:['Backed up, with a weakness','bad'],gap:['No backup known','bad'],'left out':['Not in the backup job','bad'],'on purpose':['No backup, on purpose',''],'not needed':['Needs none','']}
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
 const machines=n=>n+(n===1?' machine':' machines'),open=(title,make)=>sidePanel(body,title,make).open()
 const card=(title,answer,cls)=>{const el=add(body,'section','','card');add(el,'h2',title);add(el,'p',answer,cls);return el}
 // Only one button on the page is the next step.
 let first='primary';const next=()=>{const now=first;first='';return now}

 // What a person adds, because no tool can know it.
 const purpose=i=>open('No backup, on purpose',box=>{
  add(box,'p',i.name+' goes without a backup. It is not listed as a trouble any more.')
  const why=type(box,'Why does it need none?','text');why.maxLength=300;why.placeholder='It can be set up again in ten minutes'
  const said=alertIn(box),row=add(box,'div','','tools')
  button(row,'Save',run(box,said,async()=>{
   need([why]);const now=await api('/inventory'),care=now.item[i.item]?.care||{}
   await api('/inventory',{revision:now.revision,kind:'item',action:'care',ref:i.item,name:'',reason:why.value,care:{use:care.use||'',unique:!!care.unique,exceptions:{...care.exceptions,backup:{value:'no',reason:why.value}}}})
   await again(i.name+' goes without a backup, on purpose.')
  }),'primary')
 })
 const copy=c=>open(c.record?'Change this copy':'A copy that no tool shows',box=>{
  add(box,'p','Write it down only if it is really made. No tool checks it.')
  const target=choose(box,'What is copied',[['','Choose …'],...items],c.target||''),store=choose(box,'Where to',[['','Choose …'],...items],c.store||''),hours=choose(box,'How often',OFTEN.some(([h])=>h===c.hours)||!c.hours?OFTEN:[...OFTEN,[c.hours,c.every]],c.hours||24)
  const said=alertIn(box),row=add(box,'div','','tools'),send=active=>run(box,said,async()=>{if(active)need([target,store]);await api('/backups/copy',{record:c.record||null,revision:c.revision||0,target:target.value,store:store.value,hours:+hours.value,active});await again(active?'Saved.':'This copy is not listed any more.')})
  button(row,'Save',send(true),'primary');if(c.record)button(row,'It is not made any more',send(false))
 })
 const tried=()=>open('I tried to restore a machine',box=>{
  add(box,'p','Bring it back beside the original, look whether it works, and delete the trial again.')
  const known=new Set(d.items.map(i=>i.item)),own=[...items].sort((a,b)=>known.has(b[0])-known.has(a[0]))
  const item=choose(box,'What did you bring back?',[['','Choose …'],...own]),on=type(box,'When','date',measure.today()),worked=choose(box,'Did it work?',[['yes','Yes'],['no','No']],'yes'),minutes=type(box,'Minutes until it was usable, if you know','number'),text=type(box,'What to remember','text');text.maxLength=1000
  const said=alertIn(box),row=add(box,'div','','tools')
  button(row,'Save',run(box,said,async()=>{need([item,on]);await api('/backups/tested',{item:item.value,tested_on:on.value,worked:worked.value==='yes',minutes:minutes.value?+minutes.value:null,note:text.value});await again(worked.value==='yes'?'Thank you. Now you know that it works.':'Noted. It stays here until a restore works.')}),'primary')
 })

 // Nobody should type in what a tool can tell.
 const locked=d.closed.filter(c=>c.commands)
 for(const o of d.offers){
  const el=add(body,'article');add(el,'strong','Do you use '+o.name+'?');add(el,'p','Connect it once. Then this page fills itself.')
  button(add(el,'div','','tools'),'Connect it',()=>show('App Store',o.id),next())
 }

 // 1. Is everything backed up?
 const is=(...s)=>d.items.filter(i=>s.includes(i.status)),fine=is('ok','noted'),look=is('failed','late','gap','left out','weak'),wait=is('waiting'),spare=is('on purpose'),all=fine.length+look.length+wait.length
 const one=card('Is everything backed up?',all?(look.length||wait.length||d.down.length?'No. ':'Yes. ')+fine.length+' of '+all+' have a good backup.':'Nothing here needs a backup yet.',look.length||d.down.length?'bad':'good')
 for(const x of d.down){const el=add(one,'article');add(el,'p',x.text,'bad');add(el,'small',(x.more?'At least since ':'Since ')+date(x.since)+' · '+x.title)}
 for(const j of d.jobs){
  const el=add(one,'p',[j.when,machines(j.count)+(j.everything?', new ones too':''),'to '+j.place].join(' · '));if(!j.on)add(one,'p',j.title+' is switched off, so it makes no backups.','bad')
  if(j.note)add(one,'p',j.note,'tag');if(j.unknown.length)add(one,'small','Not in the inventory yet: '+j.unknown.join(', '))
 }
 // While no run works at all, that is the trouble. The machines behind it stay folded.
 const behind=d.down.length?look.filter(i=>i.status==='late'):[]
 for(const i of look){
  if(behind.includes(i))continue
  const el=add(one,'article');add(el,'strong',i.name);add(el,'p',i.says)
  const row=add(el,'div','','tools');if(d.manager&&i.status!=='weak')button(row,'It needs no backup',()=>purpose(i));if(d.manager&&(i.status==='gap'||i.status==='left out'))button(row,'It is copied another way',()=>copy({target:i.item}));button(row,'Open it',()=>show('Inventory','Items',i.item))
 }
 const fold=(into,title,rows,says)=>{if(!rows.length)return;const box=add(into,'details','','invbox');add(box,'summary',title+' · '+rows.length);for(const i of rows){const b=button(box,'',()=>show('Inventory','Items',i.item),'item');add(b,'strong',i.name);add(b,'small',says(i))}}
 fold(one,'Too old, because no backup works',behind,i=>i.says)
 fold(one,'Wait for the next backup',wait,i=>i.says)
 fold(one,'Fine',fine,i=>i.at?'Last backup '+date(i.at)+(i.checked?.worked&&i.checked.newest?' · checked':''):i.says)
 fold(one,'On purpose without a backup',spare,i=>i.says)

 // 2. Is there a second copy elsewhere?
 const bare=d.places.filter(p=>!p.second)
 const two=card('Is there a second copy somewhere else?',!d.places.length?'No backup is known yet, so there is nothing to copy again.':bare.length?bare.length===d.places.length?'No.':'Not for all of them.':'Yes.',!d.places.length?'':bare.length?'bad':'good')
 for(const p of d.places){
  const el=add(two,'article');add(el,'strong',p.name);add(el,'p',['Holds the backups of '+machines(p.count),p.on.length?'runs on '+p.on.map(o=>o.name).join(', '):''].filter(Boolean).join(' · '))
  const space=add(el,'div');for(const at of [p.item&&{item:p.item,name:p.name},...p.on].filter(Boolean))fullest(space,at)
  for(const a of p.again){add(el,'p','Copied again to '+a.name+', '+a.every+'. Somebody wrote this down, no tool checks it.',a.apart?'good':'tag');if(!a.apart)add(el,'p','Both stand on the same device, so this is no second copy.','bad');else if(a.together)add(el,'small','Both are in the same building. A fire takes both.');fullest(space,{item:a.store,name:a.name});if(d.manager)button(add(el,'div','','tools'),'Change this copy',()=>copy(a))}
  if(!p.second)add(el,'p','If '+(p.on[0]?.name||p.name)+' fails, all backups in this place are gone.','bad')
  if(d.manager&&p.item&&!p.again.length)button(add(el,'div','','tools'),'There is another copy',()=>copy({target:p.item}))
 }

 // 3. Can we bring something back?
 const t=d.tests,last=t.rows[0],three=card('Can we bring something back?',{never:'Nobody has tried it yet. Only a restore shows that a backup is good.',worked:'Yes, it worked last time.',old:'It worked, but that is more than a year ago. Try it again.',failed:'The last try failed.'}[t.state],{worked:'good',never:'tag',old:'tag',failed:'bad'}[t.state])
 for(const r of t.rows)add(three,'p',[r.name,(r.worked?'worked on ':'failed on ')+measure.day(r.on),r.minutes!=null?r.minutes+' minutes':'',r.note].filter(Boolean).join(' · '))
 const seen=d.items.filter(i=>i.at&&i.checked!==undefined),checked=seen.filter(i=>i.checked?.worked).length
 if(d.servers.some(s=>s.read_at)&&seen.length)add(three,'p','The backup server checked '+checked+' of '+seen.length+' machines for damage.',checked?'':'tag')
 if(d.can_test)button(add(three,'div','','tools'),'I tried to restore a machine',tried,t.state==='worked'?'':next())

 // What only an administrator can answer: rights, and which CI something is.
 const belongs=(row,said,send,text)=>run(row,said,async()=>{await api('/backups/belongs',send());await again(text)})
 const hand=d.noted.filter(h=>!d.places.some(p=>p.again.some(a=>a.record===h.record)))
 const ask=d.servers.filter(s=>s.problem||!s.item),rest=d.closed.length||ask.length||d.unknown.length||d.manager&&hand.length
 if(rest&&(d.manager||ask.some(s=>s.problem)))add(body,'h2','For this page to know more')
 for(const c of d.closed){
  const el=add(body,'article');add(el,'strong',c.title)
  if(!c.commands){add(el,'p','It did not show its backup jobs just now.'+(c.read_at?' You see its answer from '+date(c.read_at)+'.':''),'tag');continue}
  add(el,'p','Rooksaga may not read its backup jobs yet. Run these two commands once in the shell of that server. They only allow reading.')
  const pre=add(el,'pre',c.commands.trim(),'way'),said=alertIn(el),row=add(el,'div','','tools')
  const take=button(row,'Copy the commands',async()=>{try{await navigator.clipboard.writeText(c.commands);take.textContent='Copied'}catch{getSelection().selectAllChildren(pre);take.textContent='Select the text and copy it'}},next())
  button(row,'I did it, ask again',run(el,said,async()=>{await api('/backups/ask',{});await again('Asked again.')}))
 }
 for(const s of ask){
  if(!d.manager&&!s.problem)continue
  const el=add(body,'article');add(el,'strong',s.title)
  if(s.paused)add(el,'p','Paused. Nobody asks it at the moment.','tag');else if(s.problem)add(el,'p',s.problem+(s.read_at?' You see its answer from '+date(s.read_at)+'.':''),'tag')
  if(!d.manager||s.item)continue
  const box=add(el,'div'),pick=choose(box,'Which CI is this server?',[['','Choose …'],...items]),said=alertIn(box),row=add(box,'div','','tools')
  button(row,'Save',belongs(row,said,()=>{need([pick]);return {source:s.source,connection:s.connection,copy:'',item:pick.value}},'Saved.'))
 }
 if(d.unknown.length){
  const box=add(body,'details','','invbox');add(box,'summary','Backups of machines that are not known here · '+d.unknown.length)
  add(box,'p','Number and name of these backups fit no CI, or more than one.')
  for(const c of d.unknown){
   const el=add(box,'article');add(el,'strong',[c.name,c.number].filter(Boolean).join(' · ')||c.copy);add(el,'p','Last backup '+date(c.last)+' · '+c.server+', '+c.store)
   const pick=choose(el,'Which CI is this?',[['','Choose …'],...items],c.maybe||''),said=alertIn(el),row=add(el,'div','','tools'),at={source:c.source,connection:c.connection,copy:c.copy}
   if(c.maybe)add(el,'small','It has the same number, but another name. Is it this one?')
   button(row,'Save',belongs(row,said,()=>{need([pick]);return {...at,item:pick.value}},'Saved.'));button(row,'None of ours',belongs(row,said,()=>({...at,item:''}),'It is not shown here any more.'))
  }
 }
 if(d.manager&&hand.length){
  const box=add(body,'details','','invbox');add(box,'summary','Copies that somebody wrote down · '+hand.length);if(hand.some(h=>h.record===opened))box.open=true
  for(const h of hand){const el=add(box,'article');add(el,'p',h.of+' → '+h.name+', '+h.every);button(add(el,'div','','tools'),'Change this copy',()=>copy(h))}
 }
}
// How full the fullest space of a place is, if a connected tool sees it now.
async function fullest(box,at){
 const line=add(box,'p');line.hidden=true
 try{
  const {tools}=await api('/inventory/storage/'+encodeURIComponent(at.item)),r=tools.flatMap(t=>t.rows).filter(r=>['space','folder'].includes(r.group)&&!r.minor&&r.used!=null).sort((a,b)=>b.used-a.used)[0]
  if(!r)return
  line.textContent='Fullest space on '+at.name+': '+r.name+', '+measure.shown('memory_percent',Math.round(r.used))+' full'+(r.free!=null?', '+decimal(r.free)+' free':'');line.hidden=false
 }catch{line.remove()}
}
// The backup of one CI, for its page. Returns the short words for the closed card.
async function copiesOf(box,id){
 let d;try{d=await api('/backups/item/'+encodeURIComponent(id))}catch(e){add(box,'p',e.message);return}
 if(!box.isConnected||!d.status)return
 const [text,cls]=BACKUPSAYS[d.status];add(box,'p',text,cls)
 if(d.when)add(box,'p','Planned: '+d.when)
 if(d.good){const c=d.real?.checked;add(box,'p','Last backup: '+date(d.good)+(d.real?c?c.worked?c.newest?' · checked':' · the one from '+measure.day(c.copy.slice(0,10))+' was checked':'':' · not checked yet':''))}
 for(const s of d.said)add(box,'p',s.text,s.level==='gap'?'bad':'')
 for(const c of d.copies){const says=(c.again?'Copied again from '+c.again+' · ':'')+(c.by==='tool'?'A tool sees it':'Written down by a person')+(c.every?' · '+c.every:'');if(c.store){const b=button(box,'',()=>show('Inventory','Items',c.store),'item');add(b,'strong','On '+c.name);add(b,'small',says)}else add(box,'p','On '+c.name+' · '+says)}
 if(d.tried)add(box,'p',(d.tried.worked?'Restored on ':'A restore failed on ')+measure.day(d.tried.on)+(d.tried.minutes!=null?' in '+d.tried.minutes+' minutes':''),d.tried.worked?'good':'bad')
 if(d.manager&&d.status!=='not needed')button(box,'All backups',()=>show('Inventory','Backups'))
 return d.good&&['ok','waiting'].includes(d.status)?'Last backup '+date(d.good):text
}
