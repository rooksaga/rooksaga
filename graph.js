// One graph explorer for portfolio, directory, inventory and knowledge.
async function graphView(parent,focus={}){
 const root=add(parent,'section','','knowledge')
 let g
 try{g=focus.graph||await api('/graph/manage')}catch(e){add(root,'p',e.message);return}
 // The person has moved on while this was loading.
 if(!root.isConnected)return
 const {nodes,edges}=g, entries=Object.entries(nodes),records=Object.values(g.records||{})
 const active=entries.filter(([,n])=>n.active!==false)
 const services=active.filter(([,n])=>n.service)
 const name=k=>nodes[k]?.name||'Unavailable'
 const label=k=>(nodes['class:'+nodes[k]?.category]?.name||nodes[k]?.kind)+' · '+name(k)
 const nav=add(root,'div','','tools'),status=add(root,'p',focus.notice||'','good'),body=add(root,'section')
 status.setAttribute('role','status')
 const pages=focus.bare?[]:['Explore','Portfolio','Organization','Relationships']
 let page=focus.page||'Explore'
 function go(p,key){
  // This view stands alone on another page. Everything else is on the map.
  if(focus.bare&&p!==page)return show('Map',{page:p,key})
  page=p;body.replaceChildren()
  for(const b of nav.children)b.classList.toggle('primary',b.textContent===p)
  if(p==='Explore')explore(key)
  else if(p==='Portfolio')portfolio()
  else if(p==='Activity')activity()
  else if(p==='Reconciliation')reconcile()
  else manage(p)
 }
 for(const p of pages)button(nav,p,()=>go(p))
 function field(parent,title,value='',type='text'){
  const el=add(add(parent,'label',title),'input')
  el.type=type;el.value=value||value===0?value:''
  return el
 }
 function select(parent,title,choices,value){
  const el=add(add(parent,'label',title),'select')
  el.setAttribute('aria-label',title)
  for(const x of choices){
   const [id,text]=Array.isArray(x)?x:[x,x]
   add(el,'option',text).value=id
  }
  if(value!==undefined)el.value=value
  return el
 }
 const choose=(test)=>[['','Choose a record'],...active.filter(([,n])=>test(n)).map(([k])=>[k,label(k)])]
 function panel(box,title){
  const el=add(box,'details','','invbox')
  add(el,'summary',title)
  return el
 }
 function jump(box,key){button(box,label(key),()=>go('Explore',key),'item')}
 function details(box,r){
  const evidence=panel(box,'Evidence and review')
  add(evidence,'p',r.evidence||r.reason||'Derived from the linked record.')
  add(evidence,'small',[r.authority,r.origin,r.confidence!=null?r.confidence+'% confidence':'',r.actor&&personName(r.actor),
   r.verified?date(r.verified):r.observed?date(r.observed):'',r.start?'From '+r.start:'',r.until?'Until '+r.until:''].filter(Boolean).join(' · '))
 }
 function explore(key){
  mapExplorer(body,g,key,{
   review(card,edge){
    if(edge.stale)add(card,'strong','Identity evidence changed · review again')
    if(edge.review?.stale)add(card,'strong','Source changed · verify again','tag')
    if(g.manager&&!edge.record){
     const review=panel(card,edge.review?'Review again':'Verify connection')
     const previous=g.records[edge.review?.record]
     form(review,'verification',{...previous,name:edge.relation,source:edge.source,target:edge.target,basis:edge.basis})
    }
   },
   async reload(){
    const graph=await api('/graph/manage')
    if(!root.isConnected)return
    parent.replaceChildren()
    await graphView(parent,{page:'Explore',graph})
    parent.querySelector('[data-pick="tool:refresh"]')?.focus({preventScroll:true})
   },
  })
 }
 function profile(box,p){
  add(box,'small','Criticality · '+p.criticality,'good')
  for(const [title,value] of [['Outcome',p.outcome],['Commitment',p.commitment],['Support',p.support]])if(value)add(box,'p',title+' · '+value)
  details(box,p)
 }
 function portfolio(){
  add(body,'p','Describe the outcome, commitments and support for a service or offering. Assign accountability, support teams and consumers under Relationships.')
  const row=add(body,'div','','tools')
  button(row,'Manage offerings',()=>show('Knowledge',{page:'Service ownership'}))
  button(row,'Open services',()=>show('Inventory','Services'))
  if(!services.length)add(body,'p','Create a service in Inventory first.')
  for(const [key,n] of services){
   const box=panel(body,(n.parent_service?name(n.parent_service)+' / ':'')+n.name)
   if(n.portfolio)profile(box,n.portfolio)
   else add(box,'p','No reviewed commitments yet.')
   for(const e of edges.filter(e=>e.target===key&&e.record))add(box,'p',name(e.source)+' · '+e.relation)
   jump(box,key)
   if(g.manager)form(panel(box,'Edit portfolio'), 'portfolio',records.find(r=>r.active&&r.type==='portfolio'&&r.target===key)||{target:key})
  }
 }
 function title(r){
  if(r.type==='entity')return r.kind+' · '+r.name
  if(r.type==='portfolio')return 'Portfolio · '+name(r.target)
  return name(r.source)+' → '+(r.type==='delegation'?r.policy:r.role?name(r.role):r.name)+' → '+name(r.target)
 }
 function manage(p){
  const agents=p==='Agents',org=p==='Organization'
  if(agents&&g.manager)personalAgents(add(body,'section'))
  add(body,'p',org?'Use a person for a human and a user account for a login. Connect them under Relationships. Directory groups can hold assignments.':
   agents?'What machine agents may change: an active agent with access can read this organization’s graph and published articles. Say for which article, item, class or place it may propose changes, until an end date. An administrator decides about every proposal.':
   'Connect records or assign a role for a defined period. Review source relationships directly in Explore. End dates are exclusive.')
  if(org)button(body,'Users and groups',()=>show('People'))
  if(g.manager){
   for(const [type,caption] of (org?[['entity','New organization record']]:agents?[['delegation','Let an agent propose changes']]:[['relationship','New relationship'],['assignment','Assign role']]))
    form(panel(body,caption),type,{})
   for(const r of records.filter(r=>org?r.type==='entity'&&r.kind!=='Agent':agents?r.kind==='Agent'||r.type==='delegation':['assignment','relationship','verification'].includes(r.type))){
    const state=!r.active?'Retired':r.until&&r.until<=g.as_of?'Expired':r.start&&r.start>g.as_of?'Scheduled':'Current'
    const box=panel(body,state+' · '+title(r))
    details(box,r)
    if(r.type==='entity')jump(box,'entity:'+r.id)
    if(r.active)form(panel(box,'Review or retire'),r.type,r)
   }
  }else{
   for(const [k,n] of entries.filter(([,n])=>org?g.kinds.includes(n.kind)&&n.kind!=='Agent':agents?n.kind==='Agent':false))jump(body,k)
   if(p==='Relationships')for(const e of edges.filter(e=>e.record))button(body,name(e.source)+' → '+e.relation+' → '+name(e.target),()=>go('Explore',e.source),'item')
  }
 }
 function reconcile(){
  add(body,'p','Names and shared addresses are clues. Check independent evidence. Decisions keep both records and all source observations. They never merge login permissions.')
  if(!g.candidates.length)add(body,'p','No unresolved candidates.')
  if(g.more)add(body,'p','Additional matches exist. Narrow shared identifiers before reviewing all matches.')
  for(const candidate of g.candidates){
   const {source,target,basis,hints,prior}=candidate
   const box=panel(body,label(source)+' / '+label(target))
   add(box,'p','Shared signals · '+hints.join(', '))
   for(const id of [source,target]){
    jump(box,id)
    add(box,'small',id.slice(-8)+' · '+(nodes[id].purpose||nodes[id].evidence||nodes[id].kind))
   }
   if(prior)add(box,'p','Evidence changed. Retire the earlier decision below before deciding again.')
   else form(panel(box,'Review identity'),'identity',{source,target,basis,origin:'confirmed'})
  }
  for(const r of records.filter(r=>r.type==='identity'&&r.active)){
   const box=panel(body,'Reviewed · '+title(r))
   details(box,r);form(panel(box,'Review or retire'),r.type,r)
  }
 }
 function activity(){
  add(body,'h3','Agent proposals')
  if(!g.drafts.length)add(body,'p','No agent submissions.')
  for(const d of g.drafts)add(body,'p',date(d.recorded_at)+' · '+personName(d.author)+' · '+d.title+' v'+d.revision+' · '+d.note+' · delegation '+d.delegation.slice(0,8)+' v'+d.delegation_revision)
  add(body,'h3','Recent graph changes')
  for(const h of g.history){
   const box=panel(body,date(h.recorded_at)+' · '+title(h.body)+' · v'+h.revision)
   add(box,'p',personName(h.actor)+' · '+(h.body.active?'Saved':'Retired'))
   details(box,h.body)
  }
 }
 function form(box,type,r){
  box.addEventListener('toggle',()=>{
   if(!box.open||box.children.length>1)return
   const inputs={},grid=add(box,'div','','invpair')
   const text=(key,title,format='text',fallback='')=>inputs[key]=field(grid,title,r[key]??fallback,format)
   const pick=(key,title,values)=>inputs[key]=select(grid,title,values,r[key]||undefined)
   const fixed={type,id:r.id,revision:r.revision||0,basis:r.basis}
   if(type==='entity'){
    if(r.kind)fixed.kind=r.kind
    else pick('kind','Record type',g.kinds.filter(k=>k!=='Agent'))
    text('name','Display name')
    if(r.kind==='Agent'){
     if(r.id)fixed.binding=r.binding
     else pick('binding','Configured identity',[['','Unbound · no access'],...g.bindings])
     add(grid,'small','Only operator-configured aliases appear here. Never enter access keys.')
    }
   }else if(type==='portfolio'){
    fixed.target=r.target
    pick('criticality','Criticality',['Unassessed','Low','Moderate','High','Critical'])
    text('outcome','Service outcome');text('commitment','Commitments');text('support','Support arrangements')
   }else{
    if(type==='identity'&&!r.id){
     fixed.source=r.source;fixed.target=r.target
     pick('name','Identity decision',['distinct identities','same identity'])
    }else if(r.id||type==='verification'){
     Object.assign(fixed,{source:r.source,target:r.target,name:r.name,role:r.role||''})
    }else if(type==='relationship'){
     const verb=pick('name','Connection',Object.keys(g.links))
     const endpoints=add(grid,'div')
     function reset(){
      endpoints.replaceChildren()
      const [from,to]=g.links[verb.value]
      inputs.source=select(endpoints,'From',choose(n=>from.includes(n.kind)))
      inputs.target=select(endpoints,'To',choose(n=>to.includes(n.kind)))
     }
     verb.onchange=reset;reset()
    }else if(type==='assignment'){
     pick('source','Assigned to',choose(n=>['Person','user','group','Agent','Service account'].includes(n.kind)))
     pick('role','Role',choose(n=>n.kind==='Role'))
     pick('target','Applies to',choose(()=>true))
    }else{
     pick('source','Agent',choose(n=>n.kind==='Agent'))
     pick('target','For this article, item, class or place',choose(n=>['article','item','class','place'].includes(n.kind)))
     add(grid,'small','An item includes what it relies on and its articles. A class or place includes everything in it. The agent also needs a group with the role Propose.')
    }
    if(type==='delegation')pick('policy','Permission',[['Propose draft','Propose changes'],['Handle feedback','Answer and close feedback'],['Ask people','Ask the people who look after it'],['Read only','Read only']])
    if(type!=='identity')text('start','Valid from','date')
    if(type!=='identity')text('until',['assignment','delegation'].includes(type)?'End date (required)':'End date','date')
   }
   text('authority','Authoritative source')
   text('evidence','Evidence or reason')
   if(type==='identity')fixed.origin='confirmed'
   else pick('origin','Origin',['declared','discovered','inferred','confirmed'])
   const confidence=text('confidence','Confidence (%)','number',100)
   confidence.min=0;confidence.max=100
   const msg=add(box,'p');msg.setAttribute('role','alert')
   async function save(active){
    const values=Object.fromEntries(Object.entries(inputs).map(([k,el])=>[k,el.value]))
    if(!values.authority.trim()||!values.evidence.trim()){msg.textContent='Provide a source and evidence.';return}
    if(!confirm(active?'Confirm this reviewed graph change?':'Retire this record and preserve its history?'))return
    box.inert=true
    try{
     await api('/graph/records',{...fixed,...values,active,start:values.start||null,until:values.until||null,confidence:Number(values.confidence)})
     parent.replaceChildren()
     await graphView(parent,{page,bare:focus.bare,notice:active?'Change recorded.':'Record retired.'})
    }catch(e){msg.textContent=e.message}
    finally{box.inert=false}
   }
   const actions=add(box,'div','','tools')
   button(actions,'Confirm and save',()=>save(true),'primary')
   if(r.id)button(actions,'Retire',()=>save(false))
  })
 }
 go(page,focus.key)
}
