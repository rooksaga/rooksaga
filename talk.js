// Asking back while somebody answers. The model helps to say for what an answer is true. Only the person saves, and only their own words.
// put(words, refs): fills in the form below.
function askingBack(box,q,words,put){
 const start=button(add(box,'div','','tools'),'Help me say it exactly',()=>begin()),talk=add(box,'div','','talk');talk.hidden=true
 let turns=[]
 const name=ref=>q.parts.find(p=>p.ref===ref)?.name||''
 const all=()=>turns.map(t=>t.asked?'“'+t.asked+'” '+t.said:t.said).join('\n')
 const call=body=>api('/interview/'+q.question+'/think',{turns,...body})
 function stop(text=''){talk.replaceChildren();talk.hidden=!text;if(text){const p=add(talk,'p',text);p.setAttribute('role','status')}start.disabled=false}
 async function begin(){
  if(missing([words]))return
  start.disabled=true;turns=[{asked:'',said:words.value.trim()}];talk.hidden=false;talk.replaceChildren()
  const told=add(talk,'p','Preparing…');told.setAttribute('role','status')
  try{
   const d=await call({});if(!talk.isConnected)return
   talk.replaceChildren();add(talk,'p','This goes to '+d.model+'. Names of CIs became letters, names of people and machines are hidden. Your next answers go the same way, until you stop.')
   const see=add(talk,'pre',d.prompt,'way');see.tabIndex=0
   const row=add(talk,'div','','tools');button(row,'Send',()=>go(d)).focus();button(row,'Cancel',()=>stop())
  }catch(e){stop(e.message)}
 }
 async function go(shown){
  talk.replaceChildren();const told=add(talk,'p','Thinking about your answer…');told.setAttribute('role','status')
  try{
   const d=shown||await call({}),r=await call({prompt:d.prompt,seal:d.seal,revision:d.revision});if(!talk.isConnected)return
   draw(r,d.prompt)
  }catch(e){put(all(),null);stop(e.message)}
 }
 function draw(r,sent){
  talk.replaceChildren();put(all(),r.true_for)
  if(r.understood){add(talk,'strong','What the AI understood');add(talk,'p',r.understood)}
  if(q.parts.length>1){add(talk,'p','True for: '+(r.true_for.map(name).join(', ')||'none yet'));if(r.open.length)add(talk,'p','Still open: '+r.open.map(name).join(', '))}
  if(r.ask){
   const field=add(add(talk,'label',r.ask),'input');field.maxLength=1000
   const row=add(talk,'div','','tools'),next=button(row,'Answer',()=>{if(missing([field]))return;turns.push({asked:r.ask,said:field.value.trim()});return go()})
   field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();next.click()}}
   button(row,'That is enough',()=>stop('Check the words and the ticks below, then save.'));field.focus()
  }else add(talk,'p','Nothing more to ask. Check the words and the ticks below, then save.').setAttribute('role','status')
  const more=add(talk,'details');add(more,'summary','What was sent');add(more,'pre',sent,'way')
  add(talk,'small','This is a help and is not saved. Only your own words are, when you save them. '+(r.cost||''))
  if(!r.ask)start.disabled=false
 }
}
