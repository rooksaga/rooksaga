// Everything one source reported, in one list. Strong suggestions are ticked, the rest is one click away.
function offersList(output,res,d,{provider,connection,title,done}){
 const rows=res.rows.filter(r=>res.offers?.[r.ref])
 if(!rows.length)return
 const panel=add(output,'section','','invbox'),lines=[]
 const known=r=>!!res.offers[r.ref].known,open=rows.filter(r=>!known(r)),names=rows.filter(known)
 add(panel,'h2',open.length?'Decide together · '+open.length:'Nothing to decide')
 if(open.length)add(panel,'p','Suggested from what '+title+' says. Untick what is wrong. Nothing is saved before you accept.')
 const says=r=>{const o=res.offers[r.ref];return o.action==='link'?'is “'+d.item[o.target].name+'”':o.action==='refresh'?'new details for “'+d.item[o.target].name+'”':'new · '+(d.class[r.category]?.name||r.category)+(o.leads?' · leads to “'+o.leads+'”':'')}
 function part(label,list,open,text){
  if(!list.length)return
  const box=add(panel,'details');box.open=open
  add(box,'summary',label+' · '+list.length)
  if(text)add(box,'p',text)
  if(list.length>5&&!text){const all=button(add(box,'div','','tools'),'',()=>{const on=mine.some(([t])=>!t.checked);for(const [t] of mine)t.checked=on;count()});all.dataset.all='1'}
  const mine=list.map(r=>{
   const line=add(box,'label','','tick'),tick=add(line,'input'),text=add(line,'span')
   tick.type='checkbox';tick.checked=res.offers[r.ref].sure;tick.onchange=()=>count()
   add(text,'strong',r.name);add(text,'span',' '+says(r))
   add(text,'small',[res.offers[r.ref].why,(d.feeds[r.source]||r.source).split(' / ').at(-1),...['address','mac','domains','backend','cdn','type','value','vlan','address_range'].filter(k=>r.raw[k]!==undefined&&r.raw[k]!=='').slice(0,3).map(k=>measure.shown(k,r.raw[k]))].join(' · '))
   lines.push([tick,r]);return [tick,r]
  })
  const all=box.querySelector('[data-all]');if(all)all.refresh=()=>{all.textContent=mine.some(([t])=>!t.checked)?'Tick all':'Untick all'}
 }
 part('Clear',open.filter(r=>res.offers[r.ref].sure),true)
 part('Less certain',open.filter(r=>!res.offers[r.ref].sure),!open.some(r=>res.offers[r.ref].sure))
 part('Known, no decision needed',names,false,'Names that lead to something else, and parts of a tool. Rooksaga uses the names to find connections. Tick one only if you want it as a CI of its own, for example to record who looks after it.')
 const reason=add(add(panel,'label','Reason'),'input'),said=add(panel,'p'),tools=add(panel,'div','','tools')
 reason.value='As reported by '+title;reason.placeholder='How do you know?';reason.maxLength=1000
 said.setAttribute('role','status')
 const send=async chosen=>{
  if(!reason.value.trim()){said.textContent='Enter a reason.';return}
  go.disabled=rest.disabled=true;said.textContent='Saving…'
  try{
   const x=await api('/inventory/apply-chosen',{provider,connection,proof:res.batch,reason:reason.value,chosen})
   await done([x.created&&x.created+' added',x.linked&&x.linked+' recognized',x.refreshed&&x.refreshed+' updated',x.connected&&x.connected+' connected',x.skipped&&x.skipped+' left out'].filter(Boolean).join(', ')+'.')
  }catch(e){said.textContent=e.message;count()}
 }
 const go=button(tools,'',()=>send(lines.filter(([t])=>t.checked).map(([,r])=>({ref:r.ref,action:res.offers[r.ref].action}))),'primary')
 const free=()=>lines.filter(([t,r])=>!t.checked&&!known(r)&&res.offers[r.ref].action!=='refresh')
 const rest=button(tools,'',async()=>{const left=free();if(await askFirst('Leave out '+left.length+' records? They come back only if '+title+' reports something else about them.'))send(left.map(([,r])=>({ref:r.ref,action:'skip'})))})
 function count(){
  const n=lines.filter(([t])=>t.checked).length,left=free().length
  go.textContent='Accept '+n;go.disabled=!n;go.hidden=!n&&!open.length
  rest.textContent='Not needed: the other '+left;rest.hidden=!left;rest.disabled=false
  for(const b of panel.querySelectorAll('[data-all]'))b.refresh()
 }
 count()
}
