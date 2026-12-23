// Applications that answer behind a proxy. The app knows what runs and where, a person says what it is there for.
async function applicationsView(root,note=''){
 const said=add(root,'p',note,note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/applications')}catch(e){failed(said,e,()=>{root.replaceChildren();return applicationsView(root)});root.tell?.(null);return}
 if(!root.isConnected)return
 openHere(root,d.applications.length)
 const again=text=>{root.replaceChildren();return applicationsView(root,text)}
 const act=(box,work)=>async()=>{const b=[...box.querySelectorAll('button')];for(const x of b)x.disabled=true;try{await work()}catch(e){said.textContent=e.message;said.className='tag';for(const x of b)x.disabled=false}}
 if(!d.applications.length)add(root,'p',!d.manager?'An administrator decides about applications.':d.on?'No application waits for a decision.':'The app “Application versions” notices which applications run on your machines. It is not switched on.')
 if(d.manager&&!d.on&&d.applications.length)add(root,'p','Other applications are noticed by the app “Application versions”. It is not switched on.')
 if(d.manager&&!d.on)button(add(root,'div','','tools'),'Open it in the App Store',()=>show('App Store','appversions'))
 for(const p of d.applications){
  const el=add(root,'article');add(el,'h3',p.software+' runs on '+p.machine_name)
  sure(add(el,'p'),'observed','It answers at '+p.names.slice(0,3).join(', ')+(p.names.length>3?' and '+(p.names.length-3)+' more':'')+' '+(p.versions.length?'· version '+p.versions.join(' and '):''))
  add(el,'p','Saved as a software instance, one installed copy with its own version. '+p.source+' says that the name leads to '+p.machine_name+'.','hint')
  const field=(label,tag='input')=>add(add(el,'label',label),tag)
  let known
  if(p.known.length){
   known=field('Is it here already?','select');add(known,'option','No, create it').value=''
   for(const c of p.known)add(known,'option','Yes, '+c.name).value=c.item
  }
  const name=field('Name');name.value=p.software
  const purpose=field('What is it there for?');if(p.services.length===1)purpose.value='Provides '+p.services[0].name
  const use=field('Used for','select');add(use,'option','Not decided yet').value='';for(const [k,text] of Object.entries(d.uses))add(use,'option',text).value=k
  use.value=p.use
  const fresh=()=>{name.parentElement.hidden=purpose.parentElement.hidden=use.parentElement.hidden=!!known?.value};if(known)known.onchange=fresh;fresh()
  if(p.services.length>1)add(el,'p','These services depend on '+p.machine_name+'. Tick those that use '+p.software+'.')
  const picks=p.services.map(s=>{const c=field(s.name+' depends on it');c.type='checkbox';c.checked=s.chosen;c.value=s.item;return c})
  // Nobody wrote down yet what the machine is there for, so the service can begin here.
  const extra=add(el,'details');add(extra,'summary','Create a new service for it');extra.open=!p.services.length
  const inside=(label,tag='input')=>add(add(extra,'label',label),tag)
  const service=inside('Name of the service'),lose=inside('What would people lose without it?'),kind=inside('Kind of service','select')
  service.maxLength=255;lose.maxLength=1000
  for(const [v,l] of [['Business service','Business service, people use it'],['Technical service','Technical service, other programs use it']])add(kind,'option',l).value=v
  add(extra,'p','Leave both fields empty if there is no new service.','hint')
  if(p.articles.length)add(el,'p',p.articles.length===1?'One article names '+p.software+'. Tick it to link it.':p.articles.length+' articles name '+p.software+'. Tick those that are about it.')
  const reads=p.articles.map(a=>{const c=field(a.title+' · '+a.why);c.type='checkbox';c.checked=a.why==='named in the title';c.value=a.article;return c})
  const row=add(el,'div','','tools')
  button(row,'Save application',act(el,async()=>{
   if(!known?.value&&missing([name,purpose])){for(const x of row.querySelectorAll('button'))x.disabled=false;return}
   const begun=service.value.trim()||lose.value.trim()
   if(begun){extra.open=true;if(missing([service,lose])){for(const x of row.querySelectorAll('button'))x.disabled=false;return}}
   const services=picks.filter(c=>c.checked).map(c=>c.value)
   const made=await api('/inventory/applications',{machine:p.machine,software:p.software,services,...(begun?{new_service:{name:service.value.trim(),purpose:lose.value.trim(),kind:kind.value}}:{}),articles:reads.filter(c=>c.checked).map(c=>c.value),...(known?.value?{item:known.value}:{name:name.value.trim(),purpose:purpose.value.trim(),use:use.value})})
   await again((known?.value?p.known.find(k=>k.item===known.value).name:name.value.trim())+' is saved. It runs on '+p.machine_name+(made.services?', and '+made.services+(made.services===1?' service depends':' services depend')+' on it.':'.')+(made.articles?' '+made.articles+(made.articles===1?' article is':' articles are')+' linked.':''))
  }))
  button(row,'Not needed',act(el,async()=>{await api('/inventory/applications/leave',{machine:p.machine,software:p.software,left_out:true});await again('Noted. It is not asked again.')}))
  button(row,'Open '+p.machine_name,()=>show('Inventory','Items',p.machine),'quiet')
 }
 if(d.left_out.length){
  const out=add(root,'details');add(out,'summary','Not needed · '+d.left_out.length)
  for(const p of d.left_out){const row=add(out,'div','','tools');add(row,'span',p.software+' on '+p.machine_name);button(row,'Ask again',act(out,async()=>{await api('/inventory/applications/leave',{machine:p.machine,software:p.software,left_out:false});await again('It is asked again.')}))}
 }
}
