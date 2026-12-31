// Settings · Backup: one recovery key that only a person has, and one file with everything.
taskKinds.push({id:'backup',name:'Backup of Rooksaga'})
async function rescueView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'');said.setAttribute('role','status')
 let d,t;try{[d,t]=await Promise.all([api('/settings/backup'),api('/settings/backup/target')])}catch(e){failed(said,e,()=>{root.replaceChildren();return rescueView(root)});return}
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
 nightlyPart(root,t,size,again)
 add(root,'h2','Backups made')
 if(!d.made.length)add(root,'p','None yet.')
 else{const list=add(root,'ul','','plain');for(const m of d.made)add(list,'li',date(m.at)+' · '+size(m.body.bytes)+' · version '+m.body.version+' · '+m.body.rows.toLocaleString()+' entries · '+(m.body.way==='target'?'on the target':'downloaded')+(m.actor==='schedule'?'':' by '+personName(m.actor))+' · '+(!m.encrypted?'not encrypted'+(m.body.passwords?', with passwords':''):m.present?'encrypted':'encrypted with an earlier key'))
  if(d.made.some(m=>m.body.way!=='target'))add(root,'p','Rooksaga knows that it sent a downloaded file. It cannot know whether you still have it.','hint')}
 if(locked){const k=step('Do you still have the key?','Last checked '+date(d.checked.at)+' by '+personName(d.checked.actor)+'. Try it once a year.')
 enter(k,'Check the key');button(add(k,'div','','tools'),'Make a new key',make)}
 add(root,'p','To restore, you need a new, empty installation'+(locked?', the file and the key':' and the file')+'. RESTORE.md, which comes with Rooksaga, has each step.','hint')
}

// The automatic backup: a target that is tested before it is saved, and a time that fits its operating times.
function nightlyPart(root,t,size,again){
 const s=add(root,'section','','card'),p=t.target,smb=x=>x.kind==='smb';add(s,'h2','Automatic backup')
 const where=x=>smb(x)?'\\\\'+[x.server,x.share,...x.folder.split(/[\\/]+/).filter(Boolean)].join('\\'):x.server+':'+x.share+(x.folder?' · '+x.folder:'')
 const out=add(s,'p');out.setAttribute('role','status')
 const act=async(b,go)=>{b.disabled=true;const was=b.textContent;b.textContent='Working…';try{await go()}catch(e){out.textContent=e.message}finally{b.disabled=false;b.textContent=was}}
 if(p){
  add(s,'p',(p.on?'Every day at '+p.time+' ('+p.zone+')':'Off')+' · '+where(p))
  if(p.restored)add(s,'p','This installation was restored from a backup. Two installations must not write to the same place, so look at the target before you turn it on.')
  if(t.failed)add(s,'p','Last try '+date(t.failed.at)+': '+t.failed.body.says)
  add(s,'p',(t.made?'Last backup there: '+date(t.made.at)+', '+size(t.made.body.bytes)+', read back and compared'+(t.made.body.kept?'. '+t.made.body.kept+' kept':'')+(t.made.body.untidy?'. Older ones could not be removed: '+t.made.body.untidy:''):'No backup there yet')+(t.next?'. Next: '+date(t.next):'')+'.')
  if(t.clash)add(s,'p',t.clash);else if(t.rests)add(s,'p',t.rests.name+' runs '+t.rests.times+'. This time fits.','hint')
  const row=add(s,'div','','tools')
  const now=button(row,'Back up now',()=>act(now,async()=>{const m=await api('/settings/backup/target/now',{});await again('The backup is on the target: '+m.name+', '+size(m.bytes)+'.')}))
  const turn=button(row,p.on?'Turn off':'Turn on',()=>act(turn,async()=>again((await api('/settings/backup/target/switch',{on:!p.on})).said)))
 }else add(s,'p','Rooksaga can save a backup every day to a share in your network, for example on a storage server. It keeps the newest of each of 7 days, 4 weeks and 6 months, and removes older ones that it made itself.')
 addPanel(s,p?'Change the target or the time':'Set up the automatic backup',box=>{
  const field=(name,hint,value='',type='text')=>{const l=add(box,'label',name),i=add(l,'input');i.type=type;i.value=value;i.autocomplete='off';i.spellcheck=false;if(hint)add(l,'small',hint);return i}
  const l=add(box,'label','Kind of share'),kind=add(l,'select');for(const [v,n] of [['smb','SMB (Windows share)'],['nfs','NFS']]){const o=add(kind,'option',n);o.value=v}
  kind.value=p?.kind||'smb'
  const server=field('Server','Its name or address in your network.',p?.server),share=field('Share','',p?.share),folder=field('Folder in the share','It has to be there already. Leave it empty for the share itself.',p?.folder)
  const account=field('Account','Make an account that can write only into this folder. Then nobody can do more with it.',p?.account),password=field('Password',p&&smb(p)?'Leave it empty to keep the present one.':'Rooksaga keeps it encrypted and never shows it again.','','password');password.autocomplete='new-password'
  const at=field('Every day at','In your time zone, also in summer. If the server does not answer, Rooksaga tries again every half hour for six hours.',p?.time||t.first,'time')
  const nfs=add(box,'p','On the NFS server, allow the address of the server on which Rooksaga runs, and allow non-privileged ports. Rooksaga writes as user 10001, if the server does not map it to another one.','hint')
  const label=share.parentElement.firstChild,look=()=>{const w=kind.value==='smb';label.textContent=w?'Share':'Exported path';account.parentElement.hidden=password.parentElement.hidden=!w;account.disabled=password.disabled=!w;nfs.hidden=w};kind.onchange=look;look()
  const told=add(box,'p');told.setAttribute('role','status');const offer=add(box,'div','','tools'),row=add(box,'div','','tools')
  const send=async keep=>{
   told.textContent='';offer.replaceChildren();need([server,share,at,...(kind.value==='smb'?[account]:[])])
   return api('/settings/backup/target',{kind:kind.value,server:server.value.trim(),share:share.value.trim(),folder:folder.value.trim(),account:account.value.trim(),password:kind.value==='smb'?password.value:'',time:at.value,keep})
  }
  const run=(b,keep)=>async()=>{b.disabled=true;const was=b.textContent;b.textContent='Testing…'
   try{const r=await send(keep);if(keep)return await again(r.said)
    told.textContent=r.said+(r.free?' '+size(r.free)+' are free.':'')+(r.clash?' '+r.clash:'');if(r.other)button(offer,'Use '+r.other,()=>{at.value=r.other;offer.replaceChildren()})}
   catch(e){told.textContent=e.message;const fits=/(\d\d:\d\d) fits every day/.exec(e.message);if(fits)button(offer,'Use '+fits[1],()=>{at.value=fits[1];offer.replaceChildren();told.textContent=''})}
   finally{b.disabled=false;b.textContent=was}}
  const test=button(row,'Test access',()=>run(test,false)()),keep=button(row,'Test, save and turn on',()=>run(keep,true)(),'primary')
 },{look:''})
}
