// Which source counts. Settings · Authoritative sources: one numbered list for each field, moved by dragging or with the arrows.
// On the page of a CI: why a value is shown, and the exception that a person made there.
// Settings · Authoritative sources also lists every attribute of one class: who can fill it, who does, and how a value is written.
let orderAt=null,classAt=''
const WAYS={locked:'locked by a person',source:'another source first',corrected:'corrected by a person'}
const byHand=s=>s==='Manual'?'entered by hand':s
async function sourceOrder(root,classes,note=''){
 if(orderAt)classAt=orderAt.category
 const pick=add(add(root,'label','Show'),'select')
 for(const [id,name] of [['','Fields where several sources meet'],['assets','Assets, the devices you own'],...classes.map(([id,name])=>[id,'All of '+name])])add(pick,'option',name).value=id
 pick.value=classAt;if(pick.value!==classAt)pick.value=classAt=''
 const again=text=>{root.replaceChildren();return sourceOrder(root,classes,text)}
 pick.onchange=()=>{classAt=pick.value;again('')}
 const said=add(root,'p',note||'Loading…',note?'good':'');said.setAttribute('role','status')
 const asked=classAt
 let d;try{d=await api('/inventory/sources/order'+(asked?'?category='+encodeURIComponent(asked):''))}catch(e){failed(said,e,()=>again(''));return}
 if(!root.isConnected||asked!==classAt)return
 said.textContent=note
 const assets=asked==='assets'
 add(root,'p',assets?'A person saves an asset. Tools and assistants only suggest, so there is no order here.':'The first source that says something is shown. The ones below fill a gap and never overwrite it.')
 if(!d.fields.length)add(root,'p','No field has two sources yet. As soon as two tools report the same thing, it appears here. Choose a class above to see all its attributes.')
 if(d.matching?.length)howFound(root,d.matching)
 const find=d.fields.length>8?add(root,'input'):null,list=add(root,'div'),now=d.fields.filter(f=>f.reading),live=now.length?add(root,'div'):null,rest=d.fields.filter(f=>f.by_hand)
 if(live){add(live,'h3','Live readings · '+now.length);add(live,'p','What is true at this moment, such as whether it runs. A reading never overwrites a described value.')}
 const readings=live&&add(live,'div'),more=rest.length?add(root,'details','','invbox'):null,hand=more&&(add(more,'summary','Only by hand · '+rest.length),add(more,'p','No app reports these for this class. A person fills them when they matter.'),add(more,'div'))
 if(find){find.type='search';find.placeholder=asked?'Find an attribute or a source':'Find a field or a class';find.setAttribute('aria-label',find.placeholder);find.oninput=()=>{const q=find.value.trim().toLowerCase();for(const b of [...list.children,...(readings?.children||[]),...(hand?.children||[])])b.hidden=!b.dataset.text.includes(q);if(live)live.hidden=[...readings.children].every(b=>b.hidden);if(more){more.hidden=[...hand.children].every(b=>b.hidden);more.open=!!q&&!more.hidden}}}
 for(const f of d.fields){
  const box=add(f.by_hand?hand:f.reading?readings:list,'details','','invbox'),sum=add(add(box,'summary'),'span','','field'),kind=asked?'':f.classes[0].name
  add(sum,'strong',f.label);if(kind)add(sum,'span',' · '+kind);if(f.differ)add(sum,'span',f.differ+(f.differ===1?' CI differs':' CIs differ'),'tag apart')
  add(sum,'small',assets?assetWord(f):fieldWord(f,asked),'block')
  box.dataset.text=[f.label,kind,f.field,...Object.keys(f.sources||{}),...(f.order||[]),...(f.off||[]),...(f.offers||[]),...Object.keys(f.together||{})].join(' ').toLowerCase()
  const fill=()=>{if(box.loaded)return;box.loaded=true;if(asked)aboutField(add(box,'div'),d,f,assets);if(!assets&&!f.reading)orderOf(add(box,'div'),d,f,again)}
  box.ontoggle=()=>{if(box.open)fill()}
  if(orderAt&&orderAt.field===f.field){box.open=true;if(f.by_hand)more.open=true;fill();setTimeout(()=>box.scrollIntoView({block:'start'}))}
 }
 orderAt=null
}
// How the records of each app find their CI. An app that only adds details says so.
function howFound(root,rows){
 const box=add(root,'details','','invbox');add(box,'summary','How the sources find their CI · '+rows.length)
 for(const r of rows){
  const p=add(box,'p');add(p,'strong',r.name+' ');add(p,'span',r.on?(r.only?'only adds details':'connected'):'not connected','tag')
  add(p,'small','Adds '+r.adds.join(', ')+'.','block')
  add(p,'small',(r.only?'It completes a CI that has the same ':'It suggests the CI with the same ')+r.by.join(', or the same ')+(r.only?'. It never creates one.':'. If none fits, you can create one.')+' A person confirms the first time. After that it is recognised by '+r.known+'.','block')
 }
}
// One line for a closed field: who fills it now, or who could.
function fieldWord(f,all){
 const says=f.order.filter(s=>f.sources[s]||f.rule),out=f.out.length?' · left out: '+f.out.join(', '):'',can=f.order.filter(s=>s!=='Manual'&&!f.sources[s]),also=Object.keys(f.together||{})
 if(f.reading)return 'A reading'+(can.length?' from '+can.join(', '):f.off.length?' · not connected: '+f.off.join(', '):'')
 if(says.length)return says.map(byHand).join(', then ')+out
 if(!all)return 'Nothing reported yet'
 return also.length?'Read together from '+also.join(', '):can.length?'No value yet. '+can.join(' or ')+' can fill it':f.off?.length?'No value yet. Not connected: '+f.off.join(', '):'No value yet'
}
const assetWord=f=>f.offers.length?'By hand · suggested by '+f.offers.join(', '):'By hand'
function aboutField(box,d,f,assets){
 if(f.meaning)add(box,'p',f.meaning+'.')
 if(f.reading)add(box,'p','This changes all the time. '+(f.order.filter(s=>s!=='Manual').join(', ')||'A connected app')+' says it, and the newest reading is shown with its time. An order is not needed.')
 if(f.offers?.length)add(box,'p','Suggested when you describe the device behind a CI: '+f.offers.join(', ')+'.')
 const also=Object.entries(f.together||{});if(also.length)add(box,'p','Read together with other tools: '+also.map(([s,n])=>s+' on '+n+(n===1?' CI':' CIs')).join(', ')+'. This stands on the CI beside the values below and needs no order.')
 if(f.off?.length)add(box,'p','Could say it too, but not connected: '+f.off.join(', ')+'.','hint')
 add(box,'h4','How it is written');for(const s of f.written)add(box,'p',s)
 for(const h of d.helpers?.[f.field]||[]){const p=add(box,'p',(assets?'':'On the asset behind a CI: ')+h.name+' · ');add(p,'span',h.on?'switched on':'not switched on','tag');add(box,'p',h.says);if(!h.on&&d.manager)button(box,'Open '+h.name,()=>show('App Store',h.app))}
 if(!assets&&!f.reading)add(box,'h4','Which source counts')
}
function orderOf(box,d,f,again,open=false){
 let order=[...f.order],out=[...f.out],changed=open
 const from=f.classes.find(c=>c.id===f.rule)
 add(box,'p',from?'This order is set for '+from.name+(from.id===f.category?'.':', a class above.'):'Nobody has set an order. This is the usual one.','hint')
 if(f.best)add(box,'p',f.best+' is recommended first, because it knows this first hand.'+(from&&f.order[0]!==f.best?' Your order starts with '+byHand(f.order[0])+'.':''),'hint')
 const list=add(box,'ol','','ranks'),off=add(box,'div'),told=add(box,'p','','sr');told.setAttribute('role','status')
 const has=s=>f.sources[s]?'on '+f.sources[s]+(f.sources[s]===1?' CI':' CIs')+(f.against?.[s]?' · differs from another source on '+f.against[s]:''):'says nothing here yet'
 const move=(s,by)=>{const i=order.indexOf(s),to=i+by;if(to<0||to>=order.length)return;order.splice(i,1);order.splice(to,0,s);touched();told.textContent=s+' is now number '+(to+1)
  ;[...list.children].find(l=>l.dataset.source===s)?.querySelector(by<0?'.up':'.down')?.focus()}
 function touched(){changed=true;draw()}
 function number(){[...list.children].forEach((li,i)=>{li.querySelector('.place').textContent=i+1})}
 function draw(){
  list.replaceChildren();off.replaceChildren()
  for(const [i,s] of order.entries()){
   const li=add(list,'li');li.dataset.source=s
   if(d.manager&&order.length>1){const grip=add(li,'span','⠿','grip');grip.title='Drag to change the order';grip.setAttribute('aria-hidden','true');grip.onpointerdown=e=>drag(e,li)}
   add(li,'span',String(i+1),'place');const w=add(li,'span','','who');add(w,'strong',s==='Manual'?'Entered by hand':s);if(s===f.best)w.append(' ');if(s===f.best)add(w,'span','recommended','tag');add(w,'small',has(s))
   if(!d.manager||order.length<2)continue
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
