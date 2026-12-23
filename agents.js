// Who may connect as an agent: tokens, the connected access provider, and what was asked.
async function agentAccess(root,note='',fresh=null,changed=null){
 const box=add(root,'section')
 add(box,'h2','Machine agents')
 const message=add(box,'p',note,'good'),body=add(box,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/agents/access')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=(text,made)=>{root.replaceChildren();return agentAccess(root,text,made,changed)}
 // The card above knows the state of the app. It has to be drawn again when that changes.
 const whole=text=>changed?changed(text):again(text)
 const say=(el,work)=>async()=>{try{await work()}catch(e){el.textContent=e.message}}
 const parties=who=>{for(const [kind,title] of [['group','Groups'],['user','People']]){const part=add(who,'optgroup');part.label=title;for(const p of (d.parties||[]).filter(p=>p.kind===kind))add(part,'option',p.name).value=p.id}}
 let more
 const rest=()=>more||=(add(body,'h3','Connected accounts'),add(body,'section'))
 const status=el=>{const p=add(el,'p');p.setAttribute('role','alert');return p}
 add(body,'p','They work on their own, without a person behind them. Each one has the role of its group, never the rights of a person, and somebody is responsible for it.')
 add(body,'p',d.enabled?'Agents connect to '+location.origin+'/mcp, with a token from here or an account of their own at the access provider.':'Switched off. You can prepare access here.',d.enabled?'':'tag')
 add(body,'p','Assistants of people are not set up here. People connect them in their profile, after you allowed it under Settings, Agents.')
 button(body,'Open personal agents',()=>show('Agents'))
 if(fresh){
  const card=add(body,'article')
  add(card,'strong','New token for '+fresh.name)
  add(card,'p','Copy it now. It is shown only once. Give it to this one assistant and never put it in a message, an issue or a file that is shared.')
  const text=add(card,'input');text.readOnly=true;text.value=fresh.token;text.setAttribute('aria-label','New token')
  const copy=button(card,'Copy',async()=>{try{await navigator.clipboard.writeText(fresh.token);copy.textContent='Copied'}catch{text.select();copy.textContent='Select the text and copy it'}},'primary')
  button(card,'Done',()=>again(''))
 }
 const agents=Object.entries(d.agents)
 {
  const open=d.groups.filter(g=>g.active),make=form=>{
  const name=add(add(form,'label','Name'),'input');name.maxLength=120;name.placeholder='For example: Night check'
  const who=add(add(form,'label','Who is responsible'),'select');who.setAttribute('aria-label','Who is responsible');add(who,'option','Choose').value='';parties(who)
  const role=add(add(form,'label','Group, which decides what it may do'),'select');role.setAttribute('aria-label','Group of the new agent')
  for(const g of open)add(role,'option',g.name+' · '+d.profiles[g.profile].label).value=g.grp
  const said=status(form)
  button(form,'Add agent',say(said,async()=>{
   need([name,who])
   await api('/agents/new',{name:name.value,party:who.value,group:role.value});await again(name.value.trim()+' is there. Now create a token for it, or let it sign in with an account of its own.')
  }),'primary')
  }
  addPanel(body,'New machine agent',make,{look:agents.length?'':'primary'})
 }
 if(d.ways?.length&&d.enabled){
  const box=add(body,'details','','invbox');add(box,'summary','What you can ask an assistant to do')
  add(box,'p','Claude and others show these as commands of the connection. Otherwise copy the text. It gives no right, the role of the group decides.')
  for(const w of d.ways){
   const one=add(box,'details');add(one,'summary',w.title+' · '+w.profiles.map(p=>d.profiles[p].label).join(' or '))
   if(w.ask)add(one,'p','Add: '+w.ask.toLowerCase()+'.')
   const text=add(one,'pre',w.text,'way'),copy=button(one,'Copy',async()=>{try{await navigator.clipboard.writeText(text.textContent);copy.textContent='Copied'}catch{getSelection().selectAllChildren(text);copy.textContent='Copy the marked text'}})
  }
 }
 if(agents.length){
  const live=d.groups.filter(g=>g.active)
  add(body,'h3','Agents and their groups')
  add(body,'p','An agent is in one group, and the group has the role. Without a group it has no access. A change counts from the next question on.')
  for(const [id,name] of agents){
   const row=add(body,'div','','decision'),pick=add(add(row,'label',name),'select'),said=status(row)
   pick.setAttribute('aria-label','Group of '+name)
   add(pick,'option','No group · no access').value=''
   for(const g of live)add(pick,'option',g.name+' · '+d.profiles[g.profile].label).value=g.grp
   pick.value=d.members[id]||''
   const own=d.charge?.[id]||[],who=add(add(row,'label','Responsible for '+name),'select')
   who.setAttribute('aria-label','Responsible for '+name)
   add(who,'option','Nobody yet').value=''
   parties(who)
   who.value=(d.parties||[]).find(p=>own[0]?.source.endsWith(':'+p.id))?.id||'';who.options[0].disabled=!!own.length
   if(!own.length)add(row,'p','Nobody is responsible for this agent. It gets no new token until somebody is.','tag')
   else if(own.length>1||!who.value)add(row,'p','Responsible: '+own.map(o=>o.name).join(', ')+'.')
   who.onchange=say(said,async()=>{await api('/agents/charge',{agent:id,party:who.value});await again(who.selectedOptions[0].textContent+' is responsible for '+name+' now.')})
   const w=d.work?.[id],decided=w?w.accepted+w.rejected:0
   if(decided||w?.waiting)add(row,'p',[decided?w.accepted+' of its last '+decided+' decided proposals were accepted':'',w.waiting?w.waiting+' waiting':''].filter(Boolean).join(' · '),decided>=5&&w.accepted*2<decided?'tag':'')
   pick.onchange=say(said,async()=>{await api('/agents/members',{agent:id,group:pick.value||null});await again(pick.value?name+' is in '+live.find(g=>g.grp===pick.value).name+' now.':name+' has no access now.')})
  }
  const part=add(body,'details','','invbox')
  add(part,'summary','Groups and their roles · '+live.length)
  add(part,'p','With a matching group, the provider decides who is in it: an account gets the role as long as it is in that group there. For tokens, the choice above counts. Use the ID if the provider sends one. A name stops matching when it is changed there.')
  for(const g of [...live,null]){
   const row=add(part,'div','','decision'),inside=g?agents.filter(([id])=>d.members[id]===g.grp).map(([,n])=>n):[]
   const name=add(add(row,'label',g?'Group':'New group'),'input');name.maxLength=80;name.value=g?.name||''
   const role=add(add(row,'label','Role'),'select')
   for(const [key,p] of Object.entries(d.profiles).filter(([k])=>k!=='personal')){const o=add(role,'option',p.label+' · '+p.text+(p.available?'':' Not available yet.'));o.value=key;o.disabled=!p.available||key==='operate'&&!d.operate}
   role.value=g?.profile||'consult'
   const open=add(row,'fieldset');add(open,'legend','It reads what is open to')
   const picks=(d.audiences||[]).map(a=>{const line=add(open,'label','','tick'),c=add(line,'input');c.type='checkbox';c.checked=!!g?.audience?.includes(a.id);add(line,'span',a.name);return [a.id,c]})
   add(open,'small','What is open to all guests is always included.')
   const more=add(row,'fieldset');add(more,'legend','Also allowed')
   const extra=Object.entries(d.rights||{}).map(([k,t])=>{const line=add(more,'label','','tick'),c=add(line,'input');c.type='checkbox';c.checked=!!g?.rights?.includes(k);add(line,'span',t);return [k,c]})
   const fit=()=>{open.hidden=role.value!=='guest';more.hidden=!['consult','maintain'].includes(role.value)}
   fit();role.onchange=fit
   const outside=add(add(row,'label','Matching group at the access provider, if any (its ID or name, exactly as the provider sends it)'),'input');outside.maxLength=200;outside.value=g?.external||''
   if(g)add(row,'p',inside.length?'In it: '+inside.join(', '):'No agent is in it.')
   const said=status(row),save=(active,text)=>say(said,async()=>{
    if(!name.value.trim())throw Error('Enter a name for the group.')
    await api('/agents/groups',{group:g?.grp||null,revision:g?.revision||0,name:name.value,profile:role.value,external:outside.value,active,audience:role.value==='guest'?picks.filter(([,c])=>c.checked).map(([id])=>id):[],rights:more.hidden?[]:extra.filter(([,c])=>c.checked).map(([k])=>k)});await again(text)})
   button(row,g?'Save group':'Add group',save(true,'Group saved.'))
   if(g&&!inside.length)button(row,'Close group',save(false,'Group closed.'))
  }
 }
 const waiting=d.accounts.filter(a=>!d.agents[a.agent])
 if(waiting.length)add(body,'h3','Accounts waiting for you')
 for(const a of [...waiting,...d.accounts.filter(a=>!waiting.includes(a))]){
  const mine=d.agents[a.agent],row=add(waiting.includes(a)?body:rest(),'div','','decision')
  add(row,'strong',a.name+(mine?' · signs in as '+mine:''))
  if(!mine)add(row,'p','Not connected to an agent since '+date(a.recorded_at)+'. It gets nothing until you say which agent it is.')
  const said=status(row)
  const save=(agent,text)=>say(said,async()=>{await api('/agents/accounts',{account:a.account,revision:a.revision,agent});await again(text)})
  if(mine)button(row,'Disconnect',async()=>{if(await askFirst('Disconnect '+a.name+' from '+mine+'? It gets nothing from its next question on.'))save(null,'Disconnected.')()})
  else if(agents.length){
   const pick=add(add(row,'label','This is'),'select')
   for(const [id,name] of agents)add(pick,'option',name).value=id
   button(row,'Connect',()=>save(pick.value,a.name+' is connected. It can ask again now.')(),'primary')
  }else add(row,'p','Add the agent first, under “New machine agent”.')
 }
 const make=add(body,'details','','invbox')
 add(make,'summary','Create a token')
 if(!Object.keys(d.agents).length)add(make,'p','Add the agent first, under “New machine agent”.')
 else{
  add(make,'p','It gets the role of the agent’s group. It sees all CIs and published articles of this organization.')
  const agent=add(add(make,'label','Agent'),'select')
  for(const [id,name] of agents)add(agent,'option',name+(d.members[id]?'':' · no group yet')).value=id
  const device=add(add(make,'label','Used on'),'input');device.maxLength=80;device.placeholder='For example: work laptop'
  const days=add(add(make,'label','Ends after'),'select')
  for(const [n,text] of [[30,'30 days'],[90,'90 days'],[365,'One year']])add(days,'option',text).value=n
  days.value=90
  const said=status(make)
  button(make,'Create token',say(said,async()=>{
   if(!device.value.trim())throw Error('Say where it is used. One token for each device.')
   const made=await api('/agents/tokens',{agent:agent.value,device:device.value,days:+days.value})
   await again('',{...made,name:d.agents[agent.value]+' · '+device.value.trim()})
  }),'primary')
 }
 for(const t of d.tokens){
  const ended=t.revoked_at?'revoked '+date(t.revoked_at):t.expired?'ended '+date(t.expires_at):!t.agent_active?'agent retired, no access':''
  const row=add(body,'div','','decision')
  add(row,'strong',(d.agents[t.agent]||'Retired agent')+' · '+t.device)
  add(row,'p',ended||'ends '+date(t.expires_at)+' · '+(t.used_at?'last used '+date(t.used_at):'not used yet'),ended?'tag':'')
  if(ended)continue
  const said=status(row)
  button(row,'Revoke',say(said,async()=>{
   if(!await askFirst('End this access now? The assistant on “'+t.device+'” can no longer connect. This cannot be undone.'))return
   await api('/agents/tokens/'+t.id+'/revoke',{});await again('Access ended.')
  }))
 }
 const testing=add(body,'details','','invbox')
 add(testing,'summary','Let agents test integrations'+(d.operate?' · on':' · off'))
 add(testing,'p','Meant for a test server. An agent in a group with the role Operate can test a saved connection, look at a preview, read past runs and stop a connection. It never sees an address or a credential, and it cannot start, change or accept anything.')
 const allowing=status(testing)
 button(testing,d.operate?'Switch off':'Allow',say(allowing,async()=>{await api('/agents/operate',{revision:d.revision,on:!d.operate});await whole(d.operate?'Agents can no longer test integrations.':'Allowed. Now add a group with the role Operate.')}))
 const way=add(body,'details','','invbox')
 add(way,'summary','Sign in with the access provider'+(d.provider.client_id?' · on':''))
 if(!d.connected)add(way,'p','No access provider is connected as sign-in app. Until then, use tokens.')
 else{
  add(way,'p','This is for machine agents with an account of their own, and for the web and phone assistants of people. They sign in at the provider that is already connected: '+d.connected+'. Its groups decide who gets in. An agent uses an account of its own and gets the role of its group. The assistant of a person has the rights of this person.')
  add(way,'p','Create a separate application for assistants there, then enter its client ID. It has no secret.')
  if(d.enabled){
   const found=status(way)
   button(way,'Check the public address',async()=>{
    found.textContent='Checking …'
    try{const a=await api('/agents/reach',{});found.textContent=(a.address?a.address+' · ':'')+a.text}catch(e){found.textContent=e.message}
   })
  }
  const id=add(add(way,'label','Client ID'),'input');id.value=d.provider.client_id
  const issuer=add(add(way,'label','Issuer, only if this application has its own address'),'input');issuer.placeholder=d.connected
  issuer.value=d.provider.issuer===d.connected?'':d.provider.issuer
  const said=status(way)
  button(way,'Check and save',say(said,async()=>{const send=confirmed=>api('/agents/provider',{revision:d.revision,client_id:id.value,issuer:issuer.value,confirmed}),first=await send(false);if(first.stops){if(!await askFirst('From now on assistants need both, their key and the sign-in. These have only a key and stop until their person connects them again:\n\n'+first.stops.join('\n')+'\n\nTheir keys stay valid. Continue?'))return;await send(true)}await whole(id.value.trim()?'Checked and saved.':'This way is switched off.')}))
 }
 const log=add(body,'details','','invbox')
 add(log,'summary','What assistants asked · '+(d.calls.length===50?'latest 50':d.calls.length))
 add(log,'p','Who asked for what and how it ended, never the question or the answer. “not allowed” means its role does not include this. “refused” means a rule said no. “limited” means more than 120 questions in a minute: the rest was refused. Entries are removed after 90 days, except the last one of each assistant.')
 if(!d.calls.length)add(log,'p','Nothing yet.')
 for(const c of d.calls)add(log,'p',date(c.recorded_at)+' · '+(c.program?'personal: '+c.name+', through '+c.program:'machine: '+c.name)+' · '+c.tool+(c.target?' · '+c.target:'')+' · '+c.outcome+(c.took_ms>=1000?' · '+(c.took_ms/1000).toFixed(1)+' s':''))
}
