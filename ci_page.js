// The top of the page of a CI: what it hangs on, its key facts, and what only a person can say. The page puts them in order.
// Names under which people open something. A tool may write several into one value.
const webNames=values=>values.flatMap(v=>String(v).split(/,\s*/)).filter((x,i,all)=>/^(https?:\/\/)?[\p{L}\p{N}.-]+(:\d+)?(\/\S*)?$/iu.test(x)&&all.indexOf(x)===i)
function webLink(parent,x,text='',look=''){const a=add(parent,'a',text||x.replace(/^https?:\/\//i,''),look);a.href=/^https?:/i.test(x)?x:'https://'+x;a.target='_blank';a.rel='noreferrer';return a}
// Where people open it. A service has no address of its own, so the programs right below it are asked. More than one is no answer.
function opensAt(d,id,service){
 const at=[id,...(service?Object.values(d.relation).filter(r=>r.active&&r.subject===id&&r.name==='depends-on').map(r=>r.target):[])]
 const all=webNames(at.flatMap(k=>[...Object.entries(d.item[k].resolved||{}).map(([f,v])=>[f,v.value]),...(d.reported?.[k]||[])]).filter(([f,v])=>v&&measure.row(f)?.opens).map(([,v])=>v))
 return all.length===1?all[0]:''
}
// Which software an instance is of. It is said only if its own name does not say it.
const ofProduct=(name,product)=>product&&!name.toLowerCase().includes(product.toLowerCase())?' of '+product:''
// The product of a CI, its instances without this one, and the applications that stand for the product itself.
function kindred(d,id){
 const same=(a,b)=>a.toLowerCase()===b.toLowerCase(),isApp=k=>d.item[k].category==='Application'&&d.item[k].life?.state!=='retired',called=k=>d.item[k].fields?.software||d.item[k].name,all=d.products||{},product=all[id]||(isApp(id)?called(id):'')
 return {product,app:isApp(id),instances:product?Object.keys(all).filter(k=>k!==id&&same(all[k],product)).sort((a,b)=>d.item[a].name.localeCompare(d.item[b].name)):[],apps:product?Object.keys(d.item).filter(k=>k!==id&&isApp(k)&&same(called(k),product)):[]}
}
// What belongs to the product is written down once. The first CI of the same product that has it lends it to the others.
function lentBy(d,id,k){
 if(!measure.row(k)?.of_product)return null
 const {instances,apps}=kindred(d,id),from=[...apps,...instances].find(x=>d.item[x].resolved?.[k]?.value)
 return from?{value:d.item[from].resolved[k].value,name:d.item[from].name,id:from}:null
}
// cdn: those that a content network receives first. Nothing is said where no tool knows.
const addressCount=(n,cdn=[])=>n+(n===1?' web address':' web addresses')+(!cdn.length?'':cdn.length<n?' · '+cdn.length+' through a CDN':' · through a CDN')
// Where there is no room for a box, the addresses are closed until somebody wants them.
function addressFold(parent,values,cdn=[]){
 const names=webNames(values||[]);if(!names.length)return
 if(names.length===1){const row=add(parent,'div','','opens');webLink(row,names[0]);if(cdn.length)add(row,'small',' · CDN');return}
 const el=add(parent,'details','','opens');add(el,'summary',addressCount(names.length,cdn));for(const x of names){const row=add(el,'div');webLink(row,x);if(cdn.length&&cdn.length<names.length&&cdn.includes(x))add(row,'small',' · CDN')}
}
// One line from what stops with it, over the CI, down to what it needs.
// o: what the map does differently. go: where a name leads, head and tail: more about the CI itself. Links without a clear effect stand elsewhere there.
async function hangsOn(box,id,name,states,o={}){
 const list=add(box,'div','','chain'),wait=add(list,'p','Loading…','wait');wait.setAttribute('role','status')
 let up,down;try{[up,down]=await Promise.all(['affects','needs'].map(way=>api('/inventory/layers/'+encodeURIComponent(id)+'?way='+way)))}catch(e){return failed(wait,e)}
 if(!list.isConnected)return
 wait.remove()
 // On another CI a contract stands only when somebody has to decide.
 for(const x of [up,down])for(const l of x.layers)for(const r of l.rows)r.contracts=(r.contracts||[]).filter(c=>c.due)
 const of=(x,effect)=>x.layers.flatMap(l=>l.rows.filter(r=>r.effect===effect)),stops=of(up,'yes'),go=o.go||(r=>show('Inventory','Items',r.item)),open=(into,r,look='quiet')=>button(into,r.name,()=>go(r),look)
 const how=(x,r,below)=>r.path.length===1?(below?name+' '+r.path[0].label+' it':r.path[0].subject===id?name+' '+r.path[0].label+' it':r.path[0].label+' this'):'through '+[...new Set(r.path.flatMap(p=>[p.subject,p.target]))].filter(k=>k!==id&&k!==r.item).map(k=>x.names[k]).join(', ')
 function step(look=''){const el=add(list,'div','','hang '+look);add(el,'i').setAttribute('aria-hidden','true');return add(el,'div')}
 function single(x,r,below,look=''){const el=step(look);el.dataset.item=r.item;open(el,r);add(el,'small',[deviceOf(r.devices),ofProduct(r.name,r.product)&&'instance'+ofProduct(r.name,r.product),how(x,r,below),r.reserve,...(r.plugged||[]).map(portOf)].filter(Boolean).join(' · '));for(const c of r.contracts||[])contractLink(add(el,'small','','waysin'),c);if(o.go)addressFold(el,r.opens,r.cdn)}
 function layer(x,l,below,total){
  const rows=l.rows.filter(r=>r.effect==='yes')
  if(rows.length<2||rows.length<=3&&total<=5)return rows.forEach(r=>single(x,r,below))
  const all=step('many'),el=add(all,'details');all.dataset.items=rows.map(r=>r.item).join(' ');const top=add(add(el,'summary'),'span',l.name+' · '+rows.length);add(top,'small',rows.slice(0,3).map(r=>r.name).join(', ')+(rows.length>3?' and '+(rows.length-3)+' more':''));const due=rows.flatMap(r=>(r.contracts||[]).map(c=>[r,c]));if(due.length)add(top,'small',due.length===1?'Contract of '+due[0][0].name+': '+dueOf(due[0][1]):due.length+' contracts need a decision','due').dataset.due=due.some(([,c])=>c.due==='passed')?'passed':'soon'
  el.ontoggle=()=>{if(el.open&&el.children.length===1)for(const r of rows){const b=open(add(el,'div'),r,'item');b.replaceChildren();b.dataset.item=r.item;add(b,'strong',r.name);add(b,'small',[how(x,r,below),r.reserve,...(r.plugged||[]).map(portOf)].join(' · '));for(const c of r.contracts||[])add(b,'small',c.name+' '+dueOf(c),'due').dataset.due=c.due;states.draw(states.now||new Map())}}
 }
 for(const l of up.layers)layer(up,l,false,stops.length)
 // Enough others do the same work, so these go on.
 for(const r of of(up,'kept'))single(up,r,false,'open')
 if(!o.go)for(const r of of(up,'unclear'))single(up,r,false,'open')
 const me=step('me');add(me,'strong',name);o.head?.(me,up);if(up.devices?.length)deviceLink(add(me,'small','','waysin'),up.devices);for(const c of up.contracts||[])if(o.go||c.due)contractLink(add(me,'small','','waysin'),c)
 if(up.plugged?.length)add(me,'small',up.plugged.map(portOf).join(' · '))
 // The front of a switch: each port in use and what is plugged into it.
 const plugs=up.layers.flatMap(l=>l.rows).flatMap(r=>(r.plugged||[]).filter(p=>p.item===id).map(p=>[p.ports,r])).sort((a,b)=>a[0][0]-b[0][0])
 if(plugs.length){const all=plugs.length>8?add(me,'details'):me;if(all!==me)add(all,'summary','Ports in use · '+plugs.length);const face=add(all,'ul','','face');for(const [n,r] of plugs){const row=add(face,'li');add(row,'span',n.join(', '),'port').setAttribute('aria-label',portWords(n));open(row,r)}}
 add(me,'small',stops.length?'If it stops, '+stops.length+(stops.length===1?' CI stops':' CIs stop')+' with it.':up.note)
 for(const x of [up,down])if(x.later)add(me,'small',x.later)
 for(const e of enoughIn(up,down))add(me,'small',enoughFor(e)).dataset.enough=e.item
 const needs=of(down,'yes');for(const l of [...down.layers])layer(down,l,true,needs.length)
 if(!needs.length)add(me,'small','What it needs itself is not recorded.','block')
 if(o.go){
  addressFold(me,up.opens,up.cdn)
  // On the way in, the outermost first. The drawing has boxes and lines for it.
  const front=of(down,'unclear').filter(r=>{const p=r.path.at(-1);return p.label==='routes to'&&p.subject===r.item}).sort((a,b)=>b.path.length-a.path.length)
  if(front.length){const way=add(me,'small','Reached through','waysin');front.forEach((r,i)=>{if(i)way.append('and');open(way,r)});for(const r of front)for(const c of r.contracts||[])contractLink(add(me,'small','Contract of '+r.name,'waysin'),c)}
 }
 o.tail?.(me);signs(box)
 // How the neighbours are comes from the live reading, a moment later.
 states.draw=all=>{for(const el of list.querySelectorAll('[data-item]')){const n=all.get(el.dataset.item);if(!n)continue;el.parentElement.dataset.state=n.state;el.parentElement.toggleAttribute('data-sure',!!n.sure);let said=el.querySelector('.is');said||=add(el.querySelector('small'),'span','','is');said.textContent=' · '+measure.words(n.says)}
  // A closed line of many says that one of them needs a look.
  for(const el of list.querySelectorAll('[data-items]')){const known=el.dataset.items.split(' ').map(k=>all.get(k)).filter(Boolean),bad=known.filter(n=>!n.calm&&!['working','unknown'].includes(n.state)).sort((a,b)=>WORST.indexOf(a.state)-WORST.indexOf(b.state));if(!known.length)continue
   el.parentElement.dataset.state=bad[0]?.state||(known.length<el.dataset.items.split(' ').length||known.some(n=>n.state!=='working')?'':'working');let said=el.querySelector('summary .is');if(!said){said=add(el.querySelector('summary>span'),'span','','is');said.after(said.previousElementSibling)};said.textContent=bad.length?' · '+bad.length+(bad.length===1?' needs':' need')+' a look':''}}
 states.draw(states.now||new Map())
 // What hangs together already, for a page that lists the rest.
 const sure=[...stops,...needs];return {rows:new Map([[id,up],...[down,up].flatMap(x=>x.layers.flatMap(l=>l.rows)).map(r=>[r.item,r])]),left:down.left,links:new Set([...sure,...of(up,'kept')].flatMap(r=>r.path.map(p=>p.link))),below:[...needs].sort((a,b)=>a.path.length-b.path.length)}
}
// The facts that the class leads with. The model has the list, and a fact without a value is left out.
function keyFacts(card,id,o,lead,where,lent=()=>null){
 const list=add(card,'dl','','facts')
 function draw(told){
  list.replaceChildren()
  if(where?.name){
   const one=add(list,'div');add(one,'dt','Location');const dd=add(one,'dd',where.name)
   if(where.through){const by=add(dd,'small','through ');button(by,where.through,where.open,'quiet')}
  }
  for(const k of lead){
   const v=o.resolved?.[k],rows=told.filter(f=>f.attribute===k),has=v&&v.value!==null&&v.value!==undefined,text=has?measure.apart(k,v.facts.map(f=>f.value))(v.value):[...new Set(factValues(rows))].join(', ')
   const from=!text&&!v?.conflict&&lent(k)
   if(!text&&!v?.conflict&&!from)continue
   const one=add(list,'div');add(one,'dt',measure.label(k));const dd=add(one,'dd')
   const row=measure.row(k),names=(row?.opens||row?.links)&&webNames(from?[from.value]:has?[v.value]:rows.map(f=>f.value))
   if(names?.length){for(const x of names.slice(0,4))webLink(add(dd,'div'),x);if(names.length>4)add(dd,'small','and '+(names.length-4)+' more under All facts')}else dd.append(from?String(from.value):text||'Not decided')
   if(from){const by=add(dd,'small','recorded on ');button(by,from.name,()=>show('Inventory','Items',from.id),'quiet')}
   if(v?.conflict&&!v.decided)add(dd,'span','sources disagree','tag')
  }
  card.hidden=!list.children.length
 }
 draw([]);staticFacts(id,d=>{if(list.isConnected)draw(d.facts)}).catch(()=>{})
}
// The network of its address says where it stands. One press saves exactly what is shown, or says that the recorded place is right.
function whereItStands(line,w,done){
 const send=(text,answer)=>button(line,text,async()=>{for(const b of line.querySelectorAll('button'))b.disabled=true;try{await api('/inventory/where',{items:{[w.item]:w.mark},answer});done()}catch(e){for(const b of line.querySelectorAll('button'))b.disabled=false;let s=line.querySelector('.tag');s||=add(line,'p','','tag');s.setAttribute('role','alert');s.textContent=e.message}})
 send('It is in '+w.place_name,'there');if(w.kind==='other')send(w.here+' is right','right')
}
// The same for many devices at once, on the page of the locations.
async function whereTheyStand(box,done){
 const {places}=await api('/inventory/where');if(!box.isConnected||!places.length)return
 const el=add(box,'article'),rows=[];add(el,'h3','Their network says where they are · '+places.length);add(el,'p','Untick what is wrong. Nothing is saved before you press the button.')
 for(const p of places){const l=add(el,'label','','tick'),t=add(l,'input'),x=add(l,'span');t.type='checkbox';t.checked=p.kind==='new';t.onchange=()=>count();add(x,'strong',p.name+' → '+p.place_name);add(x,'small','Its address belongs to '+p.network_name+(p.kind==='other'?'. Recorded in '+p.here+' until now':''));rows.push([t,p])}
 const said=add(el,'p');said.setAttribute('role','alert')
 const go=button(add(el,'div','','tools'),'',async()=>{go.disabled=true;try{const r=await api('/inventory/where',{items:Object.fromEntries(rows.filter(([t])=>t.checked).map(([,p])=>[p.item,p.mark]))});done(r.saved===1?'1 location is saved.':r.saved+' locations are saved.')}catch(e){said.textContent=e.message;go.disabled=false}})
 const count=()=>{const n=rows.filter(([t])=>t.checked).length;go.textContent='Save '+n;go.disabled=!n};count()
}
// What only a person can say. A calm list, one button for each line, and gone when nothing is missing.
async function stillMissing(card,id,acts){
 const rows=(await api('/inventory/missing/'+encodeURIComponent(id))).filter(r=>acts[r.what])
 if(!card.isConnected)return rows
 card.replaceChildren();card.hidden=!rows.length
 if(rows.length)add(card,'h2','Still missing · '+rows.length)
 for(const r of rows){const line=add(card,'div','','gap'),words=add(line,'span',r.title);add(words,'small',r.says);if(r.where)whereItStands(line,r.where,acts.again);button(line,acts[r.what][0],()=>acts[r.what][1](line,r)).setAttribute('aria-label',acts[r.what][0]+' · '+r.title)}
 return rows
}
