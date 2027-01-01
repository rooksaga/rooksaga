// The map in layers: what people use on top, what it stands on below. core/impact.py decides which layer a CI is in, and what stops with it.
// The signs are our own. One stands for a kind of CI, and a kind without a sign takes that of the class above it.
const SIGNS={Service:'M10 3a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM3 10h14M10 3c4 4 4 10 0 14M10 3c-4 4-4 10 0 14',Delivery:'M3 10h10M9 6l4 4-4 4M16.500 4v12',Software:'M3 4h14v12H3zM3 7.500h14M5.500 5.800h.100',
 'Virtual machine':'M3 4h14v9H3zM7.500 16.500h5M10 13v3.500',Container:'M3 6h14v9H3zM6.500 6v9M10 6v9M13.500 6v9',Compute:'M3 4h14v5H3zM3 11h14v5H3zM6 6.500h.100M6 13.500h.100','Storage system':'M4 5.500c0-3 12-3 12 0v9c0 3-12 3-12 0zM4 5.500c0 3 12 3 12 0M4 10c0 3 12 3 12 0',
 'Connected device':'M7 3h6v14H7zM9.500 14.500h1','Storage pool':'M4 6c0-2.500 12-2.500 12 0v8c0 2.500-12 2.500-12 0zM4 6c0 2.500 12 2.500 12 0','Data set':'M5 3h7l3 3v11H5zM12 3v3h3M7.500 9h5M7.500 11.500h5M7.500 14h3','Hardware component':'M6 6h8v8H6zM8 3v3M12 3v3M8 14v3M12 14v3M3 8h3M3 12h3M14 8h3M14 12h3',Network:'M10 4v5M4 13h12M4 13v3.500M16 13v3.500M10 9v4M7.500 4h5'}
const signOf=(g,key)=>{const line=g.nodes[key]?.line||[];return SIGNS[line.find(x=>SIGNS[x])]||SIGNS.Compute}

// A small sign with its words. Only the counts of a box stand without them, and a pointer, the keyboard and a screen reader get the words there.
const TELLS={contract:'M5 3h7l3 3v11H5zM12 3v3h3M7.500 10h5M7.500 13h5',article:'M10 5.500C8.500 4 6 3.500 3 3.800v11.700c3-.3 5.500.2 7 1.700 1.500-1.500 4-2 7-1.700V3.800c-3-.3-5.500.2-7 1.700zM10 5.500v11.700',device:'M3.500 3.500h6.200l7 7a1.400 1.400 0 0 1 0 2l-4.200 4.200a1.400 1.400 0 0 1-2 0l-7-7zM5.900 7a1.100 1.100 0 1 0 2.200 0 1.100 1.100 0 1 0 -2.200 0z',stops:'M5.100 11.400a3.500 3.500 0 1 0 7 0 3.500 3.500 0 1 0 -7 0zM6.580 8.542L3.993 4.880M2.100 3.900a1.200 1.200 0 1 0 2.400 0 1.200 1.200 0 1 0 -2.400 0zM11.075 8.925L15.051 4.949M14.700 4.100a1.200 1.200 0 1 0 2.400 0 1.200 1.200 0 1 0 -2.400 0zM12.018 12.155L16.028 13.041M16 13.300a1.200 1.200 0 1 0 2.400 0 1.200 1.200 0 1 0 -2.400 0zM6.599 14.271L4.686 17.016M2.800 18a1.200 1.200 0 1 0 2.400 0 1.200 1.200 0 1 0 -2.400 0z',opens:'M10 3a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM3 10h14M10 3c4 4 4 10 0 14M10 3c-4 4-4 10 0 14',outages:'M11 2.500L5 11h4.500L9 17.500 15 9h-4.500z'}
// The device behind a CI in words, and as a way to its asset.
const deviceOf=all=>all?.length?all[0].name+(all.length>1?' and '+(all.length-1)+' more':''):''
function deviceLink(box,all){const b=button(box,deviceOf(all),()=>show('Inventory','Assets',all[0].record),'quiet device');b.setAttribute('aria-label','Open the asset '+all[0].name);return b}
// A contract that pays for a CI, with its next date. The words say what the colour says.
const dueOf=c=>!c.what?'':c.what[0].toLowerCase()+c.what.slice(1)+' '+measure.day(c.on)+(c.due==='passed'?' · passed':c.due==='soon'?c.days?' · in '+c.days+(c.days===1?' day':' days'):' · today':'')
function contractLink(box,c){const b=button(box,c.name,()=>show('Inventory','Contracts',c.record),'quiet device');b.dataset.due=c.due;if(c.what)add(b,'small',dueOf(c));b.setAttribute('aria-label','Open the contract '+c.name+(c.what?', '+dueOf(c):''));return b}
// The port that a cable goes into, in the words of the device that has it.
const portWords=p=>(p.length>1?'Ports ':'Port ')+p.join(', '),portOf=p=>portWords(p.ports)+' of '+p.name
// What hangs on a box, always in this order: the word for the address, its sign, the number in words, what the list is called, and one entry in a line.
const COUNTS={
 impact:{sign:'stops',of:r=>r.stops||0,words:n=>n+(n===1?' stops':' stop')+' with it',title:(n,name)=>n+(n===1?' CI stops':' CIs stop')+' with '+name,explain:'How many CIs stop with it. A press shows which ones.'},
 assets:{sign:'device',of:r=>(r.devices||[]).length,words:(n,all)=>n===1?'Asset: '+all[0].name:n+' assets',title:(n,name)=>n+(n===1?' asset stands behind ':' assets stand behind ')+name,explain:'The devices you own behind it.'},
 contracts:{sign:'contract',of:r=>(r.contracts||[]).length,words:n=>n+(n===1?' contract':' contracts'),title:(n,name)=>n+(n===1?' contract pays for ':' contracts pay for ')+name,explain:'Contracts that pay for it.'},
 articles:{sign:'article',of:r=>(r.articles||[]).length,words:n=>n+(n===1?' article':' articles'),title:(n,name)=>n+(n===1?' article explains ':' articles explain ')+name,explain:'Published articles about it.'}
}
function counts(b,r,key,press){
 const box=add(b,'span','','counts')
 for(const [of,c] of Object.entries(COUNTS)){const n=c.of(r);if(!n)continue;const x=button(box,String(n),()=>press(of,key),'count');icon(x,'',TELLS[c.sign]);x.dataset.list=of;const says=c.words(n,r.devices);x.dataset.says=says;x.setAttribute('aria-label',says);if(n>1)x.setAttribute('aria-expanded','false')}
}
// The entries behind a number, as many as it says. o.name: the name of a CI, o.type: its class, o.go: a press on a CI.
function countedRows(box,of,r,o){
 const list=add(box,'div','','counted'),row=(name,go,...words)=>{const b=button(list,'',go,'item');add(b,'strong',name);const s=add(b,'small',words.filter(Boolean).join(' · '));return [b,s]}
 if(of==='impact')for(const x of r){const by=x.path.at(-1).target,[b]=row(x.name,()=>o.go('item:'+x.item),o.type('item:'+x.item),x.state!=='active'&&x.state,x.path.length===1?'directly':'through '+o.name('item:'+by));b.classList.add('hop');b.dataset.key='item:'+x.item}
 if(of==='assets')for(const a of r)row(a.name,()=>show('Inventory','Assets',a.record),a.kind)
 if(of==='contracts')for(const c of r){const [,s]=row(c.name,()=>show('Inventory','Contracts',c.record),c.provider,c.what?'':'No date recorded');if(c.what){const d=add(s,'span',dueOf(c),'due');d.dataset.due=c.due}}
 if(of==='articles')for(const a of r){const [,s]=row(a.title,()=>show('Knowledge',{article:a.article}),a.review_on?'':'No review date');if(a.review_on){const d=add(s,'span',(a.overdue?'Review was due on ':'Review on ')+measure.day(a.review_on),'due');d.dataset.due=a.overdue?'soon':''}}
}
function tell(box,kind,words){const el=add(box,'span',words);icon(el,'',TELLS[kind]);return el}

// The addresses of one application. They are facts and no CI, so the box has no light and no thick frame, and each line in it opens a website.
function addressBox(list,r,press){
 const el=add(list,'div','','box sites'),names=webNames(r.of.opens);el.dataset.of='item:'+r.of.item;button(el,r.of.name,()=>press('item:'+r.of.item),'quiet').setAttribute('aria-label','Go to '+r.of.name);icon(el,'',TELLS.opens);add(el,'small',addressCount(names.length,r.of.cdn))
 const all=add(el,'div'),some=r.of.cdn?.length<names.length?r.of.cdn:[],rows=names.map((x,i)=>{const a=webLink(all,x);if(some.includes(x))add(a,'small','CDN');a.hidden=i>=r.most;return a})
 if(names.length>r.most){const more=button(el,'Show '+(names.length-r.most)+' more',()=>{for(const a of rows)a.hidden=false;more.remove();rows[r.most].focus()},'quiet')}
 return el
}

// Layers of boxes. o.press: what a press does. o.count: what a press on a number does, and without it the number of CIs stands in words. o.most: how many of a layer stand there at once. Returns how to put them in order again.
function layerBoxes(box,layers,o){
 const all=layers.map(l=>{
  const el=add(box,'section','','layer');el.dataset.group=l.group;if(l.most)el.classList.add('plugs');const own=l.rows.filter(r=>!r.away).reduce((n,r)=>n+(r.of?webNames(r.of.opens).length:1),0),title=add(el,'h2',l.name);if(own)add(title,'small',' · '+own)
  const list=add(el,'div','','boxes'),more=button(el,'',()=>{whole=true;show_();o.moved?.()},'quiet');let whole=false
  let level=l.rows[0]?.level
  for(const r of l.rows){
   if(r.level!==level){add(list,'i','','turn');level=r.level}
   if(r.of){o.box?.(addressBox(list,r,o.press),r);continue}
   const names=o.opens?[]:webNames(r.opens||[])
   const key='item:'+r.item,device=!o.count&&r.devices?.length,paid=(r.contracts||[]).filter(c=>c.due),counted=o.count&&Object.values(COUNTS).some(c=>c.of(r)),own=device||paid.length||counted
   // A box with a device, a contract or a number leads to several places, so it holds several buttons. The first one lies under everything and is as large as the box.
   const b=own?add(list,'div','','box hop two'):button(list,'',()=>o.press(key),'box hop');if(own)button(b,'',()=>o.press(key),'press').setAttribute('aria-label',r.name);b.dataset.key=key;b.dataset.row=r.rank??'';b.classList.toggle('away',!!r.away)
   // The ports in use stand on the upper edge, and each cable ends at its number.
   if(r.ports?.length){b.classList.add('switch');const all=add(b,'span','','ports');all.setAttribute('aria-hidden','true');for(const n of r.ports)add(all,'span',String(n)).dataset.port=n}
   icon(b,'',signOf(o.g,key));add(b,'strong',r.name);add(b,'small',typeName(o.g,o.g.nodes[key])+ofProduct(r.name,r.product||'')+(shortStatus(o.g.nodes[key])?' · '+shortStatus(o.g.nodes[key]):''));if(r.called)add(b,'small','Also called '+r.called,'standsat');if(r.reserve)add(b,'small',r.reserve,'standsat');if(o.at&&r.at)add(b,'small',r.at,'standsat')
   if(counted)counts(b,r,key,o.count)
   if(device||paid.length||r.stops&&!o.count||r.outages||names.length){const told=add(b,'span','','told');if(r.stops&&!o.count)tell(told,'stops',COUNTS.impact.words(r.stops));if(names.length)tell(told,'opens',names.length===1?names[0].replace(/^https?:\/\//i,''):addressCount(names.length));if(r.outages)tell(told,'outages',r.outages+(r.outages===1?' outage':' outages'));/* Last, so that a press in the middle still leads to the CI. */for(const c of paid)contractLink(tell(told,'contract',''),c);if(device)deviceLink(tell(told,'device',''),r.devices)}
   o.box?.(b,r)
  }
  const show_=()=>{const rows=[...list.children].filter(b=>!b.matches('.turn'));rows.forEach((b,i)=>b.hidden=!whole&&i>=(l.most||o.most)&&!b.matches('.centre'));const n=rows.filter(b=>b.hidden).length;more.hidden=!n;more.textContent='Show '+n+' more'}
  show_();return {list,show:show_}
 })
 // rank: a number for each box, the lowest first. Boxes with the same number keep their order.
 return rank=>{for(const {list,show} of all){list.append(...[...list.children].map((b,i)=>[rank(b),i,b]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]).map(x=>x[2]));show()}}
}

// The lines run like cables: down from a box, along a track of their own between two rows, and beside the boxes of a row they only pass.
// Lines to the same place share one track, as in a cable duct. Different ones never lie on each other.
// rows: from the top, each with its boxes; signs of a box: from where to where a port sign stands on its upper edge. links: from, to, kind (what may share a track) and at (the place on the box, for a port). Returns the points of each link, from its box to the other one.
function cables(rows,links,width){
 const STEP=9,where=new Map(rows.flatMap((r,i)=>r.boxes.map(b=>[b.key,{i,b}]))),nets=new Map(),sides=new Map()
 const middle=l=>l.reduce((a,b)=>a+b,0)/l.length,free=(used,x,gap)=>used.every(u=>Math.abs(u-x)>=gap)
 for(const l of links){
  const a=where.get(l.from),b=where.get(l.to),top=a.i<b.i,key=[l.to,l.kind,top,l.at??''].join()
  if(!nets.has(key))nets.set(key,{key,top,t:b.i,b:b.b,at:l.at,links:[],x:{},y:{},out:{}});const n=nets.get(key);n.links.push({l,a});l.net=n
 }
 // Every line leaves and arrives at a place of its own on the edge of a box, on the side to which it goes.
 const slot=(key,side,want,set)=>{const k=key+side;if(!sides.has(k))sides.set(k,[]);sides.get(k).push({want,set})}
 for(const n of nets.values()){
  if(n.at==null)slot(n.b.key,n.top?'top':'bottom',middle(n.links.map(x=>x.a.b.x)),x=>n.enter=x);else n.enter=n.at
  for(const {a} of n.links)if(!(a.b.key in n.out)){n.out[a.b.key]=a.b.x;slot(a.b.key,n.top||a.i===n.t?'bottom':'top',n.b.x,x=>n.out[a.b.key]=x)}
 }
 // A line without a port ends beside the signs of the ports, not behind them.
 const open=(x,b,side)=>side==='bottom'||!b.signs?.some(([l,r])=>x>l-6&&x<r+6)
 for(const [k,all] of sides){
  const [,key,side]=k.match(/^(.*)(top|bottom)$/),{b}=where.get(key),gap=Math.min(20,(b.right-b.left-36)/all.length),at=all.sort((x,y)=>x.want-y.want).map((s,i)=>b.x+(i-(all.length-1)/2)*gap)
  if(!at.every(x=>open(x,b,side))){const used=[];at.forEach((want,i)=>{let best=null;for(let x=b.left+12;x<=b.right-12;x++)if(open(x,b,side)&&free(used,x,10)&&(best===null||Math.abs(x-want)<Math.abs(best-want)))best=x;used.push(at[i]=best??want)});at.sort((x,y)=>x-y)}
  all.forEach((s,i)=>s.set(at[i]))
 }
 // Almost below each other: a straight line instead of a small step.
 for(const n of nets.values())if(n.at==null&&n.links.length===1){
  const {a}=n.links[0],k=a.b.key,alone=(key,side)=>sides.get(key+side).length===1,inside=(x,b,side)=>x>b.left+12&&x<b.right-12&&open(x,b,side);if(Math.abs(a.i-n.t)!==1||Math.abs(n.out[k]-n.enter)>=24)continue
  if(alone(k,n.top?'bottom':'top')&&inside(n.enter,a.b,n.top?'bottom':'top'))n.out[k]=n.enter;else if(alone(n.b.key,n.top?'top':'bottom')&&inside(n.out[k],n.b,n.top?'top':'bottom'))n.enter=n.out[k]
 }
 // Beside the boxes: the free track that is nearest to where the line goes.
 const used=rows.map(()=>[]),ends=rows.map(()=>[]),list=[...nets.values()].sort((a,b)=>a.t-b.t||a.enter-b.enter)
 for(const n of list){ends[n.t].push([n,n.enter]);for(const {a} of n.links)ends[a.i].push([n,n.out[a.b.key]])}
 for(const n of list){
  const from=n.links.map(x=>x.a.i),far=n.top?Math.min(...from):Math.max(...from);let want=n.enter
  for(let r=n.top?n.t-1:n.t+1;n.top?r>far:r<far;r+=n.top?-1:1){
   let best=null
   const others=[r-1,r+1].flatMap(i=>[...(used[i]||[]).filter(u=>u!==n.x[i]),...(ends[i]||[]).filter(([m])=>m!==n).map(([,x])=>x)])
   for(const [gap,edge,near] of [[STEP,12,6],[STEP,8,0],[6,8,0],[3,6,0]]){if(best!==null)break;for(let x=8;x<width-7;x+=2)if(rows[r].boxes.every(b=>x<b.left-edge||x>b.right+edge)&&free(used[r],x,gap)&&free(others,x,near)&&(best===null||Math.abs(x-want)<Math.abs(best-want)))best=x}
   want=n.x[r]=best??want;used[r].push(want)
  }
 }
 // Between two rows: each line gets a height of its own where it runs across.
 for(let c=0;c<rows.length;c++){
  const across=[],lanes=[]
  for(const n of list){
   if(n.top?c>=n.t:c<n.t)continue
   const up=[n.top?n.x[c]:c===n.t?n.enter:n.x[c]],down=[n.top&&c+1===n.t?n.enter:n.x[c+1]]
   for(const {a} of n.links)if(a.i===c&&(n.top||c===n.t))up.push(n.out[a.b.key]);else if(!n.top&&a.i===c+1)down.push(n.out[a.b.key])
   const [u,d]=[up,down].map(l=>l.filter(x=>x!=null)),xs=[...u,...d]
   if(xs.length>1&&Math.max(...xs)-Math.min(...xs)>1)across.push({n,u,d,a:Math.min(...xs),b:Math.max(...xs)})
  }
  across.sort((x,y)=>x.a-y.a||y.b-x.b)
  // A line that comes from above at the place where another one goes on downwards has to turn first.
  const first=(o,s)=>o!==s&&o.u.some(x=>s.d.some(y=>Math.abs(x-y)<8))
  for(let left=[...across];left.length;){
   const s=left.find(s=>!left.some(o=>first(o,s)))||left[0],from=Math.max(0,...across.filter(o=>o.lane!=null&&first(o,s)).map(o=>o.lane+1))
   let l=from;while(lanes[l]?.some(o=>s.a<=o.b+8&&s.b>=o.a-8))l++
   while(lanes.length<=l)lanes.push([]);lanes[l].push(s);s.lane=l;left=left.filter(x=>x!==s)
  }
  const top=rows[c].bottom+9,room=(rows[c+1]?.top??top+30)-14-top,step=Math.min(STEP,room/Math.max(1,lanes.length));for(const s of across)s.n.y[c]=top+(room-step*(lanes.length-1))/2+s.lane*step
 }
 return links.map(l=>{
  const n=l.net,a=where.get(l.from),x=n.out[l.from],points=[],to=(nx,c)=>{const px=points.at(-1)[0];if(n.y[c]!=null&&Math.abs(nx-px)>.5)points.push([px,n.y[c]],[nx,n.y[c]])}
  points.push([x,n.top||a.i===n.t?a.b.bottom:a.b.top])
  if(n.top)for(let c=a.i;c<n.t;c++)to(c+1===n.t?n.enter:n.x[c+1],c);else for(let c=a.i===n.t?n.t:a.i-1;c>=n.t;c--)to(c===n.t?n.enter:n.x[c],c)
  points.push([n.enter,n.top?n.b.top-(l.rise||0):n.b.bottom]);return points
 })
}
// The points as a line with round corners. It starts at the arrow, so that the dashes of lines on one track fall together.
function wayOf(points){
 const p=[...points].reverse().filter((x,i,all)=>!i||Math.hypot(x[0]-all[i-1][0],x[1]-all[i-1][1])>.5),toward=(a,b,r)=>{const d=Math.hypot(b[0]-a[0],b[1]-a[1]),t=Math.min(r,d/2)/d;return [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t].map(v=>+v.toFixed(1)).join(' ')}
 return 'M'+p[0].join(' ')+p.slice(1).map((x,i)=>i+2<p.length?'L'+toward(x,p[i],8)+'Q'+x.join(' ')+' '+toward(x,p[i+2],8):'L'+x.join(' ')).join('')
}

// What belongs to a needed CI and is not needed itself. It is named below the map, so that nobody looks for it in vain.
function notDrawn(box,name,left,go){
 if(!left?.length)return
 const el=add(box,'details','','beside');add(el,'summary','Not drawn · '+left.length)
 add(el,'p','Nothing recorded says that '+name+' needs '+(left.length===1?'this CI. If it does':'these CIs. If it does')+', connect them with “depends on”.')
 const all=add(el,'ul','','plain');for(const r of left){const row=add(all,'li');button(row,r.name,()=>go(r),'quiet');add(row,'small','“'+r.part+'” is part of “'+r.whole+'”')}
}
// The whole chain of one CI: what stops with it above, what it needs below. The drawing and the text to take along are made from this.
// found: the CIs of each layer in their order. drawn: the links between two of them. unsure: nobody knows whether a fault gets through a link.
async function chainOf(g,key,edges,at=''){
 const id=key.slice(5),[up,down]=await Promise.all(['affects','needs'].map(way=>api('/inventory/layers/'+encodeURIComponent(id)+'?way='+way+(at?'&place='+encodeURIComponent(at):''))))
 const found=new Map(),group={},rows=new Map([[id,{item:id,name:up.name,effect:'me',at:up.at,stops:up.stops,outages:up.outages}]])
 for(const way of [down,up])for(const l of way.layers){group[l.name]=l.group;for(const r of l.rows)if(r.effect!=='no'&&!(rows.get(r.item)?.effect==='yes')&&r.item!==id)rows.set(r.item,{...r,in:l.name})}
 rows.get(id).in=up.layer;Object.assign(rows.get(id),{product:up.product,called:up.called,opens:up.opens,devices:up.devices,cdn:up.cdn,contracts:up.contracts,articles:up.articles,plugged:up.plugged})
 // Addresses that belong to an application of this chain. With several applications each one shows fewer.
 const open=[...rows.values()].filter(r=>webNames(r.opens||[]).length),SITES='Websites and access'
 for(const r of open)rows.set('sites:'+r.item,{item:'sites:'+r.item,name:r.name,effect:r.effect,in:SITES,of:r,most:open.length>1?2:6})
 if(open.length)group[SITES]=up.of[SITES]
 // Neighbours stand near each other: each layer follows the order of the one that is nearer to the CI in the middle.
 const drawn=edges.filter(e=>e.source!==e.target&&rows.has(e.source.slice(5))&&rows.has(e.target.slice(5))&&e.source.startsWith('item:')&&e.target.startsWith('item:'))
 const leads=open.map(r=>({source:'item:sites:'+r.item,target:'item:'+r.item,relation:'opens'}))
 // Which port each line goes to, and how high a CI stands above others of its own layer: what is plugged into a switch stands directly above it.
 const portsAt=e=>rows.get(e.source.slice(5))?.plugged?.find(p=>p.item===e.target.slice(5))?.ports||[]
 for(const e of drawn){const to=rows.get(e.target.slice(5)),p=portsAt(e);if(p.length)to.ports=[...new Set([...(to.ports||[]),...p])].sort((a,b)=>a-b)}
 const inner=drawn.filter(e=>rows.get(e.source.slice(5)).in===rows.get(e.target.slice(5)).in),DEEP=6
 for(const r of rows.values())r.level=0
 // A circle has no top, so the counting ends.
 for(let i=0;i<DEEP;i++)for(const e of inner){const a=rows.get(e.source.slice(5)),b=rows.get(e.target.slice(5));a.level=Math.min(DEEP,Math.max(a.level,b.level+1))}
 const near={};for(const e of [...drawn,...leads])for(const [a,b] of [[e.source,e.target],[e.target,e.source]])(near[a.slice(5)]||=[]).push(b.slice(5))
 const place=new Map([[id,0]]),middle=up.order.indexOf(up.layer),steps=up.order.map((name,i)=>[Math.abs(i-middle),name]).sort((a,b)=>a[0]-b[0]).map(x=>x[1])
 for(const name of steps){
  const all=[...rows.values()].filter(r=>r.in===name),order=[]
  // From the level that others hang on upwards. What is plugged in stands in the order of the ports.
  const at=r=>{const n=(near[r.item]||[]).filter(k=>place.has(k)).map(k=>{const p=r.plugged?.find(x=>x.item===k)?.ports[0],on=rows.get(k).ports||[];return place.get(k)+(p==null?0:on.indexOf(p)/on.length-.5)});return r.item===id?-99:n.length?n.reduce((a,b)=>a+b)/n.length:99}
  for(const level of [...new Set(all.map(r=>r.level))].sort((a,b)=>a-b)){
   const own=all.filter(r=>r.level===level).map(r=>[r.effect==='unclear'?1:0,at(r),r]).sort((a,b)=>(a[2].item===id?-1:b[2].item===id?1:0)||a[0]-b[0]||a[1]-b[1]||a[2].name.localeCompare(b[2].name)).map(x=>x[2])
   own.forEach((r,i)=>{if(r.item!==id)place.set(r.item,i-(own.length-1)/2)});order.unshift(...own)
  }
  found.set(name,order)
 }
 const unsure=e=>[e.source,e.target].some(k=>rows.get(k.slice(5)).effect==='unclear')
 return {id,up,down,rows,group,found,order:up.order,drawn,leads,portsAt,unsure}
}
// The chain as boxes, with a line for each link between two boxes that stand there.
// o.choose: a press on a line. Returns what the page needs to know: which links are drawn, and what lies below.
async function chainInLayers(box,g,key,edges,o){
 const wait=add(box,'p','Loading…');wait.setAttribute('role','status')
 let chain;try{chain=await chainOf(g,key,edges,o.at)}catch(e){failed(wait,e);return}
 if(!box.isConnected)return
 const {id,up,down,rows,group,found,drawn,leads,portsAt,unsure}=chain
 wait.remove();const said=o.places(up);if(said&&up.place)said.textContent='What stands elsewhere is drawn paler.'
 const stops=up.layers.flatMap(l=>l.rows).filter(r=>r.effect==='yes').length
 add(box,'p',stops?'If '+up.name+' stops, '+stops+(stops===1?' CI stops':' CIs stop')+' with it.':up.note)
 for(const x of [up,down])if(x.later)add(box,'p',x.later,'hint')
 const groups=enoughIn(up,down);for(const e of groups)add(box,'p',enoughFor(e),'hint').dataset.enough=e.item
 const map=add(box,'div','','layers wired'),svg=(parent,tag,attributes)=>{const el=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attributes))el.setAttribute(k,v);parent.append(el);return el}
 const lines=svg(map,'svg',{class:'lines'}),defs=svg(lines,'defs',{}),paths=svg(lines,'g',{});for(const id of ['arrow','arrow-open'])svg(svg(defs,'marker',{id,viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:8,markerHeight:8,orient:'auto-start-reverse'}),'path',{d:'M0 0L10 5L0 10z'})
 const boxes=new Map();layerBoxes(map,up.order.filter(n=>found.get(n)?.length).map(name=>({name,group:group[name]||up.of[name],rows:found.get(name),...(found.get(name).some(r=>r.ports)?{most:16}:{})})),{g,at:!up.place,opens:true,most:o.most,press:o.press,count:o.count,moved:()=>draw(),
  box(b,r){boxes.set('item:'+r.item,b);b.classList.toggle('centre',r.item===id);if(r.item===id)b.setAttribute('aria-current','true');b.classList.toggle('open',r.effect==='unclear')
   // Who looks at a box sees which lines are its own.
   for(const [on,off] of [['pointerenter','pointerleave'],['focusin','focusout']]){b.addEventListener(on,()=>only('item:'+r.item));b.addEventListener(off,()=>only(''))}}})
 const told_=e=>{const p=portsAt(e);return sentence(g,e)+(p.length?' '+portWords(p)+'.':'')+(enoughAt(groups,e.ref)?' '+enoughAt(groups,e.ref).says+'.':'')}
 // Lines step back for the box that somebody looks at, and for a list beside the map. kept: the CIs of this list.
 let near_='',kept=null;const real=k=>k.replace('item:sites:','item:'),far=p=>near_?p.dataset.from!==near_&&p.dataset.to!==near_:!!kept&&!(kept.has(real(p.dataset.from))&&kept.has(real(p.dataset.to)))
 const paint=()=>{for(const p of paths.children)p.classList.toggle('far',far(p))},only=k=>{near_=k;paint()}
 function draw(){
  const held=document.activeElement?.closest?.('.lines [data-edge]')?.dataset.edge
  paths.replaceChildren();const base=map.getBoundingClientRect();if(!base.width)return
  const at=(key,b)=>{const r=b.getBoundingClientRect();return {key,x:r.left-base.left+r.width/2,left:r.left-base.left,right:r.right-base.left,top:r.top-base.top,bottom:r.bottom-base.top,signs:[...b.querySelectorAll('[data-port]')].map(p=>{const q=p.getBoundingClientRect();return [q.left-base.left,q.right-base.left]})}},twice={},stand=[]
  for(const [key,b] of boxes)if(!b.hidden){const r=at(key,b),row=stand.find(x=>Math.abs(x.top-r.top)<2);if(row){row.boxes.push(r);row.bottom=Math.max(row.bottom,r.bottom)}else stand.push({top:r.top,bottom:r.bottom,boxes:[r]})}
  stand.sort((a,b)=>a.top-b.top)
  const shown=[...drawn,...leads].filter(e=>!boxes.get(e.source).hidden&&!boxes.get(e.target).hidden)
  const ways=cables(stand,shown.map(e=>{const pair=[e.source,e.target].sort().join(),n=twice[pair]=(twice[pair]??-1)+1,port=portsAt(e)[0],plug=port!=null&&boxes.get(e.target).querySelector('[data-port="'+port+'"]')?.getBoundingClientRect();return {from:e.source,to:e.target,...(plug?{at:plug.left-base.left+plug.width/2,rise:boxes.get(e.target).getBoundingClientRect().top-plug.top}:{}),kind:[e.relation==='opens'?'opens':edgeSure(e)+!unsure(e),n].join()}}),base.width)
  for(const [i,e] of shown.entries()){
   const d=wayOf(ways[i])
   // The line of an address box is no link between two CIs, so there is nothing to press.
   if(e.relation==='opens'){svg(svg(paths,'g',{'aria-hidden':'true','data-from':e.source,'data-to':e.target,class:'link sites'}),'path',{d,class:'line','marker-start':'url(#arrow-open)'});continue}
   const clear=!unsure(e),g_=svg(paths,'g',{role:'button',tabindex:0,'aria-label':told_(e),'data-edge':edgeID(e),'data-from':e.source,'data-to':e.target,class:'link '+(edgeSure(e)||'plain')+(clear?'':' open')})
   svg(g_,'title',{}).textContent=told_(e);svg(g_,'path',{d,class:'line','marker-start':'url(#arrow'+(clear?'':'-open')+')'});svg(g_,'path',{d,class:'hit'})
   g_.onclick=()=>o.choose(e);g_.onkeydown=x=>{if(x.key==='Enter'||x.key===' '){x.preventDefault();o.choose(e)}}
   if(held===edgeID(e))g_.focus({preventScroll:true})
  }
  paint()
 }
 draw();const watch=new ResizeObserver(()=>{if(map.isConnected)draw();else watch.disconnect()});watch.observe(map)
 return {rows,keep:keys=>{kept=keys;paint()},left:down.left,links:new Set(drawn.map(e=>e.ref||edgeID(e))),below:down.layers.flatMap(l=>l.rows).filter(r=>r.effect==='yes').sort((a,b)=>a.path.length-b.path.length)}
}
