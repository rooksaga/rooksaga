// Parts of a host that machines take for themselves. A tool knows the place, a person knows what is plugged in.
async function partsView(root,note=''){
 const said=add(root,'p',note,note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/parts')}catch(e){failed(said,e,()=>{root.replaceChildren();return partsView(root)});root.tell?.(null);return}
 if(!root.isConnected)return
 openHere(root,d.parts.length)
 const again=text=>{root.replaceChildren();return partsView(root,text)}
 const act=(box,work)=>async()=>{const b=[...box.querySelectorAll('button')];for(const x of b)x.disabled=true;try{await work()}catch(e){said.textContent=e.message;said.className='tag';for(const x of b)x.disabled=false}}
 if(!d.parts.length)add(root,'p','No part of a host waits for a name.')
 for(const p of d.parts){
  const el=add(root,'article'),shared=p.users.length>1,host=p.host.split('/').at(-1),who=p.users.map(u=>u.name).join(', ')
  add(el,'h3',shared?p.users.length+' machines use the same part of '+host:who+' uses a part of '+host)
  sure(add(el,'p'),'observed',p.source+' · '+p.spots.join(' and '))
  if(shared)add(el,'p',who+'. Only one of them can have it at a time.')
  add(el,'p','The tool knows only the place, not what is plugged in.','hint')
  if(!d.manager)continue
  const field=(label,tag='input')=>add(add(el,'label',label),tag)
  let known
  if(p.known.length){
   known=field('What is it?','select');add(known,'option','Something new').value=''
   for(const c of p.known)add(known,'option',c.name+(c.needed?' · needed already':'')).value=c.item
   if(p.known[0].needed)known.value=p.known[0].item
  }
  const name=field(known?'Name':'What is it?');name.placeholder='Such as a graphics card or a radio stick'
  const purpose=field('Purpose');purpose.value='Used by '+who
  const picks=p.places.length>1?p.places.map((v,i)=>{const c=field(p.spots[i]+' belongs to it');c.type='checkbox';c.checked=true;c.value=v;return c}):null
  const fresh=()=>{const old=!!known?.value;name.parentElement.hidden=purpose.parentElement.hidden=old};if(known)known.onchange=fresh;fresh()
  const row=add(el,'div','','tools')
  button(row,'Save component',act(el,async()=>{
   if(!known?.value&&missing([name,purpose])){for(const x of row.querySelectorAll('button'))x.disabled=false;return}
   const places=picks?picks.filter(c=>c.checked).map(c=>c.value):p.places
   if(!places.length)throw Error('Tick at least one place.')
   const made=await api('/inventory/parts',{places,users:p.users.map(u=>u.item),...(known?.value?{item:known.value}:{name:name.value.trim(),purpose:purpose.value.trim()})})
   await again((known?.value?known.selectedOptions[0].textContent.split(' · ')[0]:name.value.trim())+' is saved, and '+(made.connected===1?who+' depends':made.connected+' machines depend')+' on it.')
  }),'primary')
  button(row,'This is no component',act(el,async()=>{await api('/inventory/parts/leave',{places:p.places,left_out:true});await again('Noted. It is not asked again.')}))
 }
 if(d.left_out.length&&d.manager){
  const out=add(root,'details');add(out,'summary','No component · '+d.left_out.length)
  for(const place of d.left_out){const row=add(out,'div','','tools');add(row,'span',place);button(row,'Ask again',act(out,async()=>{await api('/inventory/parts/leave',{places:[place],left_out:false});await again('It is asked again.')}))}
 }
}
