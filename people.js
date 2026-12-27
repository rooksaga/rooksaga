// Users and groups: one record for each person and team, and the sign-ins that belong to them.
async function peopleView(root,note=''){
 const message=add(root,'p',note,'good')
 message.setAttribute('role','status')
 const body=add(root,'section')
 let data,docs,known=null,accounts=[],rights={purposes:{},settings:null,accounts:[]}
 try{
  ;[data,docs]=await Promise.all([api('/inventory'),api(docsURL)])
  if(isAdmin()||profile?.people)[accounts,rights]=await Promise.all([api('/people/accounts'),api('/people/access')])
  if(isAdmin()&&profile?.mode==='oidc')known=await api('/people/known')
 }catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const entries=Object.values(docs.directory).sort((a,b)=>a.name.localeCompare(b.name)),me=profile?.person
 const can=isAdmin()||!!profile?.people,locked=x=>!isAdmin()&&(rights.locked.includes(x.id)||x.role||(x.purposes||[]).some(p=>rights.rights.includes(p)))
 const again=text=>{frame();return peopleView(add(main,'div'),text)}
 const run=(said,work)=>async()=>{try{await again(await work())}catch(e){said.textContent=e.message;said.scrollIntoView({block:'nearest'})}}
 const status=box=>{const p=add(box,'p');p.setAttribute('role','status');return p}

 // What a person or group looks after, directly or through a group.
 const teams=id=>entries.filter(x=>x.kind==='group'&&x.active&&x.members.includes(id)).map(x=>x.id)
 function duties(id){
  const who=new Set([id,...teams(id)]),list=[]
  for(const s of Object.values(docs.scopes))if(who.has(s.steward))list.push({text:data.item[s.service]?.name+(s.offering?' / '+s.offering:'')+' · knowledge steward',through:s.steward===id?'':docs.directory[s.steward].name,open:()=>show('Knowledge',{page:'Service ownership'})})
  const known=new Map(docs.published.map(a=>[a.article,a]))
  for(const a of docs.latest)known.set(a.article,a)
  for(const a of known.values()){
   const steward=docs.scopes[a.scope]?.effective||a.steward
   if(a.status!=='archived'&&who.has(steward))list.push({text:a.title+' · '+(a.status==='draft'?'draft':'article')+(a.overdue?' · review due':''),through:steward===id?'':docs.directory[steward].name,open:()=>show('Knowledge',{article:a.article})})
  }
  return list
 }
 function looksAfter(box,id,empty){
  const list=duties(id)
  if(!list.length)add(box,'p',empty)
  for(const d of list)button(box,d.text+(d.through?' · through '+d.through:''),d.open,'item')
 }

 if(me){
  const box=add(body,'section','','invbox')
  add(box,'h2','You')
  if(me.state==='linked'){add(box,'p','You are signed in as '+me.name+'.');looksAfter(box,me.id,'Nothing is assigned to you.')}
  else add(box,'p',me.state==='inactive'?'Your user record is inactive. Ask an administrator.':
   'Your sign-in is not connected to a user record yet. '+(can?'Choose your record below.':'An administrator has to confirm it. You can keep working.'))
 }

 if(isAdmin()&&profile?.mode==='oidc'){
  const box=add(body,'details','','invbox'),list=add(box,'section')
  add(box,'summary','Who is signed in now')
  box.ontoggle=()=>{if(box.open)showSessions(list).catch(e=>{list.textContent=e.message})}
 }
 if(isAdmin()){
  const box=add(body,'details','','invbox'),list=add(box,'section')
  add(box,'summary','Refused sign-ins')
  box.ontoggle=()=>{if(box.open)showRefused(list).catch(e=>{list.textContent=e.message})}
 }
 const open=accounts.filter(a=>a.state!=='linked'&&!a.locked)
 if(open.length){
  add(body,'h2','Sign-ins without a person · '+open.length)
  add(body,'p','Someone signed in, and the name could belong to a person who is here already, or the link was undone. A name does not prove who it is. Ask the person if you are not sure.')
  for(const a of open){
   const box=add(body,'article')
   add(box,'strong',a.name+(a.you?' · this is you':''))
   add(box,'p',(a.state==='waiting'?'First signed in ':'Unlinked ')+date(a.recorded_at))
   const users=entries.filter(x=>x.kind==='user'&&x.active&&!locked(x)),likely=users.filter(x=>a.similar.includes(x.id))
   const pick=add(add(box,'label','Belongs to'),'select')
   add(pick,'option','Choose').value=''
   for(const x of [...likely,...users.filter(x=>!likely.includes(x))])add(pick,'option',x.name+(likely.includes(x)?' · similar name':'')).value=x.id
   add(pick,'option','Someone new').value='new'
   const label=add(box,'label','Name of the new user'),name=add(label,'input')
   name.value=a.name;label.hidden=true
   pick.onchange=()=>{label.hidden=pick.value!=='new'}
   const said=status(box)
   button(box,'Connect',run(said,async()=>{
    if(!pick.value)throw Error('Choose who this is.')
    const x=docs.directory[pick.value]
    if(x&&!await askFirst('Connect the sign-in “'+a.name+'” to '+x.name+'? Whoever signs in with it sees what '+x.name+' looks after.'))throw Error('Not connected.')
    await api('/people/accounts',{account:a.account,revision:a.id,action:x?'link':'new',...(x?{person:x.id}:{name:name.value})})
    await loadNames();if(a.you)showProfile(await api('/auth/me'))
    return 'Connected.'
   }),'primary')
  }
 }

 const word=k=>rights.purposes[k]?.label||k[0].toUpperCase()+k.slice(1),ranks=['administrator','editor','reviewer','reader','guest'],outer=x=>x==='access'||x==='audience'
 const what=x=>(x.purposes||[]).map(p=>word(p)+(p==='support'&&x.level?' level '+x.level:'')+(p==='access'?' as '+word(x.role):'')).join(', ')
 const best=(a,change)=>{
  const roles=[a.base,...a.groups.map(id=>change?.id===id?change.role:docs.directory[id]?.active&&docs.directory[id].role)]
  return ranks.find(r=>roles.includes(r))
 }
 // Who gets less or more by a change of a group for access, as far as it is known.
 function effect(entry,after){
  const list=[]
  for(const a of rights.accounts.filter(a=>a.groups.includes(entry.id))){
   const now=best(a),then=best(a,{id:entry.id,role:after.active&&after.external===entry.external?after.role:null})
   if(now!==then)list.push('• '+a.name+(a.you?' (you)':'')+': '+word(now||'none')+' → '+(then?word(then):'no access'))
  }
  return list
 }
 // Who is who at the access provider, chosen before the first sign-in. It never gives a role.
 function accountForm(box,entry){
  add(box,'h3','Account at the access provider')
  add(box,'p','Choose it now, and '+entry.name+' is connected at the first sign-in. What '+entry.name+' may do still comes from the groups at the access provider.')
  const said=status(box),connect=async(key,name)=>{
   if(!key)throw Error('Choose an account, or enter its key.')
   if(!await askFirst((name?'Is “'+name+'” the account of '+entry.name+'?':'Does this key belong to '+entry.name+'?')+' Whoever signs in with it sees what '+entry.name+' looks after.'))throw Error('Nothing changed.')
   await api('/people/ahead',{person:entry.id,key});await loadNames()
   return entry.name+' is connected to this account.'
  }
  const free=known.accounts.filter(a=>!a.person&&a.active)
  if(free.length){
   const pick=add(add(box,'label','Account'),'select'),count=new Map();for(const a of free)count.set(a.name,(count.get(a.name)||0)+1)
   add(pick,'option','Choose').value=''
   for(const a of free)add(pick,'option',a.name+(count.get(a.name)>1?' · key '+a.key.slice(0,8):'')).value=a.key
   button(box,'Connect this account',run(said,()=>connect(pick.value,free.find(a=>a.key===pick.value)?.name)),'primary')
  }else if(known.on)add(box,'p',known.problem?'The list of accounts could not be read. '+known.problem:known.fits?'Every account in the list belongs to somebody already.':known.at?'The keys in the list are not those of the sign-in, so none is offered. '+known.hint:'The list was not read yet.','tag')
  const row=add(box,'div','','tools')
  if(known.on)button(row,'Read the list again',run(said,async()=>{await api('/people/known',{});return 'The list of accounts was read again.'}),'quiet')
  const more=add(box,'details');add(more,'summary','Enter the key instead')
  add(more,'p','The fixed key of the account, which the access provider sends as “sub”. This works with every provider.'+(known.on?'':' An app for your access provider can offer a list to choose from.'),'hint')
  const typed=add(add(more,'label','Fixed key'),'input');typed.autocomplete='off';typed.spellcheck=false;typed.maxLength=255
  button(more,'Connect this key',run(said,()=>connect(typed.value.trim())))
 }
 function purposeForm(box,entry){
  const chosen=new Set(entry.purposes||[]),checks={}
  add(box,'h3','What is this group for?')
  if(entry.id&&!chosen.size){chosen.add(duties(entry.id).some(d=>!d.through)?'knowledge':'team');add(box,'p','Not chosen yet. This is a suggestion from how the group is used. Check it before you save.','tag')}
  const area=add(box,'div')
  for(const [key,p] of Object.entries(rights.purposes)){
   const line=add(area,'label',p.label+' · '+p.text+(p.used?'':' Noted for now, nothing uses it yet.')+' '),check=add(line,'input')
   check.type='checkbox';check.checked=chosen.has(key);checks[key]=check;check.setAttribute('aria-label',p.label)
  }
  const level=add(box,'label','Support level'),step=add(level,'select')
  for(const [v,t] of [['','Not set'],[1,'First level'],[2,'Second level'],[3,'Third level']])add(step,'option',t).value=v
  step.value=entry.level||''
  const access=add(box,'section')
  add(access,'p','The access provider decides who is in this group. Members cannot be chosen here.')
  const role=add(add(access,'label','Role'),'select')
  for(const r of [...ranks].reverse().filter(r=>r!=='guest'))add(role,'option',word(r)).value=r
  role.value=entry.role&&entry.role!=='guest'?entry.role:'reader'
  const outside=add(add(access,'label','Group at the access provider'),'input');outside.maxLength=200;outside.value=entry.external||''
  if(rights.outside?.length){const names=add(access,'datalist');names.id='outside-'+(entry.id||'new');for(const n of rights.outside)add(names,'option').value=n;outside.setAttribute('list',names.id)}
  add(access,'small','Its ID or name, exactly as the provider sends it. Prefer the ID: a name stops matching when it is changed there.')
  if(!rights.settings)add(access,'p','No access provider is connected yet, so this group cannot be saved.','tag')
  const known=entry.id?rights.accounts.filter(a=>a.groups.includes(entry.id)):[]
  if(entry.role)add(access,'p',known.length?'In it at their latest sign-in: '+known.map(a=>a.name).join(', '):'Nobody has signed in through this group yet.')
  const picked=()=>Object.keys(checks).filter(k=>checks[k].checked)
  const draw=()=>{level.hidden=!checks.support.checked;const from=checks.access?.checked||checks.audience?.checked;access.hidden=!from;members.hidden=from;role.parentElement.hidden=!checks.access?.checked}
  // A group for access is for nothing else.
  for(const [key,check] of Object.entries(checks))check.onchange=()=>{if(check.checked)for(const [k,c] of Object.entries(checks))if(k!==key&&(outer(k)||outer(key)))c.checked=false;draw()}
  const members=add(box,'section')
  draw()
  return {members,read:()=>{
   const purposes=picked(),access=purposes.some(outer)
   if(!purposes.length)throw Error('Choose what the group is for.')
   if(access&&!outside.value.trim())throw Error('Enter the group at the access provider.')
   return {purposes,level:purposes.includes('support')&&+step.value||null,role:purposes.includes('audience')?'guest':access?role.value:null,external:access?outside.value.trim():''}
  }}
 }

 function form(entry,panel){
  const isGroup=entry.kind==='group',count=isGroup?entry.members?.filter(m=>docs.directory[m]?.active).length:0
  const box=panel||add(body,'details','','invbox')
  if(!panel)add(box,'summary',entry.name+(entry.active?'':' · inactive')+(me?.id===entry.id?' · you':'')+(isGroup?(what(entry)?' · '+what(entry):'')+(entry.role?'':' · '+count+(count===1?' member':' members')):''))
  if(entry.id){
   if(isGroup&&!entry.revision)add(box,'p','Ready-made. It gives nobody anything until you fill it. Rename or deactivate it as you like.')
   else if(isGroup&&!entry.role)add(box,'p',entry.members.map(m=>docs.directory[m]?.name).join(', ')||'No members')
   else{const own=teams(entry.id);if(own.length)add(box,'p','Member of '+own.map(g=>docs.directory[g].name).join(', '))}
   add(box,'h3','Looks after')
   looksAfter(box,entry.id,'Nothing yet.')
   for(const a of accounts.filter(a=>a.person===entry.id)){
    const row=add(box,'div','','decision')
    add(row,'p',a.chosen?'Account chosen '+date(a.recorded_at)+' · has not signed in yet':'Signs in as '+a.name+' · connected '+date(a.recorded_at)+(a.you?' · this is you':''))
    if(known?.accounts.some(x=>x.person===entry.id&&!x.active&&a.account.endsWith('#'+x.key)))add(row,'p','This account is switched off at the access provider. Nothing was removed here.','tag')
    // The sign-in recognizes the account by this key. A local account has none, there the name counts.
    if(isAdmin()&&a.account.includes('#')){
     const key=a.account.slice(a.account.lastIndexOf('#')+1),line=add(row,'p','Fixed key of the account: '),short=add(line,'code',key.length>16?key.slice(0,8)+'…'+key.slice(-4):key);short.title=key
     add(row,'p','It stays the same when the name changes. Rooksaga recognizes the person by it, never by a name or an email address.','hint')
     const copy=button(add(row,'div','','tools'),'Copy the key',async()=>{try{await navigator.clipboard.writeText(key);copy.textContent='Copied'}catch{short.textContent=key;getSelection().selectAllChildren(short);copy.textContent='Select the key and copy it'}},'quiet')
    }
    const right=rights.accounts.find(r=>r.account===a.account)
    if(right)add(row,'p','Role at the latest sign-in: '+word(right.role)+', through '+([...right.groups.map(id=>docs.directory[id]).filter(g=>g?.role===right.role).map(g=>g.name),...(right.base===right.role?['the sign-in app']:[])].join(' and ')||'a group that changed since')+'.')
    const said=status(row)
    if(!a.locked)button(row,a.chosen?'Take this choice back':'Undo this link',run(said,async()=>{
     if(!await askFirst(a.chosen?'Take the choice back? The first sign-in then does not count as '+entry.name+' by itself.':'Undo the link? The person keeps their role, but no longer counts as '+entry.name+'.'))throw Error('Nothing changed.')
     await api('/people/accounts',{account:a.account,revision:a.id,action:'unlink'})
     await loadNames();if(a.you)showProfile(await api('/auth/me'))
     return a.chosen?'Taken back.':'Link undone.'
    }))
   }
   if(can&&!isGroup&&!accounts.some(a=>a.person===entry.id)){add(box,'p','Has not signed in yet, or the sign-in is not connected.');if(known?.provider&&entry.active)accountForm(add(box,'section'),entry)}
  }
  if(!can)return
  if(entry.id&&locked(entry))return void add(box,'p','Only an administrator changes this, because it gives a right.')
  const name=add(add(box,'label','Name'),'input'),members=[]
  name.value=entry.name||''
  let active=null
  if(entry.id){
   const line=add(box,'label','Active ');active=add(line,'input');active.type='checkbox';active.checked=entry.active
  }
  let purpose
  if(isGroup){
   purpose=purposeForm(box,entry)
   add(purpose.members,'h3','Members')
   for(const x of entries.filter(x=>x.active&&x.kind==='user')){
    const line=add(purpose.members,'label',x.name+' '),check=add(line,'input')
    check.type='checkbox';check.checked=entry.members?.includes(x.id)||false
    members.push([x.id,check])
   }
  }
  const said=status(box)
  button(box,entry.id?'Save':'Add '+entry.kind,run(said,async()=>{
   need([name])
   const left=active&&entry.active&&!active.checked?duties(entry.id).filter(d=>!d.through):[]
   if(left.length&&!await askFirst(entry.name+' still looks after:\n\n'+left.slice(0,10).map(d=>'• '+d.text).join('\n')+(left.length>10?'\n… and '+(left.length-10)+' more':'')+'\n\nChoose someone else for these, or they have nobody. Deactivate anyway?'))throw Error('Nothing changed.')
   const more=purpose?.read(),on=active?active.checked:true
   if(entry.role||more?.role){
    const lines=entry.id?effect(entry,{...more,active:on}):[]
    if(!await askFirst((lines.length?'This changes the role of:\n\n'+lines.join('\n'):'Nobody who signed in before changes their role.')+(on&&more.role?'\n\nEveryone in “'+more.external+'” at the access provider gets '+word(more.role)+'. Rooksaga cannot list them beforehand.':'')+'\n\nIt counts from each person’s next sign-in renewal, after 15 minutes at most. Save?'))throw Error('Nothing changed.')
   }
   await api('/directory',{...more,...(entry.id?{id:entry.id,revision:entry.revision}:{}),kind:entry.kind,name:name.value,active:on,members:members.filter(([,c])=>c.checked&&!more?.role).map(([id])=>id)})
   await loadNames()
   if(entry.id&&me?.id===entry.id)showProfile(await api('/auth/me'))
   return entry.id?'Saved.':'Added.'
  }))
 }
 for(const [kind,title] of [['user','Users'],['group','Groups']]){
  const rows=entries.filter(x=>x.kind===kind)
  add(body,'h2',title+' · '+rows.length)
  if(can)addPanel(body,'Add a '+kind,box=>form({kind},box),{look:''})
  if(!rows.length)add(body,'p',kind==='group'?'A group shares one responsibility between several people.':'Nobody yet.')
  if(kind==='group'&&rights.settings)for(const [role,title] of [['administrator','Administrators'],['reviewer','Reviewers'],['reader','Readers']]){
   if(!rights.settings[role])continue
   const box=add(body,'details','','invbox')
   add(box,'summary',title+' · Access as '+word(role)+' · from the sign-in app')
   add(box,'p','Everyone in “'+rights.settings[role]+'” at the access provider gets this role. Change it in the App Store, in the sign-in app. It stays valid whatever you do here, so administrators keep their way in.')
  }
  for(const x of rows)form(x)
 }
}
