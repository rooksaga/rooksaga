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
// One connection is one device. Each has its own address and sign-in.
function deviceForm(card,a,result,refresh,status){
 add(card,'p','Each device is a connection of its own. Add as many as you like.')
 const entry=(caption,type='text',more='')=>{const label=add(card,'label',caption),x=add(label,'input');x.type=type;x.autocomplete=type==='password'?'new-password':'off';x.spellcheck=false;if(more)add(label,'small',more);return x}
 const saved=a.connections||[],pick=add(add(card,'label','Device'),'select')
 add(pick,'option','Add a new device').value=''
 for(const c of saved)add(pick,'option',c.cluster+' · '+c.endpoint+(c.paused?' · paused':'')).value=c.cluster
 pick.parentElement.hidden=!saved.length
 const at=entry('Address of the device');at.placeholder='192.0.2.40'
 const name=entry('Short name');name.placeholder='Example: star-archive'
 const version=add(add(card,'label','SNMP version'),'select')
 add(version,'option','Version 3, encrypted').value='3';add(version,'option','Version 2, not encrypted').value='2'
 const warn=add(card,'p','With version 2 the password travels readable through the network. Use it only if the device knows nothing else, and never a password that is used elsewhere.','tag')
 const user=entry('User name'),secret=entry('Password','password'),second=entry('Encryption password','password','Leave it empty if it is the same.')
 const old=()=>saved.find(c=>c.cluster===pick.value)
 const shape=()=>{const two=version.value==='2';warn.hidden=!two;user.parentElement.hidden=second.parentElement.hidden=two;secret.parentElement.firstChild.textContent=two?'Password (community)':'Password'}
 async function send(control,path,body){
  if(control.disabled)return
  control.disabled=true;result.textContent='Asking the device…'
  try{const said=await api('/apps/snmp/'+path,{...body,revision:a.revision});await refresh();status.textContent=said.message}
  catch(e){result.textContent=e.message;if(path==='connect'&&!body.same_cluster&&e.message.startsWith('None of the reviewed records')&&await askFirst('Another device answers at this address than the one you confirmed as '+pick.value+'. Is it really the same device, only with a new name?')){control.disabled=false;return send(control,path,{...body,same_cluster:true})}}
  finally{control.disabled=false}
 }
 const go=button(card,'Connect',()=>{
  const need=[['the address',at],['a short name',name],...(version.value==='3'?[['the user name',user]]:[]),['the password',secret]].filter(([,x])=>!x.value.trim())
  if(need.length){result.textContent='Still missing: '+need.map(([n])=>n).join(', ')+'.';need[0][1].focus();return}
  if(!/^[a-z0-9][a-z0-9_-]*$/.test(name.value.trim().toLowerCase())){result.textContent='Use only the letters a to z, numbers, - or _ in the short name.';name.focus();return}
  if(version.value==='3'&&[secret,second].some(x=>x.value&&x.value.length<8)){result.textContent='Passwords for version 3 have at least 8 characters.';secret.focus();return}
  const body={endpoint:at.value,cluster:name.value,version:version.value,user:user.value,secret:secret.value,privacy:second.value,replace:!!pick.value}
  secret.value=second.value='';return send(go,'connect',body)
 },'primary')
 const pause=button(card,'Pause this device',()=>send(pause,'connection',{cluster:pick.value,action:old().paused?'resume':'pause'}))
 const forget=button(card,'Remove this device',async()=>{if(await askFirst('Forget the address and sign-in of '+pick.value+'? Its CI and what was confirmed stay.'))send(forget,'connection',{cluster:pick.value,action:'disconnect'})})
 pick.onchange=()=>{
  const c=old();at.value=c?.endpoint||'';name.value=c?.cluster||'';name.disabled=!!c;user.value=secret.value=second.value=result.textContent=''
  pause.hidden=forget.hidden=!c;pause.textContent=c?.paused?'Resume this device':'Pause this device';go.textContent=c?'Replace address and sign-in':saved.length?'Connect another device':'Connect'
 }
 version.onchange=shape;shape();pick.onchange()
 if(a.enabled)button(card,'Review in Discovery',()=>show('Inventory','Discovery'))
}
// One connection is one home. After connecting, a person chooses which devices come along.
function homeForm(card,a,result,refresh,status){
 const saved=a.connections||[],entry=(caption,type='text',more='')=>{const label=add(card,'label',caption),x=add(label,'input');x.type=type;x.autocomplete=type==='password'?'new-password':'off';x.spellcheck=false;if(more)add(label,'small',more);return x}
 const choosing=add(card,'div');for(const c of saved)if(!c.paused)chooseDevices(choosing,a,c,refresh,status)
 if(saved.length)add(card,'h3','Connections')
 const pick=add(add(card,'label','Home'),'select')
 add(pick,'option','Add a new home').value=''
 for(const c of saved)add(pick,'option',c.cluster+' · '+c.endpoint+(c.paused?' · paused':'')).value=c.cluster
 pick.parentElement.hidden=!saved.length
 const at=entry('Address of Home Assistant','url');at.placeholder='https://home.example.org'
 const warn=add(card,'p','Without https the token travels readable through your network. Use the address that starts with https if you have one.','tag')
 const name=entry('Short name');name.placeholder='Example: observatory'
 const token=entry('Token','password','A long-lived access token of a user that is no administrator. Rooksaga only asks for the list of devices and rooms. But such a token could also switch devices, so treat it like a password.')
 const old=()=>saved.find(c=>c.cluster===pick.value),plain=()=>{warn.hidden=!/^http:/i.test(at.value.trim())}
 async function send(control,path,body){
  if(control.disabled)return
  control.disabled=true;result.textContent='Asking Home Assistant…'
  try{const said=await api('/apps/homeassistant/'+path,{...body,revision:a.revision});token.value='';await refresh();status.textContent=said.message}
  catch(e){result.textContent=e.message;if(path==='connect'&&!body.same_cluster&&e.message.startsWith('None of the reviewed records')&&await askFirst('This home has none of the devices that you confirmed for '+pick.value+'. Is it really the same one?')){control.disabled=false;return send(control,path,{...body,same_cluster:true})}}
  finally{control.disabled=false}
 }
 const go=button(card,'Connect',()=>{
  const need=[['the address',at],['a short name',name],['the token',token]].filter(([,x])=>!x.value.trim())
  if(need.length){result.textContent='Still missing: '+need.map(([n])=>n).join(', ')+'.';need[0][1].focus();return}
  if(!/^https?:\/\//i.test(at.value.trim())){result.textContent='The address starts with https:// or http://.';at.focus();return}
  if(!/^[a-z0-9][a-z0-9_-]*$/.test(name.value.trim().toLowerCase())){result.textContent='Use only the letters a to z, numbers, - or _ in the short name.';name.focus();return}
  return send(go,'connect',{endpoint:at.value,cluster:name.value,secret:token.value,replace:!!pick.value})
 },saved.length?'':'primary')
 const pause=button(card,'Pause this home',()=>send(pause,'connection',{cluster:pick.value,action:old().paused?'resume':'pause'}))
 const forget=button(card,'Remove this home',async()=>{if(await askFirst('Forget the address, the token and the choice of devices of '+pick.value+'? CIs and what was confirmed stay.'))send(forget,'connection',{cluster:pick.value,action:'disconnect'})})
 pick.onchange=()=>{
  const c=old();at.value=c?.endpoint||'';name.value=c?.cluster||'';name.disabled=!!c;token.value=result.textContent='';plain()
  pause.hidden=forget.hidden=!c;pause.textContent=c?.paused?'Resume this home':'Pause this home';go.textContent=c?'Replace address and token':saved.length?'Connect another home':'Connect'
 }
 at.oninput=plain;pick.onchange()
}
// The list is read when somebody wants to see it, and only the choice is saved.
function chooseDevices(box,a,c,refresh,status){
 const part=add(box,'section','','invbox');add(part,'h3','Devices from '+c.cluster)
 add(part,'p',c.chosen?c.chosen+(c.chosen===1?' device is':' devices are')+' chosen.':'No device is chosen yet, so nothing comes from this home.')
 const row=add(part,'div','','tools'),said=add(part,'p');said.setAttribute('role','status')
 const open=button(row,c.chosen?'Change the choice':'Choose devices',async()=>{
  open.disabled=true;said.textContent='Reading the list…'
  try{draw(await api('/apps/homeassistant/choices?connection='+encodeURIComponent(c.cluster)));said.textContent='';row.hidden=true}catch(e){said.textContent=e.message}
  finally{open.disabled=false}
 },c.chosen?'':'primary')
 if(c.chosen)button(row,'Confirm in Discovery',()=>show('Inventory','Discovery'),'primary')
 function draw(list){
  list.rows.sort((x,y)=>x.name.localeCompare(y.name,undefined,{numeric:true}))
  const ticks=new Map(),byId=new Map(list.rows.map(r=>[r.id,r])),behind=id=>list.rows.filter(r=>r.through===id),body=add(part,'div')
  const find=add(add(body,'label','Search'),'input');find.type='search'
  const rooms=add(body,'div'),foot=add(body,'div'),count=add(foot,'p');count.setAttribute('role','status')
  const tally=()=>{const n=[...ticks.values()].filter(t=>t.checked).length;count.textContent=n?n+' chosen':'Nothing chosen'}
  const line=(into,r,more='')=>{
   const label=add(into,'label','','tick'),t=add(label,'input'),text=add(label,'span');t.type='checkbox';t.checked=r.chosen||r.used;t.disabled=r.used
   add(text,'strong',r.name);add(text,'small',[r.what,more,r.used&&'in your inventory'].filter(Boolean).join(' · '))
   ticks.set(r.id,t);label.dataset.words=(r.name+' '+r.what+' '+r.room).toLowerCase()
   t.onchange=()=>{if(t.checked&&r.through&&ticks.has(r.through))ticks.get(r.through).checked=true;if(!t.checked)for(const x of behind(r.id))if(!ticks.get(x.id).disabled)ticks.get(x.id).checked=false;tally()}
  }
  const top=list.rows.filter(r=>!byId.has(r.through)),names=[...new Set(top.map(r=>r.room))].sort((x,y)=>!x-!y||x.localeCompare(y))
  for(const room of names){
   const group=add(rooms,'section','','invbox');add(group,'h4',room||'Without a room')
   for(const r of top.filter(r=>r.room===room)){
    line(group,r)
    const inner=behind(r.id)
    if(inner.length){const d=add(group,'details');add(d,'summary',inner.length+(inner.length===1?' device':' devices')+' connected through '+r.name);for(const x of inner)line(d,x,x.room);d.open=inner.some(x=>x.chosen)}
   }
  }
  find.oninput=()=>{
   const q=find.value.trim().toLowerCase()
   for(const l of rooms.querySelectorAll('.tick'))l.hidden=!!q&&!l.dataset.words.includes(q)
   for(const d of rooms.querySelectorAll('details')){const hit=!!d.querySelector('.tick:not([hidden])');d.hidden=!hit;if(q&&hit)d.open=true}
   for(const g of rooms.children)g.hidden=!g.querySelector('.tick:not([hidden])')
  }
  if(!list.rows.length)add(rooms,'p','No device can be offered. Give the devices a room in Home Assistant first.')
  if(list.left_out.length){const d=add(foot,'details');add(d,'summary',list.left_out.reduce((n,x)=>n+x.count,0)+' entries are not on this list');for(const x of list.left_out)add(d,'p',x.why+' · '+x.count);add(d,'small','A device appears here once it has a room in Home Assistant.')}
  const end=add(foot,'div','','tools')
  const keep=button(end,'Save the choice',async()=>{
   if(keep.disabled)return
   keep.disabled=true;said.textContent='Saving…'
   try{const r=await api('/apps/homeassistant/choose',{cluster:c.cluster,chosen:[...ticks].filter(([,t])=>t.checked).map(([id])=>id),revision:a.revision});await refresh();status.textContent=r.message;status.scrollIntoView({block:'nearest'})}
   catch(e){said.textContent=e.message;foot.append(said)}
   finally{keep.disabled=false}
  },'primary')
  button(end,'Close',()=>{body.remove();row.hidden=false})
  tally()
 }
}
