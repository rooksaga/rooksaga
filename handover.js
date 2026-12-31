// "Not me": pass a task on, or ask somebody to look after something. It is theirs only after a yes.
async function handoverForm(box,{task,item,duty='owner',done}){
 const old=box.querySelector(':scope > .handover');if(old)return old.remove()
 const form=add(box,'form','','handover');form.onsubmit=e=>e.preventDefault()
 let list;try{list=await api('/handover/choices?duty='+duty)}catch(e){return add(form,'p',e.message)}
 if(!form.isConnected)return
 const pick=add(add(form,'label',task?'Whose is it?':duty==='support'?'Who helps when it fails?':'Who should look after it?'),'select')
 add(pick,'option',task?'I do not know':'Choose …').value=''
 for(const p of list){if(task&&p.me)continue;add(pick,'option',p.name+(p.me?' · that is you':p.kind==='group'?' · group':'')).value=p.id}
 const self=()=>!task&&!!list.find(p=>p.id===pick.value)?.me
 let always
 if(task?.item){const line=add(form,'label','','tick');always=add(line,'input');always.type='checkbox';add(line,'span','From now on, not only this once')
  pick.onchange=()=>{line.hidden=!pick.value;if(!pick.value)always.checked=false};pick.onchange()}
 const word=add(form,'label','A word to them, if you like'),note=add(word,'input');note.maxLength=300
 const said=add(form,'p');said.setAttribute('role','alert')
 const send=button(add(form,'div','','tools'),task?'Pass it on':'Ask',async()=>{
  if(!task&&!pick.value){said.textContent='Choose who should look after it.';return}
  send.disabled=true
  try{await api('/handover',{...(task?{task:task.key,version:task.version}:{items:[item],duty}),party:pick.value||null,lasting:!!always?.checked,note:self()?'':note.value})
   await done(self()?duty==='owner'?'Saved. You look after it.':'Saved.':pick.value?pick.selectedOptions[0].textContent.replace(/ · group$/,'')+' is asked. Until then it stays with '+(task?'you.':'whoever has it now.'):'Passed on. Somebody else decides whose it is.')}
  catch(e){said.textContent=e.message;send.disabled=false}
 },'primary')
 // Nobody asks themselves. Who chooses their own name says yes with it.
 if(!task)pick.onchange=()=>{word.hidden=self();send.textContent=self()?'Save':'Ask'}
 pick.focus()
}
// Somebody was asked to look after something: the CIs in question, and the two answers. Nothing else is done with such a task.
taskKinds.push({id:'care',name:'Will you look after it',first(row,t,{said,again,person}){
 const all=t.items.length>3?add(row,'details'):row;if(all!==row)add(all,'summary','All '+t.items.length+' of them')
 for(const i of t.items)button(all,'Look at '+i.name,()=>show('Inventory','Items',i.id))
 if(t.mine&&person)handoverAnswer(add(row.parentElement,'div','','tools'),t.care,t.yes,again,said)
 return 'all'
}})
// The answer of the one who was asked.
function handoverAnswer(row,id,yes,done,said){
 const act=(answer,text,note='')=>async()=>{for(const b of row.querySelectorAll('button'))b.disabled=true;try{await api('/handover/'+id,{answer,note});await done(text)}catch(e){said.textContent=e.message;for(const b of row.querySelectorAll('button'))b.disabled=false}}
 button(row,yes,act('yes','Thank you. It is yours now.'),'primary')
 button(row,'I cannot',()=>{if(row.querySelector('input'))return;const why=add(add(row,'label','Why, if you like'),'input');why.maxLength=300;button(row,'Send',()=>act('no','Noted. The others see it.',why.value)());why.focus()})
}
// On the page of an item: who looks after it, and why.
async function looksAfterBox(box,id){
 let d;try{d=await api('/handover/item/'+encodeURIComponent(id))}catch(e){return add(box,'p',e.message)}
 if(!box.isConnected||!d.fallback)return d
 add(box,'p',d.name?(d.here?d.name:d.why):'Nobody in particular. Questions go to '+d.fallback+'.')
 if(!d.name&&d.why&&!/^Nobody/.test(d.why))add(add(box,'p'),'small',d.why)
 const again=async text=>{box.replaceChildren();await looksAfterBox(box,id);add(box,'p',text,'good')},said=document.createElement('p');said.setAttribute('role','alert')
 for(const w of d.waiting){const row=add(box,'div','','tools');add(row,'span',w.to+' was asked '+date(w.since).split(',')[0]+', no answer yet');if(w.mine)button(row,'Yes, I look after it',async()=>{try{await api('/handover/'+w.id,{answer:'yes',note:''});await again('Saved. You look after it.')}catch(e){said.textContent=e.message}});if(d.may_ask)button(row,'Take it back',async()=>{try{await api('/handover/'+w.id,{answer:'withdrawn'});await again('Taken back.')}catch(e){said.textContent=e.message}})}
 box.append(said)
 if(d.may_ask&&!d.waiting.length)button(add(box,'div','','tools'),d.here?'Hand it over':'Ask somebody',()=>handoverForm(box,{item:id,done:again}))
 return d
}
