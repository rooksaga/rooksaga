// Everything that waits for a decision, in one list. Each kind keeps its own rules and rights, the server checks them.
const KINDS={Connections:'Connections',Advice:'Worth a look',Components:'Components',Applications:'Applications',Proposals:'Proposals',Duplicates:'Reconciliation','From automation':'From automation','From articles':'From articles'}
// A list tells the page around it how many entries are open, also after each decision.
const openHere=(root,count)=>root.tell?.(count)
// One thing that was written down as two CIs. Joining moves the connections, and nothing is deleted.
async function doubles(box,note=''){
 let d;try{d=await api('/inventory/doubles')}catch(e){failed(add(box,'p'),e);openHere(box,null);return}
 if(!box.isConnected)return
 openHere(box,d.pairs.length)
 if(note){const p=add(box,'p',note,'good');p.setAttribute('role','status')}
 if(!d.pairs.length)return
 add(box,'h2','Written down twice?')
 for(const p of d.pairs){
  const el=add(box,'article');add(el,'h3',p.goes.name+' and '+p.stays.name);if(p.hint){const h=add(el,'p');add(h,'span','Pointed out by '+p.hint.by,'tag');add(h,'span',' “'+p.hint.reason+'” No rule of Rooksaga found this, so look closely.')}else add(el,'p','They have '+p.why.join(' and ')+'.')
  for(const [o,what] of [[p.stays,'stays'],[p.goes,'goes']]){
   const line=add(el,'p');add(line,'strong',o.name+' · '+what);add(line,'br');add(line,'small',[o.kind,o.runs_on.length?'runs on '+o.runs_on.join(', '):'no machine',o.connections+(o.connections===1?' connection':' connections'),o.tools?'known to '+o.tools+(o.tools===1?' record':' records')+' of your tools':''].filter(Boolean).join(' · '))
  }
  if(p.left.length){add(el,'p','Before they can be joined, look at this first:');const ul=add(el,'ul');for(const x of p.left)add(ul,'li',x)}
  else add(el,'p',(p.moves.length?'Added to it: '+p.moves.join(', ')+'. ':'Everything it is connected with is known at “'+p.stays.name+'” already. ')+'“'+p.goes.name+'” is retired. It keeps its history, and you can restore it.')
  const row=add(el,'div','','tools'),said=add(el,'p');said.setAttribute('role','status')
  const send=(way,text)=>async()=>{try{const x=await api('/inventory/doubles/'+way,{goes:p.goes.item,stays:p.stays.item});staticFacts.forget();box.replaceChildren();return doubles(box,text(x))}catch(e){said.textContent=e.message;said.className='tag'}}
  if(!p.left.length)button(row,'It is the same, keep '+p.stays.name,send('join',x=>'Joined. “'+x.stays+'” stays, “'+x.retired+'” is retired.'))
  button(row,'They are two different things',send('apart',()=>'Noted. You are not asked again about these two.'))
  for(const o of [p.goes,p.stays])button(row,'Open '+o.name,()=>show('Inventory','Items',o.item),'quiet')
 }
}
async function duplicatesView(root){
 const admin=myRole==='administrator',counts=[null,null,null,admin?null:0],boxes=[0,1,2,3].map(i=>{const box=add(root,'div');box.tell=n=>{counts[i]=n;all()};return box})
 // One part that cannot be read makes the number unknown.
 const all=()=>openHere(root,counts.includes(null)?null:counts.reduce((a,b)=>a+b))
 await Promise.all([
  doubles(boxes[0]),
  successors(boxes[1]),
  api('/identity').then(pairs=>showMatches(boxes[2],rows,pairs)).catch(e=>{failed(add(boxes[2],'p'),e);boxes[2].tell(null)}),
  admin?graphView(boxes[3],{page:'Reconciliation',bare:true}):null,
 ])
 all()
}
// Relationships that tools report, such as the host a machine runs on. They come from the database, no tool is asked.
async function connectionsView(root,note=''){
 const said=add(root,'p',note,note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/connections')}catch(e){failed(said,e,()=>{root.replaceChildren();return connectionsView(root)});root.tell?.(null);return}
 if(!root.isConnected)return
 const all=d.connections;openHere(root,all.length)
 if(!all.length){add(root,'p','No reported connection waits.');listHints(root);return}
 const send=async(list,accept)=>{const n=list.length;await api('/inventory/connections',{pairs:list.map(({subject,target,name})=>({subject,target,name})),accept});root.replaceChildren();return connectionsView(root,accept?n+(n===1?' relationship was':' relationships were')+' added.':'Noted. It is not suggested again.')}
 const run=(list,accept)=>async()=>{try{await send(list,accept)}catch(e){said.textContent=e.message;said.className='tag'}}
 const clear=all.filter(c=>!c.instead_of.length&&!c.ask)
 if(d.manager&&clear.length>1)button(add(root,'div','','tools'),'Accept all '+clear.length,run(clear,true),'primary')
 for(const c of all){
  const el=add(root,'article');add(el,'h3',c.subject_name+' '+c.label+' '+c.target_name,'');inWords(el,c.label,c.subject_name,c.target_name,c.names)
  sure(add(el,'p'),'observed',c.source+' · '+c.why)
  if(c.ask)add(el,'p',c.ask)
  if(c.instead_of.length)add(el,'p','Recorded now: '+c.instead_of.join(', ')+(c.name==='runs-on'?'. Accepting ends that one, its history stays.':'. That one stays.'),'tag')
  const row=add(el,'div','','tools')
  if(d.manager){button(row,'Accept',run([c],true));button(row,'Not this',run([c],false))}
  button(row,'Open '+c.subject_name,()=>show('Inventory','Items',c.subject),'quiet')
 }
 listHints(root)
}
const DECIDE={Connections:connectionsView,Advice:adviceView,Components:partsView,Applications:applicationsView,Proposals:proposalsView,Duplicates:duplicatesView,'From automation':installedView,'From articles':toldView}
// The chosen kind stays after a decision.
let deciding=''
async function decideView(root,only=''){
 deciding=only
 const kinds=Object.keys(DECIDE).filter(k=>!['From automation','Advice'].includes(k)||myRole==='administrator'),count={},parts={}
 let settled=false
 const bar=add(root,'div','','chips'),none=add(root,'p','Loading…','wait'),body=add(root,'div','','decide');bar.setAttribute('role','group');bar.setAttribute('aria-label','Which kind')
 none.setAttribute('role','status')
 // A list that arrives later must not push away what a person is already working on.
 let held=null
 const top=part=>part.getBoundingClientRect().top+scrollY
 const watch=new ResizeObserver(()=>{if(!held||!root.isConnected)return;const now=top(held.part);scrollBy(0,now-held.at);held.at=now})
 body.classList.add('filling');watch.observe(root)
 body.addEventListener('click',e=>{const part=e.target.closest('.decide>section');if(part&&!settled)held={part,at:top(part)}})
 // A kind that could not be read counts as unknown, never as nothing.
 const total=()=>kinds.some(k=>count[k]===null)?null:kinds.reduce((n,k)=>n+(count[k]||0),0)
 function draw(){
  const ready=kinds.every(k=>k in count),kept=document.activeElement?.dataset?.kind
  bar.replaceChildren()
  for(const [k,text] of [['','Everything'],...kinds.map(k=>[k,KINDS[k]])]){
   const n=k?count[k]:total(),b=button(bar,text+(n===undefined?'':' · '+(n??'?')),()=>{only=deciding=k;draw()},'chip');b.dataset.kind=k;b.setAttribute('aria-pressed',String(only===k));if(kept===k)b.focus()
  }
  body.classList.toggle('all',!only)
  for(const k of kinds)parts[k].hidden=only?only!==k:count[k]!==null&&!count[k]&&!parts[k].touched
  none.hidden=ready&&(!!only||total()!==0);none.className=ready?'':'wait';none.textContent=ready?'Nothing waits for a decision. Suggestions come from connected tools, assistants, imported lists and articles.':'Loading…'
 }
 for(const k of kinds){
  const part=parts[k]=add(body,'section');add(part,'h2',KINDS[k]);add(part,'p',WORDS.pages[k].says,'hint')
  const box=add(part,'div');box.tell=n=>{part.touched||=settled||count[k]>0;count[k]=n;if(root.isConnected)draw()}
 }
 draw()
 // One kind that fails does not take the others with it. Its own message says what happened.
 await Promise.all(kinds.map(async k=>{try{await DECIDE[k](parts[k].lastChild)}catch(e){add(parts[k].lastChild,'p',e.message,'tag')}if(!(k in count))parts[k].touched=true,parts[k].lastChild.tell(null)}))
 settled=true
 if(root.isConnected)draw()
 // The last list still counts, so the watch ends one picture later.
 requestAnimationFrame(()=>requestAnimationFrame(()=>{watch.disconnect();body.classList.remove('filling')}))
}
