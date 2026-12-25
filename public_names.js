// Where the public names lead. What fits stays closed, what somebody should look at stands first.
async function namesBox(box){
 let d;try{d=await api('/inventory/names')}catch{return}
 if(!box.isConnected)return
 add(box,'h2','Public names')
 // What the own tools say, without asking anybody outside.
 const inUse=()=>{
  const through=d.names.filter(n=>n.cdn==='yes').length
  if(d.names.length){
   const part=add(box,'details','','invbox');add(part,'summary',d.names.length+(d.names.length===1?' name':' names')+' in use'+(d.names.some(n=>n.cdn)?' · '+through+' through a content network (CDN)':''))
   add(part,'p','A content network receives visitors first and hides the address of your own connection. A name without one leads straight to you, or is only for inside.')
   for(const [cdn,title] of [['yes','Through a content network'],['no','Without a content network'],['','Not known']]){
    const rows=d.names.filter(n=>n.cdn===cdn);if(!rows.length)continue
    if(d.names.some(n=>n.cdn))add(part,'h3',title+' · '+rows.length)
    for(const n of rows){const row=add(part,'article');add(row,'strong',n.name);add(row,'p','Inside: '+(n.inside.length?'leads to '+n.inside.join(', '):d.inside.length?'no record of its own, so the same way as outside':'no name record known')+' · Outside: '+(n.cdn==='yes'?'through a content network':!n.to?'not asked':n.to.length?'leads to '+n.to.join(', '):'not public'));button(add(row,'div','','tools'),n.item_name,()=>show('Inventory','Items',n.item))}
   }
  }
 }
 // What the name service of the own network says, and which of its machines nobody has recorded yet.
 const within=()=>{
  if(!d.inside.length)return
  const part=add(box,'details','','invbox');add(part,'summary',d.inside.length+(d.inside.length===1?' name':' names')+' in your own name service')
  add(part,'p','Devices in your network ask it first. It can lead them another way than visitors from outside.')
  const by={};for(const n of d.inside)for(const i of n.items)(by[i.id]||(by[i.id]={name:i.name,names:[]})).names.push(n.name)
  for(const [id,i] of Object.entries(by).sort((a,b)=>a[1].name.localeCompare(b[1].name))){const row=add(part,'article');add(row,'strong','Leads to '+i.name);add(row,'p',i.names.join(', '));button(add(row,'div','','tools'),'Open '+i.name,()=>show('Inventory','Items',id))}
  const said=add(part,'p');said.setAttribute('role','status');const act=add(part,'div','','tools')
  const look=button(act,'Look for names without a CI',async()=>{
   look.disabled=true;said.textContent='Asking your tools. This takes a few seconds.'
   let r;try{r=await api('/inventory/names/loose')}catch(e){said.textContent=e.message;look.disabled=false;return}
   if(!box.isConnected)return
   act.remove();said.textContent=(r.names.length?r.names.length+(r.names.length===1?' name leads':' names lead')+' to a machine that no CI stands for yet. As soon as there is one, the name appears there by itself.':'Every name leads to a CI.')+(r.silent.length?' No answer from '+r.silent.join(', ')+'.':'')
   for(const n of r.names){
    const row=add(part,'article'),open=n.machines.find(m=>!m.decided);add(row,'strong',n.name)
    add(row,'p','Leads to '+(n.to.join(', ')||'nothing known')+(n.machines.length?' · '+n.machines.map(m=>m.source+' calls it '+m.name).join(', '):' · No other tool knows this machine.'))
    if(open&&isAdmin())button(add(row,'div','','tools'),'Decide about '+open.name,()=>show('Inventory','Discovery',{provider:open.provider,connection:open.connection,ref:open.ref}))
   }
  })
 }
 if(!d.on){
  inUse();within()
  add(box,'p','The public name service can say where the names of your websites lead, and which ones are left over. It learns only the names, never a machine or an inside address.')
  if(isAdmin())button(box,'Open “Public names” in the App Store',()=>show('App Store','publicnames'))
  return
 }
 const said=add(box,'p');said.setAttribute('role','status')
 const line=(into,r)=>{
  const el=add(into,'article');add(el,'strong',r.name)
  if(r.why)add(el,'p','Still public. '+r.why)
  if(r.to.length)add(el,'p','Leads to '+r.to.join(', ')+(r.via.length?', through '+r.via.join(', '):''))
  add(el,'small',(r.read_at?'Asked '+date(r.read_at)+(r.stale?', and there was no answer since':''):'Not answered yet')+' · known from '+r.source)
  const row=add(el,'div','','tools'),send=(path,body)=>async e=>{e.currentTarget.disabled=true;try{const x=await api(path,body);box.replaceChildren();await namesBox(box);const top=add(box,'p',x.said,'good');top.setAttribute('role','status');box.children[0].after(top)}catch(x){said.textContent=x.message;said.scrollIntoView()}}
  if(r.what==='other'||r.what==='left')button(row,r.what==='left'?'It stays on purpose':'That is right',send('/inventory/names/right',{name:r.name,to:r.to}))
  if(r.what==='fine')button(row,'Ask again',send('/tasks/undo',{answers:[r.answer]}))
  button(row,'Open '+r.item_name,()=>show('Inventory','Items',r.item),'quiet')
 }
 const many=(n,one,more)=>n+' '+(n===1?one:more)
 for(const [what,title,text] of [
  ['left',n=>many(n,'name is left over','names are left over'),'Everybody is still sent there. Remove the name record where you manage your names, or somebody else could answer in its place. If it stays on purpose, say so.'],
  ['other',n=>many(n,'name leads','names lead')+' somewhere else','Most of your names share one address. These do not. That can be right, for example for a shop at another provider. Then say so, and it is asked again only if the name leads elsewhere. If it is wrong, change the name record where you manage your names.'],
  ['unknown',n=>many(n,'name was','names were')+' not answered yet','That says nothing about them. They are asked again by themselves.'],
  ['inside',n=>many(n,'name is','names are')+' not public','Nobody outside gets there. Either no public record exists, or it names an address of your own network. That is right for something that is only for inside.'],
  ['fine',n=>many(n,'name is','names are')+' right, as you said','They are asked again only if they lead somewhere else.'],
  ['usual',n=>many(n,'name leads','names lead')+' where you expect it','They share the usual address, or there are too few names to know a usual one.']]){
  const rows=d.rows.filter(r=>r.what===what);if(!rows.length)continue
  const part=add(box,'details','','invbox');part.open=what==='left';add(part,'summary',title(rows.length));add(part,'p',text)
  for(const r of rows)line(part,r)
 }
 inUse();within()
 if(!d.rows.length)add(box,'p','No tool reported a public name yet. A connected reverse proxy does.')
 else button(box,'Ask again now',async e=>{said.textContent='Asking …';try{await api('/inventory/names/refresh',{});box.replaceChildren();await namesBox(box)}catch(x){said.textContent=x.message}})
}
