// The messages of a machine's log. Loaded only when an administrator asks, and never stored.
function logLines(parent,ref){
 const box=add(parent,'article'),head=add(box,'div','','tools'),said=add(box,'p'),sum=add(box,'div'),list=add(box,'div')
 add(box,'small','Passwords, keys, names and addresses of people are taken out as far as they can be recognized. So be careful when you pass this on.')
 said.setAttribute('role','status')
 const span=add(add(head,'label','Log messages of the last'),'select')
 for(const [v,t] of [[60,'hour'],[360,'6 hours'],[1440,'day'],[10080,'week']])add(span,'option',t).value=v
 let turn=0
 async function load(){
  const mine=++turn;said.textContent='Reading the log…'
  try{
   const d=await api('/inventory/logs/'+encodeURIComponent(ref)+'?minutes='+span.value)
   if(mine!==turn||!box.isConnected)return
   list.replaceChildren();sum.replaceChildren()
   said.textContent=(d.rows.length?'':d.read?'Nothing here can be shown. ':'No errors or warnings. ')+(d.full?(+span.value>1440?'This log is long. The newest lines of each day were read, '+d.read+' in all, so the real numbers are higher. ':'Only the newest '+d.read+' lines were read. '):'')+(d.hidden?d.hidden+(d.hidden===1?' line is':' lines are')+' not shown because of private content.':'')
   let rest
   for(const [n,r] of d.rows.entries()){
    if(n===5&&d.rows.length>7){rest=add(list,'details');add(rest,'summary','Show '+(d.rows.length-5)+' more kinds of messages')}
    const p=add(rest||list,'p');add(p,'strong',(r.level==='error'?'■ ':'▲ ')+(r.where||d.host),r.level==='error'?'bad':'');add(p,'span',' '+r.text+' ');add(p,'small',(r.count>1?r.count+' times · ':'')+'last '+date(r.last))
   }
   if(d.more)add(list,'p','And '+d.more+' more kinds of messages.')
   if(d.explain)explained(add(sum,'div'),span.value)
  }catch(e){if(mine===turn){list.replaceChildren();sum.replaceChildren();said.textContent=e.message}}
 }
 // Nothing is sent before the exact text was on the screen.
 function explained(part,minutes){
  const at='/inventory/logs/'+encodeURIComponent(ref)+'/explain',told=add(part,'p');told.setAttribute('role','status')
  const ask=button(part,'Summarize with AI',async()=>{
   ask.disabled=true;told.textContent=''
   try{
    const q=await api(at,{minutes:+minutes});if(!part.isConnected)return
    ask.hidden=true;const form=add(part,'div');add(form,'p',(q.left?'The first '+q.messages+' messages go':q.messages===1?'This message goes':'These '+q.messages+' messages go')+' to '+q.model+'. Names of machines and addresses are taken out. This is the exact text:')
    const see=add(form,'pre',q.prompt);see.tabIndex=0;see.className='way';const row=add(form,'div','','tools')
    const send=button(row,'Send',async()=>{
     send.disabled=true;told.textContent='Waiting for the answer…'
     try{const r=await api(at,{prompt:q.prompt,seal:q.seal,revision:q.revision});if(!part.isConnected)return
      form.remove();told.textContent='';add(part,'h4','What the AI says');const p=add(part,'p',r.text);p.className='asis';add(part,'small','An explanation, not a finding. It knows only the lines above. It is not saved. '+(r.cost||''))
     }catch(e){told.textContent=e.message;send.disabled=false}
    },'primary')
    button(row,'Cancel',()=>{form.remove();ask.hidden=false;ask.disabled=false;ask.focus()});send.focus()
   }catch(e){told.textContent=e.message;ask.disabled=false}
  })
 }
 span.onchange=load
 button(head,'Read again',load);button(head,'Close',()=>box.remove())
 load()
}
// The form in the App Store: one address.
function logForm(card,a,result,refresh,status){
 add(card,'p','The errors are counted only when somebody opens a machine. Everyone sees how many errors there were. Only administrators can read the messages.')
 add(card,'p','A log server often has no sign-in of its own. Then every machine that reaches it can read all logs. Allow only the machines that need it.','tag')
 if(a.endpoint){
  const row=add(card,'label','Find applications in containers'),tick=add(row,'input');tick.type='checkbox';tick.checked=!!a.settings?.containers
  add(card,'p','Once a day Rooksaga reads which container wrote a log on which machine. Only the names, no message. If your log collector sends them, the name and version of the image are read as well. You decide what becomes a CI.','hint')
  tick.onchange=async()=>{
   tick.disabled=true;result.textContent=tick.checked?'Looking for containers…':'Saving…'
   try{const d=await api('/apps/loki/containers',{on:tick.checked,revision:a.revision});await refresh();status.textContent=d.message}
   catch(e){result.textContent=e.message;tick.checked=!tick.checked;tick.disabled=false}
  }
  const more=add(card,'div','','tools');if(a.enabled&&tick.checked)button(more,'Open the applications',()=>show('Applications'))
  button(more,'How to get the versions as well',()=>show('Knowledge',{page:'Library',lesson:'see-which-version-a-container-runs'}))
 }
 const at=add(add(card,'label','Address of the log server'),'input');at.type='url';at.placeholder='http://192.0.2.60:3100';at.value=a.endpoint||'';at.autocomplete='off'
 const go=button(card,a.endpoint?'Save this address':'Connect',async()=>{
  if(!at.value.trim()){result.textContent='Enter the address.';at.focus();return}
  go.disabled=true;result.textContent='Asking the log server…'
  try{const d=await api('/apps/loki/connect',{endpoint:at.value,revision:a.revision});await refresh();status.textContent=d.message}
  catch(e){result.textContent=e.message}finally{go.disabled=false}
 },'primary')
}
