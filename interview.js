// A question that can be answered in parts, put aside, passed on and taken up again.
// Who can be asked: people who can sign in here, and their groups. Filled in when somebody needs it.
async function askWhom(select){
 for(const [kind,title] of [['user','People'],['group','Groups']]){
  const part=add(select,'optgroup');part.label=title
  for(const p of (await api('/handover/choices')).filter(p=>p.kind===kind))add(part,'option',p.name).value=p.id
 }
}
// One request keeps its number when it is sent again, so that a lost answer from the server never counts twice.
const oneRequest=()=>crypto.randomUUID?.()||([1e7]+-1e3+-4e3+-8e3+-1e11).replace(/[018]/g,c=>(c^crypto.getRandomValues(new Uint8Array(1))[0]&15>>c/4).toString(16))
const partState={open:'Nobody said yet',unknown:'Not known',conflict:'People say different things',answered:'Answered',gone:'Not in use any more'}

function talkCard(box,q,write,after,ai){
 const el=add(box,'article'),several=q.parts.length>1,day=t=>date(t+'T12:00:00').split(',')[0]
 add(el,'small',q.name+(q.offered?' · from your assistant on ':' · asked by '+personName(q.by)+' on ')+date(q.since).split(',')[0])
 add(el,'h3',q.text)
 add(el,'p','Why it matters: '+q.why)
 if(q.connection)add(el,'p','About the connection: '+q.connection)
 if(q.passed?.to)add(el,'p',personName(q.passed.by)+' thinks that '+q.passed.to+' knows this'+(q.passed.note?': “'+q.passed.note+'”':'.'),'tag')
 if(q.paused)add(el,'p','Put aside until '+day(q.paused)+'.','tag')
 const known=q.parts.filter(p=>p.claims.length),keep={}
 for(const p of known){
  const part=add(el,'div','','said');if(several||p.status==='conflict')add(part,'strong',p.name+(p.status==='conflict'?' · People say different things':''))
  for(const c of p.claims){
   const line=add(part,p.status==='conflict'&&q.decides&&write?'label':'p','',p.status==='conflict'&&q.decides&&write?'tick':'')
   if(p.status==='conflict'&&q.decides&&write){const r=add(line,'input');r.type='radio';r.name=q.question+p.ref;r.onchange=()=>{keep[p.ref]=c.id}}
   add(line,'span','“'+c.said+'”');add(line,'small',' '+personName(c.by)+(c.via?', written down by '+c.via:'')+' · '+date(c.at)+(c.changed?' · the record changed since':''));lookedUp(part,c.where)
  }
 }
 const alert=document.createElement('p');alert.setAttribute('role','alert')
 if(!write||!q.you&&!q.decides){add(el,'p',write?'Somebody else answers this.':'Your role can read. Someone else has to save the answer.');return}
 let request=oneRequest()
 async function send(row,body,text){
  for(const b of el.querySelectorAll('button'))b.disabled=true
  try{await api('/interview/'+q.question,{seen:q.seen,request,...body});await after(text)}
  catch(e){alert.textContent=e.message;for(const b of el.querySelectorAll('button'))b.disabled=false}
 }
 const base=refs=>Object.fromEntries(refs.map(ref=>[ref,q.parts.find(p=>p.ref===ref).revision]))
 if(q.parts.some(p=>p.status==='conflict')&&q.decides){
  const row=add(el,'div','','tools')
  button(row,'This one counts',()=>{const refs=Object.keys(keep);if(!refs.length){alert.textContent='Choose one of the statements.';return}send(row,{action:'settle',keep,base:base(refs)},'Noted. The other words stay in the history.')})
 }
 if(q.draft?.via)add(el,'p','Your assistant '+q.draft.via+' wrote this down for you. It counts after you save it.','tag')
 const words=add(add(el,'label','In your own words'),'textarea');words.rows=3;words.className='own';words.maxLength=2000;words.value=q.draft?.said||'';words.setAttribute('aria-label','In your own words')
 const spot=add(el,'details');spot.open=!!q.draft?.where;add(spot,'summary','Say where it can be looked up');const where=add(add(spot,'label','A place or a link'),'input');where.maxLength=300;where.value=q.draft?.where||''
 const helper=add(el,'div')
 const ticks={},use=q.parts.filter(p=>p.status!=='gone')
 if(several){
  const set=add(el,'fieldset');add(set,'legend','For which of these is it true?')
  for(const p of use){
   const line=add(set,'label','','tick'),c=add(line,'input');c.type='checkbox';c.checked=!!q.draft?.covers.includes(p.ref);ticks[p.ref]=c
   add(line,'span',p.name+' · '+partState[p.status])
  }
  add(set,'small','Tick only what you are sure about. The others stay open.')
 }
 if(ai&&q.you)askingBack(helper,q,words,(text,refs)=>{words.value=text.slice(0,2000);if(refs)for(const [ref,c] of Object.entries(ticks))c.checked=refs.includes(ref)})
 const chosen=()=>several?use.filter(p=>ticks[p.ref].checked).map(p=>p.ref):use.map(p=>p.ref)
 add(el,'small','Please no passwords and no private details.')
 el.append(alert)
 const row=add(el,'div','','tools')
 const covered=action=>{
  const refs=chosen();if(!refs.length){alert.textContent='Tick for which ones.';return}
  if(action==='answer'&&!words.value.trim()){alert.textContent='Write an answer, or choose “I don’t know”.';words.focus();return}
  const rest=use.filter(p=>!refs.includes(p.ref)&&['open','conflict'].includes(p.status)).length
  send(row,{action,said:action==='answer'?words.value:'',where:action==='answer'?where.value:'',covers:refs,base:base(refs)},action==='answer'?'Thank you. Saved.'+(rest?' '+rest+(rest===1?' is':' are')+' still open.':''):'Noted as not known.')
 }
 button(row,'Save',()=>covered('answer'),'primary')
 button(row,'I don’t know',()=>covered('unknown'))
 const more=add(el,'details');add(more,'summary','Later, or somebody else')
 const later=add(more,'div','','tools'),until=add(add(later,'label','Ask me again'),'select');until.setAttribute('aria-label','Ask me again')
 for(const [n,t] of [[1,'tomorrow'],[7,'in a week'],[30,'in a month']])add(until,'option',t).value=n
 button(later,'Put aside',()=>{const d=new Date();d.setDate(d.getDate()+ +until.value);const iso=[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');send(row,{action:'later',until:iso,said:words.value,covers:chosen()},'Put aside. What you wrote is kept for you.')})
 const pass=add(more,'div'),who=add(add(pass,'label','Who might know it?'),'select');who.setAttribute('aria-label','Who might know it?');add(who,'option','Choose').value=''
 const note=add(add(pass,'label','A word for them, if you like'),'input');note.maxLength=500
 add(pass,'small','They see the question and what is saved above. They do not see what you wrote and did not save.')
 more.ontoggle=()=>{if(more.open&&who.options.length===1)askWhom(who).catch(e=>{alert.textContent=e.message})}
 const last=add(more,'div','','tools')
 button(last,'Pass it on',()=>{if(!who.value){alert.textContent='Choose who might know it.';return}send(row,{action:'pass',party:who.value,said:note.value},who.selectedOptions[0].textContent+' is asked now.')})
 if(q.passed?.to&&q.you)button(last,'I am the wrong person',()=>send(row,{action:'pass',party:null,said:note.value},'It goes back to whoever looks after it.'))
 button(last,q.offered?'Drop it':'This helps nobody',()=>send(row,{action:'useless'},q.offered?'Dropped.':'Thank you. This is not asked again.'))
 button(last,'Open the CI',()=>show('Inventory','Items',q.item))
}

// The part of My tasks: what waits for this person, what they put aside, and what became of their own questions.
function talks(root,d,after){
 const today=[new Date().getFullYear(),String(new Date().getMonth()+1).padStart(2,'0'),String(new Date().getDate()).padStart(2,'0')].join('-')
 const wait=d.talks||[],aside=wait.filter(q=>q.paused&&q.paused>today),mine=wait.filter(q=>!aside.includes(q)&&q.you),others=wait.filter(q=>!aside.includes(q)&&!q.you)
 for(const q of mine)talkCard(root,q,d.can_write,after,d.ai)
 const fold=(title,list,draw)=>{if(!list.length)return;const box=add(root,'details','','invbox');add(box,'summary',title+' · '+list.length);for(const q of list)draw(box,q)}
 fold('Put aside',aside.filter(q=>q.you),(box,q)=>talkCard(box,q,d.can_write,after,d.ai))
 fold('Questions for others',[...others,...aside.filter(q=>!q.you)],(box,q)=>talkCard(box,q,d.can_write,after,d.ai))
 fold('Questions you asked',d.sent||[],(box,q)=>{
  const row=add(box,'div','','decision'),open=q.parts.filter(p=>['open','conflict'].includes(p.status)),none=q.parts.filter(p=>p.status==='unknown');add(row,'strong',q.text)
  add(row,'p',q.name+' · '+(q.state==='saved'?'Answered':q.state==='useless'?'Closed: it helps nobody':open.length?'Still open'+(q.parts.length>1?': '+open.map(p=>p.name).join(', '):''):'Not known'+(q.parts.length>1?': '+none.map(p=>p.name).join(', '):'')))
  for(const p of q.parts)for(const c of p.claims){add(row,'p',(q.parts.length>1?p.name+': ':'')+'“'+c.said+'”');add(row,'small',personName(c.by)+' · '+date(c.at))}
  const said=add(row,'p');said.setAttribute('role','alert')
  const act=(action,text)=>async()=>{try{await api('/interview/'+q.question,{seen:q.seen,request:oneRequest(),action});await after(text)}catch(e){said.textContent=e.message}}
  if(!d.can_write)return
  if(q.state==='unknown')button(row,'Ask again',act('reopen','Asked again.'))
  if(q.state==='open')button(row,'Take it back',act('withdraw','Taken back.'))
 })
}

// On the page of an item: ask whoever looks after it, or somebody by name.
function askAbout(root,id,d){
 const box=add(root,'details','','invbox');add(box,'summary','Ask somebody about this')
 const form=add(box,'div'),o=d.item[id],text=add(add(form,'label','Your question'),'input');text.maxLength=300;text.placeholder='For example: What happens to pictures taken during a restart?'
 const why=add(add(form,'label','Why does the answer matter?'),'input');why.maxLength=300
 const name=k=>d.item[k]?.name||k,near=Object.entries(d.relation||{}).filter(([,r])=>r.active&&[r.subject,r.target].includes(id))
 const link=add(add(form,'label','About'),'select');link.setAttribute('aria-label','About');add(link,'option',o.name).value=''
 for(const [k,r] of near)add(link,'option',name(r.subject)+' '+(r.label||r.name)+' '+name(r.target)).value=k
 const refs=[...new Set(near.map(([,r])=>r.subject===id?r.target:r.subject))].filter(k=>d.item[k]),ticks={}
 if(refs.length){
  const set=add(form,'details');add(set,'summary','The answer can differ. Ask for each of these')
  for(const k of refs.slice(0,30)){const line=add(set,'label','','tick'),c=add(line,'input');c.type='checkbox';ticks[k]=c;add(line,'span',name(k))}
  add(set,'small','The question stays open until each one has an answer.')
 }
 const who=add(add(form,'label','Ask'),'select');who.setAttribute('aria-label','Ask');add(who,'option','Whoever looks after it').value=''
 let request=oneRequest(),filled
 box.ontoggle=()=>{if(box.open&&!filled){filled=true;askWhom(who).catch(e=>{said.textContent=e.message})}}
 const said=add(form,'p');said.setAttribute('role','alert')
 const go=button(form,'Ask',async()=>{
  if(!text.value.trim()||!why.value.trim()){said.textContent='Write the question, and why the answer matters.';(text.value.trim()?why:text).focus();return}
  go.disabled=true
  try{await api('/interview',{item:id,text:text.value.trim(),why:why.value.trim(),relation:link.value,parts:Object.keys(ticks).filter(k=>ticks[k].checked),party:who.value||null,request})
   form.replaceChildren();const done=add(form,'p','Asked. You see the answer here and in My tasks, under “Questions you asked”.','good');done.setAttribute('role','status')
  }catch(e){said.textContent=e.message;go.disabled=false}
 },'primary')
}
