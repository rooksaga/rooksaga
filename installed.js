// Which software a machine has, by the roles that automation gives it.
async function installedView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':''),body=add(root,'div');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/installed')}catch(e){said.textContent=e.message;said.className='tag';return}
 if(!root.isConnected)return
 if(!note)said.textContent='A role says what should be on a machine. Say once what a role installs, then every machine with it gets the same suggestion.'
 const again=text=>{root.replaceChildren();return installedView(root,text)}
 const act=(box,b,work)=>async()=>{b.disabled=true;let p=box.querySelector('[role=alert]');if(!p){p=add(box,'p','','tag');p.setAttribute('role','alert')}p.textContent='';try{await work()}catch(e){p.textContent=e.message;b.disabled=false}}
 const tick=(box,text,on)=>{const l=add(box,'label','','tick'),i=add(l,'input');i.type='checkbox';i.checked=on;add(l,'span',text);return i}
 const go=(box,text,work,look='')=>{const b=button(box,text,()=>b.run(),look);b.run=act(box.closest('article')||body,b,work);return b}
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
 const open=d.roles.filter(r=>r.software===null),known=d.roles.filter(r=>r.software!==null)
 const list=(box,roles,text)=>{
  const rows=roles.map(r=>{const line=add(box,'div','','seats'),on=tick(line,r.role+' · '+(r.hosts.length===1?r.hosts[0]:r.hosts.length+' machines'),!!r.software),name=add(line,'input');name.value=r.software||r.guess;name.maxLength=80;name.hidden=!on.checked;name.setAttribute('aria-label','What '+r.role+' installs');on.onchange=()=>{name.hidden=!on.checked;if(on.checked)name.focus()};return [r,on,name]})
  go(add(box,'div','','tools'),text,async()=>{if(rows.some(([,on,n])=>on.checked&&!n.value.trim()))throw Error('Give the software a name.');await api('/inventory/installed/roles',{roles:rows.map(([r,on,n])=>({role:r.role,software:on.checked?n.value.trim():''}))});await again('Saved.')},'primary')
 }
 if(open.length){add(body,'h2','Which roles install software?');const box=add(body,'article');add(box,'p','Tick the ones that do. The others are not asked about again.');list(box,open,'Save roles')}
 if(known.length){const box=add(body,'details','','invbox');add(box,'summary','Roles decided earlier · '+known.length);list(add(box,'article'),known,'Save changes')}
 if(!d.gone.length&&!d.offers.length&&!open.length)add(body,'p','Nothing is open.','good')
}
