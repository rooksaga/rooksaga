// What does not work. There is no status to keep up to date: who has it now is the status. The server works out everything else.
taskKinds.push({id:'incident',name:'Incidents',open:t=>show('Incidents',{record:t.record}),button:'Open the incident',anyone:true})
const LEVEL=['','First help','Repairs it','Provider']
const stepWords={joined:s=>'Reported it, too',service:s=>'Service: '+s.name,cause:s=>'The cause is '+s.name,maybe:s=>'It could be '+s.name,took:()=>'Took it',handed:()=>'Handed it over',said:()=>'Told who reported it',asked:()=>'Asked',answered:()=>'Answered',
 tried:s=>(s.name||'Something else')+(s.helped?'. It helped':'. It did not help'),reported:s=>'Reported to '+s.name,returned:()=>'The provider answered',works:()=>'It works again. The repair is still open',repaired:()=>'It is repaired',
 confirmed:()=>'Confirmed that it works again',still:()=>'It still does not work',priority:s=>'Set the priority to '+s.value.toLowerCase(),extent:s=>s.partly?'It still works in part':'It does not work at all',note:()=>'Added',closed:()=>'Closed it',merged:()=>'Joined it with another incident',learned:s=>'Suggested for “'+s.name+'”'}
const incidentBy=s=>s.agent||personName(s.by,'Somebody')
const reportable=(d,o)=>{let c=o.category;while(c){if(c==='Business service')return true;c=d.class[c]?.parent}return false}
const hasIt=r=>r.has.waits?r.has.says:r.has.says.startsWith('Has it now')?r.has.name+' has it':r.has.name+' · '+r.has.says.toLowerCase()
function incidentsView(root,focus){
 if(focus?.record)return incidentView(root,focus.record)
 if(focus?.report!==undefined)return reportView(root,focus.report,focus.said)
 return incidentList(root)
}
async function incidentList(root){
 const wait=add(root,'p','Loading…','wait');wait.setAttribute('role','status')
 let d;try{d=await api('/incidents')}catch(e){return failed(wait,e,()=>{root.replaceChildren();return incidentList(root)})}
 if(!root.isConnected)return
 wait.remove();if(!visiting())button(add(root,'div','','tools'),'Report what does not work',()=>show('Incidents',{report:''}),'primary')
 const open=d.incidents.filter(r=>!r.closed),done=d.incidents.filter(r=>r.closed)
 const list=(box,rows)=>{const all=add(box,'div','','panel');for(const r of rows){
  const b=button(all,'',()=>show('Incidents',{record:r.id}),'item');add(b,'strong',r.said)
  if(!r.closed&&r.priority.value==='High')add(b,'span',r.priority.value,'tag')
  add(b,'small',[r.service?.name||'Nobody knows which service',r.closed?'closed '+date(r.moved):hasIt(r)+' · since '+date(r.since)].join(' · '))}}
 const now=add(root,'section');add(now,'h2',open.length?'Open · '+open.length:'Nothing is reported');if(open.length)list(now,open);else add(now,'p','When something does not work, one sentence is enough.')
 if(done.length){const past=add(root,'section');add(past,'h2','Closed in the last 30 days');list(past,done)}
}
// Three fields, and two of them are filled in already.
async function reportView(root,service,words=''){
 $('main>h1').textContent='What does not work?';$('main>.about')?.remove()
 const form=add(root,'form','','report'),label=(text,tag)=>add(add(form,'label',text),tag)
 const said=label('Say it in your own words','textarea');said.rows=3;said.maxLength=1000;said.value=words
 const which=label('What is it about','select'),why=add(which.parentElement,'small');add(which,'option','I do not know').value='';why.setAttribute('role','status')
 const same=add(form,'div');same.setAttribute('role','status')
 const when=add(form,'fieldset');add(when,'legend','Since when');const chips=add(when,'div','','chips');let since=null,touched=!!service,turn=0
 const morning=measure.moment(measure.today()+'T08:00'),times=[['Just now',()=>null],['An hour ago',()=>new Date(Date.now()-36e5).toISOString()]]
 if(Date.parse(morning)<Date.now()-36e5)times.push(['This morning',()=>morning])
 const other=add(add(when,'label','Another time'),'input');other.type='datetime-local';other.parentElement.hidden=true
 const choose=(b,run)=>{for(const x of chips.children)x.setAttribute('aria-pressed',String(x===b));other.parentElement.hidden=!!run;since=run?run():null;if(!run)other.focus()}
 for(const [text,run] of [...times,['Another time',null]]){const b=button(chips,text,()=>choose(b,run),'chip');b.type='button';b.setAttribute('aria-pressed',String(text==='Just now'))}
 const wrong=add(form,'p');wrong.setAttribute('role','alert')
 const bar=add(form,'div','','tools'),send=button(bar,'Send',()=>go(),'primary');send.type='button';button(bar,'Cancel',()=>show('Incidents')).type='button'
 async function go(id=null){
  if(missing([said]))return
  if(!other.parentElement.hidden){since=measure.moment(other.value);if(!since){wrong.textContent='Choose a day and a time.';other.focus();return}}
  try{const made=await api('/incidents',{said:said.value.trim(),service:which.value,since,same:id});await countTasks();show('Incidents',{record:made.id})}catch(e){wrong.textContent=e.message}
 }
 // The words name the service. What the person chose is never changed again.
 async function look(){
  const mine=++turn;let d;try{d=await api('/incidents/look',{said:said.value,service:touched?which.value:''})}catch(e){if(which.options.length<2)wrong.textContent=e.message;return}
  if(mine!==turn||!root.isConnected)return
  // What the person may use comes first. The rest stays, because nobody may have written it down, or getting in is what does not work.
  if(which.options.length<2){
   const mine=d.services.filter(s=>s.mine),rest=d.services.filter(s=>!s.mine)
   for(const [title,rows] of mine.length&&rest.length?[['Services you may use',mine],['Other services',rest]]:[['',d.services]]){const to=title?add(which,'optgroup'):which;if(title)to.label=title;for(const s of rows)add(to,'option',s.name).value=s.id}
  }
  if(!touched||which.value===''&&service){which.value=d.service||'';why.textContent=!touched&&d.service?'Suggested from your words. Change it if it is wrong.':''}
  same.replaceChildren();if(!d.open.length||!which.value)return
  const box=add(same,'div','','guidance');add(box,'strong','Is it one of these?')
  for(const r of d.open){const row=add(box,'p',(r.said?'“'+r.said+'”':'Somebody reported something about this')+' · since '+date(r.since)+(r.cause?' · the cause is '+r.cause:''));button(add(box,'div','','tools'),'Yes, I have this too',()=>go(r.id)).type='button'}
 }
 which.onchange=()=>{touched=!!which.value;why.textContent='';look()}
 let soon;said.oninput=()=>{clearTimeout(soon);if(!touched)soon=setTimeout(look,500)}
 await look();if(service){which.value=service;await look()}
 said.focus()
}
async function incidentView(root,id,note='',tries=0){
 const wait=add(root,'p',note||'Loading…',note?'good':'wait');wait.setAttribute('role','status')
 let r;try{r=await api('/incidents/'+encodeURIComponent(id))}catch(e){return failed(wait,e,()=>{root.replaceChildren();return incidentView(root,id)})}
 if(!root.isConnected)return
 if(!note)wait.remove()
 const again=(text='',n=0)=>{root.replaceChildren();return incidentView(root,id,text,n)}
 const heading=$('main>h1');heading.textContent=r.said.length>90?r.said.slice(0,88)+'…':r.said;$('main>.about')?.remove()
 // The way back stands above the title, so the tabs would say it twice.
 $('main>.pages')?.remove()
 if(!$('main>.crumb'))heading.before(button(main,'← Incidents',()=>show('Incidents'),'quiet crumb'))
 add(root,'p',[r.service?.name||'Nobody knows yet which service',r.you?'reported by you':'reported by '+personName(r.reporter,'somebody')+(r.reports>1?' and '+(r.reports-1)+' more':''),'since '+date(r.since)].join(' · '),'lead')
 const alert=add(root,'p');alert.setAttribute('role','alert')
 const step=async(kind,more={},text='Saved.')=>{alert.textContent='';try{await api('/incidents/'+r.id+'/step',{seen:r.step,kind,...more});await countTasks();await again(text)}catch(e){alert.textContent=e.message;alert.scrollIntoView({block:'nearest'})}}
 // Who has it now.
 const at=add(root,'ol','','levels');for(const l of r.levels){
  const now=r.has.level===l.level,li=add(at,'li','',now?'here':'');if(now)li.setAttribute('aria-current','step')
  add(li,'small','Level '+l.level+' · '+LEVEL[l.level]);add(li,'strong',l.name||(l.level===1?'Nobody is set':'None recorded'));add(li,'span',now?r.has.says:l.level===1&&r.handed?'Handed over':'')}
 if(r.has.waits||r.closed)add(root,'p',r.closed||(r.has.says+'.'),'tag')
 // A sentence, asked in the same place.
 const write=(box,label,send,run,{value='',must=true}={})=>{const f=add(box,'div','','write'),t=add(add(f,'label',label),'textarea');t.rows=2;t.maxLength=1000;t.value=value;button(add(f,'div','','tools'),send,()=>{if(must&&missing([t]))return;return run(t.value.trim())});return t}
 const opens=(bar,text,box,fill)=>{const b=button(bar,text,()=>{const on=box.dataset.open!==text;box.replaceChildren();box.dataset.open=on?text:'';for(const x of bar.children)if(x.hasAttribute('aria-expanded'))x.setAttribute('aria-expanded',String(on&&x===b));if(on){fill(box);box.querySelector('textarea,select')?.focus()}});b.setAttribute('aria-expanded','false');return b}
 const next=(title,text='')=>{const box=add(root,'section','','next');add(box,'h2',title);if(text)add(box,'p',text);return box}
 let main_=false;const lead=()=>main_?'':(main_=true,'primary')
 const more=[]
 if(r.you&&!r.closed){
  if(r.asked){const box=next('A question for you',r.asked);write(box,'Your answer','Answer',said=>step('answered',{said},'Thank you. '+r.contact+' reads it.'))}
  if(r.works&&!r.confirmed){const bar=add(next('Does it work again?',r.repaired?'It is repaired.':'It works in another way for now, and the repair goes on.'),'div','','tools');button(bar,'Yes, it works',()=>step('confirmed',{},'Thank you.'),lead());button(bar,'No, still the same',()=>step('still',{},r.contact+' looks at it again.'))}
  else if(!r.helper){const box=next(r.works?'It works again':r.asked?'Or does it work again?':'You have nothing to do',r.works?'The repair is still open.':'Your contact is '+r.contact+'.'),bar=add(box,'div','','tools'),place=add(box,'div')
   if(!r.works)button(bar,'It works again',()=>step('confirmed',{},'Thank you.'));opens(bar,'Say more',place,b=>write(b,'What else did you see','Send',said=>step('note',{said})))}
 }
 if(r.helper&&!r.closed){helperPart();if(!r.works&&r.may_use&&(r.may_use.groups.length||r.may_use.unknown.length))affected(add(root,'section'),r.may_use,'h2')}
 if(r.helper&&r.works&&!r.steps.some(s=>s.kind==='learned')&&r.closed&&!r.into){
  const box=next('What should the next person know?','One sentence goes as a suggestion to who keeps the article. Leave it out if this happens only once.')
  const tried=r.steps.filter(s=>s.kind==='tried'&&s.helped).at(-1);write(box,'What was it, and what helped','Suggest it',async said=>{alert.textContent='';try{const x=await api('/incidents/'+r.id+'/lesson',{said});await countTasks();await again('Suggested for “'+x.name+'”.')}catch(e){alert.textContent=e.message}},{value:tried&&(r.cause?.name||r.service?.name)?(r.cause||r.service).name+': '+(tried.said||tried.name)+'.':''})}
 function helperPart(){
  if(!r.sure){const bar=add(next('Is it about '+r.service.name+'?','An assistant named this service. Nobody confirmed it yet.'),'div','','tools');button(bar,'Yes',()=>step('service',{item:r.service.id}),lead())}
  if(r.works){const box=next(r.repaired?'It is repaired':'It works again, but is it repaired?',r.repaired?'It is closed when '+personName(r.reporter,'who reported it')+' says that it works.':'It stays with you until somebody says that it is repaired.'),bar=add(box,'div','','tools');if(!r.repaired)button(bar,'It is repaired',()=>step('repaired',{},'Saved.'),lead())}
  // What it most likely is, why, and what nobody looked at.
  if(!r.cause&&!r.works){
   const hint=r.maybe||r.likely[0],box=next(hint?'Most likely: '+hint.name:'What is broken?')
   const rows=(r.seen?.rows||[]).filter(x=>hint&&x.item===hint.id)
   if(r.maybe)add(box,'p','First help suggests it.')
   for(const x of rows)add(box,'p','Because '+x.tool+' says: '+x.says+(x.since?', since '+date(x.since):'')+'.')
   if(!hint)add(box,'p',r.seen?(r.seen.asked.length?'No tool says that something is silent. ':'No connected tool could be asked. ')+'Look yourself, and choose it here.':'Rooksaga is asking the connected tools.')
   const bar=add(box,'div','','tools'),place=add(box,'div');if(hint)button(bar,'Yes, that is the cause',()=>step('cause',{item:hint.id},'Saved. The ways to repair it are below.'),lead())
   opens(bar,hint?'It is something else':'Choose the cause',place,b=>{const s=add(add(b,'label','What is broken'),'select');add(s,'option','Choose').value='';for(const c of r.choices)add(s,'option',c.name).value=c.id;button(add(b,'div','','tools'),'Save',()=>s.value?step('cause',{item:s.value},'Saved. The ways to repair it are below.'):s.focus())})
  }
  if(!r.repaired)waysPart()
  if(r.has.level===1){const box=next('Hand it over',(r.levels[1].name||'The administrators')+' gets it with everything that was seen and tried.');write(box,'What should they know','Hand it over',said=>step('handed',{said},'Handed over.'))}
  else if(!r.handed&&r.has.level===2)button(add(root,'div','','tools'),'I take it',()=>step('took',{},'You have it now.'))
  if(r.has.name&&r.has.level===3){const bar=add(next(r.has.name+' has it now','You keep it until they answer.'),'div','','tools');button(bar,'They answered',()=>step('returned'),lead())}
  // What is needed now and then.
  const box=add(root,'details','','next');add(box,'summary','Ask, change or close it');const bar=add(box,'div','','tools'),place=add(box,'div')
  opens(bar,'Ask who reported it',place,b=>write(b,'Your question','Ask',said=>step('asked',{said},'Asked. You get it back with the answer.')))
  opens(bar,'Tell who reported it',place,b=>write(b,'How it goes','Send',said=>step('said',{said})))
  opens(bar,'Change the priority',place,b=>{const s=add(add(b,'label','Priority'),'select');for(const v of ['High','Normal','Low'])add(s,'option',v).value=v;s.value=r.priority.value;write(b,'Why','Save',said=>step('priority',{value:s.value,said}))})
  button(bar,r.partly?'It does not work at all':'It still works in part',()=>step('extent',{partly:!r.partly}))
  if(r.cause)opens(bar,'The cause is something else',place,b=>{const s=add(add(b,'label','What is broken'),'select');for(const c of r.choices)add(s,'option',c.name).value=c.id;button(add(b,'div','','tools'),'Save',()=>step('cause',{item:s.value}))})
  opens(bar,'It is about another service',place,async b=>{const s=add(add(b,'label','Business service'),'select');const d=await api('/incidents/look',{});for(const c of d.services)add(s,'option',c.name).value=c.id;s.value=r.service?.id||d.services[0]?.id||'';button(add(b,'div','','tools'),'Save',()=>step('service',{item:s.value}))})
  opens(bar,'Add a note',place,b=>write(b,'Note','Save',said=>step('note',{said})))
  opens(bar,'Close it',place,b=>write(b,'Why is there nothing left to do','Close it',said=>step('closed',{said},'Closed.')))
  for(const s of r.same)button(add(box,'p','“'+s.said+'” has the same cause. '),'It is the same incident',()=>step('merged',{into:s.id}))
 }
 function waysPart(){
  const box=next(r.works?'Ways to repair it':'Get it working again')
  drawAt('incident-ways',box,r)
  if(!r.ways.length)add(box,'p','No article, spare device or contract is recorded for it.')
  const list=add(box,'ol','','fixes');if(!r.ways.length)list.remove()
  for(const w of r.ways){const li=add(list,'li'),text=add(li,'div');add(text,'strong',w.says);if(w.note)add(text,'small',w.note)
   if(w.kind==='article')articleHere(text,{title:w.name,article:w.ref})
   else button(text,w.name,()=>show('Inventory',w.kind==='asset'?'Assets':'Contracts',w.ref),'quiet')
   if(w.tried)add(li,'span',w.helped?'It helped':'Tried, did not help',w.helped?'good':'')
   else{const bar=add(li,'div','','tools');if(w.kind==='contract'){if(!r.provider&&r.has.level!==3)button(bar,'I reported it',()=>step('reported',{way:w.key},'Saved. '+w.provider+' has it now.'))}else button(bar,'It helped',()=>repairedToo(li,{way:w.key}));if(w.kind!=='contract')button(bar,'It did not help',()=>step('tried',{way:w.key}))}}
  const bar=add(box,'div','','tools'),place=add(box,'div')
  opens(bar,'Something else helped',place,b=>write(b,'What helped','Next',said=>repairedToo(b,{said})))
  opens(bar,'I tried something else',place,b=>write(b,'What did not help','Save',said=>step('tried',{said})))
 }
 // Working again and being repaired are two things.
 function repairedToo(box,what){
  box.querySelector('.write')?.remove();for(const b of box.querySelectorAll('.tools'))b.remove()
  const q=add(box,'div','','write');add(q,'strong','Is it repaired, too?');const bar=add(q,'div','','tools');button(bar,'Yes, it is repaired',()=>step('tried',{...what,helped:true,repaired:true},'Good.'));button(bar,'No, it only works again',()=>step('tried',{...what,helped:true},'Good. The repair stays open.'));bar.firstChild.focus()}
 const cols=add(root,'div','','answers'),known=add(cols,'section','','known');add(known,'h2','What is known')
 const dl=add(known,'dl'),fact=(k,v,go)=>{add(dl,'dt',k);const dd=add(dl,'dd');if(go)button(dd,v,go,'quiet');else dd.textContent=v;return dd}
 if(r.service)fact('Service',r.service.name,()=>show('Inventory','Services',r.service.id));else fact('Service','Nobody knows it yet')
 if(r.cause)fact('Cause',r.cause.name,()=>show('Inventory','Items',r.cause.id));else fact('Cause','Not known yet')
 add(fact('Priority',r.priority.value),'small',(r.priority.by?personName(r.priority.by,'Somebody')+' set it: ':'')+r.priority.why,'block')
 add(fact('Since',date(r.since)),'small','as reported','block')
 add(known,'h3','What the tools said then')
 if(!r.seen&&Date.now()-Date.parse(r.recorded_at)>18e4)add(known,'p','The tools were not asked at that moment.')
 else if(!r.seen){add(known,'p','Rooksaga is asking the connected tools.','wait');if(tries<15)setTimeout(()=>{if(root.isConnected&&!alert.textContent&&![...root.querySelectorAll('textarea')].some(t=>t.value)&&!root.contains(document.activeElement))again('',tries+1)},2500)}
 else{
  const bad=r.seen.rows.filter(x=>x.state!=='working'),good=r.seen.rows.length-bad.length
  for(const x of bad)add(add(known,'p',x.name+' · '+x.says+(x.since?' · since '+date(x.since):'')+(x.planned?' · as planned':'')),'small','from '+x.tool,'block')
  if(good)add(known,'p',good+(good===1?' part answered':' parts answered')+' as it should.');if(!r.seen.rows.length)add(known,'p',r.seen.asked.length?'The tools said nothing about it.':'No connected tool could be asked.')
  if(r.seen.failed.length)add(known,'p','Did not answer: '+r.seen.failed.join(', ')+'.','tag')
  add(known,'h3','Changed in the seven days before');if(!r.seen.changed.length)add(known,'p','Nothing that is recorded.')
  for(const c of r.seen.changed)button(add(known,'p',date(c.on)+' · '),c.name,()=>show('Inventory','Items',c.item),'quiet')
 }
 const story=add(cols,'section','','hit');add(story,'h2','How it went');const ol=add(story,'ol','','went')
 const first=add(ol,'li');add(first,'small',date(r.recorded_at)+' · '+personName(r.reporter,'Somebody'));add(first,'span','Reported it')
 for(const s of r.steps){const li=add(ol,'li');add(li,'small',date(s.at)+' · '+incidentBy(s)+(s.via&&!s.agent?' through '+s.via:''));add(li,'span',stepWords[s.kind]?.(s)||s.kind);if(s.said)add(li,'q',s.said);if(s.record)button(li,'What was tried there',()=>show('Incidents',{record:s.record}),'quiet')}
 if(r.into)button(add(root,'div','','tools'),'Open the other incident',()=>show('Incidents',{record:r.into}),'primary')
 if(r.closed&&(r.helper||r.you)&&!r.into){const box=add(root,'details');add(box,'summary','Add something later');add(box,'p','A closed incident cannot be changed. You can only add to it.');if(r.helper)write(box,'Note','Add',said=>step('note',{said}))}
}
