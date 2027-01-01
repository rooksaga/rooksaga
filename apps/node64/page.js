// The part of the App Store page that is special about Node64: one address and one key.
connectForms.node64=(card,a,page)=>{
 const special={remove:'Remove Node64 and forget its saved MCP key? History will remain.'}
 if(!a.endpoint){readyLine(card,a,'Server address configured');return special}
 const address=add(add(card,'label','MCP address'),'input')
 address.type='url'
 address.value=a.endpoint
 const key=add(add(card,'label','MCP key'),'input')
 key.type='password'
 key.autocomplete='new-password'
 key.placeholder=a.has_key?'Replace saved key':'Paste a Node read key'
 add(card,'small','Uses HTTPS even if you paste http://. Only Node read access is needed.')
 const feedback=add(card,'p')
 feedback.setAttribute('role','status')
 const connect=button(card,'Connect',async()=>{
  if(page.pending)return
  if(!key.value.trim()){feedback.textContent='Enter an MCP key.';return}
  page.pending=true
  connect.disabled=true
  feedback.textContent='Checking Node64…'
  try{
   const answer=await api('/apps/'+a.id+'/connect',{endpoint:address.value.trim(),token:key.value.trim(),revision:a.revision})
   key.value=''
   await page.refresh()
   page.status.textContent=answer.message
   page.status.scrollIntoView({block:'nearest'})
  }catch(e){feedback.textContent=e.message}
  finally{key.value='';page.pending=false;connect.disabled=false}
 },'primary')
 if(a.has_key)add(card,'p','MCP key saved. Remove this app to forget it.','good')
 return special
}
