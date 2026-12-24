// Which source counts. Settings · Authoritative sources: one numbered list for each field, moved by dragging or with the arrows.
// On the page of a CI: why a value is shown, and the exception that a person made there.
let orderAt=null
const WAYS={locked:'locked by a person',source:'another source first',corrected:'corrected by a person'}
async function sourceOrder(root,classes,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/inventory/sources/order')}catch(e){failed(said,e,()=>{root.replaceChildren();return sourceOrder(root,classes)});return}
 if(!root.isConnected)return
 said.textContent=note
 const again=text=>{root.replaceChildren();return sourceOrder(root,classes,text)}
 add(root,'p','The first source that says something is shown. The ones below fill a gap and never overwrite it.')
 if(!d.fields.length)add(root,'p','No field has two sources yet. As soon as two tools report the same thing, it appears here.')
 const list=add(root,'div'),find=d.fields.length>8?add(root,'input'):null
 if(find){find.type='search';find.placeholder='Find a field or a class';find.setAttribute('aria-label','Find a field or a class');list.before(find);find.oninput=()=>{const q=find.value.trim().toLowerCase();for(const b of list.children)b.hidden=!b.dataset.text.includes(q)}}
 for(const f of d.fields){
  const box=add(list,'details','','invbox'),n=Object.keys(f.sources).length,sum=add(add(box,'summary'),'span','','field'),kind=f.classes[0].name
  add(sum,'strong',f.label);add(sum,'span',' · '+kind);if(f.differ)add(sum,'span',f.differ+(f.differ===1?' CI differs':' CIs differ'),'tag apart')
  add(sum,'small',n?f.order.filter(s=>f.sources[s]||f.rule).map(s=>s==='Manual'?'entered by hand':s).join(', then ')+(f.out.length?' · left out: '+f.out.join(', '):''):'Nothing reported yet','block')
  box.dataset.text=(f.label+' '+kind+' '+Object.keys(f.sources).join(' ')).toLowerCase()
  const fill=()=>{if(!box.loaded){box.loaded=true;orderOf(add(box,'div'),d,f,again)}};box.ontoggle=()=>{if(box.open)fill()}
  if(orderAt&&orderAt.category===f.category&&orderAt.field===f.field){box.open=true;fill();setTimeout(()=>box.scrollIntoView({block:'start'}))}
 }
 orderAt=null
 if(!d.manager)return
 const other=add(root,'details','','invbox');add(other,'summary','Set an order for another field')
 const cl=add(add(other,'label','Class'),'select'),fl=add(add(other,'label','Attribute'),'input'),into=add(other,'div')
 for(const [id,name] of classes)add(cl,'option',name).value=id
 fl.placeholder='Hostname';if(cl.querySelector('[value=Host]'))cl.value='Host'
 button(other,'Choose the sources',()=>{
  if(missing([fl]))return
  const field=measure.named(fl.value);into.replaceChildren()
  orderOf(into,d,d.fields.find(f=>f.category===cl.value&&f.field===field)||{category:cl.value,field,label:measure.label(field),order:['Manual'],out:[],sources:{},exceptions:[],rule:'',classes:[{id:cl.value,name:cl.selectedOptions[0].textContent}]},again,true)
 })
}
function orderOf(box,d,f,again,open=false){
 let order=[...f.order],out=[...f.out],changed=open
 const from=f.classes.find(c=>c.id===f.rule)
 add(box,'p',from?'This order is set for '+from.name+(from.id===f.category?'.':', a class above.'):'Nobody has set an order. This is the usual one.','hint')
 const list=add(box,'ol','','ranks'),off=add(box,'div'),told=add(box,'p','','sr');told.setAttribute('role','status')
 const has=s=>f.sources[s]?'on '+f.sources[s]+(f.sources[s]===1?' CI':' CIs'):'says nothing here yet'
 const move=(s,by)=>{const i=order.indexOf(s),to=i+by;if(to<0||to>=order.length)return;order.splice(i,1);order.splice(to,0,s);touched();told.textContent=s+' is now number '+(to+1)
  ;[...list.children].find(l=>l.dataset.source===s)?.querySelector(by<0?'.up':'.down')?.focus()}
 function touched(){changed=true;draw()}
 function number(){[...list.children].forEach((li,i)=>{li.querySelector('.place').textContent=i+1})}
 function draw(){
  list.replaceChildren();off.replaceChildren()
  for(const [i,s] of order.entries()){
   const li=add(list,'li');li.dataset.source=s
   if(d.manager&&order.length>1){const grip=add(li,'span','⠿','grip');grip.title='Drag to change the order';grip.setAttribute('aria-hidden','true');grip.onpointerdown=e=>drag(e,li)}
   add(li,'span',String(i+1),'place');const w=add(li,'span','','who');add(w,'strong',s==='Manual'?'Entered by hand':s);add(w,'small',has(s))
   if(!d.manager)continue
   const up=button(li,'↑',()=>move(s,-1),'up'),down=button(li,'↓',()=>move(s,1),'down')
   up.setAttribute('aria-label','Move '+s+' up');down.setAttribute('aria-label','Move '+s+' down');up.disabled=!i;down.disabled=i===order.length-1
   if(s!=='Manual'&&order.length>1)button(li,'Leave out',()=>{order=order.filter(x=>x!==s);out.push(s);touched()},'leave').setAttribute('aria-label','Leave out '+s)
  }
  if(out.length)add(off,'h4','Left out. What they say stays recorded and is not used.')
  for(const s of out){const row=add(off,'p',s+' · '+has(s)+' ');if(d.manager)button(row,'Use again',()=>{out=out.filter(x=>x!==s);order.push(s);touched()})}
  acts.hidden=!changed
 }
 // The dragged line stays where it is in the page. The others move around it, so the finger never loses it.
 function drag(e,li){
  if(e.button)return
  e.preventDefault();li.classList.add('held')
  const at=ev=>{
   const before=li.previousElementSibling,after=li.nextElementSibling,mid=x=>{const r=x.getBoundingClientRect();return r.top+r.height/2}
   if(before&&ev.clientY<mid(before)){li.after(before);number()}else if(after&&ev.clientY>mid(after)){li.before(after);number()}
  }
  const end=()=>{
   removeEventListener('pointermove',at);removeEventListener('pointerup',end);removeEventListener('pointercancel',end);li.classList.remove('held')
   const now=[...list.children].map(l=>l.dataset.source);if(now.join('\n')===order.join('\n'))return
   order=now;touched();told.textContent=li.dataset.source+' is now number '+(order.indexOf(li.dataset.source)+1)
  }
  addEventListener('pointermove',at);addEventListener('pointerup',end);addEventListener('pointercancel',end)
 }
 if(d.manager){const more=add(box,'details');add(more,'summary','Add a source that says nothing here yet');const pick=add(add(more,'label','Source'),'select')
  for(const s of d.providers)if(!order.includes(s)&&!out.includes(s))add(pick,'option',s).value=s
  button(more,'Add',()=>{const s=pick.value;if(!s||order.includes(s)||out.includes(s))return;order.push(s);touched()});if(!pick.children.length)more.hidden=true}
 const acts=add(box,'div'),where=add(add(acts,'label','Counts for every CI of the class'),'select'),wrong=add(acts,'p');wrong.setAttribute('role','alert')
 for(const c of f.classes)add(where,'option',c.name+(c.id===f.category?'':' and all classes below')).value=c.id
 where.value=f.rule||f.category
 const send=async(body,text)=>{try{await api('/inventory/sources/order',{revision:d.revision,field:f.field,...body});await again(text)}catch(e){wrong.textContent=e.message}}
 const tools=add(acts,'div','','tools');button(tools,'Save the order',()=>send({category:where.value,order,out},'The order for '+f.label+' is saved.'),'primary')
 if(!open)button(tools,'Cancel',()=>{order=[...f.order];out=[...f.out];changed=false;draw()})
 if(from&&d.manager)button(box,'Back to the usual order',()=>send({category:from.id,order:[],out:[]},f.label+' follows the usual order again.'))
 if(f.exceptions.length){add(box,'h4','Exceptions');for(const x of f.exceptions){const p=add(box,'p');button(p,x.name,()=>show('Inventory','Items',x.item),'link');add(p,'span',WAYS[x.way]+(x.way==='source'?': '+x.source:''),'tag apart')}}
 draw()
}

// Why this value is shown, in one sentence.
function whyFact(r){
 const feeds=new Set(r.facts.map(f=>f.feed)),own=r.own
 if(own?.way==='locked')return 'Exception on this CI. A person locked this value: '+own.reason
 if(own?.way==='source')return 'Exception on this CI. '+own.source+' comes first: '+own.reason
 if(own)return 'A person corrected this value on this CI. That counts more than the sources.'
 if(r.value==null&&feeds.has(r.priority))return r.priority+' leads here and says different things itself. Nothing is chosen until a person decides.'
 if(r.value==null)return 'Sources say different things, and '+r.leads+' leads here but says nothing. Nothing is chosen until a person decides.'
 if(r.rule&&!r.provisional)return r.priority===r.leads?'Shown because '+r.priority+' comes first in the order.':'Shown because '+r.priority+' is the first in the order that says something. '+r.leads+' says nothing here.'
 if(r.conflict)return feeds.has(r.priority)?'Shown because '+r.priority+' leads on this. Another source says something else.':'Sources say different things. '+r.priority+' leads on this and says nothing.'
 if(r.provisional)return 'Provisional: '+r.priority+' leads on this and has not said anything yet.'
 return feeds.size>1?'All sources agree. '+r.priority+' leads on this.':'Main source · '+r.priority
}
// The short line beside a value: how many sources there are, and which one is shown.
function sourcesWord(v){
 const n=new Set(v.facts.map(f=>f.feed)).size,shown=v.value==null?'not decided':v.own?.way==='locked'?'locked':v.provisional?'not ranked':v.priority+' is shown'
 return n+(n===1?' source':' sources')+' · '+(v.conflict&&!v.decided?'they disagree':v.conflict?'values differ, '+shown:shown)
}
// What everybody said about one attribute, the exception that stands, and for administrators the way to make or end one.
function sourcesOf(all,v,{field,item,category,name,say,seen,manager,revision,again}){
 add(all,'small',whyFact(v),'block')
 for(const f of v.facts)add(all,'small',f.feed+' · '+say(f.value)+' · '+(seen?'last seen ':'')+date(f.observed),'block').title=measure.exact(field,f.value)
 for(const f of v.unused||[])add(all,'small',f.feed+' · '+say(f.value)+' · not used','block')
 const send=async(body,wrong)=>{try{await api('/inventory/sources/exception',{revision,item,field,...body});await again()}catch(e){wrong.textContent=e.message}}
 const tools=add(all,'div','','tools'),wrong=add(all,'p');wrong.setAttribute('role','alert')
 button(tools,'Order for all of this class',()=>{orderAt={category,field};show('Inventory','Field sources')},'link')
 if(!manager)return
 if(v.own)button(tools,'End the exception',()=>send({way:'usual'},wrong))
 const box=add(all,'details');add(box,'summary',v.own?'Change the exception':'Make an exception for '+name)
 const way=add(add(box,'label','What counts here'),'select')
 for(const s of new Set([...v.facts,...(v.unused||[])].map(f=>f.feed)))add(way,'option',(s==='Manual'?'What was entered by hand':s)+' comes first').value='source:'+s
 if(v.value!=null)add(way,'option','Lock the value '+say(v.value)).value='locked'
 const why=add(add(box,'label','Why this CI is different'),'input');why.maxLength=300;why.value=v.own?.reason||''
 button(box,'Save the exception',()=>{if(missing([why]))return;const [w,s='']=way.value.split(/:(.*)/s);send({way:w,source:s,reason:why.value.trim()},wrong)})
}
