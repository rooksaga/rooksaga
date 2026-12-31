// The pairs of an old and a new machine: in the list of the task, on the page of a CI and under Duplicates.
taskLists['same:old']=box=>successors(box)
addAt('ci-page',successors)
addAt('duplicates',(box,wait)=>wait(successors(box)))
// An old machine and the one that took its place. Asked once.
async function successors(box,item=''){
 let d;try{d=await api('/inventory/successors')}catch{return}
 const rows=d.pairs.filter(p=>!item||p.old===item||p.new===item)
 openHere(box,rows.length)
 if(!rows.length||!box.isConnected)return
 if(!item){add(box,'h2','Replaced machines?');add(box,'p','The names are almost the same, one is switched off and the other one runs. They stay two records, because they are two machines.')}
 for(const p of rows){
  const el=add(box,'article'),said=add(el,'p');said.setAttribute('role','status')
  said.textContent=p.old_name+' is switched off, and '+p.new_name+' has almost the same name and runs. Did it take the place of '+p.old_name+'?'+(p.needed_by.length?' Still connected to the old one: '+p.needed_by.join(', ')+'.':'')
  if(!d.manager)continue
  const row=add(el,'div','','tools')
  if(item!==p.old)button(row,'Yes, open '+p.old_name,()=>show('Inventory','Items',p.old))
  else add(el,'small','If so, change its state below: dormant if you keep it for an emergency, retired if it can go.')
  button(row,'Not this, both are needed',async()=>{try{await api('/inventory/successors',{old:p.old,new:p.new});el.replaceChildren();add(el,'p','Noted. You are not asked again about these two.','good')}catch(e){said.textContent=e.message}})
 }
}
