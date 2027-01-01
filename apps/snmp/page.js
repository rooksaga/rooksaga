// The part of the App Store page that is special about SNMP: one connection is one device, each with its own address and sign-in.
connectForms.snmp=(card,a,page)=>{
 add(card,'p','Each device is a connection of its own. Add as many as you like.')
 const entry=(caption,type='text',more='')=>{const label=add(card,'label',caption),x=add(label,'input');x.type=type;x.autocomplete=type==='password'?'new-password':'off';x.spellcheck=false;if(more)add(label,'small',more);return x}
 let now=null
 const at=entry('Address of the device');at.placeholder='192.0.2.40'
 const name=entry('Short name');name.placeholder='Example: star-archive';keepShort(name)
 const version=add(add(card,'label','SNMP version'),'select')
 add(version,'option','Version 3, encrypted').value='3';add(version,'option','Version 2, not encrypted').value='2'
 const warn=add(card,'p','With version 2 the password travels readable through the network. Use it only if the device knows nothing else, and never a password that is used elsewhere.','tag')
 const user=entry('User name'),secret=entry('Password','password'),second=entry('Encryption password','password','Leave it empty if it is the same.')
 const shape=()=>{const two=version.value==='2';warn.hidden=!two;user.parentElement.hidden=second.parentElement.hidden=two;secret.parentElement.firstChild.textContent=two?'Password (community)':'Password'}
 async function send(control,body){
  if(control.disabled)return
  control.disabled=true;page.result.textContent='Asking the device…'
  try{const said=await api('/apps/'+a.id+'/connect',{...body,revision:a.revision});await page.refresh();page.status.textContent=said.message}
  catch(e){page.result.textContent=e.message;if(!body.same_cluster&&e.message.startsWith('None of the reviewed records')&&await askFirst('Another device answers at this address than the one you confirmed as '+body.cluster+'. Is it really the same device, only with a new name?')){control.disabled=false;return send(control,path,{...body,same_cluster:true})}}
  finally{control.disabled=false}
 }
 const row=add(card,'div','','tools'),go=button(row,'Connect',()=>{
  const need=[['the address',at],['a short name',name],...(version.value==='3'?[['the user name',user]]:[]),['the password',secret]].filter(([,x])=>!x.value.trim())
  if(need.length){page.result.textContent='Still missing: '+need.map(([n])=>n).join(', ')+'.';need[0][1].focus();return}
  if(version.value==='3'&&[secret,second].some(x=>x.value&&x.value.length<8)){page.result.textContent='Passwords for version 3 have at least 8 characters.';secret.focus();return}
  const body={endpoint:at.value,cluster:name.value,version:version.value,user:user.value,secret:secret.value,privacy:second.value,replace:!!now}
  secret.value=second.value='';return send(go,body)
 },'primary')
 page.fill=c=>{
  now=c;at.value=c?.endpoint||'';name.value=c?.cluster||'';name.disabled=!!c;user.value=secret.value=second.value=page.result.textContent='';row.before(page.result)
  go.textContent=c?'Replace address and sign-in':a.connections?.length?'Connect another one':'Connect'
 }
 version.onchange=shape;shape();page.fill(null)
}
