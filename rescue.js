// Settings · Backup: one recovery key that only a person has, and one file with everything.
async function rescueView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/settings/backup')}catch(e){failed(said,e,()=>{root.replaceChildren();return rescueView(root)});return}
 if(!root.isConnected)return
 said.textContent=note
 const again=t=>{root.replaceChildren();return rescueView(root,t)}
 add(root,'p','A backup is one file with everything in Rooksaga: CIs, articles, pictures, contracts, people and settings.')
 // Three kinds of file. Each says its own risk before it is chosen, and an open file asks once more.
 const kinds={
  encrypted:['Encrypted, with passwords (recommended)','Only your recovery key opens it, and a restore brings everything back. If you lose the key, nobody can open the backup, not even the makers of Rooksaga.'],
  open:['Not encrypted, without passwords','You need no key. Whoever gets the file can read your devices, addresses, articles, contracts and people. After a restore you open emergency access on the server, set up the sign-in and connect the apps again.',
   'Whoever gets this file can read your devices, addresses, articles, contracts and people. Passwords are left out. Continue without encryption?'],
  'open-with-passwords':['Not encrypted, with passwords','You need no key, and a restore brings everything back. Whoever gets the file can read everything and get into your connected systems at once.',
   'This file holds the passwords to your connected systems, and nothing protects it. Whoever finds it can use them at once. Keep it only where you alone can open it. Continue all the same?']}
 const box=add(root,'fieldset','','kinds');add(box,'legend','What a backup looks like')
 for(const [way,[name,risk,ask]] of Object.entries(kinds)){
  const line=add(box,'label','','tick'),i=add(line,'input'),text=add(line,'span');i.type='radio';i.name='backup-way';i.value=way;i.checked=d.way===way
  add(text,'strong',name);add(text,'small',risk)
  i.onchange=async()=>{
   for(const x of box.querySelectorAll('input'))x.checked=x.value===d.way
   if(ask&&!await askFirst(ask))return
   try{await again((await api('/settings/backup/way',{way})).said)}catch(e){said.textContent=e.message}
  }
 }
 const locked=d.way==='encrypted'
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

 if(locked&&!d.key){
  const s=step('1. Make a recovery key','It is the only thing you have to keep. Rooksaga cannot open its own backups, so somebody who takes a file cannot read it either.')
  button(add(s,'div','','tools'),'Make a recovery key',make,'primary');return
 }
 if(locked&&!d.checked){
  const s=step('2. Show that you have it','Enter the key from the place where you keep it. Rooksaga looks whether it is the right one and forgets it again.')
  enter(s,'Check the key','primary')
  add(root,'p','You do not have it? Nothing is lost yet.','hint');button(add(root,'div','','tools'),'Make a new key',make);return
 }
 const s=step('Download a backup','The file has the version in its name: '+d.version+'. A newer Rooksaga can always restore it.')
 const act=add(s,'div','','tools');button(act,'Download a backup',()=>{const a=document.createElement('a');a.href='/settings/backup/file';a.download='';a.click();said.textContent='The backup is being made. Your browser shows when it is saved.'},'primary')
 const size=n=>measure.shown('disk_bytes',n)
 add(root,'h2','Backups made')
 if(!d.made.length)add(root,'p','None yet.')
 else{const list=add(root,'ul','','plain');for(const m of d.made)add(list,'li',date(m.at)+' · '+size(m.body.bytes)+' · version '+m.body.version+' · '+m.body.rows.toLocaleString()+' entries · '+personName(m.actor)+' · '+(!m.encrypted?'not encrypted'+(m.body.passwords?', with passwords':''):m.present?'encrypted':'encrypted with an earlier key'))
  add(root,'p','Rooksaga knows that it sent the file. It cannot know whether you still have it.','hint')}
 if(locked){const k=step('Do you still have the key?','Last checked '+date(d.checked.at)+' by '+personName(d.checked.actor)+'. Try it once a year.')
 enter(k,'Check the key');button(add(k,'div','','tools'),'Make a new key',make)}
 add(root,'p','To restore, you need a new, empty installation'+(locked?', the file and the key':' and the file')+'. RESTORE.md, which comes with Rooksaga, has each step.','hint')
}
