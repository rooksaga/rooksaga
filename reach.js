// "Can Rooksaga reach it?" One button for each saved connection of an app, and the three steps under it.
function reachPart(card,a){
 if(!a.reach?.length)return
 const box=add(card,'section','','reach')
 add(box,'h4','Can Rooksaga reach it?')
 add(box,'p','It tries the name, the port and the answer, one after the other, and says which one does not work. Nothing is stored.','hint')
 for(const one of a.reach){
  const line=add(box,'div')
  const go=button(line,a.reach.length>1?'Try '+one.connection:'Try it now',async()=>{
   go.disabled=true;steps.replaceChildren();said.textContent='Trying '+(one.connection||a.name)+'…'
   try{
    const r=await api('/apps/'+a.id+'/reach',{connection:one.connection})
    const wrong=r.steps.find(s=>s.ok===false)
    said.textContent=wrong?wrong.title+' does not work.':'Yes, Rooksaga reaches it.'
    for(const s of r.steps){
     const li=add(steps,'li','',s.ok?'works':s.ok===false?'fails':'')
     add(li,'strong',s.title+(s.ok?' works':s.ok===false?' does not work':''));add(li,'span',s.says)
    }
   }catch(e){said.textContent=e.message}
   finally{go.disabled=false}
  })
  add(line,'small',one.endpoint)
  const said=add(line,'p');said.setAttribute('role','status')
  const steps=add(line,'ol')
 }
}
