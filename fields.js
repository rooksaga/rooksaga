// A part of a form, made from the description that the server gives. Its fields are written once, in contracts.py.
// Gives a function that reads what was filled in. parties: [ID, name] of people and groups.
function partForm(box,fields,value,parties){
 const read={},shown=[]
 for(const f of fields){
  const area=add(box,'div'),was=value?.[f.key]??f.value,hint=to=>{if(f.hint)add(to,'small',f.hint,'hint')}
  if(f.fields||f.parties){area.className='part';add(area,'h3',f.label);hint(area)}
  if(f.fields)read[f.key]=rowsForm(area,f,was||[],parties)
  else if(f.parties)read[f.key]=partyForm(area,f,was||[],parties)
  else{
   const label=add(area,'label',f.label);hint(label)
   const el=add(label,f.choices?'select':'input')
   if(f.choices)for(const [v,t] of Object.entries(f.choices))add(el,'option',t).value=v
   else if(f.number){el.type='number';el.min=1}
   if(f.most)el.maxLength=f.most
   if(was!=null)el.value=was
   if(f.needed&&!f.choices)el.required=true
   read[f.key]=()=>f.number?+el.value||1:el.value.trim()
  }
  if(f.only)shown.push(()=>{const on=read[f.only[0]]()===f.only[1];area.hidden=!on;return on})
 }
 // A field that needs a certain choice is hidden without it, and then counts as empty.
 const settle=()=>shown.forEach(s=>s());box.addEventListener('change',settle);settle()
 return()=>Object.fromEntries(fields.map(f=>[f.key,f.only&&read[f.only[0]]()!==f.only[1]?f.value:read[f.key]()]))
}
function rowsForm(box,f,rows,parties){
 const list=add(box,'div'),all=new Set()
 const row=value=>{
  const el=add(list,'fieldset');add(el,'legend',f.label+' · '+(all.size+1),'hush')
  const read=partForm(el,f.fields,value,parties);all.add(read)
  button(el,'Remove',()=>{all.delete(read);el.remove();more.focus()}).setAttribute('aria-label','Remove from '+f.label)
  return el
 }
 for(const v of rows)row(v)
 const more=button(box,'Add one',()=>row().querySelector('input,select').focus());more.setAttribute('aria-label','Add one: '+f.label)
 return()=>[...all].map(read=>read())
}
function partyForm(box,f,ids,parties){
 const name=new Map(parties),chosen=new Set(ids),list=add(box,'div'),pick=add(box,'select');pick.setAttribute('aria-label',f.label)
 add(pick,'option',f.ask||'Add a person or group …').value='';for(const [v,t] of parties)add(pick,'option',t).value=v
 const draw=()=>{list.replaceChildren();for(const id of chosen){const n=name.get(id)||'Not active any more';button(list,n+' ×',()=>{chosen.delete(id);draw();pick.focus()}).setAttribute('aria-label','Remove '+n)}}
 pick.onchange=()=>{if(pick.value){chosen.add(pick.value);pick.value='';draw()}};draw()
 return()=>[...chosen]
}
// How help is reached and what is promised, on the page of a contract and of a CI.
function helpBox(box,h){
 if(!h)return
 add(box,'h3','Support')
 for(const c of h.channels||[]){
  const p=add(box,'p'),to={phone:'tel:'+c.address.replace(/[^+\d]/g,''),email:'mailto:'+c.address}[c.how]||(c.address.startsWith('https://')?c.address:'')
  p.append(c.how[0].toUpperCase()+c.how.slice(1)+' · ')
  if(to){const a=add(p,'a',c.address);a.href=to;if(to.startsWith('https')){a.target='_blank';a.rel='noopener noreferrer'}}else p.append(c.address)
  if(c.when)p.append(' · '+c.when)
 }
 for(const [label,text] of h.rows)add(box,'p',label+' · '+text)
 const numbers=[h.number&&'Contract number '+h.number,h.customer&&'Customer number '+h.customer].filter(Boolean)
 if(numbers.length)add(box,'p',numbers.join(' · '))
 if(!h.may)add(box,'p',h.rows.some(([l])=>l==='Who may contact')?'Ask one of them. They see how to reach the provider.':'Ask an administrator how to reach them.')
}
