// The short name of a connection from whatever a person types: "Café Mond" becomes "cafe-mond". It is written back into the field, so nothing changes unseen.
const shortName=text=>text.trim().toLowerCase().replace(/[øöœ]/g,'oe').replace(/[æä]/g,'ae').replace(/å/g,'aa').replace(/ü/g,'ue').replace(/ß/g,'ss').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9_-]+/g,'-').replace(/^[-_]+|-+$/g,'').slice(0,63).replace(/-+$/,'')
const keepShort=x=>{x.addEventListener('change',()=>x.value=shortName(x.value));return x}
// One form for every tool that is asked over the web. The app says in its description which fields it needs.
function toolForm(card,a,result,refresh,status){
 const entry=(caption,type='text',more='')=>{const label=add(card,'label',caption),x=add(label,'input');x.type=type;x.autocomplete=type==='password'?'new-password':'off';x.spellcheck=false;if(more)add(label,'small',more);return x}
 const saved=a.connections||[],pick=add(add(card,'label','Connection'),'select'),old=()=>saved.find(c=>c.cluster===pick.value)
 add(pick,'option','Add a new connection').value=''
 for(const c of saved)add(pick,'option',c.cluster+' · '+c.endpoint+(c.paused?' · paused':'')).value=c.cluster
 pick.parentElement.hidden=!saved.length
 // Off at first. The tool then needs a right of its own for each of them.
 for(const what of ['accounts','entitled'])if(a[what]&&saved.length&&isAdmin()){
  const row=add(card,'label',a[what].allow+' '),tick=add(row,'input');tick.type='checkbox';tick.checked=!!a.settings?.[what];add(card,'p',a[what].about,'hint')
  tick.onchange=async()=>{
   tick.disabled=true;result.textContent=tick.checked?'Asking '+a.name+'…':'Saving…'
   try{const said=await api('/apps/'+a.id+'/'+what,{on:tick.checked,revision:a.revision});await refresh();status.textContent=said.message}
   catch(e){result.textContent=e.message;tick.checked=!tick.checked;tick.disabled=false}
  }
 }
 const at=entry('Address of '+a.name,'url');at.placeholder=a.connect.example
 const name=entry('Short name','text','It always stands for the same installation.');name.placeholder='Example: observatory';keepShort(name)
 const inputs=a.connect.fields.map(f=>[f,entry(f.label,f.secret?'password':'text',f.hint||'')])
 async function send(control,path,body,agreed={}){
  if(control.disabled)return
  control.disabled=true;result.textContent='Asking '+a.name+'…'
  let next=null
  try{const said=await api('/apps/'+a.id+'/'+path,{...body,...agreed,revision:a.revision});await refresh();status.textContent=said.message}
  catch(e){
   result.textContent=e.message
   const seen=!agreed.fingerprint&&e.message.match(/SHA-256 fingerprint: ([0-9A-F]{64})$/)?.[1]
   if(path!=='connect');
   else if(!agreed.open&&e.message.startsWith('This address has no encryption')){if(await askFirst(e.message+' At home, on one machine or behind your own router, many people accept that. Your sign-in was not sent yet. Connect without encryption?'))next={open:true}}
   else if(seen){if(await askFirst(a.name+' uses its own certificate. Your sign-in was not sent yet.\n\nFingerprint: '+seen.match(/.{2}/g).join(':')+'\n\nTrust exactly this certificate? You can compare it with the one your browser shows for this address.'))next={fingerprint:seen}}
   else if(!agreed.same_cluster&&e.message.startsWith('None of the reviewed records')&&await askFirst(e.message+' Is this really the same installation as before?'))next={same_cluster:true}
   if(!next&&(seen||e.message.startsWith('This address has no encryption')))result.textContent='Not connected. Nothing was saved.'
  }finally{control.disabled=false}
  if(next)return send(control,path,body,{...agreed,...next})
  for(const [f,x] of inputs)if(f.secret)x.value=''
 }
 const go=button(card,'Connect',()=>{
  const need=[['the address',at],['a short name',name],...inputs.filter(([f])=>!f.optional).map(([f,x])=>['the '+(/^[A-Z][a-z]/.test(f.label)?f.label[0].toLowerCase()+f.label.slice(1):f.label),x])].filter(([,x])=>!x.value.trim())
  if(need.length){result.textContent='Still missing: '+need.map(([n])=>n).join(', ')+'.';need[0][1].focus();return}
  return send(go,'connect',{endpoint:at.value,cluster:name.value,replace:!!pick.value,...Object.fromEntries(inputs.map(([f,x])=>[f.key,x.value]))})
 },'primary');go.before(result)
 const pause=button(card,'Pause this connection',()=>send(pause,'connection',{cluster:pick.value,action:old().paused?'resume':'pause'}))
 const forget=button(card,'Remove this connection',async()=>{if(await askFirst('Forget the address and sign-in of '+pick.value+'? CIs in the inventory stay.'))send(forget,'connection',{cluster:pick.value,action:'disconnect'})})
 pick.onchange=()=>{
  const c=old();at.value=c?.endpoint||'';name.value=c?.cluster||'';name.disabled=!!c;result.textContent='';for(const [,x] of inputs)x.value=''
  pause.hidden=forget.hidden=!c;pause.textContent=c?.paused?'Resume this connection':'Pause this connection';go.textContent=c?'Replace address and sign-in':saved.length?'Connect another one':'Connect'
 }
 pick.onchange()
}
// A new app says so, and where to tell what is missing.
function freshNote(parent,how){
 const p=add(parent,'p',how==='documented'?'New. It was built from the documentation of the provider and not tried with a real account yet. ':'New. It was tested with the real program, but few people have used it yet. ','fresh'),link=add(p,'a','Tell us what is missing')
 link.href='https://github.com/rooksaga/rooksaga/issues/new';link.target='_blank';link.rel='noopener noreferrer'
}
