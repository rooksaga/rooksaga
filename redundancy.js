// One of several is enough: a person says which of the CIs that something needs do the same work, and how many of them have to run.
// The same words everywhere: on the CI page, on the map and for a screen reader.
const enoughFor=e=>e.says+' for '+e.name+': '+e.members.join(', ')+'.'+(e.shared.length?' '+failTogether(e.members.length,e.shared):'')
const failTogether=(n,names)=>(n===2?'Both need ':'They all need ')+andMore(names)+'. If '+(names.length===1?'it fails':'one of these fails')+', '+(n===2?'both fail.':'too few are left.')
const enoughIn=(...sides)=>[...new Map(sides.flatMap(x=>x.enough||[]).map(e=>[e.links.join(),e])).values()],enoughAt=(all,link)=>all.find(e=>e.links.includes(link))
// Under the relationships of a CI. Where nothing depends on two things there is nothing to say, so nothing stands there.
let justSaved=''
async function oneIsEnough(box,id,name,docs,again){
 let d;try{d=await api('/inventory/redundancy/'+encodeURIComponent(id))}catch(e){return failed(box,e,()=>{box.replaceChildren();return oneIsEnough(box,id,name,docs,again)})}
 // After saving the whole page is drawn again. What was saved stays open and in sight.
 const saved=()=>{justSaved=id;again('Saved.')},back=justSaved===id;if(back)justSaved=''
 if(!box.isConnected||!d.own.length&&!d.member.length&&!(d.manager&&d.needs.length>1))return
 headed(box,'One of several is enough','redundancy')
 const article=k=>docs.find(a=>a.article===k),lone=d.needs.filter(n=>!d.own.some(g=>g.members.some(m=>m.item===n.item)))
 for(const g of d.own){
  const card=add(box,'div','','enough');add(card,'strong',g.says+': '+g.members.map(m=>m.name).join(', '))
  facts(card,g)
  if(!d.manager)continue
  const bar=add(card,'div','','tools'),said=add(card,'p');said.setAttribute('role','alert')
  button(bar,'Change',()=>form(g).open()).setAttribute('aria-label','Change: '+g.says)
  const go=button(bar,'All are needed',async()=>{
   if(!await askFirst(name+' needs all of them again?\nThen Rooksaga says that it stops when one of them does.'))return
   go.disabled=true;try{await api('/inventory/redundancy/'+g.ref+'/end',{revision:g.revision});saved()}catch(e){go.disabled=false;said.textContent=e.message}
  },'quiet')
 }
 for(const g of d.member){const card=add(box,'div','','enough'),line=add(card,'p');line.append(g.says+' for ');button(line,g.subject.name,()=>show('Inventory','Items',g.subject.item),'quiet');line.append(': '+g.members.map(m=>m.name).join(', ')+'.');facts(card,g)}
 if(d.manager&&lone.length>1){
  if(!d.own.length)add(box,'p','Do some of them do the same work? Then say how many have to run. Without that, '+name+' stops when any of them does.')
  button(add(box,'div','','tools'),'Say that one is enough',()=>form().open())
 }
 if(d.changes.length){const log=add(box,'details');add(log,'summary','Changes · '+d.changes.length);for(const c of d.changes)add(log,'p',date(c.at)+' · '+personName(c.by,'somebody')+' · '+c.says)}
 if(back){box.closest('details').open=true;box.scrollIntoView({block:'center'})}
 function facts(card,g){
  const line=text=>add(card,'small',text,'block'),how=article(g.article)
  if(g.by_itself)line('Another one takes over by itself.')
  else{line('Somebody has to switch.'+(how?'':' No article says how.'));if(how)button(card,how.title,()=>show('Knowledge',{article:g.article}),'quiet')}
  line(g.tried?'Seen to work on '+measure.day(g.tried)+'.':'Never tried.')
  for(const m of g.members)if(m.out)line(m.name+' '+m.out+', so it does not count.')
  if(!g.holds)add(card,'p','There is no reserve now. All that are left are needed.','tag')
  if(g.shared.length)add(card,'p',failTogether(g.members.filter(m=>!m.out).length,g.shared.map(s=>s.name).concat(g.more?[g.more+' more']:[])),'tag')
 }
 function form(g){
  const panel=sidePanel(box,'One of several is enough',form=>{
   add(form,'p','Choose what does the same work for '+name+'.')
   const picks=[...(g?d.needs.filter(n=>g.members.some(m=>m.item===n.item)):[]),...lone].map(n=>{const l=add(form,'label','','tick'),t=add(l,'input');t.type='checkbox';t.checked=!!g?.members.some(m=>m.item===n.item);t.onchange=()=>count();add(l,'span',n.name);return [n.item,t]})
   const enough=add(add(form,'label','How many of them have to run'),'select'),how=add(add(form,'label','If one of them stops'),'select')
   for(const [v,t] of [['','Somebody has to switch to another one'],['itself','Another one takes over by itself']])add(how,'option',t).value=v
   how.value=g?.by_itself?'itself':''
   const by=add(form,'div'),guide=add(add(by,'label','Article that says how to switch'),'select');add(guide,'option','None').value=''
   for(const a of [...docs].sort((a,b)=>a.title.localeCompare(b.title)))add(guide,'option',a.title).value=a.article
   guide.value=article(g?.article)?g.article:'';const settle=()=>{by.hidden=!!how.value};how.onchange=settle;settle()
   const tried=add(add(form,'label','Day on which somebody saw it work'),'input');tried.type='date';tried.value=g?.tried||'';add(form,'p','Leave it empty if nobody ever tried it. The page says so then.','hint')
   function count(){const n=picks.filter(([,t])=>t.checked).length,was=enough.value||String(g?.enough||1);enough.replaceChildren();for(let i=1;i<Math.max(n,2);i++)add(enough,'option',i+' of '+Math.max(n,2)).value=i;enough.value=Number(was)<Math.max(n,2)?was:'1'}
   count();const wrong=add(form,'p');wrong.setAttribute('role','alert')
   const go=button(add(form,'div','','tools'),'Save',async()=>{
    const members=picks.filter(([,t])=>t.checked).map(([k])=>k);if(members.length<2){wrong.textContent='Choose at least two.';return}
    go.disabled=true
    try{await api('/inventory/redundancy',{record:g?.ref||null,revision:g?.revision||0,subject:id,members,enough:Number(enough.value),by_itself:!!how.value,article:!how.value&&guide.value||null,tried:tried.value||null});panel.box.close();saved()}
    catch(e){go.disabled=false;wrong.textContent=e.message}
   },'primary')
  })
  return panel
 }
}
