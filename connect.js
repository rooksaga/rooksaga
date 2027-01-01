// The short name of a connection from whatever a person types: "Café Mond" becomes "cafe-mond". It is written back into the field, so nothing changes unseen.
const shortName=text=>text.trim().toLowerCase().replace(/[øöœ]/g,'oe').replace(/[æä]/g,'ae').replace(/å/g,'aa').replace(/ü/g,'ue').replace(/ß/g,'ss').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9_-]+/g,'-').replace(/^[-_]+|-+$/g,'').slice(0,63).replace(/-+$/,'')
const keepShort=x=>{x.addEventListener('change',()=>x.value=shortName(x.value));return x}
// One form for every tool that is asked over the web. The app says in its description which fields it needs.
// What is special about one app on this page: id → function(card,a,page). It stands in apps/<id>/page.js, and all of them are /apps.js.
// page: refresh(), status and result to say something, recovery, pending. It may answer {usable:false} while it cannot be enabled, and
// remove, its own question before it is taken away.
const connectForms={}
// An app without a form of its own: whether it has what it needs.
function readyLine(card,a,ready='Server credential present',missing=a.setup){add(card,'p',a.ready?ready:missing,a.ready?'good':'tag')}
// The form for an address, a short name and a sign-in. Words of an app stand in its manifest under connect, see apps/README.md. Returns its row of buttons.
function toolForm(card,a,page){
 const {result,status,refresh}=page,say={address:'Address of '+a.name,name:'Short name',name_says:'It always stands for the same installation.',name_example:'observatory',needs:['the address','a short name'],thing:'installation',
  go:'Connect',another:'Connect another one',replace:'Replace address and sign-in',own:a.name+' uses its own certificate. Your sign-in was not sent yet.',forget:'Forget the address and sign-in of {}? CIs in the inventory stay.',...a.connect}
 const entry=(caption,type='text',more='',example='')=>{const label=add(card,'label',caption),x=add(label,type==='lines'?'textarea':'input');if(type==='lines')x.rows=2;else x.type=type;x.placeholder=example;x.autocomplete=type==='password'?'new-password':'off';x.spellcheck=false;if(more)add(label,'small',more);return x}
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
 const at=entry(say.address,'url');at.placeholder=say.example
 const name=entry(say.name,'text',say.name_says);name.placeholder='Example: '+say.name_example;keepShort(name)
 const inputs=say.fields.map(f=>[f,entry(f.label,f.secret?'password':f.lines?'lines':'text',f.hint||'',f.example)])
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
   else if(seen){if(await askFirst(say.own+'\n\nFingerprint: '+seen.match(/.{2}/g).join(':')+'\n\nTrust exactly this certificate? You can compare it with the one your browser shows for this address.'))next={fingerprint:seen}}
   else if(!agreed.same_cluster&&e.message.startsWith('None of the reviewed records')&&await askFirst(e.message+' Is this really the same '+say.thing+' as before?'))next={same_cluster:true}
   if(!next&&(seen||e.message.startsWith('This address has no encryption')))result.textContent='Not connected. Nothing was saved.'
  }finally{control.disabled=false}
  if(next)return send(control,path,body,{...agreed,...next})
  for(const [f,x] of inputs)if(f.secret)x.value=''
 }
 const row=add(card,'div','','tools'),go=button(row,say.go,async()=>{
  const need=[[say.needs[0],at],[say.needs[1],name],...inputs.filter(([f])=>!f.optional).map(([f,x])=>['the '+(/^[A-Z][a-z]/.test(f.label)?f.label[0].toLowerCase()+f.label.slice(1):f.label),x])].filter(([,x])=>!x.value.trim())
  if(need.length){result.textContent='Still missing: '+need.map(([n])=>n).join(', ')+'.';need[0][1].focus();return}
  if(say.ask&&!await askFirst(say.ask.replace('{}',at.value)))return
  return send(go,'connect',{endpoint:at.value,cluster:name.value,replace:!!pick.value,...Object.fromEntries(inputs.map(([f,x])=>[f.key,x.value]))})
 },'primary');row.before(result)
 const pause=button(row,'Pause this connection',()=>send(pause,'connection',{cluster:pick.value,action:old().paused?'resume':'pause'}))
 const forget=button(row,'Remove this connection',async()=>{if(await askFirst(say.forget.replace('{}',pick.value)))send(forget,'connection',{cluster:pick.value,action:'disconnect'})})
 pick.onchange=()=>{
  const c=old();at.value=c?.endpoint||'';name.value=c?.cluster||'';name.disabled=!!c;result.textContent='';for(const [f,x] of inputs)x.value=f.value||''
  pause.hidden=forget.hidden=!c;pause.textContent=c?.paused?'Resume this connection':'Pause this connection';go.textContent=c?say.replace:saved.length?say.another:say.go
 }
 pick.onchange()
 return row
}
// A new app says so, and where to tell what is missing.
function freshNote(parent,how){
 const p=add(parent,'p',how==='documented'?'New. It was built from the documentation and not tried with a real server or account yet. ':'New. It was tested with the real program, but few people have used it yet. ','fresh'),link=add(p,'a','Tell us what is missing')
 link.href='https://github.com/rooksaga/rooksaga/issues/new';link.target='_blank';link.rel='noopener noreferrer'
}
