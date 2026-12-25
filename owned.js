// Things we own, contracts we pay for, and what ends soon. The item stays when its device is replaced.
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
 function assetCard(box,a){
  actions(box,[['Edit','Change '+a.name,b=>assetForm(b,a),'primary'],...(['retired','disposed'].includes(a.state)?[]:[...(a.item?[]:[['Create its CI','Create the CI of '+a.name,b=>ciForm(b,a)]]),[a.item?'Replace or end its use':'Use it for a CI',a.item?'Replace '+a.name+' or end its use':'Use '+a.name+' for a CI',b=>useForms(b,a)]]),...(a.model?[['Add another of this model','Add another '+[a.maker,a.called].filter(Boolean).join(' '),b=>assetForm(b,undefined,undefined,{kind:a.kind,maker:a.maker,model:a.called})]]:[])])
  add(box,'p',[a.kind,a.quantity>1?a.quantity+' pieces':'',[a.maker,a.called].filter(Boolean).join(' '),a.place_name].filter(Boolean).join(' · '))
  if(a.called!==a.model){
   const p=add(box,'p','Entered as “'+a.model+'” '),said=alertIn(box)
   if(d.manager)button(p,'It is not '+a.called,run(p,said,async()=>{await api('/owned/models',{maker:a.maker,model:a.model,name:null});await again(a.model+' has its own name again.',a.record)}))
  }
  if(a.clues?.length)add(box,'p',(a.maker&&!a.model?'The model is not recorded. ':'')+'Your tools say · '+clue(a.clues))
  const whole=d.assets.find(x=>x.record===a.part_of),parts=d.assets.filter(x=>x.part_of===a.record)
  if(whole)add(box,'p','Part of · '+whole.name)
  if(parts.length)add(box,'p','Parts · '+names(parts))
  if(a.item){const row=add(box,'div','','tools');button(row,'Is the device for '+a.uses.at(-1).name,()=>show('Inventory','Items',a.item));affected(box,a)}
  if(a.responsible)add(box,'p','Responsible · '+a.responsible)
  for(const x of a.dates)add(box,'p',x.what+' · '+when(x.on)+(x.what==='Warranty ends'&&a.warranty_from?' · according to '+a.warranty_from:''),away(x.on)<0?'tag':'')
  if(a.updates&&!['retired','disposed'].includes(a.state)){
   const p=add(box,'p',{full:'Gets all updates',security:'Gets security updates only',ended:'Gets no more updates. New security holes stay open.'}[a.updates]+' · checked '+day(a.updates_checked),a.updates==='ended'?'tag':'')
   if(a.updates_from){p.append(' · ');const l=add(p,'a','Page of the maker');l.href=a.updates_from;l.target='_blank';l.rel='noopener noreferrer'}
   if(d.manager){const said=alertIn(box);button(add(box,'div','','tools'),'Still true, I looked today',run(box,said,async()=>{await api('/owned/assets/'+a.record+'/checked',{revision:a.revision});await again('Noted for '+a.name+'.',a.record)}))}
  }
  if(!d.manager&&a.amount!=null)add(box,'p',money(a.amount,a.currency))
  if(d.manager){
   const facts=[a.serial&&'Serial number '+a.serial,a.bought_on&&'bought '+day(a.bought_on),a.supplier&&'from '+a.supplier,a.amount!=null&&money(a.amount,a.currency)].filter(Boolean)
   if(facts.length)add(box,'p',facts.join(' · '))
  if(a.look_up){
   const row=add(box,'div','','tools'),told=add(box,'small');told.setAttribute('role','status')
   button(row,'Look it up at '+a.maker,async()=>{
    // Copied first, because the new page takes the focus. It learns nothing about this one.
    const copied=navigator.clipboard?.writeText(a.serial)||Promise.reject();window.open(a.look_up,'_blank','noopener,noreferrer')
    try{await copied;told.textContent='The serial number is copied. Paste it there. Then enter model and warranty under “Edit”, with “Maker” as the source.'}
    catch{told.textContent='Enter the serial number there. Copying was not possible.'}
   })
  }
   if(a.note)add(box,'p',a.note)
   if(a.receipt){const l=add(box,'a','Receipt');l.href=a.receipt;l.target='_blank';l.rel='noopener noreferrer'}
  }
  if(a.uses.length>1||a.uses.length&&!a.item){
   const past=fold(box,'Earlier use')
   for(const u of a.uses)add(past,'p',day(u.since)+' · '+(u.name?'used for '+u.name:'use ended'))
  }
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
 function contractCard(box,c){
  actions(box,[['Edit','Change '+c.name,b=>contractForm(b,c),'primary']])
  add(box,'p',(c.kind==='other'?'':d.contract_kinds[c.kind]+' · ')+c.provider+(c.holder?' · in the name of '+c.holder:''))
  if(c.idle)add(box,'p','It pays for nothing that is still in use.','tag')
  add(box,'p',c.pays.length?(c.kind==='support'?'Covers · ':'Pays for · ')+c.pays.map(p=>p.name||'something that is not there any more').join(', '):'Nobody said yet what it '+(c.kind==='support'?'covers.':'pays for.'));affected(box,c)
  if(c.cost)add(box,'p',money(c.cost.year,c.cost.currency)+' per year · '+money(c.cost.month,c.cost.currency)+' per month'+(c.usage_based?' · plus a part that varies with use':''))
  else if(d.manager||c.amount!=null)add(box,'p',c.amount!=null?money(c.amount,c.currency)+' once'+(c.usage_based?' · plus a part that varies with use':''):c.usage_based?'The cost varies with use.':'No price recorded.')
  for(const x of c.dates)add(box,'p',x.what+' · '+when(x.on),away(x.on)<0?'tag':'')
  if(c.responsible)add(box,'p','Responsible · '+c.responsible)
  helpBox(box,c.helps)
  if(c.usage)usageOf(box,c)
  if(d.manager){
   const facts=[!c.helps&&c.number&&'Contract number '+c.number,!c.helps&&c.customer&&'Customer number '+c.customer,c.payment&&'paid with '+c.payment].filter(Boolean)
   if(facts.length)add(box,'p',facts.join(' · '))
   if(c.note)add(box,'p',c.note)
  }
  for(const [k,t] of [['website','Customer page'],['document','Document']])if(c[k]){const l=add(box,'a',t);l.href=c[k];l.target='_blank';l.rel='noopener noreferrer';box.append(' ')}
  add(box,'small','Last confirmed '+date(c.confirmed))
  if(!d.manager)return
  if(c.state==='active'&&c.renews_on&&c.renew_months){
   const said=alertIn(box)
   button(box,'It goes on for another '+d.periods[c.renew_months],run(box,said,async()=>{await api('/owned/contracts/'+c.record+'/keep',{revision:c.revision});await again('The next renewal moved. Nothing was renewed or paid from here.',c.record)}))
  }
 }
 // Somebody who comes for one device finds it at the top. What to tidy up in all of them stands below.
 const tidy=document.createElement('div');if(!opened)body.append(tidy)
 if(asset&&d.manager)modelQuestions(add(tidy,'section'),d.models,text=>again(text))
 if(asset&&d.manager)lookupBox(add(tidy,'section'),d.assets,text=>again(text))
 const from=asset&&opened?.uses?opened:null
 if(d.manager)addPanel(body,from?'Add asset for '+from.name:asset?'Add asset':'Add contract',box=>(asset?assetForm:contractForm)(box,undefined,from),{open:!!from})
 if(!asset&&d.manager){
  const sums={};for(const c of all)if(c.state==='active'&&c.cost)sums[c.cost.currency]=(sums[c.cost.currency]||0)+c.cost.year
  if(Object.keys(sums).length)add(body,'p','Fixed cost per year · '+Object.entries(sums).map(([k,v])=>money(v,k)).join(' and ')+(all.some(c=>c.state==='active'&&c.usage_based)?', plus what varies with use':''))
 }
 const closed=r=>asset?['retired','disposed'].includes(r.state):r.state==='ended',query=input(body,'Search')
 const list=add(body,'section'),old=all.filter(closed)
 const card=(box,r)=>{
  const el=fold(box,r.name+' · '+(asset?r.state:r.provider+(r.state==='ended'?' · ended':r.idle?' · pays for nothing':'')),r.record===opened)
  ;(asset?assetCard:contractCard)(el,r)
  if(r.record===opened)requestAnimationFrame(()=>el.scrollIntoView())
 }
 for(const r of all.filter(r=>!closed(r)))card(list,r)
 if(!all.length)add(list,'p',asset?'No device yet. Add one when it has a price, a warranty or a serial number worth keeping.':'No contract yet. Start with one that a service would stop without, such as a domain name or a mailbox.')
 if(old.length){const box=fold(list,(asset?'Retired and disposed':'Ended')+' · '+old.length,old.some(r=>r.record===opened));for(const r of old)card(box,r)}
 query.oninput=()=>{const q=query.value.trim().toLowerCase();for(const el of list.children)el.hidden=!!q&&!el.textContent.toLowerCase().includes(q)}
 if(opened)body.append(tidy)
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
