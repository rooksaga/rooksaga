// Read every connected source in the right order and accept what is clear, in one step.
const FIRST=['proxmox','unifi','snmp','homeassistant','ansible','node64']
function readTogether(box){
 const head=add(box,'article'),row=add(head,'div','','tools'),said=add(head,'p'),out=add(head,'div')
 said.setAttribute('role','status')
 said.textContent='Reads all connected sources, one after the other, and shows what is clear in one list. Nothing is saved before you accept.'
 const go=button(row,'Read all sources',()=>read(),'primary')
 const path=(p,s)=>p+'?provider='+encodeURIComponent(s.provider)+(s.connection?'&connection='+encodeURIComponent(s.connection):'')
 const scan=s=>api(path('/inventory/discover',s),{})
 const clear=res=>res.rows.filter(r=>res.offers?.[r.ref]?.sure),links=res=>res.placements.filter(p=>p.sure&&!p.previous.length)
 async function read(note=''){
  go.disabled=true;out.replaceChildren()
  try{
   const d=await api('/inventory'),rank=s=>FIRST.includes(s.provider)?FIRST.indexOf(s.provider):FIRST.length
   const sources=(d.feeders||[]).filter(f=>f.ready).sort((a,b)=>rank(a)-rank(b)),found=[]
   if(!sources.length){said.textContent='No source is connected yet. Connect one in the App Store.';return}
   for(const [i,s] of sources.entries()){
    said.textContent='Reading '+s.title+' · '+(i+1)+' of '+sources.length+' …'
    try{found.push({s,res:await scan(s)})}catch(e){found.push({s,error:e.message})}
    if(!box.isConnected)return
   }
   draw(d,found,note)
  }catch(e){said.textContent=e.message}
  finally{go.disabled=false;go.textContent='Read all sources again'}
 }
 function draw(d,found,note){
  const picked=[],name=id=>d.item[id]?.name||'a CI';let open=0
  for(const {s,res,error} of found){
   if(error){add(out,'p',s.title+' · '+error,'tag');continue}
   const sure=clear(res),joins=links(res),rest=Object.keys(res.offers||{}).length-sure.length+res.placements.length-joins.length
   open+=rest
   const part=add(out,'details','','invbox');add(part,'summary',s.title+' · '+(sure.length+joins.length)+' clear'+(rest?' · '+rest+' to look at':'')+(res.outcome==='complete'?'':' · not everything could be read'))
   const entry={s,refs:[],joins:[]};picked.push(entry)
   const line=(text,small,keep)=>{const l=add(part,'label','','tick'),t=add(l,'input'),x=add(l,'span');t.type='checkbox';t.checked=true;t.onchange=count;add(x,'strong',text);add(x,'small',small);keep(t)}
   for(const r of sure){
    const o=res.offers[r.ref]
    line(r.name,[o.action==='create'?'new · '+(d.class[r.category]?.name||r.category):o.action==='refresh'?'new details for “'+name(o.target)+'”':'is “'+name(o.target)+'”',o.leads&&'leads to “'+o.leads+'”',r.raw.address,r.raw.cdn&&'behind '+r.raw.cdn].filter(Boolean).join(' · '),t=>entry.refs.push([t,r.ref,o]))
   }
   for(const p of joins)line(name(p.guest)+' → '+p.name+' → '+name(p.host),'Recognized by '+p.why,t=>entry.joins.push([t,p.id]))
   if(rest)button(part,'Look at the other '+rest,()=>show('Inventory','Discovery',{provider:s.provider,connection:s.connection,ref:''}))
  }
  for(const {s,res} of found)if(res?.wired?.others.length)cableDevices(out,res.wired.others,d,{provider:s.provider,connection:s.connection,title:s.title,done:text=>read(text)})
  assetsBehind(out)
  const all=()=>picked.flatMap(e=>[...e.refs,...e.joins]).filter(([t])=>t.checked).length
  said.textContent=[note,all()?'':open?'Nothing more is clear by itself. '+open+' need a look by a person.':'Everything that the sources report is accepted.'].filter(Boolean).join(' ')
  if(!all())return
  if(found.some(f=>f.res?.rows.some(r=>r.source==='routes'&&f.res.offers?.[r.ref])))add(out,'p','A website is connected to the machine behind it as soon as exactly one machine has its address.')
  const accept=button(out,'',async()=>{
   accept.disabled=go.disabled=true;const sum={created:0,linked:0,refreshed:0,connected:0},failed=[]
   for(const e of picked){
    const refs=e.refs.filter(([t])=>t.checked),joins=e.joins.filter(([t])=>t.checked).map(([,id])=>id),base={provider:e.s.provider,connection:e.s.connection,reason:'As reported by '+e.s.title}
    if(!refs.length&&!joins.length)continue
    said.textContent='Saving what '+e.s.title+' reports …'
    try{
     // What was saved before can change the picture. Only what is still the same and still clear is accepted.
     let res=await scan(e.s)
     const chosen=refs.filter(([,ref,o])=>{const n=res.offers?.[ref];return n?.sure&&n.action===o.action&&n.target===o.target}).map(([,ref,o])=>({ref,action:o.action}))
     if(chosen.length){const x=await api('/inventory/apply-chosen',{...base,proof:res.batch,chosen});for(const k in sum)sum[k]+=x[k]||0;if(joins.length)res=await scan(e.s)}
     const still=joins.filter(id=>res.placements.some(p=>p.id===id&&p.sure))
     if(still.length)sum.connected+=(await api('/inventory/apply-connections',{...base,chosen:still})).applied
    }catch(x){failed.push(e.s.title+': '+x.message)}
    if(!box.isConnected)return
   }
   await read('Saved: '+[[sum.created,'added'],[sum.linked,'recognized'],[sum.refreshed,'updated'],[sum.connected,'connected']].filter(([n])=>n).map(([n,w])=>n+' '+w).join(', ')+'.'+(failed.length?' Not saved · '+failed.join(' · '):''))
  },'primary')
  function count(){accept.textContent='Accept '+all();accept.disabled=!all()}
  count()
 }
}
// What is on a cable and not in the inventory. A person picks what matters, the rest is never saved.
function guessDevice(name){
 const n=name.toLowerCase(),is=(...w)=>w.some(x=>n.includes(x))
 if(is('nas','synology','qnap','storage'))return ['Storage system','']
 if(is('kvm'))return ['Connected device','KVM']
 if(is('cam','doorbell')||/\bg[3-6]\b/.test(n))return ['Connected device','Camera']
 if(is('gateway','hub','bridge'))return ['Connected device','Protocol gateway']
 if(is('printer'))return ['Connected device','Printer']
 if(is('switch','router','access point'))return ['Network device','']
 if(is('server','imac','macbook','mbp','laptop','desktop')||/\bpc\b|^(pve|pbs)/.test(n))return ['Host','']
 return ['Connected device','']
}
function cableDevices(box,others,d,{provider,connection,title,done}){
 const panel=add(box,'details','','invbox'),own=others.filter(o=>!o.virtual),virtual=others.length-own.length,groups=new Map()
 add(panel,'summary','Other devices connected by cable · '+own.length)
 add(panel,'p','They are not in the inventory. Tick what matters to you. Nothing about the others is saved.')
 if(virtual)add(panel,'p',(virtual===1?'1 more is the network card of a virtual machine':virtual+' more are network cards of virtual machines')+'. They are recognized as soon as you accept the addresses that your virtualization source reports, such as Proxmox.')
 for(const o of own){const k=o.label&&!o.unclear?o.label.toLowerCase():o.id;groups.set(k,[...(groups.get(k)||[]),o])}
 const kinds=Object.keys(d.class).filter(k=>{const up=[];for(let c=k;c;c=d.class[c]?.parent)up.push(c);return up.includes('Compute')&&k!=='Compute'||up.includes('Network device')}).sort()
 const rows=[],where=o=>[o.switch&&o.switch+(o.port?', port '+o.port:''),o.network].filter(Boolean).join(' · ')
 for(const g of groups.values()){
  const o=g[0],line=add(panel,'label','','tick')
  if(o.unclear){line.className='';add(line,'span',o.name+' · '+where(o)+' · fits '+o.unclear+' CIs');continue}
  const t=add(line,'input'),x=add(line,'span'),form=add(panel,'div','','tools'),[cls,what]=guessDevice(o.label);t.type='checkbox';form.hidden=true
  add(x,'strong',o.label||o.name);add(x,'small',[...new Set(g.map(where))].filter(Boolean).join(' and ')+(g.length>1?' · '+g.length+' network cards, seen as one device':''))
  const field=(label,tag)=>{const l=add(form,'label',label);return add(l,tag)}
  const name=field('Name','input'),kind=field('What it is','select'),more=field('Kind of device','input')
  name.value=o.label;name.maxLength=255;more.maxLength=64;more.value=what;more.placeholder='Such as camera or protocol gateway'
  for(const k of kinds){const op=add(kind,'option',k);op.value=k}
  kind.value=kinds.includes(cls)?cls:kinds[0]
  const shape=()=>{more.parentElement.hidden=kind.value!=='Connected device'};kind.onchange=shape;shape()
  t.onchange=()=>{form.hidden=!t.checked;count()};name.oninput=()=>count()
  rows.push({t,name,kind,more,ids:g.map(o=>o.id)})
 }
 if(!rows.length)return
 const also=add(panel,'label','','tick'),asset=add(also,'input'),said=add(panel,'p');asset.type='checkbox';asset.checked=true;add(also,'span','They are mine: also add them as assets')
 said.setAttribute('role','status')
 const go=button(panel,'',async()=>{
  go.disabled=true;said.textContent='Saving…'
  try{
   const x=await api('/inventory/add-devices',{provider,connection,reason:'As reported by '+title,devices:rows.filter(r=>r.t.checked).map(r=>({ids:r.ids,name:r.name.value.trim(),category:r.kind.value,kind:r.kind.value==='Connected device'?r.more.value.trim():''}))})
   let owned=0,trouble=''
   if(asset.checked)try{const mine=(await api('/owned/suggested')).assets.map(a=>a.item).filter(i=>x.items.includes(i));if(mine.length)owned=(await api('/owned/suggested',{items:mine})).added}catch(e){trouble=' The assets were not added: '+e.message}
   done(x.added+(x.added===1?' device':' devices')+' added'+(x.connected?', '+x.connected+' connected':'')+(owned?', '+owned+(owned===1?' asset':' assets')+' added':'')+'.'+trouble)
  }catch(e){said.textContent=e.message;count()}
 },'primary')
 const count=()=>{const on=rows.filter(r=>r.t.checked);also.hidden=!on.length;go.textContent='Add '+on.length+(on.length===1?' device':' devices');go.disabled=!on.length||on.some(r=>!r.name.value.trim())};count()
 return panel
}
// Devices one can touch that are in the inventory but not among the assets.
async function assetsBehind(box,done){
 let d;try{d=await api('/owned/suggested')}catch{return}
 if(!d.assets.length||!box.isConnected)return
 const part=add(box,'details','','invbox'),ticks=[];add(part,'summary','Devices without an asset · '+d.assets.length)
 add(part,'p','These are in the inventory as CIs. A CI says what something does, an asset is the device you own behind it. Untick what is not yours or not a device of its own. You can add price, serial number and warranty later, or never.')
 for(const a of d.assets){const l=add(part,'label','','tick'),t=add(l,'input'),x=add(l,'span');t.type='checkbox';t.checked=true;t.onchange=()=>count();add(x,'strong',a.name);add(x,'small',[a.kind,[a.maker,a.model].filter(Boolean).join(' ')].filter(Boolean).join(' · '));ticks.push([t,a.item])}
 const said=add(part,'p');said.setAttribute('role','status')
 const go=button(part,'',async()=>{
  go.disabled=true
  try{const x=await api('/owned/suggested',{items:ticks.filter(([t])=>t.checked).map(([,i])=>i)});if(done)return done();part.replaceChildren();add(part,'summary','Devices without an asset');add(part,'p',x.added+(x.added===1?' asset was added.':' assets were added.'),'good');button(part,'Open the assets',()=>show('Inventory','Assets'))}
  catch(e){said.textContent=e.message;count()}
 },'primary')
 const count=()=>{const n=ticks.filter(([t])=>t.checked).length;go.textContent='Add '+n+(n===1?' asset':' assets');go.disabled=!n};count()
 return part
}
// An old machine and the one that took its place. Asked once.
async function successors(box,item=''){
 let d;try{d=await api('/inventory/successors')}catch{return}
 const rows=d.pairs.filter(p=>!item||p.old===item||p.new===item)
 openHere(box,rows.length)
 if(!rows.length||!box.isConnected)return
 if(!item){add(box,'h2','Replaced machines?');add(box,'p','The names are almost the same, one is switched off and the other one runs. They stay two records, because they are two machines.')}
 for(const p of rows){
  const el=add(box,'article'),said=add(el,'p');said.setAttribute('role','status')
  said.textContent=p.old_name+' is switched off, and '+p.new_name+' has almost the same name and runs. Did it take the place of '+p.old_name+'?'+(p.needed_by.length?' Still connected to the old one: '+p.needed_by.join(', ')+'.':'')
  if(!d.manager)continue
  const row=add(el,'div','','tools')
  if(item!==p.old)button(row,'Yes, open '+p.old_name,()=>show('Inventory','Items',p.old))
  else add(el,'small','If so, change its state below: dormant if you keep it for an emergency, retired if it can go.')
  button(row,'Not this, both are needed',async()=>{try{await api('/inventory/successors',{old:p.old,new:p.new});el.replaceChildren();add(el,'p','Noted. You are not asked again about these two.','good')}catch(e){said.textContent=e.message}})
 }
}
