// What people said about things. Their words, without names. It proves that somebody said so, not that it is true.
function saidRow(box,s,open){
 const p=add(box,'p','“'+s.words+'” ');add(p,'small',date(s.said_at).split(',')[0]+' · '+s.who+(s.earlier?' · said about an earlier version':''))
 if(open&&s.feedback)button(p,'Open the message',()=>show('Feedback'))
}
async function saidView(root){
 const said=add(root,'p','Loading…');said.setAttribute('role','status')
 let d
 try{d=await api('/evidence/people')}catch(e){said.textContent=e.message;said.className='tag';return}
 if(!root.isConnected)return
 said.textContent='What people said about things, in their own words. It is a reason to look, not a proof, and it changes nothing by itself.'
 if(!d.said.length)add(root,'p','Nothing is marked yet. In Feedback, choose “It says something about…” on a message.')
 const by=new Map();for(const s of d.said)by.set(s.item,[...(by.get(s.item)||[]),s])
 for(const [item,rows] of by){
  const box=add(root,'article');add(box,'strong',rows[0].name);add(box,'small',' · '+(rows[0].people===1?'1 person':rows[0].people+' different people'))
  for(const s of rows)saidRow(box,s,true)
  button(add(box,'div','','tools'),'Open the item',()=>show('Inventory','Items',item))
 }
}
async function saidBox(box,item){
 try{const d=await api('/evidence/people?item='+encodeURIComponent(item));if(!d.said.length||!box.isConnected)return
  add(box,'h3','What people said about it');for(const s of d.said.slice(0,5))saidRow(box,s,false)
  if(d.said.length>5)button(box,'All '+d.said.length,()=>show('From people'))
 }catch{}
}
// On a message: which part says how something is, and what it is about.
function saidMark(row,el,f,run,fail){
 if(f.statement){
  const p=add(el,'p','Says about '+f.statement.name+' · “'+f.statement.words+'”','good')
  return button(p,'Take it back',run(()=>api('/feedback/'+f.id+'/statement',{}),'It is no longer evidence.'))
 }
 if(!f.text||f.kind==='thanks')return
 const b=button(row,'It says something about…',async()=>{
  let inv;b.disabled=true
  try{inv=await api('/inventory')}catch(e){fail.textContent=e.message;return}finally{b.disabled=false}
  if(!el.isConnected)return
  b.hidden=true
  const form=add(el,'div'),words=add(add(form,'label','The part that says how something is. Shorten it, but keep the words'),'textarea'),pick=add(add(form,'label','What is it about?'),'select')
  words.rows=2;words.maxLength=500;words.value=f.text.slice(0,500);add(pick,'option','Choose').value=''
  for(const [ref,x] of Object.entries(inv.item).filter(([,x])=>x.life?.state!=='retired').sort((a,b)=>a[1].name.localeCompare(b[1].name)))add(pick,'option',x.name+' · '+(inv.class[x.category]?.name||x.category)).value=ref
  if(f.target_kind==='item')pick.value=f.target
  const line=add(form,'div','','tools')
  button(line,'Keep as evidence',()=>{
   if(!words.value.trim()||!pick.value){fail.textContent=pick.value?'Leave the words that say it.':'Choose what it is about.';return}
   return run(()=>api('/feedback/'+f.id+'/statement',{words:words.value,item:pick.value}),'It is evidence now. The request stays as it is.')()
  },'primary')
  button(line,'Cancel',()=>{form.remove();b.hidden=false;b.focus()});words.focus()
 })
}
