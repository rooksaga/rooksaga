// The map in Map → Explore. It shows the existing graph and never works out impact itself.
const PAGE=8,COLUMN=330,ROW=72,WIDTH=210
let mapState=null,mapLive=null

// Which records and connections are on the map. A record appears once, however many ways lead to it.
function mapModel(nodes,edges,s){
 const usable=edges.filter(e=>nodes[e.source]&&nodes[e.target]&&(!s.relation||e.relation===s.relation))
 const touching=new Map()
 function touch(key,other,e,out){
  if(s.direction==='out'&&!out||s.direction==='in'&&out)return
  if(!touching.has(key))touching.set(key,[])
  touching.get(key).push({other,e,out})
 }
 for(const e of usable){touch(e.source,e.target,e,true);touch(e.target,e.source,e,false)}
 const near=key=>[...new Set((touching.get(key)||[]).map(x=>x.other))]
  // The class stands in each box already, so as a neighbour it comes last.
  .sort((a,b)=>(nodes[a].kind==='class')-(nodes[b].kind==='class')||nodes[a].name.localeCompare(nodes[b].name)||a.localeCompare(b))
 const open=new Set(s.open),seen=new Set([s.centre]),queue=[s.centre],parent={},grouped=[]
 for(const key of queue){
  if(!open.has(key))continue
  const all=near(key)
  for(const other of all.slice(0,s.limit[key]||PAGE))if(!seen.has(other)){
   seen.add(other);queue.push(other)
   parent[other]={key,out:touching.get(key).some(x=>x.other===other&&x.out)}
  }
  grouped.push([key,all])
 }
 const more=grouped.map(([key,all])=>({key,hidden:all.filter(k=>!seen.has(k)).length})).filter(x=>x.hidden)
 const drawn=new Set()
 for(const key of queue)if(open.has(key))for(const x of touching.get(key)||[])if(seen.has(x.other))drawn.add(x.e)
 return {keys:queue,parent,more,edges:[...drawn],near}
}
// Records already on the map stay where they are. Only new ones look for a free place.
function mapPlaces(model,s){
 const placed={},taken=[]
 const free=(x,y)=>!taken.some(([a,b])=>Math.abs(a-x)<WIDTH+30&&Math.abs(b-y)<ROW-8)
 const put=(key,p)=>{placed[key]=p;taken.push(p)}
 function near([px,py],side){
  for(let column=0;;column++){
   const x=px+side*COLUMN*(column+1)
   for(let i=0;i<=20;i++){
    const y=py+(i%2?1:-1)*Math.ceil(i/2)*ROW
    if(free(x,y))return [x,y]
   }
  }
 }
 const before=new Set(s.last||[])
 for(const key of [...model.keys].sort((a,b)=>before.has(b)-before.has(a)))
  if(s.pos[key]&&free(...s.pos[key]))put(key,s.pos[key])
 for(const key of model.keys){
  if(placed[key])continue
  const from=model.parent[key]
  if(!from){put(key,free(0,0)?[0,0]:near([0,0],1));continue}
  const origin=placed[from.key]||[0,0],centre=placed[s.centre]||[0,0]
  put(key,near(origin,Math.sign(origin[0]-centre[0])||(from.out?1:-1)))
 }
 const more=model.more.map(m=>{
  const origin=placed[m.key],children=model.keys.filter(k=>model.parent[k]?.key===m.key)
  const last=children.length?placed[children.reduce((a,b)=>placed[a][1]>placed[b][1]?a:b)]:[origin[0]+COLUMN,origin[1]-ROW]
  let [x,y]=last
  do y+=ROW;while(!free(x,y))
  taken.push([x,y])
  return {...m,at:[x,y]}
 })
 return {placed,more}
}
// On a phone or in a small window there is room for one column. What needs the centre stands above it, what it needs stands below, each step a little further in.
const STEP=78,INDENT=22
function mapColumn(model,s){
 const placed={},more=[],children={}
 for(const key of model.keys){const p=model.parent[key];if(p)(children[p.key]||=[]).push(key)}
 const hidden=Object.fromEntries(model.more.map(m=>[m.key,m]))
 placed[s.centre]=[0,0]
 for(const side of [1,-1]){
  let y=0
  const walk=(key,depth)=>{
   for(const k of children[key]||[]){
    if(key===s.centre&&(model.parent[k].out?1:-1)!==side)continue
    placed[k]=[depth*INDENT,y+=side*STEP];walk(k,depth+1)
   }
   if(hidden[key]&&(key!==s.centre||side===1))more.push({...hidden[key],at:[depth*INDENT,y+=side*STEP]})
  }
  walk(s.centre,1)
 }
 return {placed,more}
}
// Short stable fingerprints: for links that must not carry names, and to notice changed records.
function fingerprint(text){
 let a=0x811c9dc5,b=0x01000193
 for(let i=0;i<text.length;i++){
  a=Math.imul(a^text.charCodeAt(i),0x01000193)
  b=Math.imul(b^text.charCodeAt(i),0x85ebca6b)
 }
 return (a>>>0).toString(16).padStart(8,'0')+(b>>>0).toString(16).padStart(8,'0')
}
const nodeToken=key=>/^[a-z]+:[0-9a-f-]{32,64}$/.test(key)?key:'h'+fingerprint(key)
const selectionToken=x=>x.type==='node'?nodeToken(x.id):'e'+fingerprint(x.id)
const freshState=centre=>({centre,open:[centre],limit:{},pos:{},last:[],selected:null,direction:'',relation:'',view:null,seen:{},changed:[]})

function mapExplorer(body,g,requested,parts){
 // What a source said stands with the fact it belongs to. As a box of its own it would hide what depends on what.
 const nodes=Object.fromEntries(Object.entries(g.nodes).filter(([,n])=>n.kind!=='Observation')),edges=g.edges.filter(e=>nodes[e.source]&&nodes[e.target])
 const name=k=>nodes[k]?.name||'Unavailable record'
 const label=k=>typeName(g,nodes[k])+' · '+name(k)
 const keys=Object.keys(nodes).sort((a,b)=>label(a).localeCompare(label(b)))
 const start=()=>keys.find(k=>nodes[k].service&&!nodes[k].parent_service&&nodes[k].active!==false)||keys[0]
 const signatures={}
 for(const k of keys)signatures[k]=[JSON.stringify(nodes[k])]
 for(const e of edges)for(const k of [e.source,e.target])
  signatures[k]?.push(JSON.stringify([e.source,e.relation,e.target,e.reason,e.evidence,e.until,e.review?.stale,e.stale]))
 for(const k of keys)signatures[k]=fingerprint(signatures[k].sort().join())
 const root=add(body,'section');document.body.classList.add('wide')
 if(!keys.some(k=>!k.startsWith('class:'))){nothing(root,'The map draws what you record. Add a service and what it needs, then you see here what depends on what.','Open the inventory',()=>show('Inventory'));return}
 const filterRow=add(root,'div','','maprow'),tools=add(filterRow,'div','','tools maptools')
 const sign=(parent,text,label,action)=>{const b=button(parent,text,action,'sign');b.title=label;b.setAttribute('aria-label',label);return b}
 const back=sign(tools,'←','Back',()=>history.back())
 sign(tools,'→','Forward',()=>history.forward())
 const again=button(tools,'Reset map',reset)
 const refresh=button(tools,'Refresh',reload)
 refresh.dataset.pick='tool:refresh'
 const notice=add(root,'p','','tag')
 notice.setAttribute('role','status')
 const filters=add(filterRow,'div','','mapfilters')
 let into=filters
 const search=add(add(filters,'label','Find a record'),'input')
 search.type='search';search.placeholder='Name or class'
 const results=add(root,'div','','panel results')
 results.hidden=true
 function choice(title,values){
  const el=add(add(into,'label',title),'select')
  el.setAttribute('aria-label',title)
  for(const [value,text] of values)add(el,'option',text).value=value
  return el
 }
 const picker=choice('In the centre',keys.map(k=>[k,label(k)]))
 // Rarely needed. What is switched on stays visible in the line.
 const more=add(filterRow,'details','','mapmore'),moreText=add(more,'summary','Filter');into=add(more,'div','','mapfilters')
 const direction=choice('Direction',[['','Both directions'],['out','Outgoing only'],['in','Incoming only']])
 const relation=choice('Relationship',[['','All relationships'],...[...new Set(edges.map(e=>e.relation))].sort().map(r=>[r,r])])
 // On a phone the way back and the search stay in sight, everything else is behind one line, so that the map has the room.
 if(matchMedia('(max-width:900px)').matches)into.append(picker.parentElement)
 const ways=add(root,'details','','ways'),waysText=add(ways,'summary'),waysList=add(ways,'dl','','factlist');ways.hidden=true
 const split=add(root,'div','','explore'),main=add(split,'div','','grow chartbox')
 const drawer=detailPanel(split,g,{close,select:x=>x.type==='node'&&nodes[x.id]?visit(x.id):choose(x),node:actions})
 function svg(parent,tag,attributes={},text){
  const el=document.createElementNS('http://www.w3.org/2000/svg',tag)
  for(const [k,v] of Object.entries(attributes))el.setAttribute(k,v)
  if(text!==undefined)el.textContent=text
  parent.append(el)
  return el
 }
 const slim=matchMedia('(max-width:900px)')
 const chart=svg(main,'svg',{class:'map',role:'group',tabindex:0,'aria-label':'Service map. Arrow keys move the view, plus and minus zoom, 0 fits everything.'})
 const marker=svg(svg(chart,'defs'),'marker',{id:'arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:8,markerHeight:8,orient:'auto-start-reverse'})
 svg(marker,'path',{d:'M0 0L10 5L0 10z',class:'head'})
 const world=svg(chart,'g',{class:'world'})
 const zooms=add(main,'div','','zooms')
 sign(zooms,'+','Zoom in',()=>zoom(1.25))
 sign(zooms,'−','Zoom out',()=>zoom(.8))
 sign(zooms,'⤢','Fit view',()=>fit())
 // On a phone the details would cover the map. So the record that was tapped says its name above the menu, and one button opens it.
 const card=add(main,'div','','mapcard'),carded=add(card,'div'),openIt=button(card,'Open',()=>choose({type:'node',id:s.centre}),'primary');openIt.dataset.pick='map:open'
 const summary=add(main,'p')
 const legend=add(main,'div','','legend');legend.setAttribute('aria-label','What the lines mean')
 for(const kind of ['confirmed','observed','reported','inferred'])sure(legend,kind)
 summary.setAttribute('role','status')
 const list=add(main,'section')
 // The list says the same in words. On a phone it is one step away.
 // Three columns and the details need a wide window. In less room names would be cut off or too small to read.
 const column=()=>split.clientWidth<1060
 main.classList.add('drawn')
 const swap=button(tools,'Show the list',()=>{const on=main.classList.toggle('drawn');swap.textContent=on?'Show the list':'Show the drawing';if(on)fit()},'phoneonly')
 if(slim.matches)add(into,'div','','tools').append(swap,again,refresh)
 // The arrangement of a phone does not fit a wide window, and the other way round.
 const resized=()=>{
  if(!chart.isConnected)return removeEventListener('resize',resized)
  if(!s||s.slim===column()&&s.phone===slim.matches)return
  rearrange();render();drawer.open(s.selected);mark();store(false)
 }
 addEventListener('resize',resized)
 function rearrange(){
  // Details that stood beside the map would cover it on a phone.
  if(s.phone===false&&slim.matches)s.selected=null
  if(s.slim===column()&&s.phone===slim.matches)return
  s.slim=column();s.phone=slim.matches;s.pos={};s.view=null
 }
 let s,model,places,origin=null,depth=0

 // History. The address carries only record identifiers or fingerprints, never names.
 const address=()=>'#map='+nodeToken(s.centre)+(s.selected?'&sel='+selectionToken(s.selected):'')
 function store(push){
  mapState=s
  if(!root.isConnected)return
  if(push)depth++
  // Some browsers limit how often history may be written. A missed view update is harmless.
  try{history[push?'pushState':'replaceState']({map:s,n:depth},'',address())}catch{}
  back.disabled=!depth
 }
 // Keep the view in the entry being left, so Back returns to exactly that picture.
 function change(edit){
  store(false)
  s=structuredClone(s)
  edit()
  store(true)
 }
 function fromAddress(){
  const wanted=new URLSearchParams(location.hash.slice(1))
  if(!wanted.has('map'))return null
  const centre=keys.find(k=>nodeToken(k)===wanted.get('map'))
  const next=freshState(centre||start())
  const sel=wanted.get('sel')
  if(sel){
   const node=keys.find(k=>nodeToken(k)===sel),edge=edges.find(e=>'e'+fingerprint(edgeID(e))===sel)
   next.selected=edge?{type:'edge',id:edgeID(edge)}:{type:'node',id:node||sel}
  }
  if(!centre)notice.textContent='The record in this link is not available. Showing another one.'
  return next
 }
 function restore(saved){
  notice.textContent=''
  s=saved?structuredClone(saved):fromAddress()||(mapState?structuredClone(mapState):freshState(start()))
  if(!nodes[s.centre]){
   notice.textContent='The record at the centre is no longer available.'
   s={...freshState(start()),direction:s.direction,relation:s.relation}
  }
  if(![...relation.options].some(o=>o.value===s.relation))s.relation=''
  rearrange()
  render()
  drawer.open(s.selected);mark()
 }

 function changes(){
  const now=new Set(s.changed.filter(k=>nodes[k]))
  let gone=0
  for(const [key,was] of Object.entries(s.seen)){
   if(!nodes[key]){gone++;delete s.seen[key]}
   else if(signatures[key]!==was)now.add(key)
  }
  for(const key of model.keys)s.seen[key]=signatures[key]
  for(const key of now)s.seen[key]=signatures[key]
  s.changed=[...now]
  if(gone)notice.textContent=gone+(gone===1?' record on your map is':' records on your map are')+' no longer available.'
  else if(now.size)notice.textContent='Records marked “Changed” were updated since you last saw them.'
 }
 function render(){
  const active=document.activeElement,held=root.contains(active)?active.dataset?.pick:null
  model=mapModel(nodes,edges,s)
  places=s.slim?mapColumn(model,s):mapPlaces(model,s)
  Object.assign(s.pos,places.placed)
  s.last=model.keys
  changes()
  picker.value=s.centre;direction.value=s.direction;relation.value=s.relation
  const about=nodes[s.centre]?.label||nodes[s.centre]?.name,heading=$('main>h1')
  if(about&&heading)heading.textContent={out:'What '+about+' needs',in:'What needs '+about}[s.direction]||'Around '+about
  moreText.textContent=['Filter',s.direction&&direction.selectedOptions[0]?.textContent,s.relation].filter(Boolean).join(' · ')
  drawMap()
  carded.replaceChildren();add(carded,'strong',nodes[s.centre].label||nodes[s.centre].name);add(carded,'small',typeName(g,nodes[s.centre]));openIt.setAttribute('aria-label','Open '+nodes[s.centre].name)
  drawWays()
  drawList()
  summary.textContent='Showing '+model.keys.length+' of '+keys.length+' records and '+model.edges.length+' connections.'+
   (model.near(s.centre).length?'':s.relation||s.direction?' No connections of this record match the filters.':' No connections recorded for this record.')
  if(!s.view)fit(false)
  else apply(false)
  mark()
  if(held)root.querySelector('[data-pick="'+CSS.escape(held)+'"]')?.focus({preventScroll:true})
 }
 function control(parent,pick,text,action,attributes={}){
  const el=svg(parent,'g',{role:'button',tabindex:0,'aria-label':text,'data-pick':pick,...attributes})
  el.onclick=action
  el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();action()}}
  el.onfocus=()=>{if(el.matches(':focus-visible'))reveal(el)}
  return el
 }
 const short=(text,max)=>text.length>max?text.slice(0,max-1)+'…':text
 // In one column a line leaves its record at the left and ends beside the next one, with its word in the gap above.
 function lineDown(e,index,lines,labels){
  const words=marks(e),inner=model.parent[e.target]?.key===e.source?e.target:model.parent[e.source]?.key===e.target?e.source:null
  const outer=inner===e.target?e.source:e.target,[ax,ay]=places.placed[outer],[bx,by]=places.placed[inner||e.source]
  const pick=()=>choose({type:'edge',id:edgeID(e)}),beside=!inner||index
  const x=ax-WIDTH/2+10,from=[x,ay+Math.sign(by-ay)*26],to=[bx-WIDTH/2,by]
  // Drawn from the same end, so that dashes of neighbouring lines fall on each other.
  let d='M'+from+'V'+by+'H'+to[0]
  if(beside){
   const [sx,sy]=places.placed[e.source],[tx,ty]=places.placed[e.target]
   d='M'+[sx+WIDTH/2,sy]+'Q'+[Math.max(sx,tx)+WIDTH/2+22,(sy+ty)/2]+' '+[tx+WIDTH/2,ty]
  }
  svg(lines,'path',{d,class:'line '+(edgeSure(e)||'plain'),[!beside&&inner===e.source?'marker-start':'marker-end']:'url(#arrow)','data-sel':'edge:'+edgeID(e)})
  svg(lines,'path',{d,class:'hit'}).onclick=pick
  if(beside)return
  const tag=control(labels,'map:edge:'+edgeID(e),sentence(g,e)+(words.length?' '+words.join(', ')+'.':''),pick,{class:'label','data-sel':'edge:'+edgeID(e)})
  svg(tag,'text',{x:to[0]+12,y:by-33},short([e.relation,...words].join(' · '),30))
 }
 // A name is no CI, so it is no box. But who looks at a machine wants to know which names lead to it.
 function drawWays(){
  if(ways.dataset.of===s.centre)return
  const key=ways.dataset.of=s.centre;ways.hidden=true;ways.open=false
  if(nodes[key].kind!=='item')return
  staticFacts(key.slice(5),d=>{
   if(!ways.isConnected||s.centre!==key)return
   const rows=d.facts.filter(f=>f.state==='seen'&&measure.leadsHere(f.attribute)),n=new Set(rows.map(f=>f.value)).size
   ways.hidden=!n;waysText.textContent=n===1?'1 name leads to '+name(key):n+' names lead to '+name(key);waysList.replaceChildren()
   for(const k of new Set(rows.map(f=>f.attribute))){
    const same=rows.filter(f=>f.attribute===k);add(waysList,'dt',measure.label(k));const dd=add(waysList,'dd'),names=add(dd,'ul','','plain')
    for(const f of same)add(names,'li',measure.shown(k,f.value))
    add(dd,'small',[...new Set(same.map(f=>f.source))].join(', '))
   }
  }).catch(()=>{})
 }
 function drawMap(){
  world.replaceChildren()
  const lines=svg(world,'g'),boxes=svg(world,'g'),labels=svg(world,'g')
  const pairs=new Map()
  for(const e of model.edges){
   const pair=[e.source,e.target].sort().join(' ')
   const index=pairs.get(pair)||0
   pairs.set(pair,index+1)
   const [ax,ay]=places.placed[e.source],[bx,by]=places.placed[e.target]
   if(s.slim){lineDown(e,index,lines,labels);continue}
   const side=Math.abs(bx-ax)<WIDTH?0:Math.sign(bx-ax)
   const from=[ax+side*WIDTH/2,ay],to=[bx-side*WIDTH/2,by]
   if(!side){from[0]=ax+WIDTH/2;to[0]=bx+WIDTH/2}
   // Keep the arrow head clear of the expand button on the right side.
   if(to[0]>bx)to[0]+=14
   const bend=[(from[0]+to[0])/2+(side?0:90+index*50),(from[1]+to[1])/2+(side?index*44:0)]
   // A line that passes over a whole column bends around the records there.
   if(Math.abs(bx-ax)>COLUMN*1.5)bend[1]+=((ay+by)/2<s.pos[s.centre][1]?-1:1)*110
   // Labels sit nearer the outer end, where neighbouring lines are further apart.
   const far=Math.hypot(...places.placed[e.source].map((v,i)=>v-s.pos[s.centre][i]))<Math.hypot(...places.placed[e.target].map((v,i)=>v-s.pos[s.centre][i]))
   // In the gap beside that end, so they do not cover other records.
   const t=side?Math.min(.7,(COLUMN-WIDTH)/2/Math.abs(to[0]-from[0])):.5
   const u=far&&side?1-t:t,at=[0,1].map(i=>(1-u)**2*from[i]+2*u*(1-u)*bend[i]+u*u*to[i])
   const words=marks(e),kind=' '+(edgeSure(e)||'plain')
   const d='M'+from+'Q'+bend+' '+to,pick=()=>choose({type:'edge',id:edgeID(e)})
   svg(lines,'path',{d,class:'line'+kind,'marker-end':'url(#arrow)','data-sel':'edge:'+edgeID(e)})
   svg(lines,'path',{d,class:'hit'}).onclick=pick
   const tag=control(labels,'map:edge:'+edgeID(e),sentence(g,e)+(words.length?' '+words.join(', ')+'.':''),pick,{class:'label','data-sel':'edge:'+edgeID(e)})
   svg(tag,'text',{x:at[0],y:at[1]-4,'text-anchor':'middle'},short([e.relation,...words].join(' · '),34))
  }
  for(const key of model.keys){
   const n=nodes[key],[x,y]=places.placed[key]
   const state=[shortStatus(n),s.changed.includes(key)?'Changed':'',key===s.centre?'Details':''].filter(Boolean)
   const group=svg(boxes,'g',{transform:'translate('+x+' '+y+')'})
   const node=control(group,'map:node:'+key,[n.name,typeName(g,n),...state].join(', '),()=>visit(key),
    {class:'node'+(shortStatus(n)?' off':'')+(key===s.centre?' centre':''),'data-sel':'node:'+key})
   svg(node,'title',{},n.name)
   svg(node,'rect',{x:-WIDTH/2,y:-26,width:WIDTH,height:52,rx:10})
   svg(node,'text',{x:-WIDTH/2+12,y:-4},short(n.name,23))
   svg(node,'text',{x:-WIDTH/2+12,y:15,class:'kind'},short([...state,typeName(g,n)].join(' · '),30))
   const near=model.near(key)
   if(!near.length||near.length===1&&near[0]===model.parent[key]?.key&&!s.open.includes(key))continue
   const open=s.open.includes(key)
   const side=control(group,'map:toggle:'+key,(open?'Hide':'Show')+' connections of '+n.name,()=>toggle(key),{class:'toggle','aria-expanded':open})
   svg(side,'circle',{cx:WIDTH/2,cy:0,r:13})
   svg(side,'text',{x:WIDTH/2,y:5,'text-anchor':'middle'},open?'−':'+')
  }
  for(const m of places.more){
   const group=svg(boxes,'g',{transform:'translate('+m.at+')'})
   const next=control(group,'map:more:'+m.key,'Show more connections of '+name(m.key)+', '+m.hidden+' not shown',()=>change(()=>{
    s.limit[m.key]=(s.limit[m.key]||PAGE)+20
    render()
   }),{class:'node more'})
   svg(next,'rect',{x:-WIDTH/2,y:-20,width:WIDTH,height:40,rx:10})
   svg(next,'text',{x:0,y:5,'text-anchor':'middle'},'Show more · '+m.hidden+' not shown')
  }
 }
 function drawList(){
  list.replaceChildren()
  const key=s.centre
  const pick=(box,x,text)=>{
   const b=button(box,text,()=>choose(x),'item')
   b.dataset.pick='list:'+x.type+':'+x.id;b.dataset.sel=x.type+':'+x.id
  }
  const grid=add(list,'div','','map-grid')
  function side(incoming){
   const column=add(grid,'section')
   add(column,'h2',incoming?'Incoming':'Outgoing')
   const matches=(incoming&&s.direction==='out')||(!incoming&&s.direction==='in')?[]:
    edges.filter(e=>e[incoming?'target':'source']===key&&nodes[e[incoming?'source':'target']]&&(!s.relation||e.relation===s.relation))
   if(!matches.length)add(column,'p','No connections')
   let count=0
   const rows=add(column,'div')
   const next=button(column,'',()=>page())
   function page(){
    for(const edge of matches.slice(count,count+=20)){
     const card=add(rows,'article')
     const relation=[edge.relation,...marks(edge),...(edge.include_descendants?['includes descendants']:[])].join(' · ')
     const other=incoming?edge.source:edge.target,go=button(card,label(other),()=>visit(other),'item')
     go.dataset.pick='list:node:'+other;go.dataset.sel='node:'+other
     pick(card,{type:'edge',id:edgeID(edge)},incoming?relation+' →':'→ '+relation)
     parts.review(card,edge)
    }
    next.textContent='Show '+Math.min(20,matches.length-count)+' more'
    next.hidden=count>=matches.length
    mark()
   }
   page()
  }
  side(true)
  const n=nodes[key],center=add(grid,'article','','map-center')
  add(center,'small',typeName(g,n)+(n.revision?' · v'+n.revision:''))
  add(center,'h2',n.name)
  if(shortStatus(n))add(center,'strong',shortStatus(n),'tag')
  pick(center,{type:'node',id:key},'Details')
  side(false)
 }
 function mark(){
  const chosen=s.selected&&s.selected.type+':'+s.selected.id
  for(const el of root.querySelectorAll('[data-sel]'))el.setAttribute('aria-current',String(el.dataset.sel===chosen))
 }

 // One tap goes there. A tap on the record in the centre opens its details. Beside a wide map the details follow by themselves.
 function visit(key){
  if(key===s.centre)return choose({type:'node',id:key})
  origin='map:node:'+key
  centre(key,slim.matches?null:{type:'node',id:key})
  drawer.open(s.selected);mark()
  // The details take room from the map, so what is around the centre is fitted into what is left.
  if(!slim.matches){fit(false);store(false)}
  else if(chart.getBoundingClientRect().bottom>card.getBoundingClientRect().top)chart.scrollIntoView({block:'start'})
 }
 function choose(next){
  const from=document.activeElement
  if(root.contains(from)&&!from.closest('.detail'))origin=from.dataset.pick
  if(!s.selected||s.selected.type!==next.type||s.selected.id!==next.id)change(()=>{
   s.selected=next
   if(s.changed.includes(next.id)){s.changed=s.changed.filter(k=>k!==next.id);render()}
  })
  drawer.open(next);mark();drawer.focus()
 }
 function close(){
  if(!s.selected)return
  const was=s.selected
  change(()=>{s.selected=null})
  drawer.open(null);mark()
  const to=pick=>pick&&root.querySelector('[data-pick="'+CSS.escape(pick)+'"]')
  ;(to(origin)||to('map:'+was.type+':'+was.id)||chart).focus({preventScroll:true})
 }
 function toggle(key){
  change(()=>{
   s.open=s.open.includes(key)?s.open.filter(k=>k!==key):[...s.open,key]
   render()
  })
  drawer.open(s.selected)
 }
 function centre(key,selected=s.selected){
  if(!nodes[key])return
  change(()=>{
   s.selected=selected;s.pos={}
   s.centre=key;s.open=[key];s.limit={}
   render()
   if(s.slim)fit(false)
   else s.view={x:s.pos[key][0],y:s.pos[key][1],k:s.view.k}
   apply(true)
  })
 }
 function actions(box,key){
  const act=(text,pick,run)=>{button(box,text,()=>{
   run();drawer.open(s.selected)
   const again=root.querySelector('[data-pick="'+pick+'"]')
   again?again.focus({preventScroll:true}):drawer.focus()
  }).dataset.pick=pick}
  if(key!==s.centre)act('Centre here','panel:centre',()=>centre(key))
  if(model.keys.includes(key)&&model.near(key).length)
   act(s.open.includes(key)?'Hide connections':'Show connections','panel:toggle',()=>toggle(key))
 }
 function reset(){
  change(()=>{s={...freshState(s.centre),slim:column(),phone:slim.matches};notice.textContent='';render()})
  drawer.open(null);mark()
 }
 async function reload(){
  refresh.disabled=true
  store(false)
  try{await parts.reload()}catch(e){notice.textContent='Could not refresh. What you see may be out of date. '+e.message;refresh.disabled=false}
 }

 // View: s.view is the map point shown in the middle, so it survives a change of width.
 const size=()=>[chart.clientWidth||600,chart.clientHeight||480]
 function apply(moving){
  const [w,h]=size(),{x,y,k}=s.view
  chart.classList.toggle('moving',moving)
  world.style.transform='translate('+(w/2-x*k)+'px,'+(h/2-y*k)+'px) scale('+k+')'
 }
 function fit(save=true){
  const points=[...model.keys.map(k=>places.placed[k]),...places.more.map(m=>m.at)]
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]),[w,h]=size()
  if(s.slim){
   // Readable first. What does not fit is reached by moving, and the record in the centre is always in sight.
   const across=Math.min(1.15,w/(Math.max(...xs)-Math.min(...xs)+WIDTH+48)),tall=h/(Math.max(...ys)-Math.min(...ys)+100)
   const k=save?Math.min(across,tall):across,half=h/2/k,low=Math.min(...ys)-50+half,high=Math.max(...ys)+50-half
   s.view={x:(Math.min(...xs)+Math.max(...xs))/2+6,y:low>high?(low+high)/2:Math.min(high,Math.max(low,places.placed[s.centre][1])),k}
   apply(save)
   if(save)store(false)
   return
  }
  const whole=Math.min(1,w/(Math.max(...xs)-Math.min(...xs)+WIDTH+50),h/(Math.max(...ys)-Math.min(...ys)+100))
  // The first view stays readable; the Fit button may shrink further to show everything.
  const k=Math.max(whole,save?.1:.7),middle=k>whole?places.placed[s.centre]:null
  s.view={x:middle?middle[0]:(Math.min(...xs)+Math.max(...xs))/2,y:middle?middle[1]:(Math.min(...ys)+Math.max(...ys))/2,k}
  apply(save)
  if(save)store(false)
 }
 function zoom(factor){
  s.view={...s.view,k:Math.min(2,Math.max(.1,s.view.k*factor))}
  apply(true);store(false)
 }
 function pan(dx,dy,moving){
  s.view={...s.view,x:s.view.x-dx/s.view.k,y:s.view.y-dy/s.view.k}
  apply(moving)
 }
 function reveal(el){
  const a=el.getBoundingClientRect(),b=chart.getBoundingClientRect()
  if(a.left<b.left||a.right>b.right||a.top<b.top||a.bottom>b.bottom)
   pan((b.left+b.right-a.left-a.right)/2,(b.top+b.bottom-a.top-a.bottom)/2,true)
 }
 const pointers=new Map()
 let moved=0
 chart.addEventListener('pointerdown',e=>{if(!pointers.size)moved=0;pointers.set(e.pointerId,[e.clientX,e.clientY])})
 chart.addEventListener('pointermove',e=>{
  const last=pointers.get(e.pointerId)
  if(!last)return
  const gap=()=>{const [a,b]=[...pointers.values()];return Math.hypot(a[0]-b[0],a[1]-b[1])}
  const before=pointers.size===2&&gap()
  pointers.set(e.pointerId,[e.clientX,e.clientY])
  moved+=Math.abs(e.clientX-last[0])+Math.abs(e.clientY-last[1])
  if(moved<6)return
  chart.setPointerCapture(e.pointerId)
  if(before){s.view={...s.view,k:Math.min(2,Math.max(.1,s.view.k*gap()/before))};apply(false)}
  else pan(e.clientX-last[0],e.clientY-last[1],false)
 })
 for(const type of ['pointerup','pointercancel','pointerleave'])chart.addEventListener(type,e=>{
  if(pointers.delete(e.pointerId)&&!pointers.size&&moved>=6)store(false)
 })
 // A drag that ends on a record is not a selection.
 chart.addEventListener('click',e=>{if(moved>=6)e.stopPropagation();moved=0},true)
 chart.addEventListener('wheel',e=>{if(e.ctrlKey||e.metaKey){e.preventDefault();zoom(e.deltaY<0?1.1:.9)}},{passive:false})
 chart.onkeydown=e=>{
  const step={ArrowLeft:[60,0],ArrowRight:[-60,0],ArrowUp:[0,60],ArrowDown:[0,-60]}[e.key]
  if(step){e.preventDefault();pan(...step,true);store(false)}
  else if(e.key==='+'||e.key==='=')zoom(1.25)
  else if(e.key==='-')zoom(.8)
  else if(e.key==='0')fit()
 }

 search.oninput=()=>{
  const words=search.value.trim().toLowerCase()
  results.replaceChildren();results.hidden=!words
  if(!words)return
  const found=keys.filter(k=>label(k).toLowerCase().includes(words))
  if(!found.length)add(results,'div','No matching records.','item')
  for(const key of found.slice(0,8))button(results,label(key)+(shortStatus(nodes[key])?' · '+shortStatus(nodes[key]):''),()=>{
   search.value='';results.hidden=true
   visit(key)
  },'item')
  if(found.length>8)add(results,'div',(found.length-8)+' more. Keep typing to narrow the list.','item')
 }
 picker.onchange=()=>{centre(picker.value);drawer.open(s.selected);mark()}
 for(const [el,key] of [[direction,'direction'],[relation,'relation']])el.onchange=()=>change(()=>{s[key]=el.value;render()})

 openSheet={alive:()=>chart.isConnected&&!!s.selected,close}
 mapLive={alive:()=>chart.isConnected,restore(saved,n){
  depth=n||0;restore(saved);back.disabled=!depth
  if(s.selected&&matchMedia('(max-width:900px)').matches)drawer.focus()
  else if(document.activeElement===document.body)chart.focus({preventScroll:true})
 }}
 // Arriving from another page: an explicit record wins, then this history entry, then the last map.
 const entry=history.state
 if(requested&&nodes[requested]){
  s={...freshState(requested),slim:column(),phone:slim.matches}
  depth=entry?.map?entry.n:0
  render();drawer.open(null)
  store(!!(entry?.map||entry?.tab))
 }else{
  depth=entry?.n||0
  // On a phone the details would cover the map that was asked for.
  if(!entry?.map&&mapState&&slim.matches)mapState={...mapState,selected:null}
  restore(entry?.map)
  store(false)
 }
}
addEventListener('popstate',e=>{
 backwards=true
 try{
  if(e.state?.map||location.hash.startsWith('#map=')){
   if(mapLive?.alive())mapLive.restore(e.state?.map,e.state?.n)
   else show('Graph')
  }else if(e.state?.item||location.hash.startsWith('#item='))show('Inventory',e.state?.page||'Items',e.state?.item||location.hash.slice(6))
  else show(e.state?.tab||'Overview',e.state?.focus,e.state?.filter)
 }finally{backwards=false}
})
