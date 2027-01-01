// A decision on one card: what is recorded now, what would be saved, and the same three answers everywhere.
// What a source said and what would be in the inventory afterwards. In the change form the last column can be written in.
function valuesTable(el,card,edit){
 const lines=card.lines||[],now=card.values.some(v=>v.before!=null)||lines.some(([,a])=>a!=null),read=[]
 if(!card.values.length&&!edit&&!lines.length)return ()=>({})
 const t=add(el,'table','','vals'),head=add(add(t,'thead'),'tr');add(head,'th','Detail');if(now)add(head,'th','Now');add(head,'th',now?'After you accept':'What is saved','to')
 const body=add(t,'tbody')
 const line=(title,before,after,field)=>{
  const r=add(body,'tr');add(r,'th',title).scope='row';if(now)add(r,'td',before)
  const c=add(r,'td','','to');if(!field){c.textContent=after;return c}
  field.setAttribute('aria-label',title);c.append(field);return c
 }
 if(edit)for(const [title,field] of edit)line(title,'—','',field)
 if(!edit?.length)for(const [title,a,b] of lines)line(title,a??'empty',b??'empty')
 for(const v of card.values){
  // Two sizes that differ never look the same here.
  const k=v.attribute,gone=v.after==null&&v.reported==null,told=v.after??v.reported,say=measure.apart(k,[v.before,v.after,v.reported].filter(x=>x!=null))
  if(!edit||gone){
   const c=line(measure.label(k),v.before==null?'empty':say(v.before),gone?'no longer reported':v.after==null?'not clear':say(v.after))
   if(v.reported!==undefined)add(c,'small',card.by+' says '+say(v.reported))
   continue
  }
  const i=document.createElement('input'),was=say(told);i.value=was
  add(line(measure.label(k),v.before==null?'empty':say(v.before),'',i),'small',card.by+' says '+say(v.reported??v.after))
  read.push(()=>{if(i.value.trim()===was)return null;if(!i.value.trim()){i.focus();throw Error('Write a value for “'+measure.label(k)+'”, or go back.')}return [k,measure.read(k,i.value)]})
 }
 return ()=>Object.fromEntries(read.map(f=>f()).filter(Boolean))
}
// Both ends of a connection, and what is recorded there today.
function endsOf(el,card){
 const e=card.ends,box=add(el,'div','','join')
 add(box,'b',e.subject_name);add(box,'span',e.label+' →');add(box,'b',e.target_name)
 if(card.instead_of.length)add(el,'p','Recorded now: '+card.instead_of.join(', ')+(card.replaces?'. Accepting ends that one, its history stays.':'. That one stays.'),'tag')
}
function whoSays(el,card){
 add(el,'p',[(card.what==='gone'?'Last seen by ':'Says ')+card.by+(card.on?', '+measure.date(card.on):''),card.how].filter(Boolean).join(' · ')+(/[.?]$/.test(card.how||'')?'':'.'),'who')
}
// One card. done(text, answers) is called when it is saved. first: its main button stands out.
function decisionCard(el,card,{task,boss,first=true,done,more}){
 const inner=add(el,'div'),leave=new Set();let note
 async function draw(change=false){
  inner.replaceChildren()
  if(card.says)add(inner,'p',card.says)
  if(card.doubt)add(inner,'p',card.doubt,'tag')
  let read=()=>({}),said
  if(change){
   let d;try{d=await api('/inventory')}catch(e){add(inner,'p',e.message,'tag');return}
   read=changeForm(inner,card,d)
  }else{
   if(card.ends)endsOf(inner,card)
   valuesTable(inner,card)
  }
  if(card.what==='gone'){
   if(card.points.length){const open=add(inner,'div','','open');add(open,'p','Still open. It is retired anyway:','tag');for(const t of card.points)add(open,'p',t)}
   const later=add(inner,'details');add(later,'summary','What to do afterwards')
   later.ontoggle=async()=>{if(!later.open||later.dataset.read)return;later.dataset.read='1';try{for(const t of (await api('/inventory/leaving/'+encodeURIComponent(card.item))).after)add(later,'p',t)}catch(e){add(later,'p',e.message)}}
  }
  // The articles that name it. They are linked with the same yes, unless a person unticks them.
  for(const a of boss?card.articles||[]:[]){
   const l=add(inner,'label','','tick'),t=add(l,'input'),x=add(l,'span');t.type='checkbox';t.checked=!leave.has(a.id)
   t.onchange=()=>t.checked?leave.delete(a.id):leave.add(a.id);add(x,'span','Link the article “'+a.title+'”');add(x,'small',a.why[0].toUpperCase()+a.why.slice(1)+'.')
  }
  if(card.by)whoSays(inner,card)
  said=note=add(inner,'p');said.setAttribute('role','alert')
  const row=add(inner,'div','','tools')
  if(!boss){add(row,'small','An administrator decides this.');more?.(row);return}
  const send=(answer,more={})=>async()=>{
   for(const b of row.querySelectorAll('button'))b.disabled=true
   const free=()=>{for(const b of row.querySelectorAll('button'))b.disabled=false}
   let reply;try{reply={card:card.id,version:card.version,answer,...(answer==='accept'?read():{}),...(answer==='accept'&&card.articles?.length?{articles:card.articles.map(a=>a.id).filter(k=>!leave.has(k))}:{}),...more}}catch(e){note.textContent=e.message;free();return}
   freshTasks.answering++
   try{
    const x=await(task?api('/tasks/answer',{task,replies:[reply]}):api('/inventory/leaving/'+encodeURIComponent(card.item),{version:card.version}));done(x.said,x.answers,x.made)
   }catch(e){
    // The source says something else by now. The card shows it here, nobody has to go and read it again.
    if(!task){const fresh=(await api('/inventory/leaving/'+encodeURIComponent(card.item)).catch(()=>({}))).card;if(fresh){card=fresh;await draw()}else free();note.textContent=e.message;return}
    const now=(await api('/tasks').catch(()=>({tasks:[]}))).tasks.find(t=>t.cards?.some(c=>c.id===card.id)),fresh=now?.cards.find(c=>c.id===card.id)
    if(fresh&&fresh.version!==card.version){card=fresh;task=now.key;await draw()}else free()
    note.textContent=e.message
    // The list looks for news every minute. It must not take this message away before somebody read it.
    if(freshTasks.root?.contains(note))freshTasks.root.dataset.begun='1'
   }finally{freshTasks.answering--}
  }
  const main=first?'primary':'',choose=card.what==='choose'
  const words={details:['Accept','No, leave it as it is'],new:['Add it','I do not need it'],same:['Yes, it is the same','I do not need it'],connection:['Yes, connect them','No'],choose:['','I do not need it'],renamed:['Take the new name','Keep “'+card.keeps+'”'],moved:['Yes, it is the new name','I do not need it'],other:['Yes, it is new'],gone:['Yes, retire it',task?'No, it is still there':''],look:['','No, leave it as it is']}[card.what]
  if(change){button(row,card.what==='new'||choose?'Save my choice':'Save with my changes',send('accept'),main);button(row,'Back',()=>draw())}
  else{
   if(words[0])button(row,words[0],send('accept'),main)
   if(card.what==='look'){
    if(card.item)button(row,'Open the CI',()=>show('Inventory','Items',card.item),main)
    else if(!card.category&&!isAdmin())add(row,'small','An administrator decides this one, on the page Discovery.')
    else if(!card.category)button(row,'Look at it in Discovery',()=>show('Inventory','Discovery',card.at),main)
   }else if(card.what==='gone'){if(task)button(row,'Open the CI',()=>show('Inventory','Items',card.item))
   }else if(card.what==='other')button(row,'No, it is still “'+card.keeps+'”',send('accept',{target:card.item}))
   else if(card.what!=='renamed'&&(card.values.length||card.what!=='details'))button(row,choose?'Choose':'Change',()=>draw(true),choose?main:'')
   if(words[1]&&(card.what!=='look'||card.item||card.category))button(row,card.category&&card.what==='look'?'Leave it out':words[1],send('no'),card.category&&card.what==='look'?main:'quiet')
  }
  more?.(row)
 }
 return draw()
}
// The same card with its values open. What is not touched is saved as it was shown.
function changeForm(el,card,d){
 const living=Object.entries(d.item).filter(([k,o])=>o.life?.state!=='retired').sort((a,b)=>a[1].name.localeCompare(b[1].name)).map(([k,o])=>[k,o.name+' · '+(d.class[o.category]?.name||o.category)])
 if(card.ends){
  const e=card.ends;add(el,'p',WORDS.links[e.label]?.asks||e.subject_name+' '+e.label+' …','hint')
  const pick=add(add(el,'label',e.subject_name+' '+e.label),'select');fitting(pick,d,d.item[e.subject],e.label,living.filter(([k])=>k!==e.subject));pick.value=e.target
  return ()=>{if(!pick.value){pick.focus();throw Error('Choose a CI.')}return {target:pick.value}}
 }
 if(card.what==='details'){const read=valuesTable(el,card,[]);return ()=>({values:read()})}
 const near=(card.matches||[]).map(m=>[m.item,m.name+' · same '+m.why.join(', ').replaceAll(' or hostname','')]),ids=new Set(near.map(([k])=>k))
 const pick=add(add(el,'label','Which CI is it?'),'select')
 if(card.what==='choose')add(pick,'option','Choose').value='?'
 if(card.own)add(pick,'option','Something new').value=''
 for(const [title,list] of [['Looks like',near],['Any other CI',living.filter(([k])=>!ids.has(k))]])if(list.length){const g=add(pick,'optgroup');g.label=title;for(const [k,text] of list)add(g,'option',text).value=k}
 pick.value=card.what==='choose'?'?':card.target
 const name=document.createElement('input'),kind=document.createElement('select'),fresh=add(el,'div'),there=add(el,'p','It keeps its name and gets what '+card.by+' knows.')
 name.value=card.record;name.maxLength=255
 for(const [k,c] of Object.entries(d.class).filter(([k])=>k!=='service-offering').sort((a,b)=>a[1].name.localeCompare(b[1].name)))add(kind,'option',c.name).value=k
 kind.value=card.category
 const read=valuesTable(fresh,card,[['Name',name],['Class',kind]])
 const turn=()=>{fresh.hidden=pick.value!=='';there.hidden=!pick.value||pick.value==='?'}
 pick.onchange=turn;turn()
 return ()=>{
  if(pick.value==='?'){pick.focus();throw Error('Choose which CI it is, or that it is something new.')}
  if(pick.value)return {target:pick.value}
  if(!name.value.trim()){name.focus();throw Error('Give it a name.')}
  return {target:'',name:name.value,category:kind.value,values:read()}
 }
}
// What was saved, in one line, with the way back.
function savedLine(el,text,answers,again,made){
 const line=el.tagName==='ARTICLE'?el:add(el,'article');line.replaceChildren();line.className='saved'
 const said=add(line,'span',text);said.setAttribute('role','status')
 const b=button(line,'Undo',async()=>{b.disabled=true;try{const x=await api('/tasks/undo',{answers});await again(x.said)}catch(e){said.textContent=e.message;b.remove()}},'quiet')
 if(made?.length)ownAlso(line,said,b,made)
 return line
}
// A new CI for a device that one can touch: the asset behind it is one more press.
async function ownAlso(line,said,undo,made){
 let mine;try{mine=(await api('/owned/suggested')).assets.map(a=>a.item).filter(i=>made.includes(i))}catch{return}
 if(!mine.length||!line.isConnected)return
 const b=button(line,mine.length===1?'Add it as an asset':'Add '+mine.length+' assets',async()=>{
  b.disabled=true
  try{await api('/owned/suggested',{items:mine});said.textContent+=mine.length===1?' The asset is added.':' '+mine.length+' assets are added.';b.remove();undo.remove()}catch(e){said.textContent=e.message;b.disabled=false}
 })
 undo.before(b)
}
function latelyList(root,list,again){
 if(!list?.length)return
 const box=add(root,'details','','invbox');add(box,'summary','Decided in the last days · '+list.length)
 for(const x of list){
  const line=add(box,'div','','lately'),text=add(line,'p',x.said);add(text,'small',personName(x.actor)+' · '+measure.date(x.at))
  const b=button(line,'Undo',async()=>{b.disabled=true;try{const r=await api('/tasks/undo',{answers:[x.id]});await again(r.said)}catch(e){text.textContent=e.message;b.remove()}},'quiet')
 }
}
