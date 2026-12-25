// The top of the page of a CI: what it hangs on, its key facts, and what only a person can say. The page puts them in order.
// Names under which people open something. A tool may write several into one value.
const webNames=values=>values.flatMap(v=>String(v).split(/,\s*/)).filter((x,i,all)=>/^(https?:\/\/)?[a-z0-9.-]+(:\d+)?(\/\S*)?$/i.test(x)&&all.indexOf(x)===i)
function webLink(parent,x,text='',look=''){const a=add(parent,'a',text||x.replace(/^https?:\/\//i,''),look);a.href=/^https?:/i.test(x)?x:'https://'+x;a.target='_blank';a.rel='noreferrer';return a}
// Where people open it. A service has no address of its own, so the programs right below it are asked. More than one is no answer.
function opensAt(d,id,service){
 const at=[id,...(service?Object.values(d.relation).filter(r=>r.active&&r.subject===id&&r.name==='depends-on').map(r=>r.target):[])]
 const all=webNames(at.flatMap(k=>[...Object.entries(d.item[k].resolved||{}).map(([f,v])=>[f,v.value]),...(d.reported?.[k]||[])]).filter(([f,v])=>v&&measure.row(f)?.opens).map(([,v])=>v))
 return all.length===1?all[0]:''
}
// One line from what stops with it, over the CI, down to what it needs.
// o: what the map does differently. go: where a name leads, head and tail: more about the CI itself. Links without a clear effect stand elsewhere there.
async function hangsOn(box,id,name,states,o={}){
 const list=add(box,'div','','chain'),wait=add(list,'p','Loading…','wait');wait.setAttribute('role','status')
 let up,down;try{[up,down]=await Promise.all(['affects','needs'].map(way=>api('/inventory/layers/'+encodeURIComponent(id)+'?way='+way)))}catch(e){return failed(wait,e)}
 if(!list.isConnected)return
 wait.remove()
 const of=(x,effect)=>x.layers.flatMap(l=>l.rows.filter(r=>r.effect===effect)),stops=of(up,'yes'),go=o.go||(r=>show('Inventory','Items',r.item)),open=(into,r,look='quiet')=>button(into,r.name,()=>go(r),look)
 const how=(x,r,below)=>r.path.length===1?(below?name+' '+r.path[0].label+' it':r.path[0].subject===id?name+' '+r.path[0].label+' it':r.path[0].label+' this'):'through '+[...new Set(r.path.flatMap(p=>[p.subject,p.target]))].filter(k=>k!==id&&k!==r.item).map(k=>x.names[k]).join(', ')
 function step(look=''){const el=add(list,'div','','hang '+look);add(el,'i').setAttribute('aria-hidden','true');return add(el,'div')}
 function single(x,r,below,look=''){const el=step(look);el.dataset.item=r.item;open(el,r);add(el,'small',how(x,r,below))}
 function layer(x,l,below,total){
  const rows=l.rows.filter(r=>r.effect==='yes')
  if(rows.length<2||rows.length<=3&&total<=5)return rows.forEach(r=>single(x,r,below))
  const all=step('many'),el=add(all,'details');all.dataset.items=rows.map(r=>r.item).join(' ');add(el,'summary',l.name+' · '+rows.length+' ');add(el.firstChild,'small',rows.slice(0,3).map(r=>r.name).join(', ')+(rows.length>3?' and '+(rows.length-3)+' more':''))
  el.ontoggle=()=>{if(el.open&&el.children.length===1)for(const r of rows){const b=open(add(el,'div'),r,'item');b.replaceChildren();b.dataset.item=r.item;add(b,'strong',r.name);add(b,'small',how(x,r,below));states.draw(states.now||new Map())}}
 }
 for(const l of up.layers)layer(up,l,false,stops.length)
 if(!o.go)for(const r of of(up,'unclear'))single(up,r,false,'open')
 const me=step('me');add(me,'strong',name);o.head?.(me)
 add(me,'small',stops.length?'If it stops, '+stops.length+(stops.length===1?' CI stops':' CIs stop')+' with it.':up.note)
 const needs=of(down,'yes');for(const l of [...down.layers])layer(down,l,true,needs.length)
 if(!needs.length)add(me,'small','What it needs itself is not recorded.','block')
 o.tail?.(me)
 // How the neighbours are comes from the live reading, a moment later.
 states.draw=all=>{for(const el of list.querySelectorAll('[data-item]')){const n=all.get(el.dataset.item);if(!n)continue;el.parentElement.dataset.state=n.state;el.parentElement.toggleAttribute('data-sure',!!n.sure);let said=el.querySelector('.is');said||=add(el.querySelector('small'),'span','','is');said.classList.toggle('sr',!!n.calm&&!el.parentElement.matches('.me'));said.textContent=' · '+measure.words(n.says)}
  // A closed line of many says that one of them needs a look.
  for(const el of list.querySelectorAll('[data-items]')){const known=el.dataset.items.split(' ').map(k=>all.get(k)).filter(Boolean),bad=known.filter(n=>!n.calm&&!['working','unknown'].includes(n.state)).sort((a,b)=>WORST.indexOf(a.state)-WORST.indexOf(b.state));if(!known.length)continue
   el.parentElement.dataset.state=bad[0]?.state||(known.length<el.dataset.items.split(' ').length||known.some(n=>n.state!=='working')?'':'working');let said=el.querySelector('summary .is');said||=add(el.querySelector('summary'),'span','','is');said.textContent=bad.length?' · '+bad.length+(bad.length===1?' needs':' need')+' a look':''}}
 states.draw(states.now||new Map())
 // What hangs together already, for a page that lists the rest.
 const sure=[...stops,...needs];return {links:new Set(sure.flatMap(r=>r.path.map(p=>p.link))),below:[...needs].sort((a,b)=>a.path.length-b.path.length)}
}
// The facts that the class leads with. The model has the list, and a fact without a value is left out.
function keyFacts(card,id,o,lead,where){
 const list=add(card,'dl','','facts')
 function draw(told){
  list.replaceChildren()
  if(where?.name){
   const one=add(list,'div');add(one,'dt','Location');const dd=add(one,'dd',where.name)
   if(where.through){const by=add(dd,'small','through ');button(by,where.through,where.open,'quiet')}
  }
  for(const k of lead){
   const v=o.resolved?.[k],rows=told.filter(f=>f.attribute===k),has=v&&v.value!==null&&v.value!==undefined,text=has?measure.apart(k,v.facts.map(f=>f.value))(v.value):[...new Set(factValues(rows))].join(', ')
   if(!text&&!v?.conflict)continue
   const one=add(list,'div');add(one,'dt',measure.label(k));const dd=add(one,'dd')
   const names=measure.row(k)?.opens&&webNames(has?[v.value]:rows.map(f=>f.value))
   if(names?.length){for(const x of names.slice(0,4))webLink(add(dd,'div'),x);if(names.length>4)add(dd,'small','and '+(names.length-4)+' more under All facts')}else dd.append(text||'Not decided')
   if(v?.conflict&&!v.decided)add(dd,'span','sources disagree','tag')
  }
  card.hidden=!list.children.length
 }
 draw([]);staticFacts(id,d=>{if(list.isConnected)draw(d.facts)}).catch(()=>{})
}
// What only a person can say. A calm list, one button for each line, and gone when nothing is missing.
async function stillMissing(card,id,acts){
 const rows=(await api('/inventory/missing/'+encodeURIComponent(id))).filter(r=>acts[r.what])
 if(!card.isConnected)return rows
 card.replaceChildren();card.hidden=!rows.length
 if(rows.length)add(card,'h2','Still missing · '+rows.length)
 for(const r of rows){const line=add(card,'div','','gap'),words=add(line,'span',r.title);add(words,'small',r.says);button(line,acts[r.what][0],()=>acts[r.what][1](line,r)).setAttribute('aria-label',acts[r.what][0]+' · '+r.title)}
 return rows
}
