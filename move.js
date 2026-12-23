// Articles from another documentation system: choose a file, say who reads what, look, take over.
const languageName=code=>{try{return new Intl.DisplayNames(['en'],{type:'language'}).of(code)||code}catch{return code||'another language'}}
function moveArticles(box){
 add(box,'h2','Articles from another system')
 add(box,'p','Take over articles with their pictures, translations and access rules. Everything arrives as a draft for the team, and a second run creates no duplicates.')
 const help=add(box,'details','','invbox');add(help,'summary','What the file looks like')
 add(help,'p','A JSON file with a list of articles. Only id, title and markdown are needed. Pictures are named in the text and added as Base64. An article without an access rule stays with the team.')
 add(help,'pre',JSON.stringify({articles:[{id:'lamp-en',title:'The lamp',markdown:'Turn it on. ![The switch](switch.png)',language:'en',address:'/help/lamp',audience:'guests',images:{'switch.png':'iVBORw0…'}},{id:'lamp-da',title:'Lampen',markdown:'Tænd den.',language:'da',translation_of:'lamp-en',audience:'guests'}]},null,1),'way')
 const form=add(box,'div','','tools'),name=add(add(form,'label','Name of the old system'),'input'),file=add(add(form,'label','File'),'input'),said=add(box,'p'),out=add(box,'div')
 name.maxLength=80;file.type='file';file.accept='.json,application/json';said.setAttribute('role','status')
 let articles=[],rules={},libraries=[]
 const small=a=>({...a,images:Object.keys(a.images||{})})
 const words={new:'New',same:'Taken over already',update:'Changed at the source',both:'Changed here and at the source',archived:'Archived here'}
 async function start(){
  out.replaceChildren();said.textContent=''
  if(!file.files[0]||!name.value.trim()){said.textContent='Enter a name and choose a file.';return}
  try{const d=JSON.parse(await file.files[0].text());articles=Array.isArray(d)?d:d.articles;if(!Array.isArray(articles)||!articles.length)throw 0}catch{said.textContent='This is not a JSON file with a list of articles.';return}
  try{libraries=(await api('/knowledge/libraries')).libraries.filter(l=>l.active);await look()}catch(e){said.textContent=e.message}
 }
 async function look(note=''){
  const d=await api('/knowledge/move/preview',{source:name.value.trim(),rules:Object.fromEntries(Object.entries(rules).filter(([,v])=>v)),articles:articles.map(small)})
  out.replaceChildren();said.textContent=note
  if(d.words.length){
   const who=add(out,'article');add(who,'h3','Who may read what?');add(who,'p','For each rule of the old system, choose the library here. The library decides who reads it, as soon as an article is published.')
   for(const w of d.words){
    const pick=add(add(who,'label','“'+w+'”'),'select');add(pick,'option','The team only').value=''
    for(const l of libraries)add(pick,'option',l.name+(l.audience?.length?' · open to guests':' · team')).value=l.library
    pick.value=rules[w]||'';pick.onchange=()=>{rules[w]=pick.value;look().catch(e=>{said.textContent=e.message})}
   }
  }
  const ready=d.rows.filter(r=>r.state==='new'||r.state==='update'),odd=ready.filter(r=>r.look.length),picked=new Map(ready.map(r=>[r.id,!r.look.some(l=>l.startsWith('The picture')||l.startsWith('It is for guests'))]))
  const count=k=>d.rows.filter(r=>r.state===k).length
  add(out,'p',Object.keys(words).filter(count).map(k=>words[k]+' · '+count(k)).join('   '))
  const list=add(out,'div')
  for(const r of [...odd,...d.rows.filter(r=>!odd.includes(r))]){
   const can=picked.has(r.id),line=add(list,can?'label':'div','','tick')
   if(can){const t=add(line,'input');t.type='checkbox';t.checked=picked.get(r.id);t.onchange=()=>{picked.set(r.id,t.checked);act()}}
   const text=add(line,'span');add(text,'strong',r.title);add(text,'span',[words[r.state],r.language&&languageName(r.language),(r.before?'“'+r.before+'”':'no rule')+' → '+(r.readers.length?r.readers.join(', ')+' in '+r.name:'the team only')].filter(Boolean).join(' · '))
   for(const l of r.look)add(text,'small',l,'tag')
  }
  const go=button(out,'',async()=>{
   go.disabled=true;let done=0;const failed=[]
   for(const a of articles.filter(a=>picked.get(String(a.id)))){
    said.textContent='Taking over '+(done+failed.length+1)+' of '+n()+' …'
    try{await api('/knowledge/move',{source:name.value.trim(),library:rules[a.audience]||null,article:{...a,images:a.images||{}}});done++}catch(e){failed.push(a.title+': '+e.message)}
    if(!box.isConnected)return
   }
   await look(done+(done===1?' article is a draft now.':' articles are drafts now.')+(failed.length?' '+failed.length+' could not be taken over.':'')).catch(e=>{said.textContent=e.message})
   if(failed.length){const f=add(out,'details');f.open=true;add(f,'summary','Not taken over · '+failed.length);for(const t of failed)add(f,'p',t)}
   button(out,'Read the drafts',()=>show('Knowledge',{page:'Articles'}))
  },'primary')
  const n=()=>[...picked.values()].filter(Boolean).length,act=()=>{go.textContent=n()?'Take over '+n()+' as drafts':'Nothing chosen';go.disabled=!n()};act()
 }
 button(form,'Look at it first',start,'primary')
 button(form,'Old addresses',async()=>{
  try{const d=await api('/knowledge/move');if(!d.moved.length){said.textContent='Nothing was taken over yet.';return}
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(d.moved,null,1)],{type:'application/json'}));a.download='old-addresses.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);said.textContent=d.moved.length+' old addresses and what they lead to now.'
  }catch(e){said.textContent=e.message}
 })
}
