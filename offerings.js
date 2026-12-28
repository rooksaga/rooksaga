// Backup as a service: what is left if something goes wrong, promise beside proof, and the offerings that promise it.
const KEPTSAYS={kept:['Kept',''],broken:['Not kept','bad'],unknown:['Nobody can say','tag'],waiting:['Not yet',''],accepted:['Accepted','']}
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
  const el=add(net,'details'),sum=add(el,'summary'),name=add(sum,'span','','wayname');add(name,'strong',r.name);add(name,'small',offers[r.offering]?.name||'');const state=KEPTSAYS[r.status];add(name,'small',r.status==='kept'?'Promise kept':r.status==='broken'?'Promise not kept':'Nobody can say whether it is kept',state[1])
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
   proofTable(el,r.promises,(li,p)=>{
    if(!d.manager||d.suggested)return
    if(p.status==='broken')button(li,'Accept it',()=>t.accept(r,p),'quiet');if(p.status==='accepted')button(li,'It counts again',()=>t.again('/backups/accept',{items:r.items.map(i=>i.item),promise:p.kind,reason:''},'This promise counts again.'),'quiet')
   })
   if(d.manager&&r.items.length===1){const i=r.items[0];add(el,'h4','What if it is gone for good?');goneFor(el,d.answers,i.said&&!i.because?i.level:'',answer=>({item:i.item,answer}),i.name).addEventListener('answered',()=>t.redraw('Saved.'))}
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
// Which service keeps the copies, and what its offerings promise.
function offeringsPart(body,d,t,service){
 const box=add(body,'section');add(box,'h2','What is promised')
 if(d.suggested){
  add(box,'p','These two offerings are a suggestion. They count as soon as you say which service keeps your copies.')
  if(d.manager)t.start(add(box,'div'))
 }
 for(const o of d.offers){
  const el=add(box,'article');add(el,'h3',o.name);const list=add(el,'ul');for(const w of o.words)add(list,'li',w)
  add(el,'p',o.count?o.kept+' of '+o.count+' have everything that is promised.':'Nothing uses it yet.',o.count&&o.kept===o.count?'good':'')
  if(o.restored)proofTable(el,[o.restored])
  if(o.suits)add(el,'small','For what gets the answer “'+d.answers[o.suits]+'”.')
  if(d.manager&&!d.suggested)button(add(el,'div','','tools'),'Change it',()=>t.offering(o))
 }
 if(d.manager&&!d.suggested&&service){const row=add(box,'div','','tools');button(row,'Add an offering',()=>t.offering({service,record:null,revision:0,name:'',suits:'',hours:168,device:true,place:false,days:null,months:null}));button(row,'It keeps no copies any more',t.stop,'quiet')}
 return box
}
// What nobody answered yet. One press is one answer, as for the question how long a service can be missing.
function openAnswers(body,d){
 if(!d.manager||!d.open.length)return
 const box=add(body,'details','','invbox'),head=add(box,'summary');let left=d.open.length;const title=()=>head.textContent=left?'What if it is gone for good? · '+left+' open':'What if it is gone for good? · all answered';title()
 add(box,'p','The answer chooses the offering. Until somebody answers, a machine counts as “'+d.answers.work+'”.');const list=add(box,'ul','','howlong')
 for(const i of d.open){const li=add(list,'li');add(li,'strong',i.name);let counted=false;goneFor(li,d.answers,'',answer=>({item:i.item,answer}),i.name).addEventListener('answered',()=>{if(!counted){counted=true;left--;title()}})}
}
// The card on the page of one CI.
async function promisesOf(box,id,name,done){
 let d;try{d=await api('/backups/promises/'+encodeURIComponent(id))}catch{return}
 if(!box.isConnected)return
 if(d.inside){const b=button(box,'',()=>show('Inventory','Items',d.inside.item),'item');add(b,'strong','It is copied together with '+d.inside.name);add(b,'small','The most important thing on a machine decides for the machine')}
 if(!d.ask&&!d.offering)return
 if(d.manager){add(box,'h4','What if it is gone for good?');goneFor(box,d.answers,d.answer,answer=>({item:id,answer}),name).addEventListener('answered',()=>done('Saved.'))}
 else if(d.said)add(box,'p','If it is gone for good: '+d.answers[d.level])
 if(d.because)add(box,'p','“'+d.answers[d.level]+'”, because of '+d.because+'.')
 if(d.offering){
  add(box,'h4','Protected by '+(d.offering.service_name?d.offering.service_name+', ':'')+'“'+d.offering.name+'”');if(d.suggested)add(box,'p','This offering is a suggestion so far.');proofTable(box,d.promises)
  if(d.offers.length>2||d.chosen){const el=add(add(box,'label','Offering'),'select');add(el,'option','The one that fits the answer').value='';for(const o of d.offers)add(el,'option',o.service_name+' · '+o.name).value=o.record;el.value=d.chosen?d.offering.record:'';el.disabled=!d.manager;el.onchange=async()=>{try{await api('/backups/choose',{item:id,offering:el.value||null});done('Saved.')}catch(e){add(box,'p',e.message,'bad')}}}
  if(d.offering.service)button(box,'Everything that this service protects',()=>show('Inventory','Services',d.offering.service),'quiet')
 }
}
// The part of the page of a service that is there only if it keeps copies.
async function keepsCopies(section,fold,inventory,id,again){
 let d;try{d=await api('/backups/keeps')}catch{return}
 if(!section.isConnected)return
 if(d.services.some(s=>s.item===id)){fold.hidden=true;return backupsView(section,inventory,'','',id)}
 if(!d.manager)return
 fold.hidden=false;add(fold,'p','Does this service copy the data of other things, so that it can be brought back? Then Rooksaga shows what it promises and whether that is kept.')
 const wrong=add(fold,'p','','bad');wrong.setAttribute('role','alert');button(add(fold,'div','','tools'),'This service keeps copies',async()=>{try{await api('/backups/keeps',{service:id,on:true});again('This service keeps copies. Two offerings are suggested, and you can change both.')}catch(e){wrong.textContent=e.message}})
}
// The earlier address of the page Backups. It leads to the service as soon as there is one.
async function backupsDoor(root,inventory,opened){
 let d;try{d=await api('/backups/keeps')}catch(e){failed(root,e);return}
 if(!root.isConnected)return
 return d.services.length?show('Inventory','Services',d.services[0].item):backupsView(root,inventory,opened)
}
