// Advice about connections and classes: in the form before saving, and for the ones that exist. It never blocks. The rules are on the server.
const order=k=>{const i=Object.keys(WORDS.links).indexOf(k);return i<0?99:i}
// Which kinds of CI usually stand at the other end. Everything else stays in the same list, below.
const FITS={'runs on':()=>['Compute'],'routes to':()=>['Compute','Software','Delivery'],
 'depends on':f=>f.includes('Service')?['Software','Technical service']:f.includes('Software')?['Software','Technical service','Compute']:f.includes('Compute')?['Compute','Hardware component','Network']:[]}
function fitting(el,d,o,kind,list){
 const kept=el.value,lineage=c=>{const all=[];while(c&&!all.includes(c)){all.push(c);c=d.class[c]?.parent}return all}
 const wanted=FITS[kind]?.(lineage(o.category))||[],fits=([k])=>lineage(d.item[k].category).some(c=>wanted.includes(c))
 const near=wanted.length?list.filter(fits):[],rest=list.filter(x=>!near.includes(x))
 el.replaceChildren();add(el,'option','Select CI').value=''
 for(const [title,part] of near.length&&rest.length?[['Usually one of these',near],['Everything else',rest]]:[['',list]]){
  const into=title?add(el,'optgroup'):el;if(title)into.label=title
  for(const [k,text] of part)add(into,'option',text).value=k
 }
 el.value=kept;if(!el.value)el.value=''
}
function adviceBefore(rel,pair,reason,done){
 const box=document.createElement('div');box.setAttribute('role','status');let turn=0
 async function ask(){
  const mine=++turn,p=pair();box.replaceChildren();if(!p.target)return
  let r;try{r=await api('/inventory/advice/before',p)}catch{return}
  if(mine!==turn||!box.isConnected)return
  for(const a of r.advice){
   const el=add(box,'article','','done');add(el,'strong',a.title);add(el,'p',a.says)
   if(a.better&&a.do){
    add(el,'p','Better: '+a.better.says,'good')
    const row=add(el,'div','','tools'),said=add(el,'p');said.setAttribute('role','status')
    const b=button(row,a.do,async()=>{b.disabled=true;try{const x=await api('/inventory/advice',{...p,mark:a.mark,answer:'better',reason:reason()});done('Saved · '+x.saved)}catch(e){said.textContent=e.message;b.disabled=false}})
   }
   if(a.rule==='circle')for(const x of a.about.filter(x=>x.item!==p.subject))button(add(el,'span'),'Open '+x.name,()=>show('Inventory','Items',x.item),'quiet')
  }
  if(r.advice.length)add(box,'p','You decide. If it is right as it is, save it below.','hint')
 }
 return {box,ask}
}
async function adviceView(root,note=''){
 const said=add(root,'p',note,note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/advice')}catch(e){failed(said,e,()=>{root.replaceChildren();return adviceView(root)});root.tell?.(null);return}
 if(!root.isConnected)return
 openHere(root,d.odd.length)
 if(!d.odd.length)add(root,'p','Nothing looks unusual.')
 const send=(r,answer,text,more={})=>async()=>{try{const x=await api('/inventory/advice',{subject:r.subject,name:r.name,target:r.target,mark:r.mark,answer,...more});root.replaceChildren();return adviceView(root,text(x))}catch(e){said.textContent=e.message;said.className='tag'}}
 for(const r of d.odd){
  const el=add(root,'article');add(el,'h3',r.what);if(r.label)inWords(el,r.label,r.subject_name,r.target_name)
  const why=add(el,'div');add(why,'strong',r.title);add(why,'p',r.says);if(r.better)add(why,'p','Better: '+r.better.says,'good')
  let name;if(r.ask){name=add(add(el,'label','Which application on '+r.ask.machine+' does it?'),'input');name.maxLength=120;name.value=r.ask.likely;if(r.ask.likely)add(name.parentElement,'small','Filled in from the name of the machine. Change it if it is another one.')}
  const row=add(el,'div','','tools')
  if(r.ask)button(row,'Save the application',()=>missing([name])?0:send(r,'better',x=>'Saved · '+x.saved,{application:name.value.trim()})())
  if(r.do)button(row,r.do,send(r,'better',x=>x.saved?'Saved · '+x.saved:'Removed. Its history stays.'))
  button(row,'It is right like this',send(r,'fine',()=>'Noted. It is not shown again.'))
  for(const x of r.about.slice(0,r.rule==='circle'?8:1))button(row,'Open '+x.name,()=>show('Inventory','Items',x.item),'quiet')
 }
 if(d.fine.length){
  const box=add(root,'details');add(box,'summary','You said these are right · '+d.fine.length)
  for(const r of d.fine){const el=add(box,'article');add(el,'strong',r.what);add(el,'p',r.says);add(el,'small',personName(r.by)+' · '+date(r.at));button(add(el,'div','','tools'),'Look at it again',send(r,'again',()=>'It is in the list again.'))}
 }
}
