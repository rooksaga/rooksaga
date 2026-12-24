// Settings · Backup: one recovery key that only a person has, and one file with everything.
async function rescueView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/settings/backup')}catch(e){failed(said,e,()=>{root.replaceChildren();return rescueView(root)});return}
 if(!root.isConnected)return
 said.textContent=note
 const again=t=>{root.replaceChildren();return rescueView(root,t)}
 add(root,'p','A backup is one file with everything in Rooksaga: CIs, articles, pictures, connected apps and settings. It is encrypted, and only your recovery key opens it.')
 const step=(title,text)=>{const s=add(root,'section','','card');add(s,'h2',title);add(s,'p',text);return s}

 const make=async()=>{
  if(d.key&&!await askFirst('The new key opens only backups made from now on. Keep the present key as long as you keep older backups. Make a new key?'))return
  try{showKey((await api('/settings/backup/key',{})).key)}catch(e){said.textContent=e.message}
 }
 const showKey=key=>{
  root.replaceChildren();const s=add(root,'section','','card');add(s,'h2','Your recovery key')
  add(s,'p','Rooksaga shows it only now and does not keep it. Without it nobody can open your backups, so keep it in two places: in your password manager, and on paper in a safe place. Never beside the backups.')
  const text=add(s,'pre',key,'way'),act=add(s,'div','','tools')
  const copy=button(act,'Copy',async()=>{try{await navigator.clipboard.writeText(key);copy.textContent='Copied'}catch{getSelection().selectAllChildren(text);copy.textContent='Select the text and copy it'}})
  button(act,'Save as a file',()=>{const a=document.createElement('a'),u=URL.createObjectURL(new Blob(['# Recovery key of Rooksaga, made '+new Date().toISOString().slice(0,10)+'\n# It opens the backups. Keep it apart from them.\n'+key+'\n'],{type:'text/plain'}));a.href=u;a.download='rooksaga-recovery-key.txt';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)})
  button(act,'I have kept it',()=>again('Now enter the key once, from the place where you keep it.'),'primary')
 }
 const enter=(s,label,look)=>{
  const l=add(s,'label','Recovery key'),i=add(l,'input');i.type='password';i.autocomplete='off';i.spellcheck=false
  const out=add(s,'p');out.setAttribute('role','status')
  const b=button(add(s,'div','','tools'),label,async()=>{b.disabled=true;try{const x=await api('/settings/backup/check',{key:i.value});i.value='';await again(x.said)}catch(e){out.textContent=e.message;b.disabled=false}},look)
 }

 if(!d.key){
  const s=step('1. Make a recovery key','It is the only thing you have to keep. Rooksaga cannot open its own backups, so somebody who takes a file cannot read it either.')
  button(add(s,'div','','tools'),'Make a recovery key',make,'primary');return
 }
 if(!d.checked){
  const s=step('2. Show that you have it','Enter the key from the place where you keep it. Rooksaga looks whether it is the right one and forgets it again.')
  enter(s,'Check the key','primary')
  add(root,'p','You do not have it? Nothing is lost yet.','hint');button(add(root,'div','','tools'),'Make a new key',make);return
 }
 const s=step('Download a backup','The file has the version in its name: '+d.version+'. A newer Rooksaga can always restore it.')
 const act=add(s,'div','','tools');button(act,'Download a backup',()=>{const a=document.createElement('a');a.href='/settings/backup/file';a.download='';a.click();said.textContent='The backup is being made. Your browser shows when it is saved.'},'primary')
 const size=n=>measure.shown('disk_bytes',n)
 add(root,'h2','Backups made')
 if(!d.made.length)add(root,'p','None yet with this key.')
 else{const list=add(root,'ul','','plain');for(const m of d.made)add(list,'li',date(m.at)+' · '+size(m.body.bytes)+' · version '+m.body.version+' · '+m.body.rows.toLocaleString()+' entries · '+personName(m.actor))
  add(root,'p','Rooksaga knows that it sent the file. It cannot know whether you still have it.','hint')}
 const k=step('Do you still have the key?','Last checked '+date(d.checked.at)+' by '+personName(d.checked.actor)+'. Try it once a year.')
 enter(k,'Check the key');button(add(k,'div','','tools'),'Make a new key',make)
 add(root,'p','To restore, you need a new, empty installation, the file and the key. RESTORE.md, which comes with Rooksaga, has each step.','hint')
}
