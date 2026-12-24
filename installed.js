// Which software a machine has, by the roles that automation gives it.
async function installedView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'wait'),body=add(root,'div');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/installed')}catch(e){failed(said,e);return}
 if(!root.isConnected)return
 said.className=note?'good':'';said.textContent=note
 const again=text=>{root.replaceChildren();return installedView(root,text)}
 const act=(box,b,work)=>async()=>{b.disabled=true;let p=box.querySelector('[role=alert]');if(!p){p=add(box,'p','','tag');p.setAttribute('role','alert')}p.textContent='';try{await work()}catch(e){p.textContent=e.message;b.disabled=false}}
 const tick=(box,text,on)=>{const l=add(box,'label','','tick'),i=add(l,'input');i.type='checkbox';i.checked=on;add(l,'span',text);return i}
 const go=(box,text,work,look='')=>{const b=button(box,text,()=>b.run(),look);b.run=act(box.closest('article')||body,b,work);return b}
 openHere(root,d.machines?d.gone.length+d.offers.length+d.roles.filter(r=>r.software===null&&!r.recorded).length:0)
 if(!d.machines)return void add(body,'p','No machine from the automation is accepted yet. Accept its hosts in Discovery first.')
 if(d.gone.length){
  add(body,'h2','Is this still there?')
  for(const g of d.gone){
   const box=add(body,'article');add(box,'strong',g.software);add(box,'p','The role “'+g.role+'” is no longer given to '+g.name+'. Nothing was removed.')
   const row=add(box,'div','','tools');go(row,'It is still there',async()=>{await api('/inventory/installed',{choices:[{role:g.role,host:g.host,outcome:'stays'}]});await again('Noted. It stays as it is.')});button(row,'Open it',()=>show('Inventory','Items',g.item))
  }
 }
 if(d.offers.length){
  add(body,'h2','Add to the machines');const box=add(body,'article'),rows=[]
  for(const o of d.offers){
   if(!o.there.length){rows.push([o,tick(box,o.add,true)]);continue}
   const pick=add(add(box,'label',o.software+' on '+o.name+' · already in the inventory?'),'select')
   for(const t of o.there)add(pick,'option','It is '+t.name).value='link:'+t.id
   add(pick,'option','No, add “'+o.add+'”').value='add';add(pick,'option','It is not on this machine').value='not';rows.push([o,pick])
  }
  add(box,'small','What is not ticked counts as not there, and is not suggested again.')
  go(add(box,'div','','tools'),'Save',async()=>{
   const list=rows.map(([o,el])=>{const v=el.type==='checkbox'?el.checked?'add':'not':el.value;return {role:o.role,host:o.host,outcome:v.split(':')[0],...(v.startsWith('link:')?{item:v.slice(5)}:{})}})
   let added=0;for(let i=0;i<list.length;i+=50)added+=(await api('/inventory/installed',{choices:list.slice(i,i+50)})).added
   await again(added?added+' added, each with its connection to the machine.':'Saved.')},'primary')
 }
 const open=d.roles.filter(r=>r.software===null&&!r.recorded),known=d.roles.filter(r=>r.software!==null)
 const list=(box,roles,text,look='primary')=>{
  const rows=roles.map(r=>{const line=add(box,'div','','seats'),on=tick(line,r.role+' · '+(r.hosts.length===1?r.hosts[0]:r.hosts.length+' machines'),!!r.software),name=add(line,'input');name.value=r.software||r.guess;name.maxLength=80;name.hidden=!on.checked;name.setAttribute('aria-label','What '+r.role+' installs');on.onchange=()=>{name.hidden=!on.checked;if(on.checked)name.focus()};return [r,on,name]})
  go(add(box,'div','','tools'),text,async()=>{if(rows.some(([,on,n])=>on.checked&&!n.value.trim()))throw Error('Give the software a name.');await api('/inventory/installed/roles',{roles:rows.map(([r,on,n])=>({role:r.role,software:on.checked?n.value.trim():''}))});await again('Saved.')},look)
 }
 if(open.length){
  // A role of one machine mostly sets up a program. What many machines get is mostly groundwork.
  const single=open.filter(r=>r.hosts.length===1),many=open.filter(r=>r.hosts.length>1),like=single[0]
  add(body,'h2','Which of these are programs?')
  add(body,'p','You can skip this. A role is a recipe of your automation.'+(like?' “'+like.role+'” is a recipe that only '+like.hosts[0]+' gets. If it sets up a program, tick it. Rooksaga then suggests the program as a CI on '+like.hosts[0]+'.':' Tick a recipe that sets up a program. Rooksaga then suggests the program as a CI on each of its machines.'))
  const part=(box,roles,look)=>{add(box,'p','What you leave without a tick is not asked about again.','hint');list(box,roles,'Save',look)}
  if(single.length)part(add(body,'article'),single)
  if(many.length){const box=add(body,'details','','invbox');box.open=!single.length;add(box,'summary','On several machines, mostly groundwork · '+many.length);part(add(box,'article'),many,single.length?'':'primary')}
 }
 if(known.length){const box=add(body,'details','','invbox');add(box,'summary','Roles decided earlier · '+known.length);list(add(box,'article'),known,'Save changes')}
 if(!d.gone.length&&!d.offers.length&&!open.length)add(body,'p','Nothing is open.','good')
}
