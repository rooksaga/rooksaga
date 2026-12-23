// Personal access: the assistants that ask for the person who is signed in, and what this person leaves them.
// How each of them is connected, in the order somebody does it. Each value stands at the step that needs it. A key is enough for all that can send one.
// With an access provider it takes both: `d.pair` says so, and the key moves to a field of its own. `key` gives the key, or says where it comes from.
// With `d.direct` nothing is copied but the address: the assistant opens Rooksaga, and the person allows it there (connecting.py).
const BY_ADDRESS={
 'claude':({address,give,step})=>{step('Open Claude, on the web or in the app. Go to Settings, Connectors, and choose “Add custom connector”.');step('Enter this address, then continue. Leave everything else as it is.');give('Address (server URL)',address);step('Choose “Connect”.')},
 'claude-code':({address,give,step})=>{step('Copy this command into the terminal and press Enter.');give('Command',`claude mcp add --transport http --scope user rooksaga ${address}`);step('Start Claude Code again, type /mcp, choose Rooksaga and “Authenticate”.')},
 'codex':({address,give,step})=>{step('Copy these two commands into the terminal, one after the other.');give('First command',`codex mcp add rooksaga --url ${address}`);give('Second command','codex mcp login rooksaga')},
 'chatgpt':({address,give,step})=>{step('Add a custom MCP server in ChatGPT with this address, and choose the sign-in with OAuth.');give('Address (server URL)',address)},
 'other':({address,give,step})=>{step('Add an MCP server with this address, and choose the sign-in with OAuth. The kind of connection is “HTTP” or “Streamable HTTP”.');give('Address (server URL)',address)},
}
const ASSISTANTS={
 'claude':{name:'Claude',where:'on the web, phone or desktop',after:({address,give,step,key,d})=>{
  step('Open Claude, on the web or in the app. Go to Settings, Connectors, and choose “Add custom connector”.')
  step('Enter this address as server URL. As name you can take Rooksaga. Then continue.');give('Address (server URL)',address)
  if(d.pair){
   step('Leave “OAuth” as sign-in method. Under “OAuth client” choose your own client and enter this client ID. It has no secret, so leave that field empty.');give('Client ID',d.client_id)
   step('Choose “Add extra header”. Enter this as its name.');give('Name of the extra header',d.header)
   step('As the value of this header enter your key.');key()
   step('Choose “Add”, then “Connect”. Claude opens your access provider. Sign in with your own account, as you do here, and accept. It counts for all your devices.')
  }else{step('Claude selects “OAuth” as sign-in method. Change it to “API key”, and send it as “Authorization: Bearer”.');step('Enter your key and choose “Add”.');key()}
 }},
 'claude-code':{name:'Claude Code',where:'on your computer',after:({address,give,step,key,d})=>{
  step('Copy this command into the terminal of your Mac or Linux computer and press Enter. It waits for your key.')
  give('Command',d.pair?`read -rs KEY && claude mcp add --transport http --scope user --client-id ${d.client_id} --callback-port 8976 rooksaga ${address} --header "${d.header}: $KEY"; unset KEY`:`read -rs KEY && claude mcp add --transport http --scope user rooksaga ${address} --header "Authorization: Bearer $KEY"; unset KEY`)
  step('Paste your key and press Enter. You see nothing while you paste, so it does not stay in the history of the terminal.');key()
  if(d.pair)step('Start Claude Code again, type /mcp, choose Rooksaga and “Authenticate”. Your access provider opens: sign in with your own account and accept.')
  else step('Start Claude Code again and type /mcp. Rooksaga stands there as connected.')}},
 'codex':{name:'Codex',where:'on your computer',after:({address,give,step,key,d})=>{
  step('Add these lines to the file ~/.codex/config.toml.')
  give('Lines for the settings',d.pair?`[mcp_servers.rooksaga]\nurl = "${address}"\nenv_http_headers = { "${d.header}" = "ROOKSAGA_KEY" }\n\n[mcp_servers.rooksaga.oauth]\nclient_id = "${d.client_id}"`:`[mcp_servers.rooksaga]\nurl = "${address}"\nbearer_token_env_var = "ROOKSAGA_KEY"`)
  step('Put your key into the environment variable ROOKSAGA_KEY, for example in the settings of your shell, and start Codex again.');key()
  if(d.pair)step('Enter “codex mcp login rooksaga” in the terminal. Sign in at your access provider and accept.')}},
 'chatgpt':{name:'ChatGPT',where:'on the web',nokey:true},
 'other':{name:'',title:'Another assistant',where:'',after:({address,give,step,key,d})=>{
  step('Add an MCP server with this address. The kind of connection is “HTTP” or “Streamable HTTP”.');give('Address (server URL)',address)
  if(d.pair){step('Choose the sign-in with OAuth and enter this client ID, without a secret.');give('Client ID',d.client_id);step('Let it also send a header with this name.');give('Name of the extra header',d.header);step('The value of the header is your key.');key();step('Sign in at your access provider and accept.')}
  else{step('Let it send the header “Authorization” with the word Bearer, a space and your key.');key()}}},
}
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

 // A text to copy, with its own button.
 function give(box,label,value){
  const row=add(box,'div','','give'),long=value.includes('\n'),text=add(add(row,'label',label),long?'textarea':'input');if(long)text.rows=value.split('\n').length;text.readOnly=true;text.value=value;text.setAttribute('aria-label',label)
  const copy=button(row,'Copy',async()=>{try{await navigator.clipboard.writeText(value);copy.textContent='Copied'}catch{text.select();copy.textContent='Select the text and copy it'}});copy.setAttribute('aria-label','Copy: '+label)
 }
 // Nobody can connect anything before an administrator allows it. For one the button is here.
 function notAllowed(how){
  if(d.on)return
  const said=alertIn(how),row=add(how,'div','','tools')
  if(!d.rules)said.textContent='An administrator has to allow personal agents first, under Settings, Agents. What you need for the connection stands below.'
  else if(!d.rules.ready){said.textContent='First install and enable “Agent access” in the App Store. Then come back here.';button(row,'Open Agent access',()=>show('App Store','mcp'),'primary')}
  else{
   said.textContent='One step before: personal agents are not allowed yet. This counts for everybody here, and each assistant has only the rights of its person.'
   button(row,'Allow personal agents',async()=>{try{await api('/agents/personal',{revision:d.rules.revision,on:true,days:d.rules.days});await again('Allowed. Now choose your assistant.')}catch(e){said.textContent=e.message}},'primary')
  }
 }
 const steps=box=>{let n=0;return text=>{const p=add(box,'p');add(p,'strong',++n+'. ');p.append(text)}}
 // The same steps before and after the key is there.
 function guide(box,kind,step,key){
  kind.after({address,give:(label,value)=>give(box,label,value),step,key,d})
  step('Ask it something, such as “What do you find in Rooksaga?”. Then come back here: under “Connected” you see that it asked, and choose what it may do.')
  add(box,'h3','Later');add(box,'p',d.pair?'Your key stays valid until you end it. The sign-in runs out after some time, which your access provider decides. Then '+(kind.name||'the assistant')+' asks you to reconnect: press that and sign in. You do not copy anything again.':'The key is valid for '+d.days+' days. Then you create a new one here and enter it in place of the old one.')
 }
 const article=box=>button(add(box,'div','','tools'),'Read how it works',()=>show('Knowledge',{page:'Library',lesson:'connect-your-assistant'}))
 if(fresh){
  const kind=ASSISTANTS[fresh.kind]||ASSISTANTS.other,card=part('Connect '+fresh.program),step=steps(card)
  step('Your key is there. It works like a password for everything you can see here, so never put it in a message or a shared file. You can look at it again until '+measure.clock(fresh.shown_until)+', under “Connected”.')
  guide(card,kind,step,()=>give(card,'Key',fresh.token))
  button(add(card,'div','','tools'),'Done',()=>again(''),'primary')
 }
 async function makeKey(program,said,kind='other'){
  try{await again('',await api('/me/assistants/keys',{program,kind}))}catch(e){said.textContent=e.message}
 }
 function choose(box,label,now,way,program,text){
  const pick=add(add(box,'label',label),'select');pick.setAttribute('aria-label',label)
  for(const [v,t] of Object.entries(program&&d.suggests?trusted:words))add(pick,'option',t).value=v
  pick.value=now.state
  const said=alertIn(box)
  pick.onchange=async()=>{
   if(pick.value==='accept'&&!await askFirst('Let '+program+' save what you accept? Rooksaga cannot see your talk. It relies on '+program+' to show you everything and to wait for your yes. The history names you and '+program+'.')){pick.value=now.state;return}
   try{await api('/me/assistants',{way,program,state:pick.value,revision:now.revision});await again(text[pick.value])}catch(e){said.textContent=e.message;pick.value=now.state}}
  return said
 }
 if(!fresh&&d.direct){
  const how=part('Connect an assistant')
  add(how,'p','An assistant such as Claude or Codex can ask Rooksaga for you. It sees what you see, never more. You can connect up to '+d.most+', each with its own rights.')
  notAllowed(how)
  const pick=add(add(how,'label','Which assistant?'),'select');pick.setAttribute('aria-label','Which assistant?')
  for(const [k,x] of Object.entries(ASSISTANTS))add(pick,'option',(x.title||x.name)+(x.where?' · '+x.where:'')).value=k
  const place=add(how,'div'),draw=()=>{
   place.replaceChildren();add(place,'h3','Step by step')
   const step=steps(place),name=ASSISTANTS[pick.value].name||'The assistant'
   BY_ADDRESS[pick.value]({address,give:(label,value)=>give(place,label,value),step})
   step('Rooksaga opens. Sign in as usual, check who asks and press “Allow”. You copy no key and no password.')
   step('Ask it something, such as “What do you find in Rooksaga?”. It then stands under “Connected”, and there you choose what it may do.')
   add(place,'h3','Later');add(place,'p','A connection lasts '+d.days+' days at most. Then '+name+' asks you to reconnect. Press that, sign in and press “Allow”. Nothing else.');add(place,'p','If you lose your access at the access provider, it ends within the hour.')
  }
  pick.onchange=draw;draw()
  const more=add(how,'details'),own=steps(more);add(more,'summary','A program that cannot sign in')
  own('Create a key for it. The key works like a password for everything you can see here, so never put it in a message or a shared file.')
  const name=add(add(more,'label','Name, so that you recognize it later'),'input');name.maxLength=40;name.placeholder='For example: My script'
  const said=alertIn(more);button(add(more,'div','','tools'),'Create key',()=>{const program=name.value.trim();if(!program){said.textContent='Enter a name, so that you recognize it later.';name.focus();return}makeKey(program,said)}).disabled=!d.on
  own('Give the program this address.');give(more,'Address of Rooksaga',address);own('Let it send the header “Authorization” with the word Bearer, a space and your key.')
  article(how)
 }else if(!fresh){
  const how=part('Connect an assistant')
  add(how,'p','An assistant such as Claude or Codex can ask Rooksaga for you. It sees what you see, never more. You can connect up to '+d.most+', each with its own key and its own rights.')
  notAllowed(how)
  const pick=add(add(how,'label','Which assistant?'),'select');pick.setAttribute('aria-label','Which assistant?')
  for(const [k,x] of Object.entries(ASSISTANTS))add(pick,'option',(x.title||x.name)+(x.where?' · '+x.where:'')).value=k
  const place=add(how,'div'),draw=()=>{
   const kind=ASSISTANTS[pick.value],step=steps(place);place.replaceChildren()
   if(kind.nokey){
    give(place,'Address (server URL)',address)
    if(d.client_id&&d.alone){
     step('Add a custom MCP server in '+kind.name+' with the address from above, and choose the sign-in with OAuth.');step('If it asks for a client ID, enter this one. It has no secret, so leave that field empty.');give(place,'Client ID',d.client_id)
     step('Sign in at your access provider with your own account, as you do here, and accept that '+kind.name+' may ask for you.');step('After its first question it appears under “Connected”.')
    }else{
     add(place,'p',kind.name+' cannot send a key'+(d.pair?', and here it takes both, the key and the sign-in. So it stays out.':'. It can only sign in at an access provider, and that is not set up.'),'tag')
     if(!d.rules)add(place,'p','An administrator can allow it.')
     else{
      if(!d.provider){step('Connect your access provider in the App Store, so that people sign in there. After that '+kind.name+' needs only the address.');button(add(place,'div','','tools'),'Open the App Store',()=>show('App Store'));return}
      step('Allow assistants without a key under Settings, Agents. Rooksaga then knows only what the program calls itself.');button(add(place,'div','','tools'),'Open the settings',()=>show('Agents'))
     }
    }
    return
   }
   add(place,'h3','Step by step');if(d.pair)add(place,'p','It takes both: the key says which assistant it is, and the sign-in at your access provider says that it is you. A copied key alone opens nothing.')
   step('Create the key here. Each assistant gets its own.')
   const name=add(add(place,'label','Name, so that you recognize it later'),'input');name.maxLength=40;name.value=kind.name;name.placeholder='For example: My assistant'
   const said=alertIn(place),make=button(add(place,'div','','tools'),'Create key',async()=>{
    const program=name.value.trim();if(!program){said.textContent='Enter a name, so that you recognize it later.';name.focus();return}
    if(d.programs.some(p=>p.way==='key'&&!p.over&&p.program===program)&&!await askFirst(program+' has a key already. Create a new one? The old one ends.'))return
    makeKey(program,said,pick.value)
   },d.on?'primary':'')
   make.disabled=!d.on;if(!d.on)add(place,'small','You can create a key as soon as personal agents are allowed.')
   guide(place,kind,step,()=>add(place,'p','You see the key here as soon as you create it in step 1.','tag'))
  }
  pick.onchange=draw;draw()
  article(how)
 }
 const list=part('Connected')
 if(!d.programs.length)add(list,'p','No assistant is connected yet.')
 for(const p of d.programs){
  const row=add(list,'div','','decision'),key=p.way==='key';add(row,'strong',p.program)
  add(row,'p',(p.client?'Signed in here for '+(LOCAL.includes(p.client)?'a program on your computer':p.client):key?'With a personal key':'Signed in at the access provider')+' · '+(p.over?'ended '+date(p.until):p.until?'valid until '+date(p.until):'valid until you end it')+' · '+(p.used?'last asked '+date(p.used):'has not asked yet'),p.over?'tag':'')
  const said=p.over?alertIn(row):choose(row,'What '+p.program+' may do',p,p.way,p.program,{accept:p.program+' can save what you accept in your talk.',suggest:p.program+' can suggest. You accept on the page.',read:p.program+' can only read now.',off:p.program+' gets nothing from its next question on.'})
  const tools=add(row,'div','','tools')
  if(p.shown_until&&!fresh)button(tools,'Show the key · until '+measure.clock(p.shown_until),async()=>{try{await again('',await api('/me/assistants/keys/'+p.key+'/show',{}))}catch(e){said.textContent=e.message}})
  if(d.on&&key&&!p.client)button(tools,p.over?'Connect again':'New key',async()=>{if(p.over||await askFirst('Create a new key for '+p.program+'? The one it uses now ends.'))makeKey(p.program,said)}).setAttribute('aria-label',(p.over?'Connect again: ':'New key: ')+p.program)
  if(d.on&&!key)button(tools,p.over?'Connect again':'Renew',async()=>{try{await api('/me/assistants',{way:p.way,program:p.program,state:p.over&&p.state==='off'?'suggest':p.state,revision:p.revision,renew:true});await again(p.program+' is connected for '+d.days+' days.')}catch(e){said.textContent=e.message}}).setAttribute('aria-label',(p.over?'Connect again: ':'Renew: ')+p.program)
  if(key)button(tools,'End',async()=>{if(!await askFirst('End the access of '+p.program+'? It stops working at once.'))return;try{await api('/me/assistants/keys/'+p.key+'/end',{});await again(p.program+' is disconnected.')}catch(e){said.textContent=e.message}}).setAttribute('aria-label','End: '+p.program)
 }
 if(d.programs.some(p=>p.way==='provider'))add(list,'p','After signing in at the access provider, the name is what the program calls itself. To be sure that nobody asks for you, choose “Nothing” for all of them, and remove the access there too.')
 choose(add(list,'div','','decision'),'All of them, also new ones',d.all,'','',{suggest:'Your assistants can ask for you.',read:'All of your assistants can only read now.',off:'No assistant can ask for you any more.'})

 const what=part('What an assistant can do')
 add(what,'p','It sees what you see. If you lose a right, it loses it too.')
 add(what,'p',d.suggests?'It can suggest changes in your name. Nothing changes until you accept it under Evidence, Decisions, or publish the article. For an assistant that you know you can choose that it saves what you accept in your talk. It never gives a right.':'It can send feedback for you if you want that. It changes nothing.')
 add(what,'small','The company behind the assistant gets to see what the assistant reads here. So connect only one that you trust with it.')
 button(add(root,'div','','tools'),'Back to your page',()=>show('You'))
}

// An assistant that knows only the address wants in. It opened Rooksaga in this browser, and the person decides here.
const LOCAL=['localhost','127.0.0.1','::1'],ASKING='rooksaga_connect'
function askedToConnect(){const kept=document.cookie.split('; ').find(c=>c.startsWith(ASKING+'='));return kept?kept.slice(ASKING.length+1):''}
function forgetAsked(){document.cookie=ASKING+'=; Max-Age=0; Path=/; Secure; SameSite=Lax'}
async function allowAssistant(root){
 const box=add(root,'section','','invbox'),said=add(box,'p');said.setAttribute('role','alert')
 const home=()=>button(add(box,'div','','tools'),'Open Personal access',()=>show('Personal access'))
 let query,d
 try{query=atob(askedToConnect().replaceAll('-','+').replaceAll('_','/'))}catch{}
 if(!query){add(box,'h2','No assistant is waiting');add(box,'p','The request was answered or is older than ten minutes. Press “Connect” in your assistant again.');home();return}
 try{d=await api('/me/assistants/asked',{query})}catch(e){add(box,'h2','This assistant cannot be connected');said.textContent=e.message;forgetAsked();home();return}
 if(!root.isConnected)return
 const where=d.here?'a program on this computer':d.host
 add(box,'h2',(d.name||'An assistant')+' wants to connect')
 const facts=add(box,'dl','','factlist');for(const [k,v] of [['The access goes to',where],['It calls itself',d.name||'nothing'],['You are signed in as',profile?.name||'you'],['Valid for',d.days+' days']]){add(facts,'dt',k);add(facts,'dd',v)}
 add(box,'p','Did you just start this yourself in your assistant? If not, or if you do not know the address above, choose “Do not connect”. Any program can take any name.','tag')
 add(box,'p','It sees what you see, never more. The company behind it gets to see what it reads here.')
 if(!d.asks)add(box,'small','Your access provider cannot be asked whether you may still come in. So this connection lasts only '+d.days+' days.')
 const name=add(add(box,'label','Name, so that you recognize it later'),'input');name.maxLength=40;name.value=d.name||''
 const pick=add(add(box,'label','What it may do'),'select');pick.setAttribute('aria-label','What it may do')
 const note=add(box,'p'),words={suggest:d.suggests?'See what I see, and suggest':'See what I see, and send feedback',read:'Only read'}
 const draw=()=>{
  const n=name.value.trim(),was=d.before[n];pick.replaceChildren()
  for(const [v,t] of Object.entries(was==='accept'?{accept:'Suggest, and save what I accept',...words}:words))add(pick,'option',t).value=v
  pick.value=words[was]||was==='accept'?was:'suggest'
  note.textContent=d.taken.includes(n)?'This takes the place of your connection “'+n+'”. To keep both, choose another name.':''
 }
 name.oninput=draw;draw()
 const row=add(box,'div','','tools'),leave=to=>{forgetAsked();said.textContent='Going back to your assistant…';location.assign(to)}
 button(row,'Allow',async()=>{
  const program=name.value.trim();if(!program){said.textContent='Enter a name, so that you recognize it later.';name.focus();return}
  try{leave((await api('/me/assistants/allow',{query,program,state:pick.value})).to)}catch(e){said.textContent=e.message}
 },'primary')
 button(row,'Do not connect',()=>leave(d.no))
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
  add(box,'small',d.pair?'This counts only for assistants without a key. A key stays until somebody ends it, and your access provider decides how long the sign-in next to it lasts.':'Then the person connects again. A shorter time counts for existing connections too, a longer one does not extend a key.')
  const said=add(box,'p');said.setAttribute('role','alert')
  const save=async(on,text)=>{try{await api('/agents/personal',{revision:d.revision,on,days:+last.value});await again(text)}catch(e){said.textContent=e.message;last.value=d.days}}
  if(d.on)last.onchange=()=>save(true,'Saved.')
  button(add(box,'div','','tools'),d.on?'Stop personal agents':'Allow personal agents',async()=>{
   if(d.on&&!await askFirst('Stop all personal agents? None of them gets an answer any more. Allowing them again brings back those that are still valid.'))return
   save(!d.on,d.on?'Stopped. No personal agent gets an answer.':'Allowed. Everybody finds this under Personal access in their profile.')
  },d.on?'':'primary')
  add(box,'p',d.pair?'It takes both: the personal key and the sign-in at the connected access provider.':'The personal key is enough. Once the sign-in for assistants is set up under Agent access, it takes both.')
  if(d.pair){
   const line=add(box,'label','','tick'),tick=add(line,'input');tick.type='checkbox';tick.checked=d.alone;add(line,'span','Also let assistants in that cannot send a key, such as ChatGPT')
   add(box,'small','They sign in too. But Rooksaga knows only what such a program calls itself, and any program can take any name.')
   tick.onchange=async()=>{try{await api('/agents/personal',{revision:d.revision,on:d.on,days:d.days,alone:tick.checked});await again('Saved.')}catch(e){said.textContent=e.message;tick.checked=d.alone}}
  }
 }
 const people=[...new Set(d.connections.map(c=>c.account))]
 if(people.length){
  const list=add(box,'details','','invbox');add(list,'summary','Who connected what · '+d.connections.length)
  add(list,'p','With a key, the role of the last sign-in counts. A person whose sign-in is refused loses all keys. Here you can end them at once.')
  for(const who of people){
   const row=add(list,'div','','decision'),mine=d.connections.filter(c=>c.account===who);add(row,'strong',personName(who))
   for(const c of mine)add(row,'p',c.program+' · '+(c.client?'signed in for '+c.client:c.way==='key'?'key':'sign-in')+' · '+(c.over?'ended '+date(c.until):c.until?'until '+date(c.until):'until somebody ends it')+' · '+(c.used?'last asked '+date(c.used):'has not asked yet'),c.over?'tag':'')
   const said=add(row,'p');said.setAttribute('role','alert')
   if(mine.some(c=>c.way==='key'))button(row,'End all keys',async()=>{if(!await askFirst('End all keys of '+personName(who)+'? These assistants stop at once.'))return;try{await api('/agents/personal/end',{account:who});await again('The keys of '+personName(who)+' ended.')}catch(e){said.textContent=e.message}}).setAttribute('aria-label','End all keys of '+personName(who))
  }
 }
 const machine=add(root,'section','','invbox');add(machine,'h2','Machine agents')
 add(machine,'p','They work on their own, without a person behind them, with the rights of their group. They are set up in the settings of the app “Agent access”: who they are, who is responsible, their group and their token.')
 button(machine,'Set up machine agents',()=>show('App Store','mcp'))
}
