// Applications that answer behind a proxy or run in containers. The app knows what runs and where, a person says what it is there for.
taskLists.applications=box=>applicationsView(box)
const serviceNames=p=>p.services.filter(s=>s.chosen).map(s=>s.name)
function applicationSays(p){
 const says=[]
 if(p.names.length)says.push('Answers at '+p.names.slice(0,3).join(', ')+(p.names.length>3?' and '+(p.names.length-3)+' more':''))
 if(p.versions.length)says.push('version '+p.versions.join(' and '))
 if(p.containers.length)says.push((p.containers.length===1?'container ':p.containers.length+' containers: ')+p.containers.slice(0,4).join(', ')+(p.containers.length>4?' and '+(p.containers.length-4)+' more':''))
 if(p.quiet)says.push('last heard '+measure.date(p.heard))
 if(p.installed_by)says.push('installed by the automation role '+p.installed_by)
 else if(p.installed_by==='')says.push('no automation role names it')
 return says.join(' · ')
}
async function applicationsView(root,note='',answers=[]){
 const said=add(root,'p',answers.length?'':note,note?'good':'');said.setAttribute('role','status')
 if(answers.length)savedLine(add(root,'div'),note,answers,text=>{root.replaceChildren();return applicationsView(root,text)})
 let d;try{d=await api('/inventory/applications')}catch(e){failed(said,e,()=>{root.replaceChildren();return applicationsView(root)});root.tell?.(null);return}
 if(!root.isConnected)return
 openHere(root,d.applications.length)
 const again=(text,answers)=>{root.replaceChildren();return applicationsView(root,text,answers)}
 const act=(box,work)=>async()=>{const b=[...box.querySelectorAll('button')];for(const x of b)x.disabled=true;try{await work()}catch(e){said.textContent=e.message;said.className='tag';for(const x of b)x.disabled=false}}
 const reads=d.on||d.containers!=='off'
 if(!d.applications.length)add(root,'p',!d.manager?'An administrator decides about applications.':reads?'No application waits for a decision.':'Two apps notice which applications run on your machines. Neither is switched on.')
 if(d.containers==='failed')add(root,'p','The log server did not answer the last time. The containers below are from before.','tag')
 if(isAdmin()&&(!d.on||d.containers==='off')){
  const row=add(root,'div','','tools')
  if(!d.on)button(row,'Find what answers behind a proxy',()=>show('App Store','versions.read'))
  if(d.containers==='off')button(row,'Find what runs in containers',()=>show('App Store','logs.read'))
 }
 const save=async(p,body)=>api('/inventory/applications',{machine:p.machine,software:p.software,...body})
 function form(el,p){
  let drop=()=>{}
  sure(add(el,'p'),'observed',applicationSays(p))
  add(el,'p','Saved as an application instance, one installation with its own version.'+(p.names.length?' '+p.source+' says that the name leads to '+p.machine_name+'.':''),'hint')
  if(p.beside.length)add(el,'p','Also on this machine: '+p.beside.join(', ')+'. If this is the same under another name, press “Not needed”.')
  const field=(label,tag='input')=>add(add(el,'label',label),tag)
  let known
  if(p.known.length){
   known=field('Is it here already?','select');add(known,'option','No, create it').value=''
   for(const c of p.known)add(known,'option','Yes, '+c.name).value=c.item
   known.value=p.joins
  }
  const idea=add(el,'div');idea.setAttribute('role','status')
  const name=field('Name');name.value=p.name
  const purpose=field('What is it there for?');purpose.value=p.purpose
  const use=field('Used for','select');add(use,'option','Not decided yet').value='';for(const [k,text] of Object.entries(d.uses))add(use,'option',text).value=k
  use.value=p.use
  const fresh=()=>{name.parentElement.hidden=purpose.parentElement.hidden=use.parentElement.hidden=!!known?.value};if(known)known.onchange=fresh;fresh()
  if(p.services.length)add(el,'p','Which services use '+p.software+'? They then depend on '+p.software+' instead of '+p.machine_name+' directly.')
  const picks=p.services.map(s=>{const c=field(s.name+' depends on it');c.type='checkbox';c.checked=s.chosen;c.value=s.item;return c})
  // Nothing says which service uses it, so a person can take any that exists.
  let more
  const free=(d.services||[]).filter(s=>!p.services.some(x=>x.item===s.item))
  if(free.length){
   more=field(p.services.length?'Another service that depends on it':'Which service depends on it?','select');add(more,'option','Choose a service …').value='';for(const s of free)add(more,'option',s.name).value=s.item
   more.onchange=()=>{
    drop()
    const s=free.find(x=>x.item===more.value);if(!s)return
    const c=field(s.name+' depends on it');c.type='checkbox';c.checked=true;c.value=s.item;more.parentElement.before(c.parentElement);picks.push(c)
    more.selectedOptions[0].remove();more.value='';if(more.options.length===1)more.parentElement.hidden=true
   }
  }
  const extra=add(el,'details');add(extra,'summary','Create a new service for it');extra.open=!free.length&&!p.services.length&&!p.containers.length
  const inside=(label,tag='input')=>add(add(extra,'label',label),tag)
  const service=inside('Name of the service'),lose=inside('What would people lose without it?'),kind=inside('Kind of service','select')
  service.maxLength=255;lose.maxLength=1000
  for(const [v,l] of [['Business service','Business service, people use it'],['Technical service','Technical service, other programs use it']])add(kind,'option',l).value=v
  add(extra,'p','Leave both fields empty if there is no new service.','hint')
  // What a program is usually there for. It only fills in the form, and says where it comes from.
  let entry=''
  function propose(t,by){
   idea.replaceChildren();entry='';if(!purpose.value)purpose.value=t.purpose
   const usual='Programs like '+p.software+' usually belong to the service “'+t.name+'”. ',take=(item,text)=>{
    const there=picks.find(c=>c.value===item);if(there)there.checked=true;else if(more){more.value=item;more.onchange()}
    idea.replaceChildren();add(idea,'p',text)
   }
   if(t.item)take(t.item,usual+(t.here===t.name?'You have it already, and it is ticked.':'Here that is “'+t.here+'”, and it is ticked.'))
   else{
    service.value=t.name;lose.value=t.purpose;kind.value=t.kind;extra.open=true;entry=t.key
    add(idea,'p',usual+'You do not have it yet, so it is filled in below as a new one. If you call it something else, change the name.')
    drop=sure=>{if(entry!==t.key||!sure&&service.value!==t.name)return;service.value=lose.value='';entry='';extra.open=false;idea.replaceChildren()}
    if(t.near.length){add(idea,'p','Or does it belong to one that you have?');const row=add(idea,'div','','tools');for(const s of t.near)button(row,'Use '+s.name,()=>{drop(true);take(s.item,'“'+s.name+'” is ticked, and no new service is made.')})}
   }
   if(by)add(idea,'small',by)
  }
  if(p.typical)propose(p.typical)
  else if(d.ai&&!p.services.some(s=>s.chosen)){
   if(p.private)add(idea,'small','“'+p.software+'” is also part of a name here, so the AI is not asked about it.')
   else{
    const row=add(idea,'div','','tools'),ask=button(row,'Ask AI what it is',async()=>{
     ask.disabled=true;ask.textContent='Asking …'
     try{const a=await api('/inventory/applications/typical',{machine:p.machine,software:p.software});if(a.typical)propose(a.typical,'Proposed by AI, check it. '+(a.cost||''));else{idea.replaceChildren();add(idea,'p','The AI does not know this program. Say yourself what it is there for.')}}
     catch(e){idea.replaceChildren();add(idea,'p',e.message,'tag')}
    })
    add(idea,'small','Sends only the name “'+p.software+'” to '+(d.ai.model||'the connected model')+', and nothing about this place.')
    const all=add(idea,'details');add(all,'summary','See the whole text');add(all,'pre',d.ai.question.replace('…',p.software),'way').tabIndex=0
   }
  }
  if(p.articles.length)add(el,'p',p.articles.length===1?'One article names '+p.software+'. Tick it to link it.':p.articles.length+' articles name '+p.software+'. Tick those that are about it.')
  const reads=p.articles.map(a=>{const c=field(a.title+' · '+a.why);c.type='checkbox';c.checked=a.why==='named in the title';c.value=a.article;return c})
  const row=add(el,'div','','tools')
  button(row,'Save application',act(el,async()=>{
   if(!known?.value&&missing([name,purpose])){for(const x of row.querySelectorAll('button'))x.disabled=false;return}
   const begun=service.value.trim()||lose.value.trim()
   if(begun){extra.open=true;if(missing([service,lose])){for(const x of row.querySelectorAll('button'))x.disabled=false;return}}
   const services=picks.filter(c=>c.checked).map(c=>c.value)
   const made=await save(p,{services,...(begun?{new_service:{name:service.value.trim(),purpose:lose.value.trim(),kind:kind.value,typical:entry}}:{}),articles:reads.filter(c=>c.checked).map(c=>c.value),...(known?.value?{item:known.value}:{name:name.value.trim(),purpose:purpose.value.trim(),use:use.value})})
   await again((known?.value?p.known.find(k=>k.item===known.value).name:name.value.trim())+' is saved. It runs on '+p.machine_name+(made.services?', and '+made.services+(made.services===1?' service depends':' services depend')+' on it.':'.')+(made.articles?' '+made.articles+(made.articles===1?' article is':' articles are')+' linked.':''),made.answers)
  }))
  button(row,'Not needed',act(el,async()=>{await api('/inventory/applications/leave',{machine:p.machine,software:p.software,left_out:true});await again('Noted. It is not asked again.')}))
  const divide=(word,apart,text)=>act(el,async()=>{await api('/inventory/applications/split',{machine:p.machine,word,apart});await again(text)})
  if(p.apart)button(row,'Put them together again',divide(p.apart,false,'They are one application again.'),'quiet')
  else if(p.containers.length>1)button(row,'These are several applications',divide(p.word,true,'Each container is listed on its own now.'),'quiet')
  button(row,'Open '+p.machine_name,()=>show('Inventory','Items',p.machine),'quiet')
 }
 // What needs no question comes in one list. The rest is one click away.
 const easy=d.applications.filter(p=>p.clear),rest=d.applications.filter(p=>!p.clear)
 if(easy.length){
  const panel=add(root,'section'),lines=[]
  add(panel,'h3','Save together · '+easy.length)
  add(panel,'p','Untick what is wrong. Each one becomes a CI between its service and its machine. Nothing is saved before you press the button.')
  for(const p of easy){
   const line=add(panel,'label','','tick'),tick=add(line,'input'),text=add(line,'span');tick.type='checkbox';tick.checked=true;tick.onchange=()=>count()
   add(text,'strong',[serviceNames(p).join(', '),p.name,p.machine_name].filter(Boolean).join(' → '))
   const titled=p.articles.filter(a=>a.why==='named in the title')
   if(p.joins)add(text,'small','You recorded it already. Only its machine is missing.')
   add(text,'small',applicationSays(p)+(titled.length?' · links the article '+titled.map(a=>'“'+a.title+'”').join(', '):''))
   lines.push([tick,p,titled])
   const more=add(panel,'details');add(more,'summary','Change '+p.name);more.ontoggle=()=>{if(more.open&&more.children.length===1)form(add(more,'div'),p)}
  }
  const go=button(add(panel,'div','','tools'),'',act(panel,async()=>{
   const list=lines.filter(([t])=>t.checked)
   const made=await api('/inventory/applications/several',{applications:list.map(([,p,titled])=>({machine:p.machine,software:p.software,services:p.services.filter(s=>s.chosen).map(s=>s.item),articles:titled.map(a=>a.article)}))})
   await again(made.saved===1?'1 application is saved, with its machine and its service.':made.saved+' applications are saved, with their machines and services.',made.answers)
  }),'primary')
  const count=()=>{const n=lines.filter(([t])=>t.checked).length;go.textContent='Save '+n;go.disabled=!n};count()
 }
 if(rest.length&&easy.length)add(root,'h3','These need an answer · '+rest.length)
 // A long list goes one after the other. The first one is open, so its buttons are there without a search.
 if(rest.length>3)add(root,'p','One after the other: press “Save application” or “Not needed”, and the next one opens. You can stop at any time.')
 for(const p of rest){
  if(rest.length<4){const el=add(root,'article');add(el,'h3',p.software+' runs on '+p.machine_name);form(el,p);continue}
  const el=add(root,'details');add(el,'summary',p.software+' runs on '+p.machine_name);el.ontoggle=()=>{if(el.open&&el.children.length===1)form(add(el,'div'),p)};el.open=p===rest[0]
 }
 if(d.unknown.length)add(root,'p',(d.unknown.length===1?'One machine has':d.unknown.length+' machines have')+' containers but no clear CI: '+d.unknown.slice(0,8).join(', ')+'. Add the machine first, then its applications show here.','hint')
 if(d.brief?.length){const el=add(root,'details');add(el,'summary','Not asked yet · '+d.brief.length);add(el,'p','A log server heard these on fewer than three days, or not in the last week. That can be a test, or something that is gone. If one of them stays, you are asked.');for(const p of d.brief)add(el,'p',p.software+' on '+p.machine_name+' · last heard '+measure.date(p.heard))}
 if(d.nowhere?.length)add(root,'p','People also sign in to '+d.nowhere.slice(0,8).join(', ')+(d.nowhere.length>8?' and '+(d.nowhere.length-8)+' more':'')+'. No tool says on which machine '+(d.nowhere.length===1?'it answers':'they answer')+', so nothing is suggested. Add such an application yourself under Configuration items, with its web address.','hint')
 if(d.left_out.length){
  const out=add(root,'details');add(out,'summary','Not needed · '+d.left_out.length)
  for(const p of d.left_out){const row=add(out,'div','','tools');add(row,'span',p.software+' on '+p.machine_name);button(row,'Ask again',act(out,async()=>{await api('/inventory/applications/leave',{machine:p.machine,software:p.software,left_out:false});await again('It is asked again.')}))}
 }
 // In the middle, so that neither the edge of the screen nor the menu of a phone covers it.
 if(note){said.scrollIntoView({block:'center'});root.scrolled?.()}
}
