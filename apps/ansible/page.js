// The part of the App Store page that is special about Ansible: a repository, and a look at single files.
connectForms.ansible=(card,a,page)=>{
 function entry(parent,label,value='',type='text'){
  const x=add(add(parent,'label',label),'input')
  x.type=type;x.value=value;x.autocomplete=type==='password'?'new-password':'off'
  x.spellcheck=false
  return x
 }
 const repo=entry(card,'Repository HTTPS URL',a.repository||'','url')
 repo.placeholder='https://github.com/owner/repository'
 repo.required=true
 const token=entry(card,'Read-only access token (optional)','','password')
 const help=add(card,'p')
 const advanced=add(card,'details','','invbox')
 add(advanced,'summary','Branch, folder and certificate')
 const branch=entry(advanced,'Branch',a.branch||'')
 branch.placeholder='Use the default branch'
 const folder=entry(advanced,'Ansible folder',a.folder||'')
 folder.placeholder='Entire repository'
 const cert=add(add(advanced,'label','Trusted Forgejo CA certificate (PEM)'),'textarea')
 cert.rows=2;cert.placeholder='Optional public certificate only'
 function destination(){
  const url=repo.value.trim()
  if(!/^https:\/\/[a-zA-Z0-9.-]+(?::[0-9]{1,5})?\/[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+\/?$/.test(url))return null
  try{
   const parsed=new URL(url)
   if(parsed.pathname.split('/').filter(Boolean).length!==2)return null
   return parsed
  }catch{return null}
 }
 function explain(){
  const dest=destination(),github=dest?.hostname==='github.com'
  help.textContent=!dest?'Paste a GitHub or Forgejo repository link. Public repositories can leave the token blank.':
   (github?'GitHub · Private repositories need Contents read access.':'Forgejo · Private repositories need read:repository access.')
  cert.parentElement.hidden=!dest||github
 }
 repo.oninput=()=>{
  token.value=cert.value=page.result.textContent=''
  if(a.repository&&repo.value!==a.repository)branch.value=folder.value=''
  explain()
 }
 explain()
 const connect=button(card,a.ready?'Replace read-only connection':'Connect read-only',async()=>{
  if(page.pending)return
  const dest=destination()
  if(!dest){
   page.result.textContent='Enter the HTTPS repository URL ending in owner/repository. Leave out credentials, branch and file paths.'
   repo.focus();return
  }
  const github=dest.hostname==='github.com'
  const recipient=github?'api.github.com':dest.host
  if(!await askFirst('Verify '+dest.origin+dest.pathname+' and enable read-only access?'+(token.value.trim()?' The token will be sent to '+recipient+'.':'')))return
  page.pending=true;connect.disabled=true
  page.result.textContent='Checking read access…'
  try{
   const answer=await api('/apps/'+a.id+'/connect',{provider:github?'github':'forgejo',repository:repo.value.trim(),branch:branch.value.trim(),folder:folder.value.trim(),token:token.value,ca:github?'':cert.value,revision:a.revision})
   await page.refresh();page.status.textContent=answer.message
   page.status.scrollIntoView({block:'nearest'})
  }catch(e){
   page.result.textContent=e.message+(token.value?' Re-enter the token before retrying.':'')
  }finally{token.value='';page.pending=false;connect.disabled=false}
 },'primary')
 card.append(page.result,page.recovery)
 if(a.enabled){
  button(card,'Review Ansible hosts',()=>show('Inventory','Discovery'))
  add(card,'small','Discovery takes the name, address, groups and roles of each host. Variable folders, secret paths and links are never read. To see how a single file is understood, list the files. Only counts are shown.')
  const files=add(card,'section')
  const listFiles=button(card,'List Ansible files',async()=>{
   files.replaceChildren();listFiles.disabled=true
   try{
    const route='/apps/'+a.id+'/files?revision='+a.revision
    const tree=await api(route)
    add(files,'p',tree.files.length+' eligible files · commit '+tree.commit.slice(0,12))
    if(!tree.files.length)return
    const file=add(add(files,'label','Ansible file'),'select')
    file.setAttribute('aria-label','Ansible file')
    for(const name of tree.files)add(file,'option',name).value=name
    const report=add(files,'div')
    file.onchange=()=>report.replaceChildren()
    const read=button(files,'Fetch and inspect',async()=>{
     report.replaceChildren();read.disabled=true;file.disabled=true
     try{
      const r=await api(route+'&commit='+tree.commit+'&path='+encodeURIComponent(file.value))
      add(report,'strong',r.path)
      add(report,'p','Blob '+r.blob.slice(0,12))
      for(const [name,count] of Object.entries(r.summary))add(report,'p',name+' · '+count)
     }catch(e){report.textContent=e.message}
     finally{read.disabled=false;file.disabled=false}
    })
   }catch(e){files.textContent=e.message}
   finally{listFiles.disabled=false}
  })
 }
 return {usable:a.ready}
}
