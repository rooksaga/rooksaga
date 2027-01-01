// The part of the App Store page that is special about SNMP: one connection is one device, each with its own address and sign-in.
connectForms.snmp=(card,a,page)=>{
 add(card,'p','Each device is a connection of its own. Add as many as you like.')
 const entry=(caption,type='text',more='')=>{const label=add(card,'label',caption),x=add(label,'input');x.type=type;x.autocomplete=type==='password'?'new-password':'off';x.spellcheck=false;if(more)add(label,'small',more);return x}
 const saved=a.connections||[],pick=add(add(card,'label','Device'),'select')
 add(pick,'option','Add a new device').value=''
 for(const c of saved)add(pick,'option',c.cluster+' · '+c.endpoint+(c.paused?' · paused':'')).value=c.cluster
 pick.parentElement.hidden=!saved.length
 const at=entry('Address of the device');at.placeholder='192.0.2.40'
 const name=entry('Short name');name.placeholder='Example: star-archive';keepShort(name)
 const version=add(add(card,'label','SNMP version'),'select')
 add(version,'option','Version 3, encrypted').value='3';add(version,'option','Version 2, not encrypted').value='2'
 const warn=add(card,'p','With version 2 the password travels readable through the network. Use it only if the device knows nothing else, and never a password that is used elsewhere.','tag')
 const user=entry('User name'),secret=entry('Password','password'),second=entry('Encryption password','password','Leave it empty if it is the same.')
 const old=()=>saved.find(c=>c.cluster===pick.value)
 const shape=()=>{const two=version.value==='2';warn.hidden=!two;user.parentElement.hidden=second.parentElement.hidden=two;secret.parentElement.firstChild.textContent=two?'Password (community)':'Password'}
 async function send(control,path,body){
  if(control.disabled)return
  control.disabled=true;page.result.textContent='Asking the device…'
  try{const said=await api('/apps/'+a.id+'/'+path,{...body,revision:a.revision});await page.refresh();page.status.textContent=said.message}
  catch(e){page.result.textContent=e.message;if(path==='connect'&&!body.same_cluster&&e.message.startsWith('None of the reviewed records')&&await askFirst('Another device answers at this address than the one you confirmed as '+pick.value+'. Is it really the same device, only with a new name?')){control.disabled=false;return send(control,path,{...body,same_cluster:true})}}
  finally{control.disabled=false}
 }
 const row=add(card,'div','','tools'),go=button(row,'Connect',()=>{
  const need=[['the address',at],['a short name',name],...(version.value==='3'?[['the user name',user]]:[]),['the password',secret]].filter(([,x])=>!x.value.trim())
  if(need.length){page.result.textContent='Still missing: '+need.map(([n])=>n).join(', ')+'.';need[0][1].focus();return}
  if(version.value==='3'&&[secret,second].some(x=>x.value&&x.value.length<8)){page.result.textContent='Passwords for version 3 have at least 8 characters.';secret.focus();return}
  const body={endpoint:at.value,cluster:name.value,version:version.value,user:user.value,secret:secret.value,privacy:second.value,replace:!!pick.value}
  secret.value=second.value='';return send(go,'connect',body)
 },'primary');row.before(page.result)
 const pause=button(row,'Pause this device',()=>send(pause,'connection',{cluster:pick.value,action:old().paused?'resume':'pause'}))
 const forget=button(row,'Remove this device',async()=>{if(await askFirst('Forget the address and sign-in of '+pick.value+'? Its CI and what was confirmed stay.'))send(forget,'connection',{cluster:pick.value,action:'disconnect'})})
 pick.onchange=()=>{
  const c=old();at.value=c?.endpoint||'';name.value=c?.cluster||'';name.disabled=!!c;user.value=secret.value=second.value=page.result.textContent=''
  pause.hidden=forget.hidden=!c;pause.textContent=c?.paused?'Resume this device':'Pause this device';go.textContent=c?'Replace address and sign-in':saved.length?'Connect another device':'Connect'
 }
 version.onchange=shape;shape();pick.onchange()
 if(a.enabled)button(row,'Review in Discovery',()=>show('Inventory','Discovery'))
}
