// The App Store explains every app from what the app itself declares: what it finds, what that becomes here,
// what it can answer right now and what it never does. Tables come from the same rules that discovery uses.
const GROUPS=[['sources','Sources','They find what you have. Nothing gets into your inventory before you agree.'],
 ['assistants','Assistants and AI','They answer and suggest. A person decides.'],
 ['signin','Sign-in','Who may open Rooksaga.']]
const groupOf=a=>a.about?.group||(a.managed?'signin':'sources')
function appState(a){
 if(a.managed)return a.enabled?['In use','on']:['Built in','']
 if(!a.installed)return ['Not installed','']
 if(!a.enabled)return [a.connections?.length||a.ready?'Switched off':'Needs a connection','wait']
 const n=a.connections?.length||0
 return [n>1?n+' connections':a.discovery?'Connected':'Switched on','on']
}
const chip=(box,text,look='')=>add(box,'span',text,'chip '+look)
// Whether the keys of the connected apps are encrypted. Only an administrator gets to see this.
function keysLine(view,keys,refresh){
 const box=add(view,'div','','keys'),again=keys.again.join(', '),text=add(box,'p')
 const go=(label,ask,action)=>button(add(box,'div','','tools'),label,async()=>{
  if(!await askFirst(ask))return
  try{text.textContent='One moment…';const said=await api('/apps/keys/'+action,{method:'POST'});await refresh();toast(said.message)}catch(e){text.textContent=e.message}
 },'quiet')
 if(keys.state==='encrypted'||keys.state==='partly'){
  text.textContent=keys.state==='encrypted'?'The keys of connected apps are encrypted.':(again?'These cannot be opened with the main key, connect them again: '+again+'.':'Some assistants have to be connected again.')
  go('Change the main key','Change the main key?\nRooksaga makes a new one and encrypts everything again. Your connections stay. The old main key opens nothing any more, also not in a backup made from now on.','change')
 }else if(keys.state==='waiting')text.textContent='The keys of connected apps are being encrypted. After an update this takes a few minutes.'
 else if(keys.state==='missing'){
  text.textContent='The main key is missing or cannot be read, so Rooksaga cannot open the keys of your apps. Put it back on the server.'+(again?' If it is lost, start with a new one and connect these again: '+again+'.':'')
  go('Start with a new main key','Start with a new main key?\nDo this only if the old one is lost. You then have to connect these again: '+(again||'the apps')+'.','start')
 }else text.textContent='The keys of connected apps are not encrypted yet, because this installation has no place for the main key. DEPLOY.md says which line to add.'
}
function appList(view,data,refresh){
 const live=data.apps.filter(a=>a.enabled&&a.live).length,sources=data.apps.filter(a=>a.enabled&&a.discovery).length
 add(view,'p',data.manager?(sources?sources+(sources===1?' source is':' sources are')+' connected'+(live?', '+live+' of them can also say how things are right now.':'.'):'Connect a first source, and Rooksaga finds what you have.'):'Only an administrator can connect apps.')
 const search=add(add(view,'div','','tools'),'input','','grow')
 search.type='search';search.placeholder='Search by name, or by a question such as “port”'
 search.setAttribute('aria-label','Search apps')
 const list=add(view,'div')
 function draw(){
  list.replaceChildren()
  const words=search.value.trim().toLowerCase()
  for(const [key,title,text] of GROUPS){
   const found=data.apps.filter(a=>groupOf(a)===key&&JSON.stringify([a.name,a.description,a.about,a.live?.answers,a.mappings,a.category]).toLowerCase().includes(words))
   if(!found.length)continue
   add(list,'h2',title);add(list,'p',text)
   const grid=add(list,'div','','appcards')
   for(const a of found.sort((x,y)=>y.enabled-x.enabled||x.name.localeCompare(y.name))){
    const card=button(grid,'',()=>show('App Store',a.id),'appcard'),[state,look]=appState(a)
    appMark(card,a.name,a.icon)
    add(card,'strong',a.name)
    add(card,'span',a.about?.headline||a.description)
    const chips=add(card,'span','','chips')
    if(data.manager||a.managed)chip(chips,state,look)
    if(a.discovery)chip(chips,'Finds '+a.mappings.length+(a.mappings.length===1?' kind of record':' kinds of records'))
    if(a.about?.connects?.length)chip(chips,'Suggests connections')
    if(a.live)chip(chips,'Live')
   }
  }
  if(!list.children.length)add(list,'p','No app fits this search.')
 }
 search.oninput=draw;draw()
 if(data.keys)keysLine(view,data.keys,refresh)
}
function appPage(view,a,data,settings,lessons,again){
 document.body.classList.add('wide')
 button(view,'← All apps',()=>show('App Store'),'quiet crumb')
 const head=add(view,'div','','apphead'),[state,look]=appState(a)
 appMark(head,a.name,a.icon)
 const top=add(head,'div')
 add(top,'h2',a.name);add(top,'p',a.about?.headline||a.description)
 if(a.fresh)freshNote(top,a.fresh)
 const chips=add(top,'div','','chips')
 if(data.manager||a.managed)chip(chips,state,look)
 chip(chips,'By '+(a.publisher||'Rooksaga'));chip(chips,a.managed?'Comes with the server':'Version '+a.version)
 // The guide stands beside the form. Without room for two columns the order is: what for, the form, the guide, and then the rest.
 const guide=lessons.find(l=>l.id==='connect-'+a.id),others=lessons.filter(l=>l!==guide),grid=add(view,'div','','cockpit')
 const places=view.clientWidth<758?[0,0,0,0]:innerWidth>=1650&&(guide||others.length)?[0,1,2,0]:[0,1,0,1],columns=places.slice(0,1+Math.max(...places)).map(()=>add(grid,'div'))
 const WHY=0,FORM=1,READ=2,REST=3,card=(place,title)=>{const c=add(columns[places[place]],'article');add(c,'h3',title);return c}
 const list=(box,rows)=>{const ul=add(box,'ul','','plain');for(const x of rows)add(ul,'li',x)}
 if(a.about)list(card(WHY,'What it helps you to answer'),a.about.answers)
 // Whoever connects it needs the steps. Later they are there to look something up.
 const form=data.manager||a.managed?card(FORM,a.managed?'How to change it':a.installed?'Connection and settings':'Install'):null
 if(form)settings(form)
 if(data.manager&&!a.managed&&a.discovery&&a.enabled)broughtSoFar(card(FORM,'What it has brought so far'),a)
 if(guide){
  const box=card(READ,guide.title),steps=guideHere(box,guide,{open:data.manager&&!a.enabled,again})
  if(form)for(const place of form.querySelectorAll('[role=status],.reach ol'))solvedBy(place,steps)
 }
 if(others.length){const box=card(READ,'Articles about this app');for(const l of others)articleHere(box,{title:l.title,lesson:l.id})}
 if(a.discovery){
  const maps=card(REST,'What it finds, and what that becomes here')
  add(maps,'p','A person agrees before a record becomes a CI. A detail that changes later is a proposal as well.')
  const table=add(add(maps,'table','','maps'),'tbody')
  for(const m of a.mappings){
   const row=add(table,'tr'),target=a.settings?.[m.source]||m.targets[0]
   add(add(row,'td'),'strong',m.label)
   const cell=add(row,'td')
   add(cell,'span','→ ','arrow');add(cell,'strong',target==='Skip'?'Left out':target)
   if(a.settings?.[m.source]&&target!==m.targets[0])add(cell,'span','you changed this','tag')
   const rule=a.discovery[m.source],keep=k=>!(rule.state||[]).includes(k)
   add(cell,'small',rule.attributes.filter(keep).map(measure.label).join(', '))
  }
  if(a.about?.examples.length){
   add(maps,'h3','For example')
   for(const x of a.about.examples){
    const box=add(maps,'div','','become'),rule=a.mappings.find(m=>m.source===x.source)
    add(box,'code',x.said)
    const line=add(box,'p');add(line,'span','becomes ','arrow');add(line,'strong',x.becomes);add(line,'span',' · '+(a.settings?.[x.source]||rule.targets[0]))
    add(box,'small',Object.entries(x.fields).map(([k,v])=>measure.label(k)+' '+measure.shown(k,v)).join(' · '))
   }
  }
 }
 if(a.about?.connects?.length){
  const links=card(REST,'Connections it suggests')
  for(const c of a.about.connects){const p=add(links,'p');add(p,'strong',c.first);add(p,'span',' '+c.how+' ','arrow');add(p,'strong',c.second);add(links,'small',c.note)}
 }
 if(a.discovery||a.live){
  const now=card(REST,'Live answers')
  if(a.live){
   add(now,'p',a.live.about+' You see them on the page of a CI, under “Right now”. Nothing of it is stored.')
   list(now,[...a.live.answers,...a.live.attributes.map(measure.label)])
  }else add(now,'p','None. It knows what should be there, not how it is right now.')
 }
 const safe=card(REST,'What it never does')
 if(a.about)list(safe,a.about.never)
 add(safe,'small',a.access)
}
function broughtSoFar(use,a){
 const text=add(use,'p','Loading…')
 api('/apps/'+a.id+'/use').then(u=>{
  text.textContent=u.linked?u.linked+(u.linked===1?' CI of your inventory uses':' CIs of your inventory use')+' it.':'No CI uses it yet.'
  for(const x of a.stopped||[])add(use,'p',(x.connection?x.connection+' · ':'')+'stopped by '+x.by+' on '+date(x.at)+': '+x.reason,'tag')
  for(const c of u.connections)add(use,'p',(c.connection?c.connection+' · ':'')+(c.last?'last read '+date(c.last)+' · '+c.outcome:'not read yet')+(c.waiting?' · '+c.waiting+' to decide':''))
  const row=add(use,'div','','tools')
  button(row,'Open Discovery',()=>show('Inventory','Discovery'),'primary')
  if(u.connections.some(c=>c.waiting))button(row,'What is waiting',()=>show('Sources'))
 }).catch(e=>{text.textContent=e.message})
}
