// Until when the software here gets security updates, from a public list.
async function endsBox(box){
 let d;try{d=await api('/inventory/ends')}catch{return}
 if(!box.isConnected)return
 add(box,'h2','Software')
 if(!d.on){
  add(box,'p','A free public list can say until when your software gets security updates. It learns only the public name of a product, never a version or a machine.')
  if(d.manager)button(box,'Open “End dates of software” in the App Store',()=>show('App Store','dates.read'))
  return
 }
 const said=add(box,'p');said.setAttribute('role','status')
 const again=()=>{box.replaceChildren();return endsBox(box)}
 if(!d.rows.length)add(box,'p','No CI has the name of its software yet. Proxmox reports it for its nodes with the next preview. For others, add “Software” and “Version” to the CI.')
 const groups=new Map();for(const r of d.rows){const k=JSON.stringify([r.software,r.line||r.version,r.product]);groups.set(k,[...(groups.get(k)||[]),r])}
 for(const rows of groups.values()){
  const r=rows[0],el=add(box,'article'),services=[...new Set(rows.flatMap(x=>x.services))]
  add(el,'h3',r.software+(r.line||r.version?' '+(r.line||r.version):''))
  const day=t=>measure.day(t)
  if(r.ended)add(el,'p','No more security updates'+(r.ends?' since '+day(r.ends):'')+'.','tag')
  else if(r.ends)add(el,'p','Security updates until '+day(r.ends)+'.',r.days<=90?'tag':'')
  else add(el,'p',r.known?'It still gets security updates. The list names no end.':!r.version?'The version is not known.':r.product===''?'The list has nothing about it.':r.product?'The list does not know this version.':'It is not clear which entry of the list this is.')
  if(r.version)add(el,'small',{running:'By the version that runs, ',recorded:'By the version somebody recorded, ',planned:'By the version the automation asks for, not by one that is known to be installed, '}[r.basis]+r.version+'.')
  if(services.length)add(el,'p','Services that rely on it · '+services.join(', '))
  const on=add(el,'p','On ');rows.forEach((x,n)=>{if(n)on.append(' ');button(on,x.name,()=>show('Inventory','Items',x.item))})
  if(r.read_at){const a=add(add(el,'small','Read '+day(r.read_at.slice(0,10))+(r.stale?', and it could not be read again since':'')+' · '),'a','endoflife.date');a.href=r.link;a.target='_blank';a.rel='noreferrer'}
  if(d.manager&&!r.product&&d.products.length){
   const form=add(el,'div','','tools'),pick=add(add(form,'label','Entry of the list'),'select')
   add(pick,'option','Choose').value='?';add(pick,'option','None of them').value='';for(const p of d.products)add(pick,'option',p.label).value=p.name
   if(r.product==='')pick.value=''
   button(form,'Save',async()=>{if(pick.value==='?')return;said.textContent='Reading …';try{await api('/inventory/ends/match',{software:r.software,product:pick.value});await again()}catch(e){said.textContent=e.message}})
  }
 }
 if(d.manager&&d.rows.length)button(box,'Read again now',async()=>{said.textContent='Reading …';try{await api('/inventory/ends/refresh',{});await again()}catch(e){said.textContent=e.message}})
}
