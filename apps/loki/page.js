// The part of the App Store page that is special about Loki: one address, and whether containers are looked for.
connectForms.loki=(card,a,page)=>{
 add(card,'p','The errors are counted only when somebody opens a machine. Everyone sees how many errors there were. Only administrators can read the messages.')
 add(card,'p','A log server often has no sign-in of its own. Then every machine that reaches it can read all logs. Allow only the machines that need it.','tag')
 if(a.endpoint){
  const row=add(card,'label','Find applications in containers'),tick=add(row,'input');tick.type='checkbox';tick.checked=!!a.settings?.containers
  add(card,'p','Once a day Rooksaga reads which container wrote a log on which machine. Only the names, no message. If your log collector sends them, the name and version of the image are read as well. You decide what becomes a CI.','hint')
  tick.onchange=async()=>{
   tick.disabled=true;page.result.textContent=tick.checked?'Looking for containers…':'Saving…'
   try{const d=await api('/apps/'+a.id+'/containers',{on:tick.checked,revision:a.revision});await page.refresh();page.status.textContent=d.message}
   catch(e){page.result.textContent=e.message;tick.checked=!tick.checked;tick.disabled=false}
  }
  const more=add(card,'div','','tools');if(a.enabled&&tick.checked)button(more,'Open the applications',()=>show('Applications'))
  button(more,'How to get the versions as well',()=>show('Knowledge',{page:'Library',lesson:'see-which-version-a-container-runs'}))
 }
 const at=add(add(card,'label','Address of the log server'),'input');at.type='url';at.placeholder='http://192.0.2.60:3100';at.value=a.endpoint||'';at.autocomplete='off'
 const go=button(card,a.endpoint?'Save this address':'Connect',async()=>{
  if(!at.value.trim()){page.result.textContent='Enter the address.';at.focus();return}
  go.disabled=true;page.result.textContent='Asking the log server…'
  try{const d=await api('/apps/'+a.id+'/connect',{endpoint:at.value,revision:a.revision});await page.refresh();page.status.textContent=d.message}
  catch(e){page.result.textContent=e.message}finally{go.disabled=false}
 },'primary')
}
