// Backup as a service: what is left if something goes wrong, promise beside proof, and the offerings that promise it.
// "seen" is less than "kept": only a copy that was checked keeps a promise.
const KEPTSAYS={kept:['Kept','good'],seen:['Copy seen, not checked','tag'],broken:['Not kept','bad'],unknown:['Nobody can say','tag'],waiting:['Not yet',''],accepted:['Accepted','']}
const FATES={back:['Should come back','good'],maybe:['May come back','tag'],lost:['Lost, against the promise','bad'],fair:['Lost, and nobody promised otherwise',''],calm:['Not touched',''],bare:['Lives on without a copy','tag']}
// How sure a copy is. The line on the page is drawn the same way.
const COPYSURE={tool:'A tool saw it',looked:'Somebody looked',told:'Written down, nobody looked lately'}
function proofTable(box,rows,more){
 if(!rows.length)return
 const list=add(box,'ul','','proof')
 for(const p of rows){
  const li=add(list,'li'),[text,cls]=KEPTSAYS[p.status];add(li,'strong',p.promise);add(li,'span',text,cls||'fine');add(li,'small',[p.says+(p.at?', '+(p.who==='A person'?measure.day(p.at.slice(0,10)):date(p.at)):''),p.who&&p.who+' says so'].filter(Boolean).join(' · '));more?.(li,p)
 }
}
// One question, three answers. The answer chooses the offering.
function goneFor(box,answers,now,save,name){
 const row=add(box,'div','','answerrow'),wrong=add(box,'small','','tag');row.setAttribute('role','group');row.setAttribute('aria-label','What if '+name+' is gone for good?');wrong.setAttribute('role','alert');wrong.hidden=true
 for(const [value,text] of Object.entries(answers)){
  const b=button(row,text,async()=>{for(const x of row.children)x.disabled=true;try{await api('/backups/answer',save(value));wrong.hidden=true;for(const x of row.children)x.setAttribute('aria-pressed',x===b)
   row.dispatchEvent(new CustomEvent('answered',{detail:value}))}catch(e){wrong.hidden=false;wrong.textContent=e.message}for(const x of row.children)x.disabled=false})
  b.setAttribute('aria-pressed',String(now===value))
 }
 return row
}
// The picture: one line for what lives and is copied the same way. t: what the page of the backups lends, such as its panels.
function leftPicture(body,d,t){
 const box=add(body,'section');add(box,'h2','What is left if something goes wrong?')
 if(!d.lines.length){nothing(box,'Nothing is protected yet. Record a machine or data that must not get lost, and it stands here.');return box}
 const say=add(box,'p','','verdictline'),picks=add(box,'div','','goes'),net=add(box,'div','','net');say.setAttribute('role','status');picks.setAttribute('role','group');picks.setAttribute('aria-label','What goes wrong')
 let now=d.cases.at(-1);const offers=Object.fromEntries(d.offers.map(o=>[o.record,o])),drawn=[]
 const heads=add(net,'div','','wayhead');for(const h of ['Where it lives','Copy in the same place','Copy somewhere else'])add(heads,'span',h);heads.setAttribute('aria-hidden','true')
 for(const r of d.lines){
  const el=add(net,'details'),sum=add(el,'summary'),name=add(sum,'span','','wayname');add(name,'strong',r.name);add(name,'small',offers[r.offering]?.name||'No promise yet');el.dataset.status=r.status;if(r.status!=='open')add(name,'small',{kept:'Promise kept',seen:'Copy seen, not checked',broken:'Promise not kept'}[r.status]||'Nobody can say whether it is kept',KEPTSAYS[r.status][1])
  const line=add(sum,'span','','stations'),stop=(cls,text,sr)=>{const s=add(line,'span','','halt '+cls.split(' ').filter(Boolean).map(c=>'is-'+c).join(' '));add(s,'i');add(s,'span',text,'cap');if(sr)add(s,'span',sr,'sr')}
  stop('home',r.way.home,'')
  for(const at of ['near','far']){
   const c=r.way[at],miss=r.way[at+'_missing']
   if(c)stop(c.how+(c.together?' same':'')+(at==='far'&&!r.way.near?' long':''),c.name+(c.at?', '+measure.day(c.at.slice(0,10)):''),COPYSURE[c.how]+(c.together?'. It falls together with the original':''))
   else if(miss)stop('miss'+(at==='far'&&!r.way.near&&!r.way.near_missing?' long':''),'Promised and missing');else if(at==='near'&&(r.way.far||r.way.far_missing))stop('pass','');else stop('none','Not promised')
  }
  const end=add(sum,'span','','fate');drawn.push(()=>{const f=r.fates[now.id],[text,cls]=FATES[f.kind];end.className='fate '+cls;end.textContent=text+(f.source&&f.kind!=='calm'?' from '+f.source:'')+(f.at&&f.kind!=='calm'?', as of '+(f.looked?measure.day(f.at.slice(0,10)):date(f.at)):'')})
  el.ontoggle=()=>{
   if(!el.open||el.loaded)return
   el.loaded=true;if(r.oldest)add(el,'p','The oldest copy decides. It is the one of '+r.oldest+'.')
   if(r.status==='open'&&r.items.length>1)add(el,'p','Nobody said yet what may be lost here. The questions stand below.')
   proofTable(el,r.promises,(li,p)=>{
    if(!d.manager||d.suggested)return
    if(p.status==='broken')button(li,'Accept it',()=>t.accept(r,p),'quiet');if(p.status==='accepted')button(li,'It counts again',()=>t.again('/backups/accept',{items:r.items.map(i=>i.item),promise:p.kind,reason:''},'This promise counts again.'),'quiet')
   })
   if(d.manager&&r.items.length===1){const i=r.items[0];add(el,'h4','What if it is gone for good?');goneFor(el,d.answers,i.said&&!i.because?i.level:'',answer=>({items:[i.item],answer}),i.name).addEventListener('answered',()=>t.redraw('Saved.'))}
   const told=['near','far'].map(k=>r.way[k]).filter(c=>c?.record&&!c.together),row=add(el,'div','','tools')
   if(d.can_look)for(const c of told)button(row,'I looked, the copy on '+c.name+' is there',()=>t.looked(c))
   if(d.manager&&r.items.length===1)button(row,'Write down a copy',()=>t.copy({target:r.items[0].item}))
   if(r.items.length===1){const i=r.items[0];button(row,'Open '+i.name,()=>show('Inventory','Items',i.item));for(const s of [i.because&&'“'+d.answers[i.level]+'”, because of '+i.because+'.',...i.says].filter(Boolean))row.before(Object.assign(document.createElement('p'),{textContent:s}));return}
   const all=add(el,'ul','','plain');for(const i of r.items){const li=add(all,'li');button(li,i.name,()=>show('Inventory','Items',i.item),'quiet');const why=[i.because&&'because of '+i.because,...i.says].filter(Boolean).join(' · ');if(why)add(li,'small',why)}
  }
 }
 const draw=()=>{say.textContent=now.headline;for(const [i,b] of [...picks.children].entries())b.setAttribute('aria-pressed',String(d.cases[i]===now));for(const f of drawn)f()}
 for(const c of d.cases)button(picks,c.title,()=>{now=c;draw()})
 draw();const legend=add(box,'ul','','waylegend');for(const [cls,text] of [['tool','A tool saw the copy'],['looked','Somebody looked'],['told','Written down, nobody looked lately'],['miss','Promised and missing']]){const li=add(legend,'li');add(li,'i','','is-'+cls);li.append(text)}
 return box
}
// The first line on the page of the service: how many are protected as promised, and the way to those that are not.
function keptFirst(body,d){
 const c=d.counts,gaps=c.promised-c.kept-c.seen,box=add(body,'section','','keptfirst'),row=()=>box.querySelector('.tools')||add(box,'div','','tools')
 add(box,'h2','What it protects');add(box,'p',c.promised?c.kept+' of '+c.promised+(c.kept===1&&c.promised===1?' is':' are')+' protected as promised.':'Nothing is promised yet.','safe top '+(c.promised&&c.kept===c.promised?'is-good':gaps>0?'is-bad':'is-seen'))
 const more=[c.seen&&c.seen+(c.kept?' more':'')+(c.seen===1?' has a copy':' have a copy')+' that nobody checked.',c.all>c.promised&&(c.all-c.promised)+(c.all-c.promised===1?' has':' have')+' no promise yet, because nobody said what may be lost.'].filter(Boolean);if(more.length)add(box,'p',more.join(' '))
 const go=el=>{if(!el)return;el.open=true;el.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});el.querySelector('summary')?.focus({preventScroll:true})}
 if(gaps>0)button(row(),gaps===1?'See the gap':'See the '+gaps+' gaps',()=>{const all=[...body.querySelectorAll('.net>[data-status=broken],.net>[data-status=unknown]')];for(const el of all)el.open=true;go(all[0])})
 if(d.manager&&d.open.length)button(row(),d.open.length===1?'Answer one question':'Answer '+d.open.length+' questions',()=>go(body.querySelector('.openanswers')))
}
// Which service keeps the copies, and what its offerings promise.
function offeringsPart(body,d,t,service){
 const box=add(body,'section');add(box,'h2',d.suggested?'What can be promised':'What is promised')
 if(d.suggested)add(box,'p','Two offerings are suggested. The answer to “What if it is gone for good?” chooses one of them, and you can change both later.')
 for(const o of d.offers){
  const el=add(box,'article');add(el,'h3',o.name);const list=add(el,'ul');for(const w of o.words)add(list,'li',w)
  if(!d.suggested)add(el,'p',o.count?o.kept+' of '+o.count+(o.count===1?' is':' are')+' protected as promised.'+(o.seen?' '+o.seen+(o.kept?' more':'')+(o.seen===1?' has':' have')+' a copy that nobody checked.':''):'Nothing uses it yet.',o.count&&o.kept===o.count?'good':'')
  if(o.restored&&!d.suggested)proofTable(el,[o.restored])
  if(o.suits)add(el,'small','For what gets the answer “'+d.answers[o.suits]+'”.')
  if(d.manager&&!d.suggested)button(add(el,'div','','tools'),'Change it',()=>t.offering(o))
 }
 if(d.suggested&&d.manager)t.start(add(box,'div'))
 if(d.manager&&!d.suggested&&service){const row=add(box,'div','','tools');button(row,'Add an offering',()=>t.offering({service,record:null,revision:0,name:'',suits:'',hours:168,device:true,place:false,days:null,months:null}));button(row,'It keeps no copies any more',t.stop,'quiet')}
 return box
}
// What nobody answered yet. One press is one answer, as for the question how long a service can be missing.
function openAnswers(body,d,t){
 if(!d.manager||!d.open.length)return
 const box=add(body,'details','','invbox openanswers'),head=add(box,'summary');let left=d.open.length;const title=()=>head.textContent=left?'What if it is gone for good? · '+left+' open':'What if it is gone for good? · all answered';title()
 add(box,'p','Your answer decides what is promised. Until then nothing is, and nobody gets a task.'+(d.open.some(i=>i.covers.length)?' One answer for a service counts for everything behind it.':''));const list=add(box,'ul','','howlong')
 for(const i of d.open){const li=add(list,'li'),what=add(li,'div');add(what,'strong',i.name);if(i.covers.length)add(what,'small','Decides for '+i.covers.slice(0,4).join(', ')+(i.covers.length>4?' and '+(i.covers.length-4)+' more':''),'block');let counted=false,ticks=[]
  // Machines that no service needs are one question. Who wants another answer for one of them unticks it.
  if(i.items.length>1){add(what,'small','Untick what needs another answer. It is asked again.','block');const all=add(what,'div','','ticks');ticks=i.items.map(x=>{const l=add(all,'label','','tick'),b=add(l,'input');b.type='checkbox';b.checked=true;b.value=x.item;add(l,'span',x.name);return b})}
  goneFor(li,d.answers,'',answer=>{const items=ticks.length?ticks.filter(b=>b.checked).map(b=>b.value):[i.items[0].item];if(!items.length)throw Error('Tick at least one.');return {items,answer}},i.name).addEventListener('answered',()=>{if(ticks.length)return t.redraw('Saved.');if(!counted){counted=true;left--;title()}})}
}
// The card on the page of one CI. The answer stands first: what a copy survives. Then how far the proof goes, and the question.
async function backupCard(box,id,name,done){
 let d,c;try{[d,c]=await Promise.all(['promises','item'].map(x=>api('/backups/'+x+'/'+encodeURIComponent(id))))}catch(e){add(box,'p',e.message);return}
 if(!box.isConnected||!c.status)return
 const [text,cls]=BACKUPSAYS[c.status],last=add(document.createElement('div'),'div','','tools')
 const ask=()=>{if(d.manager){add(box,'h4','What if it is gone for good?');goneFor(box,d.answers,d.answer,answer=>({items:[id],answer}),name).addEventListener('answered',()=>done('Saved.'))}else if(d.answered)add(box,'p','If it is gone for good: '+d.answers[d.level])}
 const back=()=>{if(d.manager&&d.answer)button(add(box,'div','','tools'),'Take this answer back',async()=>{try{await api('/backups/answer',{items:[id],answer:''});done('Saved.')}catch(e){add(box,'p',e.message,'bad')}},'quiet flush')}
 // A service has no copy of its own. Its answer counts for everything behind it.
 if(d.behind.length){
  ask();add(box,'p',(d.answered?'The answer counts':'One answer counts')+' for everything that this service stands on:');const list=add(box,'ul','','plain')
  for(const x of d.behind){const li=add(list,'li');button(li,x.name,()=>show('Inventory','Items',x.item),'quiet flush');if(x.own)add(li,'small','It has an answer of its own: “'+d.answers[x.own]+'”')}
  back();return d.answered?d.answers[d.level]:'No answer yet'
 }
 if(d.ask||d.offering||c.copies.length){
  for(const [i,v] of d.verdict.entries()){const p=add(box,'p',v.text+'.','safe'+(i?'':' top')+(v.kind?' is-'+v.kind:''));if(v.why)add(p,'small',v.why)}
  if(d.inside)add(box,'p','It is copied together with '+d.inside.name+'.')
  for(const s of d.notes)add(box,'p',s.text,s.level==='gap'?'bad':'')
  if(d.steps.length){const list=add(box,'ul','','proof');for(const s of d.steps){const li=add(list,'li');add(li,'strong',s.title);add(li,'span',s.done?'Yes':s.bad?'No':'Not yet',s.done?'good':s.bad?'bad':'tag');const says=[s.says,s.at&&(s.id==='seen'?date(s.at):measure.day(s.at.slice(0,10)))].filter(Boolean).join(', ');if(says)add(li,'small',says)}}
  if(c.when)add(box,'small','Planned: '+c.when)
  ask()
  if(d.because)add(box,'p','“'+d.answers[d.level]+'”, because of '+d.because+'.'+(d.manager?' An answer here comes first.':''))
  if(d.heard)add(box,'p',d.heard.more?d.heard.name+' got the answer “'+d.answers[d.heard.answer]+'”. That is more than the answer here, and the answer here counts.':'Without the answer here, the one of '+d.heard.name+' counts: “'+d.answers[d.heard.answer]+'”.',d.heard.more?'tag':'')
  back()
  if(d.level==='again'&&c.copies.length)add(box,'p','No copy is promised, on purpose.')
  if(!d.offering&&!d.answered)add(box,'p','No promise yet. '+(d.manager?'Your answer decides what is promised.':'Nobody answered this question.'))
  if(d.offering&&d.suggested){add(box,'p','This answer asks for the promise “'+d.offering.name+'”.'+(d.manager?' Next, say which service makes your copies.':' No service makes it yet.'));if(d.manager)button(last,'Set up the backup service',()=>show('Inventory','Backups','setup'))}
  else if(d.offering){
   add(box,'h4',d.offering.service_name+' promises “'+d.offering.name+'”');proofTable(box,d.promises.map(p=>['kept','seen'].includes(p.status)||d.verdict.some(v=>v.why===p.says+'.')?{...p,says:'',at:null,who:''}:p))
   if(d.offers.length>2||d.chosen){const el=add(add(box,'label','Offering'),'select');add(el,'option','The one that fits the answer').value='';for(const o of d.offers)add(el,'option',o.service_name+' · '+o.name).value=o.record;el.value=d.chosen?d.offering.record:'';el.disabled=!d.manager;el.onchange=async()=>{try{await api('/backups/choose',{item:id,offering:el.value||null});done('Saved.')}catch(e){add(box,'p',e.message,'bad')}}}
   button(last,'Everything that this service protects',()=>show('Inventory','Services',d.offering.service))
  }
  // One copy stands above already. Several are a list of their own.
  const says=x=>[x.again&&'Copied again from '+x.again,x.by==='tool'?'A tool sees it':'Written down by a person',x.every].filter(Boolean).join(' · ')
  if(c.copies.length>1){const all=add(box,'details');add(all,'summary','All copies · '+c.copies.length);for(const x of c.copies)if(x.store){const b=button(all,'',()=>show('Inventory','Items',x.store),'item');add(b,'strong','On '+x.name);add(b,'small',says(x))}else add(all,'p','On '+x.name+' · '+says(x))}
  else if(c.copies[0]?.store)button(last,'Open '+c.copies[0].name,()=>show('Inventory','Items',c.copies[0].store))
  if(d.inside)button(last,'Open '+d.inside.name,()=>show('Inventory','Items',d.inside.item))
 }else add(box,'p',text,cls)
 if(d.manager&&c.status!=='not needed'&&!last.textContent.includes('Set up'))button(last,'All backups',()=>show('Inventory','Backups'))
 if(last.children.length)box.append(last)
 return c.good&&['ok','waiting','on purpose'].includes(c.status)?'Last backup '+date(c.good):text
}
// The service that was switched on a moment ago. Its page says so once.
let backupStarted=''
// The part of the page of a service that is there only if it keeps copies.
async function keepsCopies(section,fold,inventory,id,again){
 let d;try{d=await api('/backups/keeps')}catch{return}
 if(!section.isConnected)return
 if(d.services.some(s=>s.item===id)){fold.hidden=true;const note=backupStarted===id?'“'+inventory.item[id].name+'” keeps your copies now. Your backups themselves did not change.':'';backupStarted='';return backupsView(section,inventory,'',note,id)}
 if(!d.manager)return
 fold.hidden=false;add(fold,'p','Does this service copy the data of other things, so that it can be brought back? Then Rooksaga shows what it promises and whether that is kept.')
 const wrong=add(fold,'p','','bad');wrong.setAttribute('role','alert');button(add(fold,'div','','tools'),'Let this service keep the copies',async()=>{try{await api('/backups/keeps',{service:id,on:true});backupStarted=id;again('')}catch(e){wrong.textContent=e.message}})
}
// The earlier address of the page Backups. It leads to the service as soon as there is one.
async function backupsDoor(root,inventory,opened){
 let d;try{d=await api('/backups/keeps')}catch(e){failed(root,e);return}
 if(!root.isConnected)return
 return d.services.length?show('Inventory','Services',d.services[0].item):backupsView(root,inventory,opened)
}
