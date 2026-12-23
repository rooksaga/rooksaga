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
function appList(view,data){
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
}
function appPage(view,a,data,settings){
 document.body.classList.add('wide')
 button(view,'← All apps',()=>show('App Store'),'quiet crumb')
 const head=add(view,'div','','apphead'),[state,look]=appState(a)
 appMark(head,a.name,a.icon)
 const top=add(head,'div')
 add(top,'h2',a.name);add(top,'p',a.about?.headline||a.description)
 const chips=add(top,'div','','chips')
 if(data.manager||a.managed)chip(chips,state,look)
 chip(chips,'By '+(a.publisher||'Rooksaga'));chip(chips,a.managed?'Comes with the server':'Version '+a.version)
 const grid=add(view,'div','','cockpit'),columns=[1,2,3].slice(0,innerWidth>=1650?3:2).map(()=>add(grid,'div'))
 const card=(n,title)=>{const c=add(columns[Math.min(n,columns.length-1)],'article');add(c,'h3',title);return c}
 const list=(box,rows)=>{const ul=add(box,'ul','','plain');for(const x of rows)add(ul,'li',x)}
 if(a.about){
  const what=card(0,'What it helps you to answer');list(what,a.about.answers)
  if(a.about.steps){const way=card(0,'How it works, step by step');const steps=add(way,'ol');for(const [title,text] of a.about.steps){const one=add(steps,'li');add(one,'strong',title+'. ');add(one,'span',text)}}
 }
 if(a.discovery){
  const maps=card(0,'What it finds, and what that becomes here')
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
  const links=card(0,'Connections it suggests')
  for(const c of a.about.connects){const p=add(links,'p');add(p,'strong',c.first);add(p,'span',' '+c.how+' ','arrow');add(p,'strong',c.second);add(links,'small',c.note)}
 }
 // An app that is not connected yet starts with that.
 const setup=()=>{if(data.manager||a.managed)settings(card(2,a.managed?'How to change it':a.installed?'Connection and settings':'Install'))}
 if(!a.enabled)setup()
 if(a.discovery||a.live){
  const now=card(1,'Live answers')
  if(a.live){
   add(now,'p',a.live.about+' You see them on the page of a CI, under “Right now”. Nothing of it is stored.')
   list(now,[...a.live.answers,...a.live.attributes.map(measure.label)])
  }else add(now,'p','None. It knows what should be there, not how it is right now.')
 }
 const safe=card(1,'What it never does')
 if(a.about)list(safe,a.about.never)
 add(safe,'small',a.access)
 if(data.manager&&!a.managed&&a.discovery&&a.enabled){
  const use=card(1,'What it has brought so far')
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
 if(a.enabled)setup()
}
