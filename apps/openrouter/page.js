// The part of the App Store page that is special about OpenRouter: one key, checked before it is saved.
connectForms.openrouter=(card,a,page)=>{
 const secret=add(add(card,'label','OpenRouter API key'),'input')
 secret.type='password'
 secret.autocomplete='new-password'
 secret.placeholder=a.ready?'Replace key':'Paste a limited API key'
 add(card,'small','Checks the key without sending a prompt. Saving disables generation until you enable it.')
 const saveKey=button(card,'Verify and save key',async()=>{
  if(page.pending)return
  if(!secret.value.trim()){page.result.textContent='Enter your OpenRouter key.';return}
  page.pending=true;saveKey.disabled=true
  try{
   const answer=await api('/apps/'+a.id+'/connect',{token:secret.value.trim(),revision:a.revision})
   secret.value=''
   await page.refresh()
   page.status.textContent=answer.message
  }catch(e){page.result.textContent=e.message}
  finally{secret.value='';page.pending=false;saveKey.disabled=false}
 })
 readyLine(card,a,undefined,'Enter and verify your key.')
}
