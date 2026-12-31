// The page of the backups: what is left if something goes wrong, what does not work, what is promised, and where the copies lie. See offerings.js.
// What a tool itself reports as wrong. What has no copy at all stands in the picture already.
taskKinds.push({id:'copied',name:'Backups'})
const LOOKAT=['failed','late','left out']
const OFTEN=[[24,'Every day'],[168,'Every week'],[720,'Every 30 days'],[12,'Twice a day'],[1,'Every hour']]
const BACKUPSAYS={ok:['Backed up','good'],noted:['A copy is written down','tag'],waiting:['Waits for the next backup','tag'],failed:['The last backup failed','bad'],late:['The last backup is too old','bad'],weak:['Backed up, with a weakness','bad'],gap:['No backup known','bad'],'left out':['Not in the backup job','bad'],'on purpose':['No backup, on purpose',''],'not needed':['Needs none','']}
async function backupsView(root,inventory,opened='',note='',service=''){
 const message=add(root,'p',note,'good'),body=add(root,'section');message.setAttribute('role','status')
 let d,l;try{[d,l]=await Promise.all([api('/backups'),api('/backups/left'+(service?'?service='+encodeURIComponent(service):''))])}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();return backupsView(root,inventory,'',text,service)}
 const items=Object.entries(inventory.item).filter(([,o])=>o.life?.state!=='retired').map(([id,o])=>[id,o.name+' · '+inventory.class[o.category].name]).sort((a,b)=>a[1].localeCompare(b[1]))
 const alertIn=box=>{const p=add(box,'p');p.setAttribute('role','alert');return p}
 const choose=(box,label,options,value='')=>{const el=add(add(box,'label',label),'select');for(const [v,t] of options)add(el,'option',t).value=v;el.value=value;return el}
 const type=(box,label,kind,value='')=>{const el=add(add(box,'label',label),'input');el.type=kind;el.value=value??'';return el}
 const run=(box,said,work)=>async()=>{const all=[...box.querySelectorAll('button')];for(const b of all)b.disabled=true;said.textContent='';try{await work()}catch(e){said.textContent=e.message;for(const b of all)b.disabled=false}}
 const machines=n=>n+(n===1?' machine':' machines'),open=(title,make)=>sidePanel(body,title,make).open()
 const card=(title,answer,cls)=>{const el=add(body,'section','','card');add(el,'h2',title);add(el,'p',answer,cls);return el}
 // Only one button on the page is the next step.
 let first=service?'':'primary';const next=()=>{const now=first;first='';return now}

 // What a person adds, because no tool can know it.
 const purpose=i=>open('I can get it again',box=>{
  add(box,'p',i.name+' goes without a backup. It is not listed as a trouble any more.')
  const why=type(box,'Why does it need none?','text');why.maxLength=300;why.placeholder='It can be set up again in ten minutes'
  const said=alertIn(box),row=add(box,'div','','tools')
  button(row,'Save',run(box,said,async()=>{need([why]);await api('/backups/answer',{items:[i.item],answer:'again',reason:why.value});await again(i.name+' goes without a backup, on purpose.')}),'primary')
 })
 const copy=c=>open(c.record?'Change this copy':'A copy that no tool shows',box=>{
  add(box,'p','Write it down only if it is really made. It counts as kept from the day on which somebody looked.')
  const target=choose(box,'What is copied',[['','Choose …'],...items],c.target||''),store=choose(box,'Where to',[['','Choose …'],...items],c.store||''),hours=choose(box,'How often',OFTEN.some(([h])=>h===c.hours)||!c.hours?OFTEN:[...OFTEN,[c.hours,c.every]],c.hours||24),versions=choose(box,'Is something still there after it was deleted at the original?',[['','I do not know'],['yes','Yes, old versions stay'],['no','No, it is a mirror']],c.versions||'')
  const said=alertIn(box),row=add(box,'div','','tools'),send=active=>run(box,said,async()=>{if(active)need([target,store]);await api('/backups/copy',{record:c.record||null,revision:c.revision||0,target:target.value,store:store.value,hours:+hours.value,versions:versions.value,active});await again(active?'Saved.':'This copy is not listed any more.')})
  button(row,'Save',send(true),'primary');if(c.record)button(row,'It is not made any more',send(false))
 })
 const tried=()=>open('I tried to restore a machine',box=>{
  add(box,'p','Bring it back beside the original, look whether it works, and delete the trial again.')
  const known=new Set(d.items.map(i=>i.item)),own=[...items].sort((a,b)=>known.has(b[0])-known.has(a[0]))
  const item=choose(box,'What did you bring back?',[['','Choose …'],...own]),on=type(box,'When','date',measure.today()),worked=choose(box,'Did it work?',[['yes','Yes'],['no','No']],'yes'),minutes=type(box,'Minutes until it was usable, if you know','number'),text=type(box,'What to remember','text');text.maxLength=1000
  const said=alertIn(box),row=add(box,'div','','tools')
  button(row,'Save',run(box,said,async()=>{need([item,on]);await api('/backups/tested',{item:item.value,tested_on:on.value,worked:worked.value==='yes',minutes:minutes.value?+minutes.value:null,note:text.value});await again(worked.value==='yes'?'Thank you. Now you know that it works.':'Noted. It stays here until a restore works.')}),'primary')
 })

 const lend={
  copy,redraw:again,again:async(path,body_,text)=>{try{await api(path,body_);await again(text)}catch(e){message.textContent=e.message}},
  looked:c=>open('I looked at the copy',box=>{
   add(box,'p','Open the copy on '+c.name+' and look for something that is new. Then this counts as proof until the promise asks for a newer one.')
   const on=type(box,'When did you look?','date',measure.today()),said=alertIn(box);button(add(box,'div','','tools'),'Save',run(box,said,async()=>{need([on]);await api('/backups/looked',{record:c.record,revision:c.revision,looked_on:on.value});await again('Saved.')}),'primary')
  }),
  accept:(r,p)=>open('Accept that it is not kept',box=>{
   add(box,'p',r.name+': “'+p.promise+'” is not kept. If you accept it, nobody is reminded any more, and the page says so.')
   const why=type(box,'Why is that all right?','text');why.maxLength=300;why.placeholder='A second storage costs too much at the moment';const said=alertIn(box)
   button(add(box,'div','','tools'),'Accept it',run(box,said,async()=>{need([why]);await api('/backups/accept',{items:r.items.map(i=>i.item),promise:p.kind,reason:why.value});await again('Accepted.')}),'primary')
  }),
  offering:o=>open(o.record?'Change this offering':'Add an offering',box=>{
   const name=type(box,'Name','text',o.name);name.maxLength=80
   const pick=(label,options,value)=>choose(box,label,value==null||options.some(([v])=>v===value)?[['','Not promised'],...options]:[['','Not promised'],...options,[value,String(value)]],value??'')
   const suits=choose(box,'It is for what gets this answer',[['','Only if somebody chooses it'],...['work','never'].map(k=>[k,l.answers[k]])],o.suits)
   const hours=pick('How old may the newest copy be?',[[24,'One day'],[72,'Three days'],[168,'A week'],[720,'30 days']],o.hours),yes=[['yes','Promised']],device=pick('A copy on another device',yes,o.device?'yes':null),place=pick('A copy in another place',yes,o.place?'yes':null)
   const days=pick('How long do old versions stay?',[[7,'A week'],[30,'30 days'],[90,'90 days'],[365,'A year']],o.days),months=pick('How often is a restore tried?',[[3,'Every three months'],[6,'Twice a year'],[12,'Every year']],o.months)
   const said=alertIn(box),row=add(box,'div','','tools'),send=active=>run(box,said,async()=>{if(active)need([name]);await api('/backups/offering',{record:o.record,revision:o.revision,service:o.service,name:name.value,suits:suits.value,hours:+hours.value||null,device:!!device.value,place:!!place.value,days:+days.value||null,months:+months.value||null,active});await again(active?'Saved.':'This offering is put away.')})
   button(row,'Save',send(true),'primary');if(o.record)button(row,'Put it away',send(false))
  }),
  start:box=>{
   const own=Object.entries(inventory.item).filter(([,o])=>{let c=o.category;while(inventory.class[c]?.parent)c=inventory.class[c].parent;return c==='Service'&&!o.service&&o.life?.state!=='retired'}).map(([id,o])=>[id,o.name]).sort((a,b)=>a[1].localeCompare(b[1]))
   // A service with this name is there already, or a new one is made. Another one can be chosen, but nobody has to choose.
   const twin=own.find(([,n])=>n.toLowerCase()==='backup'),c=l.counts,ask=c.all-c.promised,has=(n,one,many)=>n+(n===1?one:many)
   add(box,'h3','What will happen');const list=add(box,'ul')
   for(const text of [c.all?has(c.all,' CI stands',' CIs stand')+' under this service. '+(c.copies?c.copies+' of them '+(c.copies===1?'has':'have')+' a copy.':'None of them has a copy yet.'):'Machines and data stand under this service as soon as they are recorded.',c.promised&&has(c.promised,' gets its promise',' get their promise')+' from the answer that somebody gave.',ask&&has(ask,' has',' have')+' no answer yet. Nothing is promised for '+(ask===1?'it':'them')+' until somebody answers. '+has(l.open.length,' question decides',' questions decide')+' for '+(ask===1?'it.':'all of them.'),c.tasks?has(c.tasks,' new task',' new tasks')+' for promises that are not kept.':'Nobody gets a new task.','Your backups themselves do not change.'].filter(Boolean))add(list,'li',text)
   const other=add(box,'details');add(other,'summary','Another service keeps my copies');const which=choose(other,'Service',twin?own:[['','A new service “Backup”'],...own],twin?.[0]||''),said=alertIn(box)
   const go=button(add(box,'div','','tools'),'',run(box,said,async()=>{let id=which.value;if(!id){const now=await api('/inventory');id=(await api('/inventory',{revision:now.revision,kind:'item',name:'Backup',category:'Technical service',reason:'Lost or damaged data can be brought back'})).ref}await api('/backups/keeps',{service:id,on:true});backupStarted=id;show('Inventory','Services',id)}),next())
   const label=()=>go.textContent=which.value?'Use service “'+which.selectedOptions[0].textContent+'”':'Create service “Backup”';which.onchange=label;label();other.hidden=!own.length||!!twin&&own.length===1
  },
  stop:async()=>{if(await askFirst('Does this service keep no copies any more?\nIts offerings are put away. Nothing that was written down gets lost.')){await api('/backups/keeps',{service,on:false});show('Inventory','Services',service)}},
 }

 // Nobody should type in what a tool can tell.
 const locked=d.closed.filter(c=>c.commands)
 if(l.main)for(const o of d.offers){
  const el=add(body,'article');add(el,'strong','Do you use '+o.name+'?');add(el,'p','Connect it once. Then this page fills itself.')
  button(add(el,'div','','tools'),'Connect it',()=>show('App Store',o.id),next())
 }

 if(!l.suggested)keptFirst(body,l)
 leftPicture(body,l,lend)
 openAnswers(body,l,lend)
 if(l.suggested){const part=offeringsPart(body,l,lend,service);if(opened==='setup')requestAnimationFrame(()=>part.scrollIntoView({block:'start'}))}

 // What does not work: troubles that a tool reports, and jobs that leave something out.
 const machines_=d.items.filter(i=>LOOKAT.includes(i.status)||i.status==='weak'&&i.checked?.worked===false),bad=l.main&&(d.down.length||machines_.length||d.jobs.length),one=bad&&card('What does the tool say?',machines_.length||d.down.length?machines_.length+(machines_.length===1?' needs':' need')+' a look.':'Its backups work.',machines_.length||d.down.length?'bad':'good')
 const look=bad?machines_:[],wait=d.items.filter(i=>i.status==='waiting')
 if(bad){
 for(const x of d.down){const el=add(one,'article');add(el,'p',x.text,'bad');add(el,'small',(x.more?'At least since ':'Since ')+date(x.since)+' · '+x.title)}
 for(const j of d.jobs){
  add(one,'p',[j.when,machines(j.count)+(j.everything?', new ones too':''),'to '+j.place].join(' · '));if(!j.on)add(one,'p',j.title+' is switched off, so it makes no backups.','bad')
  if(j.note)add(one,'p',j.note,'tag');if(j.unknown.length)add(one,'small','Not in the inventory yet: '+j.unknown.join(', '))
 }
 // While no run works at all, that is the trouble. The machines behind it stay folded.
 const behind=d.down.length?look.filter(i=>i.status==='late'):[]
 const rows_=look.length>behind.length?add(one,'ul','','howlong'):null
 for(const i of look){
  if(behind.includes(i))continue
  const el=add(rows_,'li');add(el,'strong',i.name);add(el,'small',i.says)
  const row=add(el,'div','','tools');if(d.manager&&i.status!=='weak')button(row,l.answers.again,()=>purpose(i));if(d.manager&&(i.status==='gap'||i.status==='left out'))button(row,'It is copied another way',()=>copy({target:i.item}));button(row,'Open it',()=>show('Inventory','Items',i.item))
 }
 const fold=(into,title,rows,says)=>{if(!rows.length)return;const box=add(into,'details','','invbox');add(box,'summary',title+' · '+rows.length);for(const i of rows){const b=button(box,'',()=>show('Inventory','Items',i.item),'item');add(b,'strong',i.name);add(b,'small',says(i))}}
 fold(one,'Too old, because no backup works',behind,i=>i.says)
 fold(one,'Wait for the next backup',wait,i=>i.says)
 }
 if(l.spare.length){const box=add(body,'details','','invbox');add(box,'summary','Go without a copy, on purpose · '+l.spare.length);for(const i of l.spare){const b=button(box,'',()=>show('Inventory','Items',i.item),'item');add(b,'strong',i.name);add(b,'small',i.says)}}
 if(!l.suggested)offeringsPart(body,l,lend,service)

 // Where the copies lie, and how much room is left there.
 if(!l.main)return
 const two=card('Where do the copies lie?',d.places.length?'':'No copy is known yet.',''),pooled=Object.fromEntries(l.pools.map(o=>[o.item,o]))
 if(d.places.length||l.pools.length)add(two,'small','Copies come from the backup tools, or a person wrote them down. How full a space is comes from the monitoring. Pools are records of the inventory: open one to change it.','block')
 const fails=p=>p.may_fail==null?'nobody said how many disks may fail':p.may_fail===0?'no disk may fail':p.may_fail+(p.may_fail===1?' disk may fail':' disks may fail'),lies=p=>p.name+' in '+p.on_name+', '+fails(p)
 const line=(list,item,name)=>{const el=add(list,'li'),words=add(el,'div');if(item)button(words,name,()=>show('Inventory','Items',item),'quiet flush');else add(words,'strong',name);return [el,words]}
 const free=(words,pool)=>pool.seen&&fullest(words,{item:pool.on,name:pool.name,seen:pool.seen}),lie=d.places.length?add(two,'ul','','howlong'):null
 for(const p of d.places){
  const [el,words]=line(lie,p.item,p.name),self=pooled[p.item],below=p.pools.map(k=>pooled[k]).filter(Boolean)
  add(words,'small',[(p.count===1?'1 copy':'Copies of '+p.count)+(p.seen?p.told?', some seen by a tool, some written down':', seen by a tool':', written down by a person'),p.on.length?'runs on '+p.on.map(o=>o.name).join(', '):'',self?'in '+self.on_name+', '+fails(self):''].filter(Boolean).join(' · '),self?.may_fail===0?'tag block':'block')
  for(const pool of below){add(words,'small','The copies lie on '+lies(pool),pool.may_fail===0?'tag block':'block');free(words,pool)}
  if(self)free(words,self);else for(const at of [p.item&&{item:p.item,name:p.name},...(below.length?[]:p.on)].filter(Boolean))fullest(words,at)
  for(const a of p.again)add(words,'small','Copied again to '+a.name+', '+a.every+(a.apart?a.together?'. Both are in the same place.':'':'. Both stand on the same device, so this is no second copy.'),a.apart?'block':'tag block')
  if(d.manager&&p.item){const row=add(el,'div','','tools');if(!p.again.length)button(row,'It is copied again',()=>copy({target:p.item}));for(const a of p.again)button(row,'Change the copy on '+a.name,()=>copy(a))}
 }
 // A pool that no known copy lies on is no place of copies. It stands apart, with the way to say that one does.
 const used=new Set(d.places.flatMap(p=>[p.item,...p.pools,...p.again.map(a=>a.store)])),bare=l.pools.filter(o=>!used.has(o.item))
 if(bare.length){
  const box=add(two,'details','','invbox');add(box,'summary','Pools without a known copy · '+bare.length);add(box,'p','Rooksaga knows of no copy on them. If one lies there, write it down.')
  const list=add(box,'ul','','howlong');for(const o of bare){const [el,words]=line(list,o.item,o.name);add(words,'small','In '+o.on_name+', '+fails(o),o.may_fail===0?'tag block':'block');free(words,o);if(d.manager)button(add(el,'div','','tools'),'A copy lies here',()=>copy({store:o.item}))}
 }

 // Can we bring something back?
 const t=d.tests,last=t.rows[0],three=card('Can we bring something back?',{never:'Nobody has tried it yet. Only a restore shows that a backup is good.',worked:'Yes, it worked last time.',old:'It worked, but that is more than a year ago. Try it again.',failed:'The last try failed.'}[t.state],{worked:'good',never:'tag',old:'tag',failed:'bad'}[t.state])
 for(const r of t.rows)add(three,'p',[r.name,(r.worked?'worked on ':'failed on ')+measure.day(r.on),r.minutes!=null?r.minutes+' minutes':'',r.note].filter(Boolean).join(' · '))
 const seen=d.items.filter(i=>i.at&&i.checked!==undefined),checked=seen.filter(i=>i.checked?.worked).length
 if(d.servers.some(s=>s.read_at)&&seen.length)add(three,'p','The backup server checked '+checked+' of '+seen.length+' machines for damage.'+(checked?'':' Most backup programs can check their copies by themselves. Switch that on, and this page sees it.'),checked?'':'tag')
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
// How full a pool or the fullest space of a place is, if a connected tool sees it now.
async function fullest(box,at){
 const line=add(box,'p');line.hidden=true
 try{
  const {tools}=await api('/inventory/storage/'+encodeURIComponent(at.item)),r=tools.flatMap(t=>t.rows).filter(r=>['space','folder'].includes(r.group)&&r.used!=null&&(at.seen?r.name===at.seen:!r.minor)).sort((a,b)=>b.used-a.used)[0]
  if(!r)return
  line.textContent=(at.seen?'':'Fullest space on '+at.name+': '+r.name+', ')+measure.shown('memory_percent',Math.round(r.used))+' full'+(r.free!=null?', '+decimal(r.free)+' free':'')+(at.seen&&tools.some(t=>t.old)?', the last known value':'');line.hidden=false
 }catch{line.remove()}
}
