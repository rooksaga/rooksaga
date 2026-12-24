// One details panel for every record and connection. Text only: names in records are untrusted.
const edgeID=e=>[e.source,e.relation,e.target,e.context||'',e.record||e.ref||''].join('|')
const PHRASES={'member of':'is a member of','child of':'sits under','classified as':'is classified as','located in':'is located in',
 'accountable for':'is accountable for','offering of':'is an offering of','default for':'is the default for','follows':'follows the responsibility set in',
 'evidence for':'is evidence for','holds role':'holds a role for work on','Read only':'may read','Propose draft':'may propose changes for','Handle feedback':'may answer feedback about','Ask people':'may ask people about'}
const MEANINGS={'member of':'Membership of a group. It never grants access here.','child of':'A place in a hierarchy of classes or locations.',
 'classified as':'The class says what kind of thing this is.','located in':'Where the thing is.','documents':'The article describes this record.',
 'knowledge steward':'Who keeps the knowledge up to date.','accountable for':'Who answers for the outcome.','supports':'Who helps when something is wrong.',
 'consumes':'Who uses it.','offering of':'A defined variant of a service.','evidence for':'What a source reported about this CI.',
 'same identity':'Two records that were reviewed as one thing. Both are kept.','belongs to':'Part of an organization or unit.',
 'follows':'The article takes its knowledge steward from this assignment.','default for':'Applies to offerings without their own steward.'}
function sentence(g,e){
 const name=k=>'“'+(g.nodes[k]?.name||'Unavailable record')+'”'
 const a=name(e.source),b=name(e.target)
 if(e.relation==='knowledge steward')return b+' is the knowledge steward of '+a+'.'
 if(e.relation==='same identity')return a+' and '+b+' are recorded as the same thing.'
 if(e.role)return a+' has the role “'+e.relation+'” for '+b+'.'
 if(e.relation==='holds role')return a+' holds a role for '+name(e.context)+': '+b+'.'
 return a+' '+(PHRASES[e.relation]||e.relation)+' '+b+'.'
}
// By which sign a source knows a CI again. Only a name is weak: under a new one it reports something new.
function recognised(el,source,before=''){
 const by=source.known_by;if(!by)return
 add(el,'p',before+'It is recognised by '+by.by+'.'+(by.weak?' That is weak: with a new name it looks like something new there.':''),by.weak?'tag':'')
}
// Short words shown next to a connection, on the map, in lists and in the panel.
function marks(e){
 const out=[]
 if(e.inherited)out.push('inherited')
 if(e.review)out.push(e.review.stale?'verify again':'verified')
 else if(e.stale)out.push('review again')
 else if(e.record&&e.origin==='confirmed')out.push('verified')
 else if(['inferred','discovered'].includes(e.origin))out.push('suggested')
 return out
}
function reviewText(e){
 const by=r=>(r.actor?' by '+personName(r.actor):'')+(r.verified?' on '+date(r.verified):'')
 if(e.review)return e.review.stale?'Was verified'+by(e.review)+', but the records changed since. Verify it again.':'Verified'+by(e.review)+'.'
 if(e.stale)return 'Was reviewed, but the evidence changed since. Review it again.'
 if(e.record&&e.origin==='confirmed')return 'Verified: reviewed and confirmed'+by(e)+'.'
 if(['inferred','discovered'].includes(e.origin))return 'Suggested: '+e.origin+' and not yet verified.'
 if(e.origin==='derived')return 'Worked out from another record. Not verified on its own.'
 return 'Recorded, not separately verified.'
}
function statusText(n){
 if(n.life==='retired')return 'Retired. Kept for history; its connections are not counted.'
 if(n.active===false)return 'Inactive. The record exists but does not currently apply.'
 if(n.life==='planned')return 'Planned. Not yet in use.'
 if(n.life==='dormant')return 'Dormant. Switched off on purpose and kept.'
 if(n.life==='phasing-out')return 'Phasing out. It still runs, but gets no new use.'
 if(n.life==='archived')return 'Archived. Only a copy is left.'
 if(n.life||n.active===true)return 'Active'+(n.now?' · '+measure.words(n.now.says):'')
 return 'No status is kept for this kind of record.'
}
const shortStatus=n=>n.life==='retired'?'Retired':n.active===false?'Inactive':({planned:'Planned',dormant:'Dormant','phasing-out':'Phasing out',archived:'Archived'})[n.life]||(n.now&&n.now.state!=='running'?{resting:'Resting','on-demand':'On demand',maintenance:'In maintenance'}[n.now.state]:'')
const typeName=(g,n)=>g.nodes['class:'+n.category]?.name||(n.kind==='class'?'Class':n.kind==='place'?'Location':n.kind==='item'?'CI':
 n.kind==='article'?'Article':n.kind==='user'?'User':n.kind==='group'?'Group':n.kind||'Record')

// Why this value is shown, in one sentence.
function whyFact(r){
 const feeds=new Set(r.facts.map(f=>f.feed))
 if(r.value==null)return 'Sources say different things, and '+r.priority+' leads here but says nothing. Nothing is chosen until a person decides.'
 if(r.conflict)return feeds.has(r.priority)?'Shown because '+r.priority+' leads on this. Another source says something else.':'Sources say different things. '+r.priority+' leads on this and says nothing.'
 if(r.provisional)return 'Provisional: '+r.priority+' leads on this and has not said anything yet.'
 return feeds.size>1?'All sources agree. '+r.priority+' leads on this.':'Main source · '+r.priority
}
// What changed from one version to the next. Values are shown the same way as everywhere else.
function changesBetween(a,b,name=x=>x){
 const flat=(o,path='')=>Object.entries(o||{}).flatMap(([k,v])=>v&&typeof v==='object'&&!Array.isArray(v)?flat(v,path+k+'.'):[[path+k,v]])
 const from=new Map(flat(a)),to=new Map(flat(b)),out=[],words={name:'Name',category:'Class',place:'Location',active:'In use',parent:'Under'}
 for(const k of new Set([...from.keys(),...to.keys()])){
  if(k==='reason'||k==='life.reason'||JSON.stringify(from.get(k))===JSON.stringify(to.get(k)))continue
  const field=k.startsWith('fields.')?k.slice(7):'',say=v=>v===undefined||v===''?'nothing':v===true?'yes':v===false?'no':field?measure.shown(field,v):Array.isArray(v)?v.map(x=>typeof x==='object'?JSON.stringify(x):x).join(', ')||'nothing':String(name(v))
  out.push((field?measure.label(field):words[k]||k.replace(/[._]/g,' '))+': '+say(from.get(k))+' → '+say(to.get(k)))
 }
 return out
}
function dataTable(into,groups){
 const find=add(add(into,'label','Search these values'),'input'),body=add(into,'div'),none=add(into,'p');find.type='search';none.setAttribute('role','status')
 const draw=()=>{
  const words=pickFold(find.value).split(' ').filter(Boolean);body.replaceChildren();let n=0
  for(const [title,rows] of groups){
   const fits=rows.filter(r=>words.every(w=>pickFold([r.label,r.key,r.shown,r.exact].join(' ')).includes(w)));if(!fits.length)continue
   add(body,'h3',title);const list=add(body,'dl')
   for(const r of fits){n++;const t=add(list,'dt',r.label);if(r.key)t.title=r.key+(r.kind?' · '+r.kind:'');const v=add(list,'dd',String(r.shown));if(r.exact)v.title=r.exact}
  }
  none.textContent=n?'':'Nothing fits.'
 }
 find.oninput=draw;draw()
}
// What an item needs and what a failure of it reaches. The server decides, the page only draws.
function layersView(into,ref,pick,later){
 const bar=add(into,'div','','tools'),body=add(into,'div'),ways=[['needs','What it needs'],['affects','What a failure affects']]
 const EFFECT={needs:{yes:'',unclear:'Not clear if needed',no:'Helps, works without it'},affects:{yes:'',unclear:'Not clear if affected',no:'Not affected, works on'}}
 const go=way=>{
  for(const b of bar.children){const on=b.dataset.way===way;b.setAttribute('aria-pressed',on)}
  body.replaceChildren()
  later(body,'/inventory/layers/'+encodeURIComponent(ref)+'?way='+way,d=>{
   if(!body.isConnected)return
   add(body,'p',d.note)
   for(const l of d.layers){
    add(body,'h3',l.name+' · '+l.rows.length)
    for(const r of l.rows){
     const b=button(body,'',()=>pick(r.item),'item layer '+r.effect);add(b,'strong',r.name)
     add(b,'small',[EFFECT[way][r.effect],r.state!=='active'&&r.state,r.path.map(s=>d.names[s.subject]+' '+s.label+' '+d.names[s.target]).join(', ')].filter(Boolean).join(' · '))
    }
   }
  })
 }
 for(const [way,text] of ways)button(bar,text,()=>go(way)).dataset.way=way
 go('needs')
}
function detailPanel(parent,g,actions){
 const box=add(parent,'aside','','detail')
 box.setAttribute('aria-label','Details')
 const narrow=matchMedia('(max-width:900px)')
 let seq=0,current=null,tab='Overview'
 const name=k=>g.nodes[k]?.name||'Unavailable record'
 function empty(){
  seq++;current=null
  box.classList.remove('open')
  document.body.classList.remove('sheet-open')
  box.removeAttribute('role');box.removeAttribute('aria-modal')
  box.replaceChildren()
  add(box,'p','Select a record or a connection to see its details.')
 }
 function head(kind,title){
  box.replaceChildren()
  box.classList.add('open')
  if(narrow.matches){box.setAttribute('role','dialog');box.setAttribute('aria-modal','true');document.body.classList.add('sheet-open')}
  const row=add(box,'div','','row')
  add(row,'small',kind,'grow good')
  button(row,'Close',actions.close)
  const h=add(box,'h2',title)
  h.tabIndex=-1
 }
 function value(list,title,text,cls=''){
  add(list,'dt',title)
  add(list,'dd',text,cls)
 }
 function link(into,edge,text){
  button(into,text||sentence(g,edge),()=>actions.select({type:'edge',id:edgeID(edge)}),'item')
 }
 // A slower answer for an earlier selection or tab is dropped.
 async function later(into,path,draw){
  const mine=seq
  const wait=add(into,'p','Loading…')
  wait.setAttribute('role','status')
  try{
   const data=await api(path)
   if(mine!==seq||!into.isConnected)return
   wait.remove();draw(data)
  }catch(e){
   if(mine!==seq||!into.isConnected)return
   wait.textContent='Could not load this. '+e.message
   wait.setAttribute('role','alert')
  }
 }
 function overview(into,key,n){
  const list=add(into,'dl')
  value(list,'Name',n.name)
  value(list,'Type',typeName(g,n))
  const purpose=n.purpose||n.evidence
  value(list,'Purpose',purpose||'Not recorded',purpose?'':'missing')
  value(list,'Status',statusText(n))
  // Where people open it. The machine below may serve many names, so only its own ones stand here.
  if(n.kind==='item'){
   const twin=document.createElement('p'),title=add(list,'dt','Web address'),open=add(list,'dd');title.hidden=open.hidden=twin.hidden=true;list.before(twin)
   staticFacts(key.slice(5),d=>{
    open.replaceChildren();twin.replaceChildren();twin.hidden=!d.twin
    // What somebody looks for here may be written there.
    if(d.twin){add(twin,'span','This looks like the same as “'+d.twin.name+'”. What is missing here may be there. ');button(twin,'Open '+d.twin.name,()=>show('Inventory','Items',d.twin.item),'quiet');if(myRole==='administrator')button(twin,'Decide',()=>show('Duplicates'),'quiet')}
    const names=d.facts.filter(f=>f.attribute==='web_addresses'&&f.state==='seen').flatMap(f=>f.value.split(/,\s*/)).filter((x,i,all)=>/^(https?:\/\/)?[a-z0-9.-]+(:\d+)?(\/\S*)?$/i.test(x)&&all.indexOf(x)===i)
    // One application can serve many websites. The first ones are enough at a glance.
    const rest=names.length>5?document.createElement('details'):null;if(rest)add(rest,'summary',names.length-4+' more')
    for(const [i,x] of names.entries()){const a=add(add(rest&&i>3?rest:open,'div'),'a',x.replace(/^https?:\/\//i,''));a.href=/^https?:/i.test(x)?x:'https://'+x;a.target='_blank';a.rel='noreferrer'}
    if(rest)open.append(rest)
    title.hidden=open.hidden=!names.length
   }).catch(()=>{})
  }
  if(n.kind==='item'){
   const places=g.edges.filter(e=>e.source===key&&e.relation==='located in')
   value(list,'Location',places.map(e=>name(e.target)).join(', ')||'Not recorded',places.length?'':'missing')
  }
  // Only explicit responsibility. Membership or participation is never treated as responsibility.
  const who=[...g.edges.filter(e=>e.target===key&&(['accountable for','supports'].includes(e.relation)||e.role)),
   ...g.edges.filter(e=>e.source===key&&e.relation==='knowledge steward')]
  add(list,'dt','Responsible')
  const owners=add(list,'dd',who.length?'':'Not recorded',who.length?'':'missing')
  for(const e of who)link(owners,e)
  if(n.kind==='article'){
   value(list,'Review by',n.review_on||'Not recorded',n.review_on?'':'missing')
   value(list,'Expires',n.expires||'No expiry date')
   if(n.flags?.length)value(list,'Needs attention',n.flags.join(' · '),'tag')
  }
  if(n.portfolio)for(const [title,key] of [['Criticality','criticality'],['Outcome','outcome'],['Commitment','commitment'],['Support','support']])
   value(list,title,n.portfolio[key]||'Not recorded',n.portfolio[key]?'':'missing')
  if(['retired','dormant','phasing-out','archived'].includes(n.life)){
   const more=add(into,'div')
   later(more,'/inventory',d=>{
    const ref=key.slice(5),item=d.item[ref]
    add(more,'p','Reason · '+(item?.life?.reason||'Not recorded'),'tag')
    for(const r of Object.values(d.relation))if(r.suspended&&[r.subject,r.target].includes(ref))
     add(more,'p','Kept, not counted: '+(d.item[r.subject]?.name||'Unavailable record')+' '+(r.label||r.name)+' '+(d.item[r.target]?.name||'Unavailable record'))
   })
  }
 }
 function connections(into,key){
  // Which source says what stands beside the facts.
  const own=g.edges.filter(e=>(e.source===key||e.target===key)&&e.relation!=='evidence for')
  if(!own.length)add(into,'p',g.nodes[key].life==='retired'?'Connections of a retired CI are not counted, so none are listed.':'No connections recorded.')
  for(const [title,list] of [['From this record',own.filter(e=>e.source===key)],['To this record',own.filter(e=>e.target===key)]]){
   if(!list.length)continue
   add(into,'h3',title+' · '+list.length)
   const rest=add(into,'div')
   let count=0
   const more=button(into,'',()=>page())
   function page(){
    for(const e of list.slice(count,count+=20))link(rest,e,sentence(g,e)+(marks(e).length?' ('+marks(e).join(', ')+')':''))
    more.textContent='Show '+Math.min(20,list.length-count)+' more'
    more.hidden=count>=list.length
   }
   page()
  }
 }
 function facts(into,key){
  later(into,'/inventory',data=>{
   const item=data.item[key.slice(5)]
   if(!item||data.revision!==g.inventory_revision){
    add(into,'p','Inventory changed. Reopen the map to see current facts.')
    return
   }
   if(item.earlier?.length)add(into,'p','Earlier names: '+item.earlier.join(', '))
   for(const [ref,l] of Object.entries(data.link))if(l.target===key.slice(5)){const s=data.source[ref];recognised(into,s,s.feed+' calls it “'+s.name+'”. ')}
   const fields=Object.entries(item.resolved)
   if(!fields.length)add(into,'p','No facts recorded for this CI.')
   for(const [field,r] of fields){
    const say=measure.apart(field,r.facts.map(f=>f.value))
    const row=add(into,'details','','invbox')
    const answer=r.value==null?'Unresolved':say(r.value)
    add(row,'summary',measure.label(field)+' · '+answer+(r.conflict?' · sources disagree':'')+(r.provisional?' · provisional':''))
    add(row,'small',whyFact(r))
    for(const f of r.facts)add(row,'p',f.feed+' · '+say(f.value)+' · '+date(f.observed)).title=measure.exact(field,f.value)
   }
  })
 }
 function structured(into,key,n){
  const basic=[['Name',n.name],['Type',typeName(g,n)],['Version',n.revision],['In use',n.active===false?'No':'Yes'],['Observed',n.observed&&date(n.observed)]].filter(([,v])=>v!==undefined&&v!==null&&v!=='')
  if(n.kind!=='item')return dataTable(into,[['This record',basic.map(([label,shown])=>({label,shown,key:''}))]])
  later(into,'/inventory',data=>{
   const item=data.item[key.slice(5)]
   if(!item||data.revision!==g.inventory_revision)return add(into,'p','Inventory changed. Reopen the map.')
   const groups=new Map([['This record',basic.map(([label,shown])=>({label,shown,key:''}))]])
   for(const [field,r] of Object.entries(item.resolved).sort((a,b)=>measure.label(a[0]).localeCompare(measure.label(b[0])))){
    const about=measure.row(field),name=!about?'Only in this installation':{identity:'Identity',configuration:'Configuration',state:'State',description:'Description'}[about.kind]||'Other'
    if(!groups.has(name))groups.set(name,[])
    groups.get(name).push({label:measure.label(field),key:field,shown:r.value==null?'Sources disagree':measure.shown(field,r.value),exact:r.value==null?'':measure.exact(field,r.value),kind:about?[about.type,about.unit].filter(Boolean).join(', '):typeof r.value})
   }
   dataTable(into,[...groups])
  })
 }
 function knowledge(into,key){
  const kind=g.nodes[key].kind,ref=key.slice(key.indexOf(':')+1)
  function render(matches){
   const links=new Map()
   for(const {doc,origins} of matches)links.set('article:'+doc.article,{origin:origins.join(' · '),doc,direct:origins.some(o=>o==='Direct'||o==='Offering')})
   for(const e of g.edges){
    const other=e.target===key?e.source:e.source===key?e.target:null
    if(other&&g.nodes[other]?.kind==='article'&&!links.has(other))links.set(other,{origin:e.relation,direct:true})
   }
   if(kind==='article')links.set(key,{origin:'Published article',direct:true})
   const known=[...links].filter(([id])=>g.nodes[id]).sort((a,b)=>b[1].direct-a[1].direct),above=known.filter(([,x])=>!x.direct).length;let title
   for(const [id,{origin,doc,direct}] of known){
    const article=g.nodes[id]
    if(above&&title!==direct){title=direct;add(into,'h3',direct?'About this record':'Applies from above')}
    const section=add(into,'details','','invbox')
    add(section,'summary',article.name)
    add(section,'small',[origin,'v'+article.revision,doc?.review_on&&'review by '+doc.review_on,...(article.flags||[]),doc?.overdue&&!article.flags?.length&&'review due'].filter(Boolean).join(' · '))
    if(key!==id)button(section,'Locate on map',()=>actions.select({type:'node',id}))
    section.ontoggle=()=>{
     if(!section.open||section.dataset.loaded)return
     section.dataset.loaded='yes'
     later(section,docsURL+'/'+encodeURIComponent(id.slice(8)),doc=>{
      if(doc.revision!==article.revision)return add(section,'p','Article changed. Reopen the map.')
      markdownView(section,doc.html)
     })
    }
   }
   if(!into.querySelector('details'))add(into,'p','No published knowledge linked here.')
  }
  if(!['item','class','place'].includes(kind))return render([])
  later(into,'/inventory',data=>{
   if(!data[kind][ref]||data.revision!==g.inventory_revision)return add(into,'p','Inventory changed. Reopen the map.')
   later(into,docsURL,library=>{render(documentationFor(data,library.published,kind,ref));ownLibrary(into,kind,ref)})
  })
 }
 function history(into,key){
  const at=key.indexOf(':'),kind=key.slice(0,at),ref=key.slice(at+1)
  const show=rows=>{
   if(!rows.length)add(into,'p','No changes have been recorded.')
   for(const [n,r] of rows.entries()){
    add(into,'p','Version '+r.revision+' · '+date(r.recorded_at)+' · '+personName(r.actor)+(r.proposed_by?', proposed by '+personName(r.proposed_by):''))
    add(into,'small',[r.body.life&&r.body.life.state+': '+r.body.life.reason,r.body.reason||r.body.evidence||r.body.name].filter(Boolean).join(' · '))
    const before=rows[n+1];if(!before){add(into,'small','First version');continue}
    const news=changesBetween(before.body,r.body,k=>g.nodes['class:'+k]?.name||g.nodes['place:'+k]?.name||k)
    for(const c of news.slice(0,12))add(into,'small',c,'change')
    if(news.length>12)add(into,'small','and '+(news.length-12)+' more changes')
    if(!news.length)add(into,'small','Confirmed again, nothing else changed')
   }
  }
  if(kind==='entity')show((g.history||[]).filter(h=>String(h.id)===ref))
  else later(into,'/inventory/history/'+kind+'/'+encodeURIComponent(ref),show)
 }
 function node(key){
  const n=g.nodes[key]
  head(typeName(g,n),n.name)
  const state=shortStatus(n)
  if(state)add(box,'strong',state,'tag')
  const tools=add(box,'div','','tools')
  actions.node?.(tools,key)
  const open=(text,go)=>button(tools,text,go)
  if(n.kind==='item')open('Open full record',()=>show('Inventory',n.service?'Services':'Items',key.slice(5)))
  else if(n.kind==='article')open('Open full record',()=>show('Knowledge',{article:key.slice(8)}))
  else if(n.kind==='class'||n.kind==='place')open(n.kind==='class'?'Open classes':'Open locations',()=>show('Inventory',n.kind==='class'?'Classes':'Locations'))
  else if(key.startsWith('directory:'))open('Open users and groups',()=>show('People'))
  else if(key.startsWith('entity:'))open(n.kind==='Agent'?'Open agents':'Open organization',()=>show('Graph',{page:n.kind==='Agent'?'Agents':'Organization'}))
  if(n.kind==='item')open('Trace service impact',()=>show('Knowledge',{item:key.slice(5)}))
  if(['item','article','class','place'].includes(n.kind))feedbackButton(tools,n.kind,key.slice(key.indexOf(':')+1),n.revision||0)
  const tabs={Overview:b=>overview(b,key,n),Connections:b=>connections(b,key)}
  if(n.kind==='item'&&n.life!=='retired')tabs['Right now']=b=>liveView(b,key.slice(5))
  if(n.kind==='item'){tabs.Facts=b=>facts(b,key);if(n.life!=='retired')tabs['Needs and affects']=b=>layersView(b,key.slice(5),(ref)=>actions.select({type:'node',id:'item:'+ref}),later)}
  tabs.Data=b=>structured(b,key,n)
  tabs.Knowledge=b=>knowledge(b,key)
  if(['item','class','place'].includes(n.kind)||key.startsWith('entity:')&&g.manager)tabs.History=b=>history(b,key)
  if(!tabs[tab])tab='Overview'
  const bar=add(box,'div','','tabs')
  bar.setAttribute('role','tablist')
  const content=add(box,'div')
  content.setAttribute('role','tabpanel');content.tabIndex=0
  function choose(next){
   tab=next;seq++
   for(const b of bar.children){
    const on=b.textContent===tab
    b.setAttribute('aria-selected',on);b.tabIndex=on?0:-1
   }
   content.setAttribute('aria-label',tab)
   content.replaceChildren()
   tabs[tab](content)
  }
  for(const t of Object.keys(tabs))button(bar,t,()=>choose(t)).setAttribute('role','tab')
  bar.onkeydown=e=>{
   const step={ArrowRight:1,ArrowLeft:-1}[e.key]
   if(!step)return
   e.preventDefault()
   const names=Object.keys(tabs),next=names[(names.indexOf(tab)+step+names.length)%names.length]
   choose(next)
   bar.children[names.indexOf(next)].focus()
  }
  choose(tab)
 }
 function edge(e){
  head('Connection',sentence(g,e))
  const tags=marks(e)
  if(edgeSure(e))sure(add(box,'p'),edgeSure(e))
  if(tags.length)add(box,'strong',tags.join(' · '),'tag')
  const list=add(box,'dl')
  value(list,'Direction','From “'+name(e.source)+'” to “'+name(e.target)+'”.')
  add(list,'dt','Meaning')
  const meaning=add(list,'dd',e.role?'A role assignment. It describes responsibility and never grants access.':MEANINGS[e.relation]||'No description is kept for this kind of connection.')
  if(e.ref&&WORDS.links[e.relation]){meaning.replaceChildren();inWords(meaning,e.relation,name(e.source),name(e.target))}
  const reason=e.reason||e.evidence
  value(list,'Reason',reason||'Not recorded',reason?'':'missing')
  value(list,'Evidence',[e.authority,e.origin&&'origin: '+e.origin,e.confidence!=null?e.confidence+'% confidence':'',e.actor&&personName(e.actor),
   e.observed?'seen '+date(e.observed):''].filter(Boolean).join(' · ')||'Not recorded')
  value(list,'Valid',e.start||e.until?[e.start?'from '+e.start:'',e.until?'until '+e.until+' (that day not included)':'no end date'].filter(Boolean).join(' '):'No dates recorded')
  value(list,'Review',reviewText(e))
  if(e.inherited)value(list,'Inherited','Yes. It comes from another record and is not set on this one.')
  if(e.include_descendants)value(list,'Reach','Also applies to everything under “'+name(e.target)+'”.')
  add(box,'h3','Records')
  for(const k of new Set([e.source,e.target,e.context].filter(k=>k&&g.nodes[k])))
   button(box,typeName(g,g.nodes[k])+' · '+name(k),()=>actions.select({type:'node',id:k}),'item')
 }
 box.addEventListener('keydown',event=>{
  if(event.key!=='Tab'||!box.hasAttribute('aria-modal'))return
  const stops=[...box.querySelectorAll('button,summary,a[href],[tabindex="0"]')].filter(x=>x.tabIndex>=0&&x.offsetParent!==null)
  const first=stops[0],last=stops.at(-1)
  if(event.shiftKey&&(document.activeElement===first||document.activeElement===box.querySelector('h2'))){event.preventDefault();last.focus()}
  else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
 })
 empty()
 return {
  // Returns false when the selected record or connection is gone.
  open(selection){
   seq++
   if(!selection){empty();return true}
   const found=selection.type==='edge'?g.edges.find(e=>edgeID(e)===selection.id):g.nodes[selection.id]
   if(!found){
    head('Not available','This record is not available')
    add(box,'p','It may have been removed or ended, or you may not be allowed to see it.')
    return false
   }
   if(current!==selection.type+selection.id)tab='Overview'
   current=selection.type+selection.id
   selection.type==='edge'?edge(found):node(selection.id)
   return true
  },
  focus(){box.querySelector('h2')?.focus({preventScroll:true})},
 }
}
// Escape and leaving the page are handled once; the explorer on screen says what closing means.
let openSheet=null
addEventListener('keydown',e=>{
 if(e.key!=='Escape'||e.defaultPrevented||!openSheet?.alive()||document.querySelector('dialog[open]')||document.querySelector('#user[open]'))return
 openSheet.close()
})

// Keep an open inspector usable when the viewport crosses the sheet breakpoint.
if(typeof matchMedia==='function')matchMedia('(max-width:900px)').addEventListener('change',event=>{
 const panel=document.querySelector('.detail.open')
 if(!panel)return
 document.body.classList.toggle('sheet-open',event.matches)
 if(event.matches){
  panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true')
  if(!panel.contains(document.activeElement))panel.querySelector('h2')?.focus()
 }else{
  panel.removeAttribute('role');panel.removeAttribute('aria-modal')
 }
})
