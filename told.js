// What articles say about things: names the inventory does not know, and statements it says differently.
async function toldView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'wait'),body=add(root,'div');said.setAttribute('role','status')
 let d,inv
 try{d=await api('/knowledge/told');if(d.manager)inv=await api('/inventory')}catch(e){failed(said,e);return}
 if(!root.isConnected)return
 said.className=note?'good':'';said.textContent=note
 const again=text=>{root.replaceChildren();return toldView(root,text)}
 const day=t=>date(t).split(',')[0]
 function sentence(box,a,text){
  const p=add(box,'p',text?'“'+text+'” ':'It is linked to it. ');button(p,a.title+(a.old?' · expired':''),()=>show('Knowledge',{article:a.article}),'')
 }
 function wrong(box,e){let p=box.querySelector('[role=alert]');if(!p){p=add(box,'p','','tag');p.setAttribute('role','alert')}p.textContent=e.message}
 function ignore(box,row,r){
  button(row,'Not this',()=>{
   const form=add(box,'div','','tools'),why=add(add(form,'label','Why?'),'input');why.maxLength=300;row.hidden=true
   button(form,'Save',async()=>{try{await api('/knowledge/told',{key:r.key,seen:r.seen,outcome:'ignore',reason:why.value});await again('Noted. It comes back only if the sentence changes.')}catch(e){wrong(box,e)}},'primary')
   button(form,'Cancel',()=>{form.remove();row.hidden=false});why.focus()
  })
 }
 openHere(root,d.against.length+(d.links?.length||0)+d.missing.length+(d.left||0))
 if(d.against.length){
  add(body,'h2','Articles and inventory disagree')
  for(const a of d.against){
   const box=add(body,'article');add(box,'strong',a.name);sentence(box,a,a.sentence)
   add(box,'p','The article is from '+day(a.said_at)+'. The inventory says since '+day(a.known_at)+': '+a.known)
   const row=add(box,'div','','tools');button(row,'Open the article',()=>show('Knowledge',{article:a.article}));button(row,'Open the CI',()=>show('Inventory','Items',a.item))
   if(d.manager)ignore(box,row,a)
  }
 }
 if(d.links?.length){
  add(body,'h2','Connections that articles describe')
  for(const l of d.links){
   const box=add(body,'article');add(box,'strong',l.name+' '+l.label+' '+l.other)
   for(const a of l.articles)for(const s of a.sentences)sentence(box,a,s)
   if(!d.manager)continue
   const row=add(box,'div','','tools')
   button(row,'Accept',async()=>{try{await api('/knowledge/told',{key:l.key,seen:l.seen,outcome:'link'});await again('Added: '+l.name+' '+l.label+' '+l.other+'.')}catch(e){wrong(box,e)}},'primary')
   ignore(box,row,l)
  }
 }
 add(body,'h2','Named, but not in the inventory')
 if(!d.missing.length)add(body,'p','Nothing is open. Only words an author marked and your own addresses are found here, so this list is never complete.')
 for(const r of d.missing){
  const box=add(body,'article');add(box,'strong',r.name);add(box,'small',' · '+(r.count===1?'In 1 article':'In '+r.count+' articles')+' · '+r.how)
  for(const a of r.articles)for(const s of a.sentences)sentence(box,a,s)
  if(!d.manager)continue
  const row=add(box,'div','','tools')
  if(r.also&&!isAdmin())add(box,'p',sourceName(r.also)+' reports something with this name too. An administrator can decide it on the page Discovery.')
  else if(r.also){add(box,'p',sourceName(r.also)+' reports something with this name too. Decide it there, then both are done.');button(row,'Open in Discovery',()=>show('Inventory','Discovery',r.also))}
  button(row,'It is this one',()=>{
   row.hidden=true
   const form=add(box,'div','','tools'),pick=add(add(form,'label','Which record?'),'select');add(pick,'option','Choose a record').value=''
   for(const [kind,label] of [['item','CI'],['place','Place']])for(const [ref,x] of Object.entries(inv[kind]).filter(([,x])=>x.life?.state!=='retired').sort((a,b)=>a[1].name.localeCompare(b[1].name)))add(pick,'option',x.name+' · '+(kind==='item'?inv.class[x.category]?.name||'':label)).value=kind+':'+ref
   button(form,'Save as another name',async()=>{const [kind,...ref]=pick.value.split(':');try{await api('/knowledge/told',{key:r.key,seen:r.seen,outcome:'same',kind,ref:ref.join(':')});await again('“'+r.name+'” is another name for it now. The editor suggests the link from now on.')}catch(e){wrong(box,e)}},'primary')
   button(form,'Cancel',()=>{form.remove();row.hidden=false})
  })
  if(!r.also)button(row,'Create it',()=>{
   row.hidden=true
   const form=add(box,'div','','tools'),name=add(add(form,'label','Name'),'input'),kind=add(add(form,'label','What is it?'),'select'),why=add(add(form,'label','What is it for?'),'input')
   name.value=r.name;why.value='Named in “'+r.articles[0].title+'”';add(kind,'option','Choose').value='';add(kind,'option','A place').value='place:'
   for(const [key,c] of Object.entries(inv.class).sort((a,b)=>a[1].name.localeCompare(b[1].name)))add(kind,'option',c.name).value='item:'+key
   if(r.kind==='place')kind.value='place:';if(r.kind==='service'&&inv.class.Service)kind.value='item:Service'
   button(form,'Create',async()=>{
    if(!kind.value)return wrong(box,Error('Choose what it is.'))
    const [k,...c]=kind.value.split(':')
    try{await api('/inventory',{revision:inv.revision,kind:k,name:name.value,reason:why.value,...(k==='item'?{category:c.join(':')}:{})});await again(name.value+' is in the inventory now.')}catch(e){wrong(box,e)}
   },'primary')
   button(form,'Cancel',()=>{form.remove();row.hidden=false})
  })
  ignore(box,row,r)
 }
 if(d.left)add(body,'p','And '+d.left+' more. They appear when these are done.')
 if(d.decided)add(body,'small',d.decided+' decided earlier.')
}
