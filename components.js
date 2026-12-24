// On the page of an application: what it consists of, and for administrators where that is written down.
const PART_STATES=[['off','Switched off'],['leaving','To be removed'],['unclear','Not clear whether it is on']]
function partNames(box,s){if(s.names.length)add(box,'p',s.names.join(', '));for(const [k,label] of PART_STATES)if(s[k].length)add(box,'p',label+' · '+s[k].join(', '))}
async function componentsOf(box,id,name){
 let d
 try{d=await api('/components/item/'+encodeURIComponent(id))}catch(e){return add(box,'p',e.message)}
 if(!box.isConnected)return
 const said=add(box,'p');said.setAttribute('role','status')
 const again=text=>{box.querySelectorAll(':scope > :not(summary)').forEach(x=>x.remove());return componentsOf(box,id,name).then(()=>{const p=box.querySelector('p[role=status]');if(p)p.textContent=text})}
 const run=work=>async e=>{const b=e?.currentTarget;if(b)b.disabled=true;said.textContent='';try{await work()}catch(x){said.textContent=x.message;if(b)b.disabled=false}}
 for(const s of d.sets){
  const part=add(box,'article');add(part,'strong',s.names.length+(s.names.length===1?' component':' components'));partNames(part,s)
  if(s.added.length)add(part,'p','New since the reading before · '+s.added.join(', '))
  if(s.removed.length)add(part,'p','No longer in the list · '+s.removed.join(', '))
  if(s.problem)add(part,'p',s.problem,'tag')
  add(part,'small','What Ansible is told to install · role '+s.role+' · changed '+date(s.read_at))
  if(d.manager)button(add(part,'div','','tools'),'Do not use this list',run(async()=>{if(!await askFirst('Stop showing the components from “'+s.list+'”? Nothing changes in Ansible.'))return;await api('/components/stop',{id:s.id});await again('The list is not used any more.')}))
 }
 if(!d.sets.length)add(box,'p','No components recorded. That is fine.')
 if(!d.manager)return
 if(!d.connected)return add(box,'small','Connect Ansible in the App Store to read them from a role.')
 if(d.sets.length)button(box,'Read again',run(async()=>{const r=await api('/components/read',{item:id});await again(r.changed?'Read again. Something changed.':'Read again. Nothing changed.')}))
 const from=add(box,'details','','invbox');add(from,'summary','Take components from an Ansible role')
 from.ontoggle=async()=>{
  if(!from.open||from.dataset.read)return
  from.dataset.read='1'
  const note=add(from,'p','Reading the repository…');note.setAttribute('role','status')
  let roles
  try{roles=(await api('/components/roles')).roles}catch(e){note.textContent=e.message;delete from.dataset.read;return}
  note.textContent=roles.length?'':'No role with variables was found.'
  if(!roles.length)return
  const pick=add(add(from,'label','Role'),'select'),area=add(from,'section'),plain=t=>t.toLowerCase().replace(/[^a-z0-9]/g,'')
  add(pick,'option','Choose …').value=''
  for(const r of roles)add(pick,'option',r).value=r
  const guess=roles.find(r=>plain(r)===plain(name))||roles.filter(r=>plain(r).length>3&&plain(name).includes(plain(r))).sort((a,b)=>b.length-a.length)[0]
  const load=async()=>{
   area.replaceChildren();note.textContent=''
   if(!pick.value)return
   const role=pick.value;let l,asked='';note.textContent='Reading the role…'
   try{l=await api('/components/lists?role='+encodeURIComponent(role))}catch(e){note.textContent=e.message;return}
   if(pick.value!==role)return
   note.textContent=l.lists.length?'':'This role has no plain list of names.'
   if(!l.lists.length)return
   const list=add(add(area,'label','Which list holds the components?'),'select')
   add(list,'option','Choose …').value=''
   for(const x of l.lists)add(list,'option',x.name+' · '+x.count+(x.used?' · a task goes through it':'')).value=x.name
   const show=add(area,'section')
   list.onchange=async()=>{
    show.replaceChildren();if(!list.value)return
    const chosen=list.value
    try{
     const n=await api('/components/names?role='+encodeURIComponent(role)+'&list='+encodeURIComponent(chosen))
     if(list.value!==chosen)return
     partNames(show,n)
     button(show,'These are components of '+name,run(async()=>{await api('/components',{item:id,role,list:chosen,seen:n.seen,asked:asked===chosen});await again('Saved. The list is read again each time Ansible is read.')}),'primary')
    }catch(e){add(show,'p',e.message)}
   }
   if(!l.model)return add(area,'small','You can also ask a model which list it is. Connect one in the App Store for that.')
   const ai=add(area,'details','','invbox');add(ai,'summary','Not sure? Ask the connected model')
   add(ai,'p','It gets exactly this text and nothing else. No entries of a list and no values. '+(l.model.name?'Model: '+l.model.name:''));add(ai,'pre',l.model.prompt)
   const answer=add(ai,'p');answer.setAttribute('role','status')
   button(ai,'Send this text',async e=>{
    const b=e.currentTarget;b.disabled=true;answer.textContent='Asking…'
    try{
     const r=await api('/components/ask',{role,prompt:l.model.prompt,revision:l.model.revision})
     answer.textContent=(r.list?'Suggestion: '+r.list+'. Look at the names above and confirm if they fit.':'The model found no fitting list.')+(r.cost?' '+r.cost:'')
     if(r.list){asked=r.list;list.value=r.list;list.onchange()}
    }catch(x){answer.textContent=x.message}
    b.disabled=false
   })
  }
  pick.onchange=load
  if(guess){pick.value=guess;await load()}
 }
}
