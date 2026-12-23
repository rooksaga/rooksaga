// Which copies exist, where they end up and whether anybody tried to bring one back.
const COPIED={machine:'Whole machine',export:'Its own export',database:'Database',files:'Files'},OFTEN=[[24,'Every day'],[168,'Every week'],[12,'Twice a day'],[1,'Every hour'],[720,'Every 30 days']]
const COPYSAYS={proven:['Has a tested copy','good'],planned:['Has a copy, never tried','tag'],weak:['Has a copy with a weakness','bad'],gap:['No copy','bad'],'on purpose':['No copy, on purpose',''],'not needed':['Needs none','']}
async function backupsView(root,inventory,opened='',note=''){
 const message=add(root,'p',note,'good'),body=add(root,'section');message.setAttribute('role','status')
 let d;try{d=await api('/backups')}catch(e){message.textContent=e.message;return}
 if(!root.isConnected)return
 const again=text=>{root.replaceChildren();return backupsView(root,inventory,'',text)}
 const items=Object.entries(inventory.item).filter(([,o])=>o.life?.state!=='retired').map(([id,o])=>[id,o.name+' · '+inventory.class[o.category].name]).sort((a,b)=>a[1].localeCompare(b[1]))
 const alertIn=box=>{const p=add(box,'p');p.setAttribute('role','alert');return p}
 const choose=(box,label,options,value='')=>{const el=add(add(box,'label',label),'select');for(const [v,t] of options)add(el,'option',t).value=v;el.value=value;return el}
 const type=(box,label,kind,value='')=>{const el=add(add(box,'label',label),'input');el.type=kind;el.value=value??'';return el}
 const run=(box,said,work)=>async()=>{const all=[...box.querySelectorAll('button')];for(const b of all)b.disabled=true;said.textContent='';try{await work()}catch(e){said.textContent=e.message;for(const b of all)b.disabled=false}}
 const ruleSays=r=>['every '+r.every.replace(/^1 /,''),r.keep_days?'kept '+r.keep_days+' days':'',r.test_months?'tried again every '+r.test_months+' months':''].filter(Boolean).join(' · ')
 // One rule for many plans. Who follows it is shown before anything changes.
 function ruleForm(box,r){
  const name=type(box,'Name','text',r.name);name.maxLength=80;name.placeholder='Every night, 30 days'
  const often=OFTEN.some(([h])=>h===r.hours)||!r.hours?OFTEN:[...OFTEN,[r.hours,'Every '+r.every.replace(/^1 /,'')]],hours=choose(box,'How often',often,r.hours||24)
  const keep=type(box,'Kept for how many days','number',r.keep_days);keep.min=1
  const test=choose(box,'Try to bring it back',[[0,'No reminder'],[6,'Every 6 months'],[12,'Once a year'],[24,'Every 2 years']],r.test_months||0)
  const plans=r.plans||[]
  if(r.record){add(box,'p',plans.length?'This also changes '+plans.length+(plans.length===1?' plan:':' plans:'):'No plan follows it.',plans.length?'tag':'');for(const p of plans)add(box,'p',p.title)}
  const reason=type(box,'Why?','text',r.record?'':'We agreed on it');reason.maxLength=1000
  const said=alertIn(box),row=add(box,'div','','tools')
  const send=active=>run(box,said,async()=>{
   if(!name.value.trim())throw Error('Give the rule a name.')
   if(!reason.value.trim())throw Error('Say why.')
   await api('/backups/rules',{record:r.record||null,revision:r.revision||0,name:name.value,hours:+hours.value,keep_days:keep.value?+keep.value:null,test_months:+test.value,reason:reason.value,active,seen:plans.map(p=>p.record)})
   await again(active?'Saved.':'The rule has ended.')
  })
  button(row,r.record?'Save changes':'Save rule',send(true),'primary')
  if(r.record&&!plans.length)button(row,'End this rule',send(false))
 }
 // `p` is a saved plan, or what is known already about a new one.
 function form(box,p){
  const kind=choose(box,'What is copied',[['one','One item'],['all','Everything that runs on a host']],p.group?'all':'one')
  const target=choose(box,'Which one',[['','Choose …'],...items],p.target||''),what=choose(box,'Kind of copy',Object.entries(COPIED),p.what||'machine')
  const help=add(box,'small')
  const store=choose(box,'Where the copy goes',[['','Choose …'],...items],p.store||'')
  add(box,'small','The place is an item too. If it is missing here, add it to the inventory first. If that place is copied again, make a plan for it as well, then the way is followed.')
  const often=OFTEN.some(([h])=>h===p.hours)||!p.hours?OFTEN:[...OFTEN,[p.hours,'Every '+p.every.replace(/^1 /,'')]],hours=choose(box,'How often',often,p.hours||24)
  const rules=d.rules||[],rule=choose(box,'Rule',[['','Only for this plan'],...rules.map(r=>[r.record,r.name])],p.rule||'')
  rule.parentElement.hidden=!rules.length
  const more=add(box,'details','','invbox');add(more,'summary','More · all of it is optional')
  const keep=type(more,'Kept for how many days','number',p.keep_days);keep.min=1
  const test=choose(more,'Try to bring it back',[[0,'No reminder'],[6,'Every 6 months'],[12,'Once a year'],[24,'Every 2 years']],p.test_months||0)
  const byRule=add(box,'small');rule.parentElement.after(byRule)
  const follow=()=>{const r=rules.find(x=>x.record===rule.value);for(const el of [hours,keep,test])el.parentElement.hidden=!!r;byRule.textContent=r?ruleSays(r)+'. Change the rule to change this.':''}
  rule.onchange=follow;follow()
  const key=choose(more,'Key or password of the copy',[['','Not known'],['none','It has none'],['elsewhere','Kept somewhere else too'],['only here','Only on the item itself']],p.key||'')
  add(more,'small','Never enter the key here, only where it is kept.')
  const docs=choose(more,'Article that explains the way back',[['','None chosen'],...(d.articles||[])],p.article||'')
  const left=add(box,'div'),exceptions=new Map((p.exceptions||[]).map(x=>[x.item,x.reason]))
  function group(){
   left.replaceChildren();help.textContent=({machine:'Brings everything back as it was, on a similar host.',export:'Brings data and settings back into a fresh installation.',database:'Brings the data back. The software has to be there first.',files:'Brings single files back.'})[what.value]
   if(kind.value!=='all'||!target.value)return
   const on=Object.values(inventory.relation).filter(r=>r.active&&r.name==='runs-on'&&r.target===target.value&&inventory.item[r.subject]?.life?.state!=='retired').map(r=>r.subject)
   add(left,'p',on.length?on.length+(on.length===1?' machine runs':' machines run')+' on it. New ones are covered too.':'Nothing runs on it yet.')
   if(!on.length)return
   const box=add(left,'details','','invbox');add(box,'summary','Leave some out');box.open=exceptions.size>0
   for(const id of on){const line=add(box,'label','','tick'),tick=add(line,'input'),why=document.createElement('input');tick.type='checkbox';tick.checked=exceptions.has(id);add(line,'span',inventory.item[id].name)
    why.placeholder='Why is it not copied?';why.setAttribute('aria-label','Why '+inventory.item[id].name+' is not copied');why.value=exceptions.get(id)||'';why.hidden=!tick.checked;why.maxLength=300;box.append(why)
    tick.onchange=()=>{why.hidden=!tick.checked;if(tick.checked)exceptions.set(id,why.value);else exceptions.delete(id)};why.oninput=()=>exceptions.set(id,why.value)}
  }
  kind.onchange=target.onchange=()=>{exceptions.clear();group()};what.onchange=group;group()
  const reason=type(box,'How do you know?','text',p.record?'':'I set it up');reason.maxLength=1000
  const said=alertIn(box),row=add(box,'div','','tools')
  const send=active=>run(box,said,async()=>{
   if(active&&(!target.value||!store.value))throw Error('Choose what is copied and where to.')
   if(!reason.value.trim())throw Error('Say how you know this.')
   if([...exceptions.values()].some(x=>!x.trim()))throw Error('Say why each one is left out.')
   await api('/backups',{record:p.record||null,revision:p.revision||0,reason:reason.value,target:target.value,group:kind.value==='all',what:what.value,store:store.value,hours:+hours.value,keep_days:keep.value?+keep.value:null,test_months:+test.value,key:key.value,article:docs.value,rule:rule.value,exceptions:[...exceptions].map(([item,reason])=>({item,reason})),active})
   await again(active?'Saved.':'The plan has ended.')
  })
  button(row,p.record?'Save changes':'Save plan',send(true),'primary')
  if(p.record)button(row,'This copy is not made any more',send(false))
  return box
 }
 const count=(...s)=>d.items.filter(i=>s.includes(i.status)).length,known=count('proven','planned','weak','gap')
 add(body,'p','Rooksaga copies nothing itself. It shows which copies should exist, follows them to their place, and says what one failure would take.')
 add(body,'p',known?count('proven')+' tried and fine · '+count('planned')+' with a copy, never tried · '+count('weak')+' with a weakness · '+count('gap')+' without a copy':'Nothing here needs a copy yet.',count('gap','weak')?'tag':'good')
 let open
 const fresh=add(body,'article');fresh.hidden=true
 function start(p,make=form,title=p.record?'Change a plan':'New plan'){fresh.replaceChildren();fresh.hidden=false;add(fresh,'h2',title);make(fresh,p);button(fresh,'Cancel',()=>{fresh.hidden=true});fresh.scrollIntoView({block:'start'})}
 if(d.manager)button(add(body,'div','','tools'),'Add a plan',()=>start({}),d.without.length?'':'primary')
 if(d.without.length){
  add(body,'h2','Without a copy')
  for(const g of d.without){
   const el=add(body,'article');add(el,'strong',g.host?g.items.length+(g.items.length===1?' machine':' machines')+' on '+g.name:g.items.length+(g.items.length===1?' item':' items'))
   add(el,'p',g.items.slice(0,8).map(i=>inventory.item[i]?.name).join(', ')+(g.items.length>8?' and '+(g.items.length-8)+' more':''))
   if(d.manager)button(add(el,'div','','tools'),g.host?'One plan for all of them':'Add a plan',()=>start(g.host?{target:g.host,group:true}:{target:g.items[0]}),'primary')
   add(el,'small','Is no copy needed? Say so under Care on the item, with a reason. Then it is not listed here.')
  }
 }
 const weak=d.items.filter(i=>i.status==='weak')
 if(weak.length){add(body,'h2','With a weakness');for(const i of weak){const b=button(body,'',()=>show('Inventory','Items',i.item),'item');add(b,'strong',i.name);add(b,'small',i.said[0])}}
 if(d.manager&&d.plans.length||d.rules?.length){
  const box=add(body,'details','','invbox');add(box,'summary','Rules · '+(d.rules||[]).length)
  add(box,'p','A rule says how often, how long and how often it is tried. Many plans can follow the same one.')
  for(const r of d.rules||[]){const el=add(box,'article');add(el,'strong',r.name);add(el,'p',ruleSays(r)+' · '+r.plans.length+(r.plans.length===1?' plan':' plans'));if(d.manager)button(add(el,'div','','tools'),'Change',()=>start(r,ruleForm,'Change a rule'))}
  if(d.manager)button(add(box,'div','','tools'),'Add a rule',()=>start({},ruleForm,'New rule'))
 }
 if(d.plans.length)add(body,'h2','Plans')
 for(const p of d.plans){
  const el=add(body,'article');add(el,'strong',p.title)
  add(el,'p',[p.rule_name?'Rule “'+p.rule_name+'”':'','every '+p.every.replace(/^1 /,''),p.keep_days?'kept '+p.keep_days+' days':'',p.group?p.members+(p.members===1?' machine':' machines')+(p.exceptions.length?', '+p.exceptions.length+' left out':''):''].filter(Boolean).join(' · '))
  const last=p.tests[0];add(el,'p',last?(last.worked?'Brought back on ':'Failed on ')+measure.date(last.on+'T12:00:00').split(',')[0]+' · '+last.item+(last.minutes!=null?' · '+last.minutes+' minutes':'')+(last.note?' · '+last.note:''):'Nobody has tried to bring it back yet.',last?(last.worked?'good':'bad'):'tag')
  const row=add(el,'div','','tools');if(d.manager)button(row,'Change',()=>start(p))
  if(d.can_test)button(row,'I tried to bring it back',()=>{
   if(el.querySelector('form'))return
   const f=add(el,'form');f.onsubmit=e=>e.preventDefault()
   const members=p.group?Object.values(inventory.relation).filter(r=>r.active&&r.name==='runs-on'&&r.target===p.target&&!p.exceptions.some(x=>x.item===r.subject)).map(r=>[r.subject,inventory.item[r.subject].name]):[[p.target,inventory.item[p.target]?.name]]
   const item=choose(f,'What came back',members,members[0]?.[0]),on=type(f,'When','date',new Date().toISOString().slice(0,10)),worked=choose(f,'Did it work',[['yes','Yes'],['no','No']],'yes'),minutes=type(f,'Minutes until it was usable, if you know','number'),text=type(f,'What to remember','text');text.maxLength=1000
   const said=alertIn(f);button(f,'Save',run(f,said,async()=>{if(!on.value)throw Error('Choose the day.');await api('/backups/tested',{record:p.record,item:item.value,tested_on:on.value,worked:worked.value==='yes',minutes:minutes.value?+minutes.value:null,note:text.value});await again(worked.value==='yes'?'Thank you. This copy is proven now.':'Noted. It counts as a weakness until it works.')}),'primary');item.focus()
  })
  if(p.record===opened){open=el;el.classList.add('chosen')}
 }
 if(open)requestAnimationFrame(()=>open.scrollIntoView({block:'center'}))
}
// Copies of one item, for its page.
async function copiesOf(box,id){
 let d;try{d=await api('/backups/item/'+encodeURIComponent(id))}catch(e){add(box,'p',e.message);return}
 if(!box.isConnected||!d.status)return
 const [text,cls]=COPYSAYS[d.status];add(box,'p',text,cls)
 for(const s of d.said)add(box,'p',s.text,s.level==='gap'?'bad':'')
 for(const c of d.copies){const b=button(box,'',()=>show('Inventory','Items',c.store),'item');add(b,'strong',(c.again?'Copied again · ':'')+c.what+' → '+c.name);add(b,'small',(c.inside?'Inside the copy of '+c.inside+' · ':'')+'at most '+c.old+' old · '+c.helps)}
 if(d.last)add(box,'small',(d.last.worked?'Brought back':'Tried')+(d.last.same?'':', as '+d.last.item)+' on '+measure.date(d.last.on+'T12:00:00').split(',')[0]+(d.last.minutes!=null?' in '+d.last.minutes+' minutes':''))
 if(d.manager&&d.status!=='not needed')button(box,d.status==='gap'?'Say how it is copied':'All copies',()=>show('Inventory','Backups'))
}
