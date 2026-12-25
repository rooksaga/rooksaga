// Who looks after what: one duty at a time, all services in one list, and one answer for as many as are ticked.
const DUTY={
 owner:['Service owner','Answers for the service as a whole: what it depends on, planned changes, and its end.'],
 support:['Support team','Helps when it fails, and knows whether the facts are right. Without one, the owner does it.'],
 steward:['Knowledge steward','Keeps the articles correct. Without one, the support team does it, and without that the owner.'],
 library:['Library steward','Gets the articles of a library that nobody else looks after, such as a guide that belongs to no service.']}
async function dutiesView(root,now='owner',note=''){
 let d;try{d=await api('/duties')}catch(e){return add(root,'p',e.message)}
 if(!root.isConnected)return
 root.replaceChildren()
 const go=(duty,note='')=>dutiesView(root,duty,note)
 const rows=now==='library'?d.libraries.map(l=>({id:l.id,name:l.name,who:l.steward,here:!!l.steward,why:'',waiting:l.waiting})):d.services.map(s=>{const a=s.answers[now];return {id:s.id,name:s.name,who:a.name,here:a.here,why:a.why,waiting:a.waiting}})
 add(root,'p','One name per service is enough to start. A CI takes the answer from its service.')
 const bar=add(root,'div','','views');bar.setAttribute('role','group');bar.setAttribute('aria-label','Responsibilities')
 const done=k=>k==='library'?d.libraries.filter(l=>l.steward).length:d.services.filter(s=>s.answers[k].here).length
 for(const k in DUTY){const b=button(bar,DUTY[k][0]+' · '+done(k)+' of '+(k==='library'?d.libraries:d.services).length,()=>go(k));if(k===now)b.setAttribute('aria-current','page')}
 add(root,'p',DUTY[now][1])
 if(now==='support')add(add(root,'p'),'small',(d.first.length?d.first.join(' and ')+' takes every report first. ':'No group takes every report first. That is a group for support with level 1, under Users and groups. ')+(d.fallback?d.fallback+' gets':'The administrators get')+' what nobody looks after.')
 const said=add(root,'p',note,'good');said.setAttribute('role','status')
 if(!rows.length)return nothing(root,'No service yet. A responsibility starts with a service.','Open the services',()=>show('Inventory','Services'))
 const ticks=[]
 if(d.may){
  const form=add(root,'form','','handover');form.onsubmit=e=>e.preventDefault()
  const list=d.choices[now],pick=add(add(form,'label',DUTY[now][0]+' for everything you tick below'),'select')
  add(pick,'option',list.length?'Choose …':'Nobody can be asked yet').value=''
  for(const p of list)add(pick,'option',p.name+(p.me?' · that is you':p.kind==='group'?' · group':'')).value=p.id
  const word=add(form,'label','A word to them, if you like'),text=add(word,'input');text.maxLength=300
  const wrong=add(form,'p');wrong.setAttribute('role','alert')
  const tools=add(form,'div','','tools'),open=rows.filter(r=>!r.here&&!r.waiting)
  const send=button(tools,'Ask',async()=>{
   const items=ticks.filter(t=>t.checked).map(t=>t.value)
   if(!pick.value||!items.length){wrong.textContent=pick.value?'Tick what it is about.':'Choose who it is.';return}
   send.disabled=true
   // One question holds 50 of them.
   try{let mine;for(let n=0;n<items.length;n+=50)mine=(await api('/handover',{items:items.slice(n,n+50),party:pick.value,duty:now,note:word.hidden?'':text.value})).yours
    await go(now,mine?'Saved.':pick.selectedOptions[0].textContent.replace(/ · group$/,'')+' is asked. It counts after a yes.')}
   catch(e){wrong.textContent=e.message;send.disabled=false}
  },'primary')
  if(open.length)button(tools,'Tick the '+open.length+' without one',()=>{for(const t of ticks)t.checked=open.some(r=>r.id===t.value);count()})
  const count=()=>{const n=ticks.filter(t=>t.checked).length,me=list.find(p=>p.id===pick.value)?.me;word.hidden=!!me;send.textContent=(me?'Save':'Ask')+(n?' for '+n:'')}
  pick.onchange=count;root.addEventListener('change',e=>{if(ticks.includes(e.target))count()})
 }
 const list=add(root,'div','','duties')
 for(const r of rows){
  const row=add(list,'article')
  if(d.may&&!r.waiting){const line=add(row,'label','','tick'),t=add(line,'input');t.type='checkbox';t.value=r.id;ticks.push(t);add(line,'strong',r.name)}
  else add(row,'strong',r.name)
  add(row,'p',r.here?r.who:r.waiting?r.waiting.to+' was asked, no answer yet':'Nobody yet',r.here?'':'missing')
  if(!r.here&&r.who)add(add(row,'p'),'small','Until then: '+r.why)
 }
}
// On the page of a CI: who gets it when it fails, step by step, and whom to tell.
async function failsBox(box,id,done){
 let d;try{d=await api('/duties/item/'+encodeURIComponent(id))}catch(e){add(box,'p',e.message);return []}
 if(!box.isConnected||!d.fallback)return []
 if(!d.steps.length&&!d.unclear&&!isAdmin())return []
 add(box,'h3','If it fails')
 for(const s of d.steps){const line=add(box,'p');add(line,'strong',s.name);add(line,'small',' '+s.why)}
 if(!d.steps.length)add(box,'p',d.fallback.replace(/^the/,'The')+(d.fallback==='the administrators'?' get it.':' gets it.'))
 if(d.unclear&&!/^Nobody/.test(d.unclear))add(add(box,'p'),'small',d.unclear+'. It needs a support team of its own.')
 if(d.inform.length)add(add(box,'p'),'small','To be told: '+d.inform.map(p=>p.name+' for '+p.services.join(', ')).join(' · '))
 if(isAdmin()){const row=add(box,'div','','tools');button(row,'Choose a support team',()=>handoverForm(box,{item:id,duty:'support',done}))}
 return d.steps
}
// The setting: does a responsibility also give the right to decide?
async function decidesBox(box){
 let d;try{d=await api('/duties')}catch(e){return add(box,'p',e.message)}
 if(!box.isConnected)return
 add(box,'h2','What a responsibility allows')
 const line=add(box,'label','','tick'),t=add(line,'input'),text=add(line,'span'),said=add(box,'p');t.type='checkbox';t.checked=d.decides
 add(text,'strong','Who looks after something may also decide about it')
 add(text,'small','A person with the reviewer role accepts suggestions about what they look after, and publishes its articles. Nothing else changes for them. Without the tick, a responsibility only says who gets a task, and editors and administrators decide.')
 add(box,'p','Assets, contracts, settings and people stay with administrators in both cases. A machine that also carries a service of somebody else gives no right through the service, and a connection needs the owner of both ends.')
 said.setAttribute('role','status')
 t.onchange=async()=>{t.disabled=true;try{t.checked=(await api('/duties/decides',{decides:t.checked})).decides;said.textContent=t.checked?'Saved. Who looks after something may decide about it.':'Saved. Only editors and administrators decide.'}catch(e){t.checked=!t.checked;said.textContent=e.message}t.disabled=false}
}
