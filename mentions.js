// What an article is about. Names are matched on the server for free. A model is asked only on a click.
function aboutArticle(box,{current,link,refuse,mark,selected}){
 add(box,'h3','What is this article about?')
 const status=add(box,'p','Write a title or some text. Records it names appear here.'),list=add(box,'div'),tools=add(box,'div','','tools'),more=add(box,'div'),unknown=add(box,'details','','invbox')
 status.setAttribute('role','status')
 let rows=[],off=new Set(),picked=new Map(),turn=0,timer
 const id=r=>r.kind+':'+r.ref,draft=()=>{const c=current();return {article:c.article||null,title:c.title.slice(0,200),markdown:c.markdown,known:c.known.map(({kind,ref})=>({kind,ref}))}}
 function draw(){
  list.replaceChildren();tools.replaceChildren()
  const c=new Set(current().known.map(id));rows=rows.filter(r=>!c.has(id(r))&&!off.has(id(r)))
  status.textContent=rows.length?rows.length+(rows.length===1?' suggestion':' suggestions')+'. Nothing is linked until you say so.':c.size?'No more suggestions.':'No record is named in the text yet. You can choose one below.'
  for(const r of rows){
   const line=add(list,'label','','tick'),tick=add(line,'input'),said=add(line,'span')
   tick.type='checkbox';tick.checked=picked.has(id(r))?picked.get(id(r)):r.origin==='name'
   tick.onchange=e=>{e.stopPropagation();picked.set(id(r),tick.checked);act()};tick.oninput=e=>e.stopPropagation()
   add(said,'strong',r.name);add(said,'span',r.what+' · '+(r.why||'fits the text'));if(r.origin==='ai')add(said,'span','AI','tag')
   if(r.quote)add(said,'small','“'+r.quote+'”')
   r.tick=tick
  }
  if(rows.length){
   const chosen=()=>rows.filter(r=>r.tick.checked)
   const yes=button(tools,'Link selected',()=>{link(chosen().map(({kind,ref,origin})=>({kind,ref,inherit:false,origin})));draw();ask()},'primary')
   const no=button(tools,'Selected are not relevant',()=>{for(const r of chosen()){off.add(id(r));refuse({kind:r.kind,ref:r.ref})}draw();ask()})
   var act=()=>{yes.disabled=no.disabled=!chosen().length};act()
  }
 }
 // Names an author marks. They count while the published text has them.
 const marked=new Map()
 let started=false
 add(unknown,'summary','Does it name something that is not in the inventory yet?')
 const names=add(unknown,'div'),form=add(unknown,'div','','tools'),word=add(add(form,'label','Name, as written in the text'),'input'),sort=add(add(form,'label','What is it?'),'select')
 word.maxLength=80;word.oninput=e=>e.stopPropagation();sort.oninput=e=>e.stopPropagation()
 for(const [v,l] of [['unknown','Not sure'],['service','A service'],['item','A thing'],['place','A place']])add(sort,'option',l).value=v
 unknown.ontoggle=()=>{if(unknown.open&&!word.value)word.value=selected().slice(0,80)}
 const setMark=(name,kind,active)=>{mark({name,kind,active});if(active)marked.set(name,kind);else marked.delete(name);drawMarks()}
 function drawMarks(){names.replaceChildren();for(const [name,kind] of marked){const p=add(names,'p',name+' ');button(p,'Remove mark',()=>setMark(name,kind,false))}}
 button(form,'Mark it',()=>{const v=word.value.trim();if(v.length<2)return;setMark(v,sort.value,true);word.value=''})
 async function ask(){
  const c=current(),mine=++turn
  if(!c.title.trim()&&!c.markdown.trim())return
  try{
   const d=await api('/knowledge/links/named',draft())
   if(mine!==turn||!box.isConnected)return
   if(!started){started=true;for(const m of d.marks||[])marked.set(m.name,m.kind);drawMarks()}
   const kept=rows.filter(r=>r.origin==='ai'&&!d.rows.some(x=>id(x)===id(r)))
   rows=[...d.rows,...kept];draw()
   if(d.ai&&!more.childElementCount)button(more,'Ask AI for more',look)
   if(!d.ai){
    more.replaceChildren()
    if(!d.on){add(more,'small','Suggestions with AI are switched off for everybody. ');button(more,'Switch on',()=>change(true))}
   }
  }catch(e){status.textContent=e.message+' You can still choose a record below.'}
 }
 async function change(on){
  try{await api('/knowledge/links/switch',{on});more.replaceChildren();await ask()}catch(e){status.textContent=e.message}
 }
 async function look(){
  more.replaceChildren()
  const said=add(more,'p','Preparing the request …');said.setAttribute('role','status')
  const back=()=>{more.replaceChildren();button(more,'Ask AI for more',look)}
  try{
   const sent=draft(),p=await api('/knowledge/links/ask',sent)
   said.textContent='This is the complete request, about '+p.words+' words. It has your text and the names of '+p.records+' records, but no addresses, people or other articles.'
   const whole=add(more,'details');add(whole,'summary','Read it');add(whole,'pre',p.prompt,'way')
   const go=button(more,'Send to '+p.model,async()=>{
    go.disabled=true;said.textContent='Asking …'
    try{
     const a=await api('/knowledge/links/ask',{...sent,confirmed:true,prompt:p.prompt,revision:p.revision})
     rows=[...rows.filter(r=>!a.rows.some(x=>id(x)===id(r))),...a.rows];draw();more.replaceChildren()
     add(more,'p',(a.rows.length?'The model suggests '+a.rows.length+'. Check each one.':'The model found nothing more.')+(a.cost?' '+a.cost:''))
     if(a.missing){add(more,'p','It thinks that “'+a.missing+'” is missing in the inventory. If that is right, mark it, so that somebody decides.');button(more,'Mark “'+a.missing+'”',()=>setMark(a.missing,'service',true))}
     button(more,'Ask AI again',look)
    }catch(e){back();status.textContent=e.message}
   },'primary')
   button(more,'Cancel',back)
   button(more,'Switch this off for everybody',()=>change(false))
  }catch(e){back();status.textContent=e.message}
 }
 ask()
 return ()=>{clearTimeout(timer);timer=setTimeout(()=>{if(box.isConnected)ask()},1500)}
}
