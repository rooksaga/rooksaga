// Settings · Import and export: records from a file, one by one after a look, and the inventory out to a file.
addAt('import and export',async box=>{
 // By the time the answer is here, another page may be drawn. The mark leaves with the old one.
 const mark=add(box,'span'),offered=await api('/knowledge/exchange').catch(()=>null)
 if(!offered||!mark.isConnected)return
 mark.remove()
 function download(value,name){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}))
  a.download=name+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 }
 function pick(box,label,options,initial){
  const el=add(add(box,'label',label),'select')
  for(const [key,text] of options)add(el,'option',text).value=key
  if(initial!==undefined)el.value=initial
  return el
 }
 function field(box,label,placeholder){
  const el=add(add(box,'label',label),'input')
  el.placeholder=placeholder
  return el
 }
 function details(box,title){
  const el=add(box,'details','','invbox')
  add(el,'summary',title)
  return el
 }
 add(box,'h2','Review a migration')
 add(box,'p','Use a minimized, authorized file. Preview sends it to your installation for analysis. Remove secrets and personal notes first. Nothing is saved until you accept a record.')
 const area=add(box,'section')
 const profile=pick(area,'File profile',[['exchange','Model exchange JSON'],...Object.entries(offered.profiles).map(([id,p])=>[id,p.name+' · CSV or JSON'])])
 const ns=field(area,'Source namespace','Stable identifier for a single source')
 const hint=add(area,'p')
 const file=field(area,'File up to 2 MB','')
 file.type='file';file.accept='.json,.csv'
 const actions=add(area,'div','','tools'),msg=add(area,'p'),out=add(area,'section')
 msg.setAttribute('role','status')
 const endpoint='/knowledge/exchange'
 let active=0
 function reset(){
  active++;out.replaceChildren();msg.textContent=''
  const p=offered.profiles[profile.value]
  ns.parentElement.hidden=!p
  hint.textContent=p?'Columns read · '+[p.identity,p.label,p.category,...Object.keys(p.fields)].join(', ')+'. Other columns are ignored. Unknown classes need review.':'Includes its own namespace. Review location and class definitions before choosing their local equivalents.'
 }
 profile.onchange=file.onchange=ns.oninput=reset;reset()
 function review(source,plan,d){
  out.replaceChildren()
  const rows=plan.rows,changes=rows.filter(r=>!r.unchanged)
  add(out,'h2',plan.namespace)
  add(out,'p',rows.length+' records · '+changes.length+' to review · '+rows.filter(r=>r.matches.length||r.similar).length+' possible matches · '+rows.filter(r=>!r.category).length+' unmapped · '+plan.edges.length+' relationships')
  if(plan.classes.length||plan.locations.length){
   const notes=details(out,'Source classes and locations')
   add(notes,'p','Create or identify the corresponding local definitions under Settings and Inventory. Source trees are never created automatically.')
   add(notes,'pre',JSON.stringify({classes:plan.classes,locations:plan.locations},null,2))
  }
  async function accept(btn,decision){
   if(!decision.reason.trim()){msg.textContent='Explain this decision before saving.';msg.scrollIntoView();return}
   btn.disabled=true
   const generation=active
   try{
    await api(endpoint,{...source,decision:{...decision,revision:plan.revision}})
    if(generation===active)await preview(source,'Decision saved. ')
   }catch(e){msg.textContent=e.message;msg.scrollIntoView();btn.disabled=false}
  }
  function path(dict,id){
   const names=[]
   while(id){names.unshift(dict[id].name);id=dict[id].parent}
   return names.join(' / ')
  }
  const targets=itemChoices(d)
  const query=field(out,'Filter records','Name or source ID'),list=add(out,'div')
  const pager=add(out,'div','','tools')
  function render(offset){
   list.replaceChildren();pager.replaceChildren()
   const filtered=changes.filter(r=>(r.name+' '+r.external).toLowerCase().includes(query.value.toLowerCase()))
   for(const row of filtered.slice(offset,offset+20)){
    const box=details(list,row.name+' · '+(row.linked?'Changed':row.matches.length||row.similar?'Possible match':'New')+' · '+(row.category||'Review class'))
    add(box,'p','Source ID · '+row.external)
    if(row.left_out?.length)add(box,'p','Left out: '+row.left_out.join(' '),'tag')
    if(row.similar)add(box,'p','Another record in this file shares a name or identifier. Check both before creating a new CI.','tag')
    for(const id of row.matches)add(box,'p','Check existing CI · '+d.item[id].name+' · '+id.slice(0,6),'tag')
    add(box,'pre',JSON.stringify(row.raw,null,2))
    const target=pick(box,'Decision',row.linked?targets.filter(([id])=>id===row.linked):[['','Choose a decision'],['new','Create separate CI'],...targets])
    const cls=pick(box,'Local class',[['','Choose a class'],...Object.entries(d.class).map(([id])=>[id,path(d.class,id)])],row.category||'')
    const place=pick(box,'Local location',[['','Unassigned'],...Object.entries(d.place).map(([id])=>[id,path(d.place,id)])])
    const why=field(box,'Review reason','What does this support?')
    const sync=()=>{const item=d.item[target.value];cls.disabled=place.disabled=!!item;cls.value=item?.category||row.category||'';place.value=item?.place||''}
    target.onchange=sync;sync()
    const b=button(box,'Accept record',async()=>{
     if(!target.value||!cls.value){msg.textContent='Select a decision and local class.';msg.scrollIntoView();return}
     if(target.value==='new'&&row.matches.length&&!await askFirst('Have you verified that this is distinct from every suggested match?'))return
     accept(b,{ref:row.ref,proof:row.proof,action:target.value==='new'?(row.matches.length?'distinct':'create'):'link',target:target.value,category:cls.value,place:place.value,reason:why.value})
    },'primary')
   }
   if(offset)button(pager,'Previous',()=>render(offset-20))
   if(offset+20<filtered.length)button(pager,'Next',()=>render(offset+20))
  }
  query.oninput=()=>render(0);render(0)
  if(plan.edges.length)add(out,'h2','Review relationships')
  for(const e of plan.edges){
   const box=details(out,e.raw.from+' → '+e.name+' → '+e.raw.to)
   add(box,'p',e.raw.reason)
   if(e.exists)add(box,'p','Already linked.')
   else if(!e.subject||!e.target||e.subject===e.target)add(box,'p','Review both endpoints as distinct CIs first.')
   else{
    add(box,'p',d.item[e.subject].name+' → '+e.name+' → '+d.item[e.target].name)
    const reason=field(box,'Evidence for this link','Why does this relationship hold?')
    const b=button(box,'Accept relationship',()=>accept(b,{action:'edge',ref:e.ref,reason:reason.value}))
   }
  }
 }
 async function preview(source,prefix=''){
  const generation=++active
  msg.textContent='Checking records…';out.replaceChildren()
  try{
   const [plan,d]=await Promise.all([api(endpoint,source),api('/inventory')])
   if(generation!==active)return
   if(plan.revision!==d.revision)throw Error('Inventory changed. Preview again.')
   msg.textContent=prefix+'Preview only · '+plan.rows.filter(r=>r.unchanged).length+' unchanged.'
   review(source,plan,d)
  }catch(e){if(generation===active)msg.textContent=e.message}
 }
 button(actions,'Preview file',async()=>{
  const selected=file.files[0]
  if(!selected||selected.size>2000000){msg.textContent='Choose a file up to 2 MB.';return}
  const source={profile:profile.value,namespace:ns.value.trim()}
  const generation=active
  source.file=await selected.text()
  if(generation===active)preview(source)
 },'primary')
 button(actions,'Try astronomy example',()=>{
  profile.value='exchange';file.value='';reset();preview({profile:'exchange',file:JSON.stringify(offered.example)})
 })
 const exp=details(box,'Export reviewed inventory')
 add(exp,'p','The export includes names, locations, reasons and current evidence. Keep it private. Credentials and deployment settings are excluded. This is a snapshot, not a backup.')
 const label=field(exp,'Export namespace','Reuse the same name for this installation')
 const status=add(exp,'p')
 button(exp,'Download inventory JSON',async()=>{
  if(!await askFirst('Download this tenant’s inventory to this device?'))return
  try{download(await api(endpoint,{profile:'export',namespace:label.value.trim()}),'inventory');status.textContent='Export prepared.'}
  catch(e){status.textContent=e.message}
 })
})
