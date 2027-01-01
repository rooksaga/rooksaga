// Things we own, contracts we pay for, and what ends soon. The item stays when its device is replaced.
// What waits because of an asset, a contract or a domain of a mail account that a contract pays for.
taskKinds.push({id:'owned',name:'Assets and contracts',open:t=>show('Inventory',t.page,t.record),button:'Open it',anyone:true,first(row,t,{act,boss}){
 if(!t.goes_on||!isAdmin())return false
 button(row,t.goes_on,act('“'+t.title+'” goes on. Nothing was renewed or paid from here.',()=>api('/owned/contracts/'+t.record+'/keep',{revision:t.revision})),'primary')
 button(row,'Open it',()=>openTask(t,boss))
}},{id:'mail',name:'Mail domains',
 // An account that is connected, and it is not clear by itself which contract pays for it.
 first(row,t,{act}){
  if(!t.contracts?.length)return false
  const pick=add(add(row,'label','Contract'),'select');for(const [v,name] of [['','Choose …'],...t.contracts.map(c=>[c.record,c.name])])add(pick,'option',name).value=v
  pick.value=t.contracts.find(c=>c.fits)?.record||''
  const save=button(row,'Save',act('Saved. Its page shows what '+t.account+' says.',()=>api('/owned/contracts/'+pick.value+'/account',{source:t.source,connection:t.connection,on:true})),'primary')
  save.disabled=!pick.value;pick.onchange=()=>save.disabled=!pick.value
 },
 open:t=>t.contracts?show('Inventory','Contracts'):t.item?show('Inventory','Items',t.item):t.record?show('Inventory','Contracts',t.record):show('App Store',t.source),
 button:t=>t.contracts?'Write down the contract':t.item?'Open the CI':t.record?'Open the contract':'Open the app',
 row(row,t,act){button(row,t.contracts?'No contract pays for it':'This is intended',act('You are not asked about this again.',()=>api('/tasks/mail',{key:t.key,version:t.version})))}})
const money=(cents,currency)=>cents==null?'':(cents/100).toLocaleString(measure.get().numbers||undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+' '+currency
// The same number in a field, written as this person writes numbers.
const plain=cents=>cents==null?'':(cents/100).toLocaleString(measure.get().numbers||undefined,{minimumFractionDigits:2,maximumFractionDigits:2,useGrouping:false})
// "12", "12,50", "1.396,01", "1,396.01" or "1 396" to whole cents. Anything else is asked again, never guessed.
// A price has at most two decimals, so three digits after a point or comma are thousands. together.py has the same rule.
function cents(text){
 const t=text.trim()
 if(!t)return null
 const m=t.match(/^(\d{1,9}|[1-9]\d{0,2}(?:([.,'’\s])\d{3})(?:\2\d{3}){0,2})(?:([.,])(\d{1,2}))?$/)
 if(!m||m[2]&&m[2]===m[3])throw Error('Write only the number, such as 1396.01 or 1.396,01. The currency has its own field.')
 return +m[1].replace(/\D/g,'')*100+ +(m[4]||'').padEnd(2,'0')
}
async function ownedView(root,page,inventory,opened='',note=''){
 const message=add(root,'p',note,'good'),body=add(root,'section')
 message.setAttribute('role','status')
 let d
 try{d=await api('/owned')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const again=(text,open=opened)=>{root.replaceChildren();return ownedView(root,page,inventory,open,text)}
 const day=t=>measure.day(t),away=t=>Math.round((Date.parse(t)-Date.parse(d.today))/864e5)
 const when=t=>{const n=away(t);return day(t)+(n<0?' · passed':n===0?' · today':n<=90?' · in '+n+(n===1?' day':' days'):'')}
 const names=list=>list.map(s=>s.name).join(', ')
 const items=Object.entries(inventory.item).filter(([,o])=>o.life?.state!=='retired').map(([id,o])=>[id,o.name+' · '+inventory.class[o.category].name]).sort((a,b)=>a[1].localeCompare(b[1]))
 const places=Object.entries(inventory.place).map(([id,p])=>{const parts=[p.name];let at=p.parent;while(at){parts.unshift(inventory.place[at].name);at=inventory.place[at].parent}return [id,parts.join(' / ')]}).sort((a,b)=>a[1].localeCompare(b[1]))
 const people=[['','Nobody chosen'],...Object.entries(d.people).sort((a,b)=>a[1].localeCompare(b[1]))]
 const input=(box,label,value='',type='text')=>{const el=add(add(box,'label',label),'input');el.type=type;el.value=value??'';return el}
 const select=(box,label,options,value='')=>{const el=add(add(box,'label',label),'select');for(const [v,t] of options)add(el,'option',t).value=v;if(value!==''&&value!=null&&![...el.options].some(o=>o.value===String(value)))add(el,'option','Earlier choice, closed today').value=value;el.value=value??'';return el}
 const fold=(box,title,open)=>{const el=add(box,'details','','invbox');add(el,'summary',title);el.open=!!open;return el}
 const alertIn=box=>{const p=add(box,'p');p.setAttribute('role','alert');return p}
 const run=(box,said,work)=>async()=>{const all=[...box.querySelectorAll('button')];for(const b of all)b.disabled=true;said.textContent='';try{await work()}catch(e){said.textContent=e.message;for(const b of all)b.disabled=false}}
 const count=n=>n+(n===1?' service':' services')
 const affected=(box,r)=>add(box,'p',r.services.length?'Services that rely on it · '+names(r.services):'No service relies on it, as far as recorded.')

 if(page==='Ending soon'){
  const rows=[...d.assets,...d.contracts].flatMap(r=>r.dates.map(x=>({...x,r,asset:'uses' in r}))).sort((a,b)=>a.on.localeCompare(b.on))
  let any=false
  for(const [title,from,to] of [['Passed',-1e9,-1],['Next 30 days',0,30],['Next 90 days',31,90],['Next 365 days',91,365]]){
   const part=rows.filter(x=>away(x.on)>=from&&away(x.on)<=to)
   if(!part.length)continue
   any=true;add(body,'h2',title+' · '+part.length)
   for(const x of part){
    const el=add(body,'article')
    add(el,'small',(x.asset?'Asset':'Contract')+' · '+when(x.on),away(x.on)<=30&&x.what!=='Renews by itself'?'bad':'')
    add(el,'h3',x.what+' · '+x.r.name);affected(el,x.r)
    if(x.r.responsible)add(el,'small','Responsible · '+x.r.responsible)
    button(add(el,'div','','tools'),'Open',()=>show('Inventory',x.asset?'Assets':'Contracts',x.r.record))
   }
  }
  const open=d.assets.filter(a=>a.updates==='ended'&&!['retired','disposed'].includes(a.state))
  if(open.length){add(body,'h2','No more updates · '+open.length);for(const a of open){const el=add(body,'article');add(el,'h3',a.name);affected(el,a);button(add(el,'div','','tools'),'Open',()=>show('Inventory','Assets',a.record))}}
  if(!any&&!open.length)add(body,'p','Nothing ends within a year, as far as recorded.')
  endsBox(add(body,'section'))
  return
 }

 const asset=page==='Assets',all=asset?d.assets:d.contracts
 const one=typeof opened==='string'&&all.find(r=>r.record===opened)
 if(!d.manager)add(body,'small','Prices and numbers are visible to administrators only.')
 else if(asset&&!opened)assetsBehind(add(body,'div'),()=>show('Inventory','Assets'))

 // `from` fills in what discovery knows about the item this device stands behind, `like` what devices of one model share.
 function assetForm(box,saved,from,like){
  const a=saved||from||like,f={}
  if(like)add(box,'p','Maker and model are filled in. This device gets its own name, serial number, purchase date and price.')
  f.name=input(box,'Name',a?.name);f.kind=select(box,'Kind',d.kinds.map(k=>[k,k]),a?.kind||'Computer')
  // Behind a CI it is in use, and that ends under “Use”. Otherwise a person says so, with or without a CI.
  let usedFor=null
  if(!a||!a.item){
   f.state=select(box,'State',d.states.map(s=>[s,s[0].toUpperCase()+s.slice(1)]),a?.state||'in use')
   if(!from){const spot=add(box,'div');usedFor=select(spot,'Used for, if it stands behind a CI',[['','Nothing chosen'],...items]);const show_=()=>{spot.hidden=f.state.value!=='in use'};f.state.onchange=show_;show_()}
  }
  f.party=select(box,'Responsible',people,a?.party||'');f.place=select(box,'Place',[['','Not said'],...places],a?.place||'')
  const more=fold(box,'Maker, purchase and warranty',a)
  if(from)add(box,'p','Maker and model come from a connected source. Price, serial number and warranty are not known there. You can add them now or later.')
  const told=k=>a?.clues?.find(c=>c.attribute===k)?.value||''
  f.maker=input(more,'Maker',a?.maker||told('maker'));f.model=input(more,'Model',a?.model||told('model'))
  // Agreed names are offered while typing. Any other name can be entered as well.
  if(!document.getElementById('makers')){const names=add(document.body,'datalist');names.id='makers'}
  const names=document.getElementById('makers');names.replaceChildren();for(const m of d.makers||[])add(names,'option').value=m
  f.maker.setAttribute('list','makers');modelHelp(add(more,'div'),f.maker,f.model)
  if(a?.clues?.length)add(more,'small','Your tools say · '+clue(a.clues))
  f.serial=input(more,'Serial number',a?.serial)
  f.quantity=input(more,'How many equal ones',a?.quantity||1,'number');f.quantity.min=1
  add(more,'small','Keep 1 for a device with its own serial number or purchase date, also if you have more of the same model. Use a number only for things you do not tell apart, such as cables.')
  f.bought_on=input(more,'Bought on',a?.bought_on,'date');f.supplier=input(more,'Bought from',a?.supplier)
  f.amount=input(more,'Price',plain(a?.amount));f.currency=input(more,'Currency, such as EUR',a?.currency);f.currency.maxLength=3
  f.warranty_until=input(more,'Warranty until',a?.warranty_until,'date');f.warranty_from=select(more,'Where the warranty date comes from',[['','Not said'],['receipt','Receipt'],['maker','Maker'],['estimate','Estimate']],a?.warranty_from||'')
  f.replace_on=input(more,'Planned replacement',a?.replace_on,'date')
  const up=fold(box,'Updates and how long',a?.updates)
  f.updates=select(up,'It gets',[['','Not known'],['full','All updates'],['security','Security updates only'],['ended','No more updates']],a?.updates||'')
  f.updates_until=input(up,'Until, if the maker says so',a?.updates_until,'date');f.updates_from=input(up,'Page of the maker that says it',a?.updates_from);f.updates_from.placeholder='https://'
  f.part_of=select(more,'Part of',[['','Nothing'],...d.assets.filter(x=>x.record!==a?.record).map(x=>[x.record,x.name])],a?.part_of||'')
  f.receipt=input(more,'Link to the receipt',a?.receipt);f.receipt.placeholder='https://';f.note=input(more,'Note',a?.note)
  const said=alertIn(box),row=add(box,'div','','tools')
  let two=false
  const save=()=>run(box,said,async()=>{
   const v=Object.fromEntries(Object.entries(f).map(([k,el])=>[k,el.value.trim()]))
   need([f.name])
   const made=await api('/owned/assets',{state:a?.state,...v,quantity:+v.quantity||1,amount:cents(v.amount),currency:v.currency.toUpperCase(),two_devices:two,
    ...Object.fromEntries(['bought_on','warranty_until','replace_on','updates_until','party','part_of'].map(k=>[k,v[k]||null])),...(saved?{record:saved.record,revision:saved.revision}:{})})
   const behind=from?from.uses:f.state?.value==='in use'?usedFor?.value:''
   if(behind)await api('/owned/assets/'+made.record+'/use',{use:a?.use||0,item:behind,since:d.today})
   await again('Saved: '+v.name,made.record)
  })()
  button(row,saved?'Save asset':'Add asset',async()=>{two=false;await save()
   if(/serial number already/.test(said.textContent)){const b=button(row,'They are two devices',()=>{two=true;b.remove();return save()})}
  },'primary')
 }
 // The asset stays what was bought. The CI beside it says what it does, and keeps its history when the device is replaced.
 function ciForm(box,a){
  add(box,'p','The asset stays as it is. The CI says what it does and who needs it, and it stays when you replace the device.')
  const name=input(box,'Name',a.name)
  const kind=select(box,'Class',[['','Choose …'],...Object.entries(inventory.class).filter(([k])=>k!=='service-offering').map(([k,c])=>[k,c.name]).sort((x,y)=>x[1].localeCompare(y[1]))],d.class_of[a.kind]||'')
  const purpose=input(box,'Purpose');purpose.placeholder='What does this support?'
  const place=select(box,'Location',[['','Not said'],...places],a.place||''),since=input(box,'In use from',d.today,'date'),said=alertIn(box);since.max=d.today
  button(box,'Create CI',run(box,said,async()=>{
   need([name,kind,purpose])
   const made=await api('/owned/assets/'+a.record+'/item',{use:a.use,name:name.value.trim(),category:kind.value,purpose:purpose.value.trim(),place:place.value,since:since.value})
   show('Inventory','Items',made.item)
  }),'primary')
 }
 function useForms(part,a){
  const since=input(part,'From',d.today,'date'),said=alertIn(part)
  since.max=d.today
  if(!a.item){
   const pick=select(part,'CI',[['','Choose …'],...items])
   button(part,'Use it',run(part,said,async()=>{if(!pick.value)throw Error('Choose a CI.');await api('/owned/assets/'+a.record+'/use',{use:a.use,item:pick.value,since:since.value});await again(a.name+' is in use now.')}),'primary')
   return
  }
  affected(part,a)
  const free=d.assets.filter(x=>!x.item&&!['retired','disposed'].includes(x.state)&&x.record!==a.record)
  if(free.length){
   const pick=select(part,'New device',[['','Choose …'],...free.map(x=>[x.record,x.name])])
   button(part,'Replace',run(part,said,async()=>{
    const by=free.find(x=>x.record===pick.value)
    if(!by)throw Error('Choose the new device.')
    await api('/owned/assets/'+a.record+'/replace',{revision:a.revision,use:a.use,by:by.record,by_revision:by.revision,since:since.value});await again(by.name+' took over from '+a.name+'. The CI stays as it was.',by.record)}),'primary')
  }else add(part,'p','Add the new device first, then replace this one here.')
  button(part,'Only end its use',run(part,said,async()=>{await api('/owned/assets/'+a.record+'/use',{use:a.use,item:null,since:since.value});await again(a.name+' is in stock again.')}))
 }
 function contractForm(box,c){
  const f={}
  f.kind=select(box,'Type',Object.entries(d.contract_kinds),c?.kind||'other')
  f.name=input(box,'Title',c?.name);f.provider=input(box,'Provider',c?.provider);f.party=select(box,'Responsible',people,c?.party||'')
  f.renewal=select(box,'How it goes on',[['automatic','Renews by itself'],['by hand','Must be renewed by hand'],['prepaid','Prepaid'],['none','Ends, or has no date']],c?.renewal||'automatic')
  f.renews_on=input(box,'Next renewal, or paid until',c?.renews_on,'date');f.renew_months=select(box,'Renews for',[['','Not said'],...Object.entries(d.periods)],c?.renew_months||'')
  f.notice_days=input(box,'Cancel how many days before',c?.notice_days||0,'number');f.notice_days.min=0
  f.amount=input(box,'Fixed price',plain(c?.amount));f.currency=input(box,'Currency, such as EUR',c?.currency);f.currency.maxLength=3
  f.period=select(box,'This price is per',[['','Once'],...Object.entries(d.periods)],c?.period||'')
  f.usage_based=input(box,'Part of the cost depends on use','','checkbox');f.usage_based.checked=!!c?.usage_based
  // What it pays for: a list that grows, so nothing chosen earlier gets lost.
  const chosen=new Map((c?.pays||[]).map(p=>[p.kind+':'+p.ref,p.name||'Not there any more'])),list=add(box,'div')
  const pick=select(box,'It pays for',[['','Add a CI or a device …'],...items.map(([v,t])=>['item:'+v,t]),...d.assets.map(a=>['asset:'+a.record,a.name+' · device'])])
  const draw=()=>{list.replaceChildren();for(const [k,n] of chosen)button(list,n+' ×',()=>{chosen.delete(k);draw();pick.focus()}).setAttribute('aria-label','Remove '+n)}
  pick.onchange=()=>{if(pick.value){chosen.set(pick.value,pick.selectedOptions[0].textContent);pick.value='';draw()}};draw()
  // What was bought and how support is reached. Their fields come from the server.
  const bought=fold(box,'What was bought',c?.lines.length),lines=partForm(bought,[{key:'lines',label:'Lines',hint:'',value:[],fields:d.line_fields}],{lines:c?.lines||[]},people.slice(1))
  const has=add(box,'label','','tick'),hasTick=add(has,'input');hasTick.type='checkbox';hasTick.checked=!!c?.support;add(has,'span','It includes support')
  const help=add(box,'section'),support=partForm(help,d.support_fields,c?.support,people.slice(1))
  const helps=()=>f.kind.value==='support'||hasTick.checked,settle=()=>{has.hidden=f.kind.value==='support';help.hidden=!helps();if(f.kind.value==='licence')bought.open=true}
  f.kind.addEventListener('change',settle);hasTick.addEventListener('change',settle);settle()
  const more=fold(box,'Dates, numbers and note',c)
  f.state=select(more,'State',[['active','Active'],['ended','Ended']],c?.state||'active');f.start=input(more,'Start',c?.start,'date');f.end=input(more,'End',c?.end,'date')
  f.holder=input(more,'In whose name',c?.holder);f.number=input(more,'Contract number',c?.number);f.customer=input(more,'Customer number',c?.customer);f.website=input(more,'Customer page',c?.website);f.website.placeholder='https://'
  f.payment=input(more,'Paid with, in words such as “club card”',c?.payment);f.payment.maxLength=60;f.payment_ends=input(more,'Payment method ends',c?.payment_ends,'date')
  f.document=input(more,'Link to the document',c?.document);f.document.placeholder='https://';f.note=input(more,'Note',c?.note)
  const own=add(more,'label','','tick'),ownTick=add(own,'input');ownTick.type='checkbox';ownTick.checked=c?.counts==='ai';add(own,'span','The AI calls of Rooksaga itself are part of this contract')
  const said=alertIn(box)
  button(add(box,'div','','tools'),c?'Save contract':'Add contract',run(box,said,async()=>{
   const v=Object.fromEntries(Object.entries(f).map(([k,el])=>[k,el.value.trim()]))
   need([f.name,f.provider,...box.querySelectorAll('fieldset input:required')].filter(el=>!el.closest('[hidden]')))
   if(/\d[\d ]{11,}\d/.test([v.payment,v.note,v.customer].join('\n'))&&!await askFirst('One of these looks like a card or account number. Never store those here. Save anyway?'))return
   const made=await api('/owned/contracts',{...v,usage_based:f.usage_based.checked,counts:ownTick.checked?'ai':'',notice_days:+v.notice_days||0,amount:cents(v.amount),currency:v.currency.toUpperCase(),
    ...Object.fromEntries(['party','start','end','renews_on','payment_ends'].map(k=>[k,v[k]||null])),renew_months:+v.renew_months||null,period:+v.period||null,
    ...lines(),support:helps()?support():null,
    pays_for:[...chosen.keys()].map(k=>({kind:k.slice(0,k.indexOf(':')),ref:k.slice(k.indexOf(':')+1)})),...(c?{record:c.record,revision:c.revision}:{})})
   await again('Saved: '+v.name,made.record)
  }),'primary')
 }
 const clue=list=>list.map(c=>c.label+' '+c.value+' ('+c.source+')').join(' · ')
 // What can be done stands at the top of an opened line, and each form opens in the panel, also on a phone.
 const actions=(box,list)=>{if(!d.manager)return;const row=add(box,'div','','tools');for(const [label,title,fill,look] of list)button(row,label,()=>sidePanel(body,title,fill).open(),look)}
 const whatIs=a=>[a.kind,[a.maker,a.called].filter(Boolean).join(' ')].filter(Boolean).join(' · ')
 // Where a device stands: its own place, or where the machine is that it is used for or built into.
 function standsIn(a,seen=[]){
  const at=k=>places.find(([id])=>id===k)?.[1]
  if(a.place)return at(a.place)
  const there=a.item&&at(inventory.item[a.item]?.place);if(there)return there
  const whole=d.assets.find(x=>x.record===a.part_of);return whole&&!seen.includes(whole.record)?standsIn(whole,[...seen,a.record]):''
 }
 // One device on its own page: what it is, what it is used for with what the tools know about that, and what nobody recorded yet.
 function assetPage(box,a){
  actions(box,[['Edit','Change '+a.name,b=>assetForm(b,a),'primary'],...(['retired','disposed'].includes(a.state)?[]:[...(a.item?[]:[['Create its CI','Create the CI of '+a.name,b=>ciForm(b,a)]]),[a.item?'Replace or end its use':'Use it for a CI',a.item?'Replace '+a.name+' or end its use':'Use '+a.name+' for a CI',b=>useForms(b,a)]]),...(a.model?[['Add another of this model','Add another '+[a.maker,a.called].filter(Boolean).join(' '),b=>assetForm(b,undefined,undefined,{kind:a.kind,maker:a.maker,model:a.called})]]:[])])
  const parted=add(box,'div','','answers'),gone=['retired','disposed'].includes(a.state)
  const own=add(parted,'section');add(own,'h2','About the device');const facts=add(own,'dl','','facts')
  const fact=(name,value,small='')=>{if(value==null||value==='')return;const one=add(facts,'div');add(one,'dt',name);const dd=add(one,'dd',value);if(small)add(dd,'small',small);return dd}
  fact('Kind',a.kind);fact('Maker',a.maker);const model=fact('Model',a.called||a.model)
  if(a.model&&a.called!==a.model){
   add(model,'small','Entered as “'+a.model+'”');const said=alertIn(own)
   if(d.manager)button(own,'It is not '+a.called,run(own,said,async()=>{await api('/owned/models',{maker:a.maker,model:a.model,name:null});await again(a.model+' has its own name again.',a.record)}))
  }
  if(a.quantity>1)fact('Pieces',String(a.quantity))
  fact('Serial number',a.serial);fact('Location',standsIn(a));fact('Responsible',a.responsible)
  fact('Bought on',a.bought_on&&day(a.bought_on));fact('Bought from',a.supplier);fact('Price',money(a.amount,a.currency))
  for(const x of a.dates)fact(x.what,when(x.on),x.what==='Warranty ends'&&a.warranty_from?'according to '+a.warranty_from:'')
  if(a.updates&&!gone)fact('Updates',{full:'Gets all updates',security:'Security updates only',ended:'Gets no more. New security holes stay open.'}[a.updates],'checked '+day(a.updates_checked))
  if(a.note)add(own,'p',a.note)
  for(const [link,text] of [[a.receipt,'Receipt'],[!gone&&a.updates&&a.updates_from,'Updates, page of the maker']])if(link){const l=add(add(own,'p'),'a',text);l.href=link;l.target='_blank';l.rel='noopener noreferrer'}
  if(a.clues?.length)add(own,'p',(a.maker&&!a.model?'The model is not recorded. ':'')+'Your tools say · '+clue(a.clues))
  if(d.manager){
   const row=add(own,'div','','tools'),said=alertIn(own),told=add(own,'small');told.setAttribute('role','status')
   if(a.updates&&!gone)button(row,'Updates are still like that, I looked today',run(row,said,async()=>{await api('/owned/assets/'+a.record+'/checked',{revision:a.revision});await again('Noted for '+a.name+'.',a.record)}))
   if(a.look_up)button(row,'Look it up at '+a.maker,async()=>{
    // Copied first, because the new page takes the focus. It learns nothing about this one.
    const copied=navigator.clipboard?.writeText(a.serial)||Promise.reject();window.open(a.look_up,'_blank','noopener,noreferrer')
    try{await copied;told.textContent='The serial number is copied. Paste it there. Then enter model and warranty under “Edit”, with “Maker” as the source.'}
    catch{told.textContent='Enter the serial number there. Copying was not possible.'}
   })
  }
  const use=add(parted,'section','','hit'),whole=d.assets.find(x=>x.record===a.part_of),parts=d.assets.filter(x=>x.part_of===a.record),to=(into,x)=>button(into,x.name,()=>show('Inventory','Assets',x.record),'item')
  add(use,'h2','Used for')
  if(a.item){
   const name=a.uses.at(-1).name,ci=inventory.item[a.item],row=button(use,'',()=>show('Inventory','Items',a.item),'item')
   add(row,'strong',name);add(row,'small',[inventory.class[ci?.category]?.name,'since '+day(a.uses.at(-1).since)].filter(Boolean).join(' · '))
   affected(use,a);button(add(use,'div','','tools'),'Show on the map',()=>show('Graph',{key:'item:'+a.item}))
   const known=add(use,'div');add(known,'h3','What your tools know about '+name);known.hidden=true;keyFacts(known,a.item,ci,inventory.lead?.[ci?.category]||[])
  }else if(!whole)add(use,'p',gone?'It is not used any more.':'For no CI yet, as far as recorded.')
  if(whole){add(use,'h3','Part of');to(use,whole)}
  if(parts.length){add(use,'h3','Parts · '+parts.length);for(const x of parts)to(use,x)}
  if(a.uses.length>1||a.uses.length&&!a.item){add(use,'h3','Earlier use');for(const u of a.item?a.uses.slice(0,-1):a.uses)add(use,'p',day(u.since)+' · '+(u.name?'used for '+u.name:'use ended'))}
  const open=d.manager&&!gone?[['Maker',a.maker],['Model',a.model],['Serial number',a.serial||a.quantity>1],['Warranty',a.warranty_until],['Updates',a.updates]].filter(([,v])=>!v).map(([k])=>k):[]
  if(open.length){const gap=add(parted,'section');add(gap,'h2','Not recorded yet · '+open.length);add(gap,'p',open.join(', ')+'. You find them on the device, on the receipt or at the maker.');button(add(gap,'div','','tools'),'Fill in',()=>sidePanel(body,'Change '+a.name,b=>assetForm(b,a)).open())}
 }
 // What is paid against what is used. Who has a place is visible to administrators only.
 function usageOf(box,c){
  const sku=n=>{const s=c.lines.find(l=>l.name===n)?.sku;return s?' · SKU '+s:''}
  // Help is not used up, so nobody has to count it.
  if(c.kind==='support'){for(const l of c.lines)add(box,'p',l.quantity+' × '+l.name+sku(l.name));return}
  const u=c.usage,post=(what,body)=>api('/owned/contracts/'+c.record+'/'+what,body),said=alertIn(box)
  const parties=people.filter(([v])=>v)
  for(const l of u.lines){
   const el=add(box,'div','','seats')
   add(el,'p',l.paid+' × '+l.name+sku(l.name)+' · '+(l.used==null?'nobody counted how many are in use':l.used+' in use'+(l.free?' · '+l.free+' free':'')+' · checked '+day(l.at)))
   if(l.over)add(el,'p',l.over+' more in use than paid. That can break the terms.','tag')
   if(l.idle)add(el,'p',l.free+' free for more than 90 days. Do you still need them?','tag')
   for(const w of l.who)if(!w.there)add(el,'p',w.name+' has a place, but is not active any more.','tag')
   const more=add(el,'details');add(more,'summary',l.who.length?'Who has one · '+l.who.length:'Count them')
   for(const w of l.who){const row=add(more,'div','','tools');add(row,'span',w.name);button(row,'Take back',run(more,said,async()=>{await post('seat',{line:l.name,kind:w.kind,ref:w.ref,active:false});await again(w.name+' has no place any more, as recorded here. Change it at the provider too.',c.record)}))}
   const has=new Set(l.who.map(w=>w.kind+':'+w.ref)),pick=select(more,'Give one to',[['','Choose a person, group or CI …'],...parties.map(([v,t])=>['party:'+v,t]),...items.map(([v,t])=>['item:'+v,t])].filter(([v])=>!has.has(v)))
   button(more,'Save',run(more,said,async()=>{if(!pick.value)throw Error('Choose who gets it.');const at=pick.value.indexOf(':');await post('seat',{line:l.name,kind:pick.value.slice(0,at),ref:pick.value.slice(at+1)});await again('Saved.',c.record)}))
   const n=input(more,'Or only the number you saw at the provider','','number');n.min=0
   button(more,'Save number',run(more,said,async()=>{if(!/^\d+$/.test(n.value))throw Error('Enter how many are in use.');await post('reading',{kind:'used',line:l.name,value:+n.value,on:d.today});await again('Saved.',c.record)}))
  }
  if(u.lost)add(box,'p',u.lost+(u.lost===1?' place belongs':' places belong')+' to a line that is not in this contract any more.','tag')
  if(u.balance)add(box,'p','Balance '+money(u.balance.amount,c.currency)+' on '+day(u.balance.on)+(u.balance.daily?' · read every day by the app':'')+(u.balance.until?' · lasts until about '+day(u.balance.until)+', an estimate by the use so far':' · too few numbers for an estimate'))
  if((c.renewal==='prepaid'||u.balance)&&c.currency){
   const more=add(box,'details');add(more,'summary','Note the balance');const v=input(more,'Left today, in '+c.currency)
   button(more,'Save balance',run(more,said,async()=>{const value=cents(v.value);if(value==null)throw Error('Enter what is left.');await post('reading',{kind:'balance',value,on:d.today});await again('Saved.',c.record)}))
  }
  if(u.ai&&c.currency==='USD'&&!u.balance?.daily)button(box,'Read the balance from the provider every day',run(box,said,async()=>{await post('balance',{});await again('Read. It is read once a day from now on. Enter a number by hand to stop that.',c.record)}))
  if(u.ai){
   add(box,'p','AI calls of Rooksaga since '+day(u.ai.since)+' · '+u.ai.calls+(u.ai.money.length?' · '+u.ai.money.map(m=>m.amount+' '+m.currency+(m.state==='confirmed'?'':' '+m.state)).join(' and '):' · no cost known')+(u.ai.unknown?' · '+u.ai.unknown+' without a known cost':''))
   for(const m of u.ai.month)add(box,'p','About '+m.amount+' '+m.currency+' for the whole month, an estimate')
   add(add(box,'p'),'small','Only what this application asked for. The bill of the provider can be higher.')
  }
 }
 // What the provider itself says, beside what is recorded here. Nothing is taken over by itself.
 function accountOf(box,c){
  const said=alertIn(box),send=(a,on)=>api('/owned/contracts/'+c.record+'/account',{source:a.source,connection:a.connection,on})
  for(const a of c.accounts.said){
   const el=add(box,'div','','seats'),p=a.plan,m=a.domains;add(el,'h3','What '+a.provider+' says');if(a.found)add(el,'p','It stands here because this contract carries its name.','hint')
   for(const l of p.plans||[])add(el,'p',l.paid+' × '+l.name+(l.used==null?'':' · '+l.used+' in use · '+(l.paid-l.used)+' free'))
   if(p.ends)add(el,'p','Ends or renews · '+day(p.ends))
   if(a.differs)add(el,'p',a.differs.own?'This contract says '+day(a.differs.own)+'. Check which one is right. Nothing was changed.':'This contract has no date for it yet.','tag')
   if(p.on)add(el,'small','Last read · '+day(p.on))
   if(p.problem)add(el,'p','Licences and end date · '+p.problem,'tag')
   if(m.domains.length){add(el,'h3','Mail domains');for(const x of m.domains){
    const state=[['MX',x.mx],['SPF',x.spf],['DKIM',x.dkim]],good=state.filter(([,v])=>v).map(([k])=>k),bad=state.filter(([k,v])=>v===false&&!x.lost[k]).map(([k])=>k)
    add(el,'p',x.shown+(x.verified?'':' · not confirmed there yet')+(good.length?' · '+good.join(', ')+' in order':'')+(bad.length?' · without '+bad.join(', '):''))
    for(const [k,on] of Object.entries(x.lost))add(el,'p',k+' of '+x.shown+' was in order once. Missing or wrong since '+day(on)+'.','tag')
   }if(m.on)add(el,'small','Last read · '+day(m.on))}
   if(m.problem)add(el,'p','Mail domains · '+m.problem,'tag')
   button(add(el,'div','','tools'),'It does not belong to this contract',run(el,said,async()=>{await send(a,false);await again('Taken back. The contract itself did not change.',c.record)}),'quiet')
  }
  const offer=(at,a)=>button(at,'Show what '+a.title+' says',run(at,said,async()=>{await send(a,true);await again('This contract pays for '+a.title+' now, as recorded here.',c.record)}))
  for(const a of c.accounts.free.filter(a=>a.fits))offer(add(box,'div','','tools'),a)
  const other=c.accounts.free.filter(a=>!a.fits)
  if(other.length){const more=add(box,'details');add(more,'summary','It pays for an account that is connected');for(const a of other)offer(more,a)}
 }
 function contractCard(box,c){
  actions(box,[['Edit','Change '+c.name,b=>contractForm(b,c),'primary']])
  add(box,'p',(c.kind==='other'?'':d.contract_kinds[c.kind]+' · ')+c.provider+(c.holder?' · in the name of '+c.holder:''))
  if(c.idle)add(box,'p','It pays for nothing that is still in use.','tag')
  add(box,'p',c.pays.length?(c.kind==='support'?'Covers · ':'Pays for · ')+c.pays.map(p=>p.name||'something that is not there any more').join(', '):'Nobody said yet what it '+(c.kind==='support'?'covers.':'pays for.'));affected(box,c)
  if(c.cost)add(box,'p',money(c.cost.year,c.cost.currency)+' per year · '+money(c.cost.month,c.cost.currency)+' per month'+(c.usage_based?' · plus a part that varies with use':''))
  else if(d.manager||c.amount!=null)add(box,'p',c.amount!=null?money(c.amount,c.currency)+' once'+(c.usage_based?' · plus a part that varies with use':''):c.usage_based?'The cost varies with use.':'No price recorded.')
  for(const x of c.dates)add(box,'p',x.what+(c.renew_months===1&&x.what==='Renews by itself'?' every month, so you can cancel it any month':'')+' · '+when(x.on),away(x.on)<0?'tag':'')
  if(c.responsible)add(box,'p','Responsible · '+c.responsible)
  helpBox(box,c.helps)
  if(c.usage)usageOf(box,c)
  if(c.accounts)accountOf(box,c)
  if(d.manager){
   const facts=[!c.helps&&c.number&&'Contract number '+c.number,!c.helps&&c.customer&&'Customer number '+c.customer,c.payment&&'paid with '+c.payment].filter(Boolean)
   if(facts.length)add(box,'p',facts.join(' · '))
   if(c.note)add(box,'p',c.note)
  }
  for(const [k,t] of [['website','Customer page'],['document','Document']])if(c[k]){const l=add(box,'a',t);l.href=c[k];l.target='_blank';l.rel='noopener noreferrer';box.append(' ')}
  add(box,'small','Last confirmed '+date(c.confirmed))
  if(!d.manager)return
  if(c.goes_on){
   const said=alertIn(box)
   button(box,c.goes_on,run(box,said,async()=>{await api('/owned/contracts/'+c.record+'/keep',{revision:c.revision});const now=(await api('/owned')).contracts.find(x=>x.record===c.record);countTasks();await again('Done, nothing more to do. It goes on until '+measure.day(now.renews_on)+'. Nothing was renewed or paid from here.',c.record)}))
  }
 }
 // One device or one contract has a page of its own, with its name as the title. Back returns to where the person came from.
 if(one){
  remember(place('Inventory',page),'Inventory',page,opened)
  const heading=$('main>h1'),ended=one.state==='ended'
  if(heading){
   heading.textContent=one.name;for(const x of document.querySelectorAll('main>.pages,main>.sides,main>.about'))x.remove()
   if(!$('main>.crumb'))heading.before(button(body,asset?'← All assets':'← All contracts',()=>backToList(asset?'assets':'contracts'),'quiet crumb'))
  }
  if(asset)add(body,'p',[whatIs(one),one.state].filter(Boolean).join(' · '));else if(ended)add(body,'p','Ended','tag')
  return (asset?assetPage:contractCard)(body,one)
 }
 const tidy=add(body,'div')
 if(asset&&d.manager)modelQuestions(add(tidy,'section'),d.models,text=>again(text))
 if(asset&&d.manager)lookupBox(add(tidy,'section'),d.assets,text=>again(text))
 const from=asset&&opened?.uses?opened:null
 if(d.manager)addPanel(body,from?'Add asset for '+from.name:asset?'Add asset':'Add contract',box=>(asset?assetForm:contractForm)(box,undefined,from),{open:!!from})
 if(!asset&&d.manager){
  const sums={};for(const c of all)if(c.state==='active'&&c.cost)sums[c.cost.currency]=(sums[c.cost.currency]||0)+c.cost.year
  if(Object.keys(sums).length)add(body,'p','Fixed cost per year · '+Object.entries(sums).map(([k,v])=>money(v,k)).join(' and ')+(all.some(c=>c.state==='active'&&c.usage_based)?', plus what varies with use':''))
 }
 if(!all.length)return add(body,'p',asset?'No device yet. Add one when it has a price, a warranty or a serial number worth keeping.':'No contract yet. Start with one that a service would stop without, such as a domain name or a mailbox.')
 // The first date that is still to come. One that has passed comes before it, because somebody has to act.
 const dated=r=>{const s=[...r.dates].sort((a,b)=>a.on.localeCompare(b.on)),x=s.find(x=>away(x.on)<0&&x.what!=='Renews by itself')||s.find(x=>away(x.on)>=0);return {next:x?.on||'9999',soon:x&&(r.renew_months===1&&x.what==='Renews by itself'?'Renews every month':{text:x.what+' '+day(x.on),late:away(x.on)<0||away(x.on)<=30&&x.what!=='Renews by itself'})}}
 const spot=placeFacet(inventory.place),upper=t=>t[0].toUpperCase()+t.slice(1)
 const rows=all.map(r=>{
  const words=(asset?[whatIs(r),standsIn(r),r.item&&'used for '+r.uses.at(-1).name,r.state]:[r.provider,r.pays.map(p=>p.name).filter(Boolean).join(', '),r.idle?'pays for nothing':'']).filter(Boolean).join(' · ')
  const lacks=(asset?[['No location',!r.where.length],['No CI behind it',!r.item],['No warranty date',!r.warranty_until],['No serial number',d.manager&&!r.serial],['No price',d.manager&&r.amount==null]]:
   [['Nobody said what it pays for',!r.pays.length],['Pays for nothing in use',r.idle],['No date',!r.dates.length],['No price',d.manager&&r.amount==null&&!r.usage_based]]).filter(([,x])=>x).map(([t])=>t)
  return {id:r.record,name:r.name,r,kind:asset?r.kind:d.contract_kinds[r.kind]||r.kind,state:r.state,where:r.where||[],at:asset&&(r.where?.length?spot.name(r.where[0]):standsIn(r))||'',lacks,changed:r.confirmed,...dated(r),closed:asset?['retired','disposed'].includes(r.state):r.state==='ended',
   text:[r.name,words,r.kind,r.serial,r.supplier,r.number,r.customer,r.responsible,r.note].filter(Boolean).join(' ').toLowerCase()}
 })
 const kind={key:'type',label:'Type',of:r=>[r.kind],name:upper}
 listBar(add(body,'div','','tools listhead'),body,{name:asset?'assets':'contracts',words:asset?['asset','assets']:['contract','contracts'],rows,over:asset?'Retired and disposed':'Ended',
  facets:[kind,...(asset?[spot]:[]),{key:'state',label:'State',all:asset?'Owned':'Running',ends:true,of:r=>[r.state],name:upper},{key:'missing',label:'Something missing',all:'Any',gap:true,of:r=>r.lacks,name:v=>v}],
  groups:[{key:'none',label:'Nothing'},{key:'type',label:'Type',of:r=>r.kind,name:upper},...(asset?[{key:'place',label:'Location',of:r=>r.where[0]||NOWHERE,name:spot.name}]:[])],
  sorts:[{key:'name',label:'Name'},{key:'changed',label:'Last changed',order:lately},{key:'next',label:'Next date',order:(a,b)=>a.next.localeCompare(b.next)},...(asset?[{key:'type',label:'What it is',order:(a,b)=>whatIs(a.r).localeCompare(whatIs(b.r))},{key:'place',label:'Location',order:(a,b)=>!a.at-!b.at||a.at.localeCompare(b.at)}]:[{key:'provider',label:'Provider',order:(a,b)=>a.r.provider.localeCompare(b.r.provider)}])],
  open:r=>show('Inventory',page,r.id),
  columns:asset?[{label:'Asset'},{label:'What it is',sort:'type',facet:'type',cell:({r})=>whatIs(r)},{label:'Location',sort:'place',facet:'place',cell:r=>r.at},{label:'Used for',cell:({r})=>r.item?r.uses.at(-1).name:upper(r.state)},{label:'Next date',sort:'next',cell:r=>r.soon}]:
   [{label:'Contract'},{label:'Provider',sort:'provider',cell:({r})=>r.provider},{label:'Pays for',cell:({r})=>r.idle?{text:'Nothing in use',late:true}:r.pays.map(p=>p.name).filter(Boolean).join(', ')},{label:'Next date',sort:'next',cell:r=>r.soon},
    ...(all.some(c=>c.cost||c.amount!=null)?[{label:'Per year',cell:({r})=>r.cost?{text:money(r.cost.year,r.cost.currency),unit:'per year'}:r.amount!=null?money(r.amount,r.currency)+' once':r.usage_based?'Varies with use':''}]:[])]})
}
// On the page of an item: the devices behind it and the contracts that pay for it.
async function ownedBy(box,id,device){
 let d
 try{d=await api('/owned/item/'+encodeURIComponent(id))}catch(e){return add(box,'p',e.message)}
 if(!box.isConnected)return
 const day=t=>measure.day(t)
 if(device&&!d.devices.length)button(box,'Add the device you own',()=>show('Inventory','Assets',{...device,uses:id}))
 if(!d.devices.length&&!d.earlier.length&&!d.contracts.length)return add(box,'p','No device and no contract recorded. That is fine.')
 for(const a of d.devices)button(box,a.name+' · since '+day(a.since)+(a.updates==='ended'?' · no more updates':a.updates==='security'?' · security updates only':''),()=>show('Inventory','Assets',a.record),'item')
 for(const a of d.earlier)button(box,'Earlier · '+a.name+' · '+day(a.since)+' to '+day(a.until),()=>show('Inventory','Assets',a.record),'item')
 for(const c of d.contracts)button(box,'Paid by · '+c.name+' · '+c.provider+(c.cost?' · '+money(c.cost.year,c.cost.currency)+' per year':'')+(c.usage_based?' · varies with use':'')+(c.shared?' · shared with others':''),()=>show('Inventory','Contracts',c.record),'item')
 for(const c of d.contracts)if(c.support){add(box,'p','If you need help · '+c.provider+(c.over?' · the contract ended on '+day(c.over):''),c.over?'tag':'');helpBox(box,c.support)}
}
