// Suggests maker and model while somebody types. Nothing is filled in until one of them is chosen.
function modelHelp(box,maker,model){
 const list=add(box,'div','','tools'),said=add(box,'small');list.setAttribute('role','group');list.setAttribute('aria-label','Suggested devices');said.setAttribute('role','status')
 let asked=0,wait=0
 const clear=text=>{list.replaceChildren();said.textContent=text||''}
 const look=()=>{clearTimeout(wait);const now=++asked;if(model.value.trim().length<2)return clear()
  wait=setTimeout(async()=>{
   let r;try{r=await api('/owned/models?'+new URLSearchParams({maker:maker.value.trim(),model:model.value.trim()}))}catch{return}
   // An answer to earlier letters is of no use.
   if(now!==asked||!list.isConnected)return
   const same=x=>x.maker===maker.value.trim()&&x.model===model.value.trim(),rows=r.rows.filter(x=>!same(x));clear(rows.length?'Tap one to fill in maker and model, or keep what you typed.':'')
   for(const x of rows)button(list,x.maker+' '+x.model,()=>{asked++;maker.value=x.maker;model.value=x.model;clear('Filled in: '+x.maker+' '+x.model+'.');model.focus()})
  },180)}
 maker.addEventListener('input',look);model.addEventListener('input',look)
}
// A model that looks like one of the list is asked about once, for all devices with this name.
function modelQuestions(box,rows,again){
 if(!rows?.length)return
 const part=add(box,'details','','invbox');add(part,'summary',rows.length===1?'1 model could have another name':rows.length+' models could have another name')
 add(part,'p','Your answer counts for every device with this model, also later. What you entered stays.')
 for(const r of rows){
  const el=add(part,'article');add(el,'strong',r.maker+' '+r.model);add(el,'small',' · '+r.devices.slice(0,3).join(', ')+(r.devices.length>3?' and '+(r.devices.length-3)+' more':''));add(el,'p','Is it one of these?')
  const row=add(el,'div','','tools'),said=add(el,'p');said.setAttribute('role','alert')
  const answer=(label,name,text)=>button(row,label,async()=>{const all=[...row.querySelectorAll('button')];for(const b of all)b.disabled=true;try{await api('/owned/models',{maker:r.maker,model:r.model,name});await again(text)}catch(e){said.textContent=e.message;for(const b of all)b.disabled=false}})
  for(const name of r.options)answer(name,name,r.model+' is called '+name+' from now on.')
  answer('None of them','',r.model+' keeps its name.')
 }
}
