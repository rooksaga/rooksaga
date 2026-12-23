// "What is this for?" One chain from what people can do down to the machine. Missing parts are ticked, a person unticks what is wrong.
function whatFor(root,ref,name,done){
 const LEVEL=['What people can do','What people use','The software','This machine','Where it runs']
 let products=[],typed=[]
 const panel=sidePanel(root,'What is '+name+' for?',null),body=panel.body
 async function draw(note=''){
  body.replaceChildren();const told=add(body,'p',note||'Looking what your tools report…',note?'good':'wait');told.setAttribute('role','status')
  let d;try{d=await api('/purpose/'+encodeURIComponent(ref),{products,typed})}catch(e){failed(told,e,()=>draw());return}
  if(!body.isConnected)return;if(!note)told.remove()
  const open=d.lines.filter(l=>!l.done),ticks={},names={}
  if(d.lines.length<2)add(body,'p','No tool reports what is set up on this machine, so nothing is proposed yet. You can say it below.')
  let level=-1
  for(const l of d.lines){
   if(l.level!==level){level=l.level;add(body,'h3',LEVEL[level])}
   const row=add(body,'div','','step'+(l.done?' done':''))
   if(l.done){add(row,'strong',l.name);add(row,'small',l.kind+(l.id==='machine'?'':' · recorded'));continue}
   const line=add(row,'label','','tick'),c=add(line,'input');c.type='checkbox';c.checked=true;ticks[l.id]=c;c.onchange=count
   const text=add(line,'span'),title=add(text,'strong',l.name);add(text,'span',l.item?'exists':'missing','chip small')
   add(row,'small',l.kind+' · '+l.why+(l.needs?' · needs '+d.lines.find(x=>x.id===l.needs).name.split(' on ')[0]:''))
   // The proposed name is usually right, so the field appears only when somebody wants another one.
   if(!l.item)button(row,'Other name',function(){const f=add(add(row,'label','Name'),'input');f.value=l.name;f.maxLength=120;f.oninput=()=>{title.textContent=f.value.trim()||l.name};names[l.id]=f;row.querySelector('.quiet').remove();f.focus()},'quiet')
  }
  const said=add(body,'p');said.setAttribute('role','alert')
  const go=open.length?button(add(body,'div','','tools'),'',async()=>{
   const lines=open.filter(l=>ticks[l.id].checked).map(l=>({id:l.id,name:names[l.id]?.value.trim()||''}))
   try{const r=await api('/purpose/'+encodeURIComponent(ref)+'/accept',{revision:d.revision,products,typed,lines});done((r.new?r.new+(r.new===1?' CI and ':' CIs and '):'')+r.links+(r.links===1?' relationship was':' relationships were')+' added.')}catch(e){said.textContent=e.message}
  },d.unknown.some(u=>u.typed)?undefined:'primary'):null
  function count(){if(!go)return;const n=Object.values(ticks).filter(c=>c.checked).length;go.textContent=n===open.length?'Accept all '+n:'Accept '+n;go.disabled=!n}
  count();if(!open.length&&d.lines.length>1)add(body,'p','Everything is recorded already.','good')
  const mine=d.unknown.filter(u=>u.typed),rest=d.unknown.filter(u=>!u.typed)
  if(mine.length)askAbout(d,mine.map(u=>({word:u.word,service:only(d)})),add(body,'div','','talk'))
  else sayMore()
  if(rest.length)others({...d,unknown:rest})
 }
 // The service that the chain has already, if it is the only one.
 const only=d=>{const s=d.lines.filter(l=>l.id.startsWith('service:'));return s.length===1?s[0].id.slice(8):''}
 // A person knows what no tool reports. Known programs join the chain at once, for the others two questions follow.
 function sayMore(){
  const box=add(body,'section'),field=add(add(box,'label','What else runs here?'),'input');field.placeholder='Program, another program'
  add(box,'p','Only programs that somebody would miss. No tool notices when they are removed again.','hint')
  const go=()=>{const more=field.value.split(',').map(x=>x.trim()).filter(Boolean);if(!more.length){field.focus();return}typed=[...new Set([...typed,...more])];return draw()}
  field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();go()}}
  button(add(box,'div','','tools'),'Add to the chain',go)
 }
 // What the list does not know: what is it called, what is it for, and does it need another program here?
 function askAbout(d,list,talk){
  talk.hidden=false;talk.replaceChildren()
  const programs=[...d.lines.filter(l=>l.word).map(l=>[l.word,l.name]),...list.map(p=>[p.word,p.name||p.word])]
  const get=list.map(p=>{
   const el=add(talk,'article');add(el,'strong',p.word)
   const name=add(add(el,'label','What is it called?'),'input');name.value=p.name||p.word;name.maxLength=60
   const what=add(add(el,'label','What do people use it for?'),'select');add(what,'option','Nothing by itself').value='';for(const [k,n] of Object.entries(d.services))add(what,'option',n).value=k;add(what,'option','Something else …').value='+'
   const own=add(el,'label','Name of that service'),input=add(own,'input');input.maxLength=80;input.value=p.new||'';what.value=p.service||(p.new?'+':'');own.hidden=what.value!=='+';what.onchange=()=>{own.hidden=what.value!=='+'}
   const other=programs.filter(([w])=>w!==p.word);let needs=null
   if(other.length){needs=add(add(el,'label','Which program here does it need?'),'select');add(needs,'option','None').value='';for(const [w,n] of other)add(needs,'option',n).value=w}
   return ()=>({word:p.word,name:name.value.trim()||p.word,service:what.value==='+'?'':what.value,new:what.value==='+'?input.value.trim():'',purpose:what.value==='+'?p.purpose||'':'',needs:needs?.value||''})
  })
  button(add(talk,'div','','tools'),'Add to the chain',()=>{products=[...products,...get.map(g=>g())];return draw()},'primary')
 }
 // Words that the list does not know. A person says what they are, or asks the model about the ones that are ticked.
 function others(d){
  const box=add(body,'details'),ticks={};box.open=d.lines.length<3;add(box,'summary','Also reported, not known here · '+d.unknown.length)
  add(box,'p','Rooksaga does not know what these are. Many are only settings. Tick those that are software of its own.')
  for(const u of d.unknown){const line=add(box,'label','','tick'),c=add(line,'input');c.type='checkbox';ticks[u.word]=c;const t=add(line,'span',u.word);add(t,'small',' '+u.source+(u.private?' · part of a name here, never sent':''))}
  const said=add(box,'p');said.setAttribute('role','alert')
  const row=add(box,'div','','tools'),chosen=()=>d.unknown.filter(u=>ticks[u.word].checked)
  const talk=add(box,'div','','talk');talk.hidden=true
  const forms=list=>askAbout(d,list,talk)
  button(row,'I know what they are',()=>{const l=chosen();if(!l.length){said.textContent='Tick at least one.';return}forms(l.map(u=>({word:u.word})))})
  if(d.ai)button(row,'Ask AI about them',async()=>{
   const l=chosen().filter(u=>!u.private);if(!l.length){said.textContent='Tick at least one that may be sent.';return}
   try{
    const words=l.map(u=>u.word),at='/purpose/'+encodeURIComponent(ref)+'/unknown',q=await api(at,{words})
    talk.hidden=false;talk.replaceChildren();add(talk,'p','This goes to '+q.model+'. Only these words, and nothing about this place.');add(talk,'pre',q.prompt,'way').tabIndex=0
    const r=add(talk,'div','','tools');button(r,'Send',async()=>{
     try{const a=await api(at,{words,prompt:q.prompt,seal:q.seal,revision:q.revision});if(a.products.length)forms(a.products);else talk.replaceChildren();if(a.left.length)add(talk,'p','Not known as software: '+a.left.join(', '));add(talk,'small','Proposed by AI, check it. '+(a.cost||''))}catch(e){said.textContent=e.message}
    }).focus();button(r,'Cancel',()=>{talk.hidden=true})
   }catch(e){said.textContent=e.message}
  })
 }
 panel.open();draw()
}
