// How long do devices get updates? An assistant looks it up, a person confirms with one look.
taskKinds.push({id:'lookup',name:'Updates of devices',open:t=>show('Inventory',t.page,t.record)})
async function lookupBox(box,assets,again){
 let d;try{d=await api('/lookups')}catch{return}
 if(!box.isConnected||!d.rows)return
 const day=t=>measure.day(t),says={full:'Gets all updates',security:'Gets security updates only',ended:'Gets no more updates'}
 const said=document.createElement('p');said.setAttribute('role','alert')
 const run=work=>async()=>{const all=[...box.querySelectorAll('button')];for(const b of all)b.disabled=true;said.textContent='';try{await work()}catch(e){said.textContent=e.message;for(const b of all)b.disabled=false}}
 const decide=(rows,outcome,reason='')=>api('/lookups/decide',{chosen:Object.fromEntries(rows.map(r=>[r.id,r.seen])),outcome,reason})
 const things=n=>n+(n===1?' device':' devices')
 const ready=d.rows.filter(r=>r.answered&&(r.level!=='open'||r.site)),open=d.rows.filter(r=>!r.answered),rest=d.rows.filter(r=>r.answered&&!ready.includes(r))
 if(!ready.length&&!open.length&&!rest.length&&!d.missing)return
 const el=add(box,'article');add(el,'h2','How long do they get updates?')
 if(d.missing){
  add(el,'p',d.missing===1?'Nobody knows it for 1 model yet.':'Nobody knows it for '+d.missing+' models yet.')
  button(add(el,'div','','tools'),'Let an assistant look it up',run(async()=>{const r=await api('/lookups',{});await again(r.asked===1?'1 question is ready for an assistant.':r.asked+' questions are ready for an assistant.')}))
  add(el,'small','It gets maker and model only. No name, number, place or price. Every answer needs your yes.')
 }
 if(!d.helpers&&(open.length||d.missing))add(el,'p','This needs an agent that works by itself, and there is none yet. Settings, App Store, Agent access: add a machine agent to a group with the role Propose. Your own assistant is not asked here.','tag')
 if(open.length)add(el,'p',(open.length===1?'1 question waits':open.length+' questions wait')+' for an assistant: '+open.slice(0,6).map(r=>r.maker+' '+r.model).join(', ')+(open.length>6?' and '+(open.length-6)+' more':''))
 el.append(said)
 const certain=ready.filter(r=>r.level==='maker')
 if(certain.length>1)button(add(el,'div','','tools'),'Confirm all '+certain.length+' that the makers say',run(async()=>{const r=await decide(certain,'confirmed');await again('Saved for '+things(r.devices)+'.')}))
 function card(into,r){
  const c=add(into,'section','','lookup'),b=r.found
  add(c,'strong',r.maker+' '+r.model+(r.devices.length>1?' · '+things(r.devices.length):''))
  if(b.status in says)add(c,'p',says[b.status]+(b.until?(b.status==='ended'?' since ':' until ')+day(b.until):'')+(r.same?' · the same as before':''))
  if(r.differs&&!r.same)add(c,'p','Something else is recorded now: '+[...new Set(r.devices.map(x=>assets.find(a=>a.record===x.record)?.updates).filter(x=>x&&x!==b.status))].map(x=>says[x].toLowerCase()).join(', ')+'.','tag')
  if(b.note)add(c,'p',b.note)
  add(c,'small',(r.sure?r.sure+' · ':'')+r.why+' · looked at on '+day(b.looked_on))
  const row=add(c,'div','','tools')
  if(/^https:\/\//.test(b.link)){const l=add(row,'a','Open the page');l.href=b.link;l.target='_blank';l.rel='noopener noreferrer'}
  if(r.site)button(row,'Yes, '+r.site+' belongs to '+r.maker,run(async()=>{await api('/lookups/sites',{maker:r.maker,host:r.site});await again('Noted. Its pages count as the maker from now on.')}))
  if(r.level==='maker'||r.level==='likely')button(row,r.same?'Still true':'Confirm',run(async()=>{const x=await decide([r],'confirmed');await again('Saved for '+things(x.devices)+'.')}))
  if(ready.includes(r))button(row,'That is wrong',()=>{
   if(c.querySelector('input'))return
   const why=add(add(c,'label','What is wrong with it?'),'input');why.maxLength=500
   button(c,'Save',run(async()=>{if(!why.value.trim())throw Error('Say what is wrong with it.');await decide([r],'rejected',why.value);await again('Noted. Nothing was changed.')}));why.focus()
  })
  else button(row,'Done',run(async()=>{await decide([r],'withdrawn');await again('Closed.')}))
 }
 for(const r of ready)card(el,r)
 if(rest.length){const more=add(el,'details','','invbox');add(more,'summary','Not found · '+rest.length);for(const r of rest)card(more,r)}
 if(d.sites.length){const more=add(el,'details','','invbox');add(more,'summary','Pages you know as those of a maker · '+d.sites.length)
  for(const s of d.sites){const row=add(more,'div','','tools');add(row,'span',s.maker+' · '+s.host);button(row,'Remove',run(async()=>{await api('/lookups/sites',{...s,active:false});await again('Removed.')}))}}
}
