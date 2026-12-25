// The map in layers: what people use on top, what it stands on below. impact.py decides which layer a CI is in, and what stops with it.
// The signs are our own. One stands for a kind of CI, and a kind without a sign takes that of the class above it.
const SIGNS={Service:'M10 3a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM3 10h14M10 3c4 4 4 10 0 14M10 3c-4 4-4 10 0 14',Delivery:'M3 10h10M9 6l4 4-4 4M16.500 4v12',Software:'M3 4h14v12H3zM3 7.500h14M5.500 5.800h.100',
 'Virtual machine':'M3 4h14v9H3zM7.500 16.500h5M10 13v3.500',Container:'M3 6h14v9H3zM6.500 6v9M10 6v9M13.500 6v9',Compute:'M3 4h14v5H3zM3 11h14v5H3zM6 6.500h.100M6 13.500h.100','Storage system':'M4 5.500c0-3 12-3 12 0v9c0 3-12 3-12 0zM4 5.500c0 3 12 3 12 0M4 10c0 3 12 3 12 0',
 'Connected device':'M7 3h6v14H7zM9.500 14.500h1','Hardware component':'M6 6h8v8H6zM8 3v3M12 3v3M8 14v3M12 14v3M3 8h3M3 12h3M14 8h3M14 12h3',Network:'M10 4v5M4 13h12M4 13v3.500M16 13v3.500M10 9v4M7.500 4h5'}
const signOf=(g,key)=>{const line=g.nodes[key]?.line||[];return SIGNS[line.find(x=>SIGNS[x])]||SIGNS.Compute}

// A small sign with its words. A sign alone would have to be guessed.
const TELLS={contract:'M5 3h7l3 3v11H5zM12 3v3h3M7.500 10h5M7.500 13h5',device:'M4 4.500h12v7H4zM10 11.500v4M6.500 15.500h7',stops:'M10 3v5M10 8H4.500v3M10 8h5.500v3M3 11h3v3.500H3zM14 11h3v3.500h-3z',opens:'M10 3a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM3 10h14M10 3c4 4 4 10 0 14M10 3c-4 4-4 10 0 14',outages:'M11 2.500L5 11h4.500L9 17.500 15 9h-4.500z'}
// The device behind a CI in words, and as a way to its asset.
const deviceOf=all=>all?.length?all[0].name+(all.length>1?' and '+(all.length-1)+' more':''):''
function deviceLink(box,all){const b=button(box,deviceOf(all),()=>show('Inventory','Assets',all[0].record),'quiet device');b.setAttribute('aria-label','Open the asset '+all[0].name);return b}
// A contract that pays for a CI, with its next date. The words say what the colour says.
const dueOf=c=>!c.what?'':c.what[0].toLowerCase()+c.what.slice(1)+' '+measure.day(c.on)+(c.due==='passed'?' · passed':c.due==='soon'?c.days?' · in '+c.days+(c.days===1?' day':' days'):' · today':'')
function contractLink(box,c){const b=button(box,c.name,()=>show('Inventory','Contracts',c.record),'quiet device');b.dataset.due=c.due;if(c.what)add(b,'small',dueOf(c));b.setAttribute('aria-label','Open the contract '+c.name+(c.what?', '+dueOf(c):''));return b}
function tell(box,kind,words){const el=add(box,'span',words);icon(el,'',TELLS[kind]);return el}

// The addresses of one application. They are facts and no CI, so the box has no light and no thick frame, and each line in it opens a website.
function addressBox(list,r,press){
 const el=add(list,'div','','box sites'),names=webNames(r.of.opens);button(el,r.of.name,()=>press('item:'+r.of.item),'quiet').setAttribute('aria-label','Go to '+r.of.name);icon(el,'',TELLS.opens);add(el,'small',addressCount(names.length,r.of.cdn))
 const all=add(el,'div'),some=r.of.cdn?.length<names.length?r.of.cdn:[],rows=names.map((x,i)=>{const a=webLink(all,x);if(some.includes(x))add(a,'small','CDN');a.hidden=i>=r.most;return a})
 if(names.length>r.most){const more=button(el,'Show '+(names.length-r.most)+' more',()=>{for(const a of rows)a.hidden=false;more.remove();rows[r.most].focus()},'quiet')}
 return el
}

// Layers of boxes. o.press: what a press does. o.most: how many of a layer stand there at once. Returns how to put them in order again.
function layerBoxes(box,layers,o){
 const all=layers.map(l=>{
  const el=add(box,'section','','layer');el.dataset.group=l.group;add(add(el,'h2',l.name),'small',' · '+l.rows.reduce((n,r)=>n+(r.of?webNames(r.of.opens).length:1),0))
  const list=add(el,'div','','boxes'),more=button(el,'',()=>{whole=true;show_();o.moved?.()},'quiet');let whole=false
  for(const r of l.rows){
   if(r.of){o.box?.(addressBox(list,r,o.press),r);continue}
   const names=o.opens?[]:webNames(r.opens||[])
   const key='item:'+r.item,device=r.devices?.length,paid=r.contracts||[],own=device||paid.length
   // A box with a device or a contract leads to several places, so it holds several buttons. The first one lies under everything and is as large as the box.
   const b=own?add(list,'div','','box hop two'):button(list,'',()=>o.press(key),'box hop');if(own)button(b,'',()=>o.press(key),'press').setAttribute('aria-label',r.name);b.dataset.key=key;b.dataset.row=r.rank??''
   icon(b,'',signOf(o.g,key));add(b,'strong',r.name);add(b,'small',typeName(o.g,o.g.nodes[key])+(shortStatus(o.g.nodes[key])?' · '+shortStatus(o.g.nodes[key]):''))
   if(own||r.stops||r.outages||names.length){const told=add(b,'span','','told');if(r.stops)tell(told,'stops',r.stops+(r.stops===1?' stops with it':' stop with it'));if(names.length)tell(told,'opens',addressCount(names.length));if(r.outages)tell(told,'outages',r.outages+(r.outages===1?' outage':' outages'));/* Last, so that a press in the middle still leads to the CI. */for(const c of paid)contractLink(tell(told,'contract',''),c);if(device)deviceLink(tell(told,'device',''),r.devices)}
   o.box?.(b,r)
  }
  const show_=()=>{const rows=[...list.children];rows.forEach((b,i)=>b.hidden=!whole&&i>=o.most&&!b.matches('.centre'));const n=rows.filter(b=>b.hidden).length;more.hidden=!n;more.textContent='Show '+n+' more'}
  show_();return {list,show:show_}
 })
 // rank: a number for each box, the lowest first. Boxes with the same number keep their order.
 return rank=>{for(const {list,show} of all){list.append(...[...list.children].map((b,i)=>[rank(b),i,b]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]).map(x=>x[2]));show()}}
}

// The free place in a row of boxes that is nearest to x.
function beside(boxes,x){const free=x=>boxes.every(b=>x<=b.left-10||x>=b.right+10);return free(x)?x:boxes.flatMap(b=>[b.left-12,b.right+12]).filter(free).sort((a,b)=>Math.abs(a-x)-Math.abs(b-x))[0]??x}

// The way of a line from one box to another. rows: all boxes that stand there, row by row from the top. shift: beside another line between the same two.
function wayOf(a,b,rows,shift=0){
 let d
 if(b.top>=a.bottom||a.top>=b.bottom){
  const down=b.top>=a.bottom,y=down?a.bottom:a.top,z=down?b.top:b.bottom;let x=a.x+shift,at_=y;d='M'+x+' '+y
  const to_=(nx,ny)=>{const m=(ny-at_)/2;d+='C'+x+' '+(at_+m)+' '+nx+' '+(ny-m)+' '+nx+' '+ny;x=nx;at_=ny}
  // A line that passes a row goes beside its boxes. Behind one it would look connected to it.
  const passed=rows.filter(r=>down?r.top>=y&&r.bottom<=z:r.bottom<=y&&r.top>=z);if(!down)passed.reverse()
  for(const r of passed){const want=x+(b.x+shift-x)*Math.min(1,Math.abs((r.top+r.bottom)/2-at_)/Math.max(1,Math.abs(z-at_))),nx=beside(r.boxes,want);to_(nx,down?r.top-4:r.bottom+4);at_=down?r.bottom+4:r.top-4;d+='L'+nx+' '+at_}
  to_(b.x+shift,z)
 }
 else if(Math.min(Math.abs(b.left-a.right),Math.abs(a.left-b.right))<40)d=b.left>a.left?'M'+a.right+' '+(a.top+30+shift)+'L'+b.left+' '+(a.top+30+shift):'M'+a.left+' '+(a.top+30+shift)+'L'+b.right+' '+(a.top+30+shift)
 else{const side=b.x>a.x?40:-40,p=a.x+side,q=b.x-side;d='M'+p+' '+a.bottom+'C'+p+' '+(a.bottom+24+shift)+' '+q+' '+(b.bottom+24+shift)+' '+q+' '+b.bottom}
 return d
}

// The whole chain of one CI: what stops with it above, what it needs below, and a line for each link between two boxes that stand there.
// o.choose: a press on a line. Returns what the page needs to know: which links are drawn, and what lies below.
async function chainInLayers(box,g,key,edges,o){
 const wait=add(box,'p','Loading…');wait.setAttribute('role','status')
 const id=key.slice(5);let up,down
 try{[up,down]=await Promise.all(['affects','needs'].map(way=>api('/inventory/layers/'+encodeURIComponent(id)+'?way='+way)))}catch(e){failed(wait,e);return}
 if(!box.isConnected)return
 wait.remove()
 const found=new Map(),group={},rows=new Map([[id,{item:id,name:up.name,effect:'me',stops:up.stops,outages:up.outages}]])
 for(const way of [down,up])for(const l of way.layers){group[l.name]=l.group;for(const r of l.rows)if(r.effect!=='no'&&!(rows.get(r.item)?.effect==='yes')&&r.item!==id)rows.set(r.item,{...r,in:l.name})}
 rows.get(id).in=up.layer;Object.assign(rows.get(id),{opens:up.opens,devices:up.devices,cdn:up.cdn,contracts:up.contracts})
 // Addresses that belong to an application of this chain. With several applications each one shows fewer.
 const open=[...rows.values()].filter(r=>webNames(r.opens||[]).length),SITES='Websites and access'
 for(const r of open)rows.set('sites:'+r.item,{item:'sites:'+r.item,name:r.name,effect:r.effect,in:SITES,of:r,most:open.length>1?2:6})
 if(open.length)group[SITES]=up.of[SITES]
 // Neighbours stand near each other: each layer follows the order of the one that is nearer to the CI in the middle.
 const drawn=edges.filter(e=>e.source!==e.target&&rows.has(e.source.slice(5))&&rows.has(e.target.slice(5))&&e.source.startsWith('item:')&&e.target.startsWith('item:'))
 const leads=open.map(r=>({source:'item:sites:'+r.item,target:'item:'+r.item,relation:'opens'}))
 const near={};for(const e of [...drawn,...leads])for(const [a,b] of [[e.source,e.target],[e.target,e.source]])(near[a.slice(5)]||=[]).push(b.slice(5))
 const place=new Map([[id,0]]),middle=up.order.indexOf(up.layer),steps=up.order.map((name,i)=>[Math.abs(i-middle),name]).sort((a,b)=>a[0]-b[0]).map(x=>x[1])
 for(const name of steps){
  const own=[...rows.values()].filter(r=>r.in===name&&r.item!==id),at=r=>{const n=(near[r.item]||[]).filter(k=>place.has(k)).map(k=>place.get(k));return n.length?n.reduce((a,b)=>a+b)/n.length:99}
  own.sort((a,b)=>(a.effect==='yes'?0:1)-(b.effect==='yes'?0:1)||at(a)-at(b)||a.name.localeCompare(b.name));own.forEach((r,i)=>place.set(r.item,i-(own.length-1)/2))
  found.set(name,name===up.layer?[rows.get(id),...own]:own)
 }
 const stops=up.layers.flatMap(l=>l.rows).filter(r=>r.effect==='yes').length
 add(box,'p',stops?'If '+up.name+' stops, '+stops+(stops===1?' CI stops':' CIs stop')+' with it.':up.note)
 const map=add(box,'div','','layers'),svg=(parent,tag,attributes)=>{const el=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attributes))el.setAttribute(k,v);parent.append(el);return el}
 const lines=svg(map,'svg',{class:'lines'}),defs=svg(lines,'defs',{}),paths=svg(lines,'g',{});for(const id of ['arrow','arrow-open'])svg(svg(defs,'marker',{id,viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:8,markerHeight:8,orient:'auto'}),'path',{d:'M0 0L10 5L0 10z'})
 const boxes=new Map();layerBoxes(map,up.order.filter(n=>found.get(n)?.length).map(name=>({name,group:group[name]||up.of[name],rows:found.get(name)})),{g,opens:true,most:o.most,press:o.press,moved:()=>draw(),
  box(b,r){boxes.set('item:'+r.item,b);b.classList.toggle('centre',r.item===id);if(r.item===id)b.setAttribute('aria-current','true');b.classList.toggle('open',r.effect==='unclear')
   // Who looks at a box sees which lines are its own.
   for(const [on,off] of [['pointerenter','pointerleave'],['focusin','focusout']]){b.addEventListener(on,()=>only('item:'+r.item));b.addEventListener(off,()=>only(''))}}})
 const only=k=>{for(const p of paths.children)p.classList.toggle('far',!!k&&p.dataset.from!==k&&p.dataset.to!==k)}
 function draw(){
  const held=document.activeElement?.closest?.('.lines [data-edge]')?.dataset.edge
  paths.replaceChildren();const base=map.getBoundingClientRect();if(!base.width)return
  const at=b=>{const r=b.getBoundingClientRect();return {x:r.left-base.left+r.width/2,left:r.left-base.left,right:r.right-base.left,top:r.top-base.top,bottom:r.bottom-base.top}},twice={},stand=[]
  for(const b of boxes.values())if(!b.hidden){const r=at(b),row=stand.find(x=>Math.abs(x.top-r.top)<2);if(row){row.boxes.push(r);row.bottom=Math.max(row.bottom,r.bottom)}else stand.push({top:r.top,bottom:r.bottom,boxes:[r]})}
  stand.sort((a,b)=>a.top-b.top)
  for(const e of [...drawn,...leads]){
   const from=boxes.get(e.source),to=boxes.get(e.target);if(from.hidden||to.hidden)continue
   const a=at(from),b=at(to),pair=[e.source,e.target].sort().join(),n=twice[pair]=(twice[pair]??-1)+1,shift=n*18
   const d=wayOf(a,b,stand,shift)
   // The line of an address box is no link between two CIs, so there is nothing to press.
   if(e.relation==='opens'){svg(svg(paths,'g',{'aria-hidden':'true','data-from':e.source,'data-to':e.target,class:'link sites'}),'path',{d,class:'line','marker-end':'url(#arrow-open)'});continue}
   const clear=rows.get(e.source.slice(5)).effect!=='unclear'&&rows.get(e.target.slice(5)).effect!=='unclear',g_=svg(paths,'g',{role:'button',tabindex:0,'aria-label':sentence(g,e),'data-edge':edgeID(e),'data-from':e.source,'data-to':e.target,class:'link '+(edgeSure(e)||'plain')+(clear?'':' open')})
   svg(g_,'title',{}).textContent=sentence(g,e);svg(g_,'path',{d,class:'line','marker-end':'url(#arrow'+(clear?'':'-open')+')'});svg(g_,'path',{d,class:'hit'})
   g_.onclick=()=>o.choose(e);g_.onkeydown=x=>{if(x.key==='Enter'||x.key===' '){x.preventDefault();o.choose(e)}}
   if(held===edgeID(e))g_.focus({preventScroll:true})
  }
 }
 draw();const watch=new ResizeObserver(()=>{if(map.isConnected)draw();else watch.disconnect()});watch.observe(map)
 return {links:new Set(drawn.map(e=>e.ref||edgeID(e))),below:down.layers.flatMap(l=>l.rows).filter(r=>r.effect==='yes').sort((a,b)=>a.path.length-b.path.length)}
}
