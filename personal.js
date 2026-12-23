// Personal access: the assistants that ask for the person who is signed in, and what this person leaves them.
async function personalAccess(root,note='',fresh=null){
 const message=add(root,'p',note,'good');message.setAttribute('role','status')
 let d
 try{d=await api('/me/assistants')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=(text,made)=>{root.replaceChildren();return personalAccess(root,text,made)}
 const part=title=>{const box=add(root,'section','','invbox');add(box,'h2',title);return box}
 const alertIn=el=>{const p=add(el,'p');p.setAttribute('role','alert');return p}
 const words={suggest:d.suggests?'See what I see, and suggest':'See what I see, and send feedback',read:'Only read',off:'Nothing'}
 // Only for one assistant that somebody chose on purpose, never for all of them.
 const trusted={accept:'Suggest, and save what I accept',...words}
 const address=d.address||location.origin+d.path

 const what=part('Assistants that ask for you')
 add(what,'p','An assistant such as Claude or ChatGPT can ask Rooksaga for you. It sees what you see, never more. If you lose a right, it loses it too.')
 add(what,'p',d.suggests?'It can suggest changes in your name. Nothing changes until you accept it under Evidence, Decisions, or publish the article. For an assistant that you know you can choose that it saves what you accept in your talk. It never gives a right.':'It can send feedback for you if you want that. It changes nothing.')
 add(what,'small','The company behind the assistant gets to see what the assistant reads here. So connect only one that you trust with it.')
 if(!d.on)add(what,'p','Not possible at the moment. An administrator has to allow personal agents under Settings, Agents.','tag')

 // A text to copy, with its own button.
 function give(box,label,value){
  const text=add(add(box,'label',label),'input');text.readOnly=true;text.value=value;text.setAttribute('aria-label',label)
  const copy=button(box,'Copy',async()=>{try{await navigator.clipboard.writeText(value);copy.textContent='Copied'}catch{text.select();copy.textContent='Select the text and copy it'}});copy.setAttribute('aria-label','Copy: '+label)
 }
 if(fresh){
  const card=part('Your key for '+fresh.program)
  add(card,'p','Copy it now. It is shown only once. It works like a password for everything you can see here, so give it to this one assistant and never put it in a message or a shared file.')
  give(card,'Address',address);give(card,'Key',fresh.token)
  add(card,'p','The assistant sends it with each request, as “Authorization: Bearer” and the key. It is valid until '+date(fresh.until)+'.')
  button(card,'Done',()=>again(''),'primary')
 }
 async function makeKey(program,said){
  try{const made=await api('/me/assistants/keys',{program});await again('',made)}catch(e){said.textContent=e.message}
 }
 function choose(box,label,now,way,program,text){
  const pick=add(add(box,'label',label),'select');pick.setAttribute('aria-label',label)
  for(const [v,t] of Object.entries(program&&d.suggests?trusted:words))add(pick,'option',t).value=v
  pick.value=now.state
  const said=alertIn(box)
  pick.onchange=async()=>{
   if(pick.value==='accept'&&!confirm('Let '+program+' save what you accept? Rooksaga cannot see your talk. It relies on '+program+' to show you everything and to wait for your yes. The history names you and '+program+'.')){pick.value=now.state;return}
   try{await api('/me/assistants',{way,program,state:pick.value,revision:now.revision});await again(text[pick.value])}catch(e){said.textContent=e.message;pick.value=now.state}}
  return said
 }
 const list=part('Connected')
 if(!d.programs.length)add(list,'p','No assistant is connected yet.')
 for(const p of d.programs){
  const row=add(list,'div','','decision'),key=p.way==='key';add(row,'strong',p.program)
  add(row,'p',(key?'With a personal key':'Signed in at the access provider')+' · '+(p.over?'ended '+date(p.until):'valid until '+date(p.until))+' · '+(p.used?'last asked '+date(p.used):'has not asked yet'),p.over?'tag':'')
  const said=p.over?alertIn(row):choose(row,'What '+p.program+' may do',p,p.way,p.program,{accept:p.program+' can save what you accept in your talk.',suggest:p.program+' can suggest. You accept on the page.',read:p.program+' can only read now.',off:p.program+' gets nothing from its next question on.'})
  const tools=add(row,'div','','tools')
  if(d.on&&key)button(tools,p.over?'Connect again':'New key',()=>{if(p.over||confirm('Create a new key for '+p.program+'? The one it uses now ends.'))makeKey(p.program,said)}).setAttribute('aria-label',(p.over?'Connect again: ':'New key: ')+p.program)
  if(d.on&&!key)button(tools,p.over?'Connect again':'Renew',async()=>{try{await api('/me/assistants',{way:p.way,program:p.program,state:p.over&&p.state==='off'?'suggest':p.state,revision:p.revision,renew:true});await again(p.program+' is connected for '+d.days+' days.')}catch(e){said.textContent=e.message}}).setAttribute('aria-label',(p.over?'Connect again: ':'Renew: ')+p.program)
  if(key)button(tools,'End',async()=>{if(!confirm('End the access of '+p.program+'? Its key stops working at once.'))return;try{await api('/me/assistants/keys/'+p.key+'/end',{});await again(p.program+' is disconnected.')}catch(e){said.textContent=e.message}}).setAttribute('aria-label','End: '+p.program)
 }
 if(d.programs.some(p=>p.way==='provider'))add(list,'p','After signing in at the access provider, the name is what the program calls itself. To be sure that nobody asks for you, choose “Nothing” for all of them, and remove the access there too.')
 choose(add(list,'div','','decision'),'All of them, also new ones',d.all,'','',{suggest:'Your assistants can ask for you.',read:'All of your assistants can only read now.',off:'No assistant can ask for you any more.'})

 if(d.on){
  const how=part('Connect an assistant')
  add(how,'p','A connection is valid for '+d.days+' days. Then you connect again.')
  const web=add(how,'article');add(web,'h3','On the web or phone, such as Claude or ChatGPT')
  if(d.client_id){
   add(web,'p','Add a connector with this address in the assistant. Then sign in with your own account, as you do here.')
   give(web,'Address',address);give(web,'Client ID, if it asks for one',d.client_id)
   add(web,'p','It has no secret. Leave that field empty. After its first question the assistant appears above.')
  }else add(web,'p','Not possible yet. These have no field for a key, so they need the sign-in at an access provider. An administrator sets that up in the App Store, under Agent access.')
  const own=add(how,'article');add(own,'h3','On a computer, such as Claude Code or Codex')
  add(own,'p','Create a key and put it into the settings of the assistant. Use one key for each assistant.')
  const name=add(add(own,'label','Name of the assistant'),'input');name.maxLength=40;name.placeholder='For example: Claude Code on my laptop'
  const said=alertIn(own)
  button(own,'Create key',()=>{
   const program=name.value.trim();if(!program){said.textContent='Enter a name, so that you recognize it later.';name.focus();return}
   if(d.programs.some(p=>p.way==='key'&&!p.over&&p.program===program)&&!confirm(program+' has a key already. Create a new one? The old one ends.'))return
   makeKey(program,said)
  },'primary')
 }
 button(add(root,'div','','tools'),'Back to your page',()=>show('You'))
}

// Settings, Agents: whether people may connect their own assistants, how long, and who did.
async function personalAgents(root,note=''){
 const message=add(root,'p',note,'good');message.setAttribute('role','status')
 let d
 try{d=await api('/agents/personal')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();return personalAgents(root,text)}
 const box=add(root,'section','','invbox');add(box,'h2','Personal agents')
 add(box,'p','People connect their own assistant, such as Claude or ChatGPT, in their profile. It has the rights of its person, never more, and only suggests.')
 if(!d.installed||!d.enabled){
  add(box,'p','First '+(d.installed?'enable':'install and enable')+' “Agent access” in the App Store.','tag');button(box,'Open Agent access',()=>show('App Store','mcp'))
 }
 if(d.installed){
  add(box,'p',d.on?'Allowed.':'Not allowed. Nobody can connect an assistant, and existing connections do not work.',d.on?'good':'tag')
  const last=add(add(box,'label','A connection is valid for'),'select');last.setAttribute('aria-label','A connection is valid for')
  for(const n of d.choices)add(last,'option',n===365?'One year':n+' days').value=n
  last.value=d.days
  add(box,'small','Then the person connects again. A shorter time counts for existing connections too, a longer one does not extend a key.')
  const said=add(box,'p');said.setAttribute('role','alert')
  const save=async(on,text)=>{try{await api('/agents/personal',{revision:d.revision,on,days:+last.value});await again(text)}catch(e){said.textContent=e.message;last.value=d.days}}
  if(d.on)last.onchange=()=>save(true,'Saved.')
  button(add(box,'div','','tools'),d.on?'Stop personal agents':'Allow personal agents',()=>{
   if(d.on&&!confirm('Stop all personal agents? None of them gets an answer any more. Allowing them again brings back those that are still valid.'))return
   save(!d.on,d.on?'Stopped. No personal agent gets an answer.':'Allowed. Everybody finds this under Personal access in their profile.')
  },d.on?'':'primary')
  add(box,'p',d.sign_in?'Web and phone assistants sign in at the connected access provider. It decides who gets in.':'Only with a personal key so far. For assistants on the web or phone, set up the sign-in under Agent access.')
 }
 const people=[...new Set(d.connections.map(c=>c.account))]
 if(people.length){
  const list=add(box,'details','','invbox');add(list,'summary','Who connected what · '+d.connections.length)
  add(list,'p','With a key, the role of the last sign-in counts. A person whose sign-in is refused loses all keys. Here you can end them at once.')
  for(const who of people){
   const row=add(list,'div','','decision'),mine=d.connections.filter(c=>c.account===who);add(row,'strong',personName(who))
   for(const c of mine)add(row,'p',c.program+' · '+(c.way==='key'?'key':'sign-in')+' · '+(c.over?'ended ':'until ')+date(c.until)+' · '+(c.used?'last asked '+date(c.used):'has not asked yet'),c.over?'tag':'')
   const said=add(row,'p');said.setAttribute('role','alert')
   if(mine.some(c=>c.way==='key'))button(row,'End all keys',async()=>{if(!confirm('End all keys of '+personName(who)+'? These assistants stop at once.'))return;try{await api('/agents/personal/end',{account:who});await again('The keys of '+personName(who)+' ended.')}catch(e){said.textContent=e.message}}).setAttribute('aria-label','End all keys of '+personName(who))
  }
 }
 const machine=add(root,'section','','invbox');add(machine,'h2','Machine agents')
 add(machine,'p','They work on their own, without a person behind them, with the rights of their group. They are set up in the settings of the app “Agent access”: who they are, who is responsible, their group and their token.')
 button(machine,'Set up machine agents',()=>show('App Store','mcp'))
}
