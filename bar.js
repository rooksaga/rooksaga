// One bar for every long list: search, filter, group and sort. The choice stands in the address, so Back and a shared
// link lead to the same list. A short list has the search only, because options for ten rows are more work than reading them.
const LONG=12,LISTS={items:['Inventory','Items'],services:['Inventory','Services'],assets:['Inventory','Assets'],contracts:['Inventory','Contracts'],articles:['Knowledge',{page:'Articles'}]}
// How each list was left, and what it showed: for the way back from a record, and for the list beside it on a large screen.
const listLeft={},listShown={}
const inAddress=()=>new URLSearchParams(location.hash.startsWith('#list=')?location.hash.slice(1):'')
// A list by its address, for a shared link and for a new window.
function openList(){
 const to=LISTS[inAddress().get('list')]||LISTS.items
 history.replaceState({tab:to[0],...(to[1]?{focus:to[1]}:{})},'',location.hash);backwards=true
 try{show(...to)}finally{backwards=false}
}
function backToList(name){show(...LISTS[name]);if(listLeft[name])history.replaceState(history.state,'',listLeft[name])}
// Places from the outside to the inside, and whether a record stands somewhere inside of one.
const inside=(places,at,wanted)=>{while(at){if(at===wanted)return true;at=places[at]?.parent}return false}
const pathTo=(places,at)=>{const names=[];while(places[at]){names.unshift(places[at].name);at=places[at].parent}return names.join(' / ')}
const NOWHERE='missing'
const placeFacet=places=>({key:'place',label:'Location',of:r=>r.where.length?r.where:[NOWHERE],name:v=>v===NOWHERE?'Location missing':pathTo(places,v),
 has:(r,v)=>v===NOWHERE?!r.where.length:r.where.some(w=>inside(places,w,v)),
 // A place around several others can be chosen too.
 more:used=>used.flatMap(v=>{const up=[];for(let at=places[v]?.parent;at;at=places[at]?.parent)up.push(at);return up})})

/* o.name: name in the address. o.words: one, many. o.rows: what is listed, each with id, name, text for the search, changed, closed
   and the values of the facets. o.facets, o.groups, o.sorts: only what makes sense for this list, the first one is the default.
   o.view: a choice of what is listed at all. o.row(box,r,sort) draws one. o.drawn(rows) is told what is shown now. */
function listBar(head,body,o){
 const p=inAddress(),mine=p.get('list')===o.name?p:new URLSearchParams(),all=()=>o.view?o.rows(at.view):o.rows
 const at={q:mine.get('q')||o.search||'',view:mine.get('show')||o.view?.value||'',group:mine.get('group')||o.groups[0].key,sort:mine.get('sort')||o.sorts[0].key}
 if(o.view&&!o.view.options.some(([v])=>v===at.view))at.view=o.view.value
 if(!o.groups.some(g=>g.key===at.group))at.group=o.groups[0].key
 if(!o.sorts.some(s=>s.key===at.sort))at.sort=o.sorts[0].key
 const find=document.createElement('input');find.type='search';find.placeholder='Search '+o.words[1];find.setAttribute('aria-label',find.placeholder);find.value=at.q;head.prepend(find)
 // What can be chosen comes from what is there. One value for all of them is no choice.
 const facets=o.facets.map(f=>{
  const used=[...new Set(all().flatMap(f.of))],options=[...new Set([...used,...(f.more?.(used)||[])])].map(v=>[v,f.name(v)]).sort((a,b)=>(a[0]===NOWHERE)-(b[0]===NOWHERE)||a[1].localeCompare(b[1])),wanted=mine.get(f.key)
  at[f.key]=options.some(([v])=>v===wanted)?wanted:'';return {has:(r,v)=>f.of(r).includes(v),...f,options}
 }).filter(f=>f.options.length>1||f.gap&&f.options.length)
 const chosen=()=>facets.filter(f=>at[f.key]),long=all().length>LONG||chosen().length>0||mine.has('group')||mine.has('sort')
 const more=add(body,'div','','bar'),folded=button(more,'',()=>{const open=options.classList.toggle('open');folded.setAttribute('aria-expanded',open)},'baropen'),options=add(more,'div','','baroptions'),selects={}
 folded.setAttribute('aria-expanded','false')
 function choose(key,label,choices,box=options){
  const el=add(add(box,'label',label),'select');for(const [v,t] of choices)add(el,'option',t).value=v
  el.dataset.choice=key;el.value=at[key];el.onchange=()=>{at[key]=el.value;draw()};selects[key]=el;return el
 }
 if(o.view&&!o.view.only)choose('view',o.view.label,o.view.options)
 if(long){
  for(const f of facets)choose(f.key,f.label,[['',f.all||'All'],...f.options])
  if(o.groups.length>1)choose('group','Group by',o.groups.map(g=>[g.key,g.label]))
  if(o.sorts.length>1)choose('sort','Sort by',o.sorts.map(s=>[s.key,s.label]))
 }
 more.hidden=!options.children.length
 const told=add(body,'div','','barsaid'),count=add(told,'p'),chips=add(told,'div','','chips'),list=o.list||add(body,'section','','panel items table');count.setAttribute('role','status')
 const clear=()=>{for(const f of facets){at[f.key]='';if(selects[f.key])selects[f.key].value=''}at.q=find.value='';draw();find.focus()}
 let wait=0
 function address(){
  const next=new URLSearchParams({list:o.name});if(at.q.trim())next.set('q',at.q.trim())
  for(const f of chosen())next.set(f.key,at[f.key])
  if(o.view&&at.view!==o.view.value)next.set('show',at.view)
  if(long&&at.group!==o.groups[0].key)next.set('group',at.group)
  if(long&&at.sort!==o.sorts[0].key)next.set('sort',at.sort)
  listLeft[o.name]=[...next].length>1?'#'+next:location.pathname
  try{history.replaceState(history.state,'',listLeft[o.name])}catch{}
 }
 function draw(first=false){
  const q=at.q.trim().toLowerCase(),fits=all().filter(r=>r.text.includes(q)&&chosen().every(f=>f.has(r,at[f.key])))
  // What is over stands below, folded, unless somebody asks for exactly that.
  const asked=chosen().some(f=>f.ends),open=fits.filter(r=>asked||!r.closed),past=fits.filter(r=>!asked&&r.closed)
  const by=o.sorts.find(s=>s.key===at.sort),order=(a,b)=>by.order?.(a,b)||a.name.localeCompare(b.name);open.sort(order);past.sort(order)
  list.replaceChildren();const shown=[]
  const put=(box,r)=>{shown.push(r);o.row(box,r,at.sort)}
  const kind=long&&o.groups.find(g=>g.key===at.group&&g.of)
  if(kind){
   const groups=new Map();for(const r of open){const k=kind.of(r);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(r)}
   for(const [k,part] of [...groups].sort((a,b)=>(a[0]===NOWHERE)-(b[0]===NOWHERE)||kind.name(a[0]).localeCompare(kind.name(b[0])))){add(list,'h2',kind.name(k)+' · '+part.length);for(const r of part)put(list,r)}
  }else for(const r of open)put(list,r)
  if(past.length){const box=add(list,'details','','invbox');add(box,'summary',o.over+' · '+past.length);box.open=!!q&&!open.length;for(const r of past)put(box,r)}
  if(!open.length&&!past.length&&all().length)add(list,'p','Nothing matches.')
  listShown[o.name]=shown.map(r=>r.id);if(typeof railWords==='string')railWords=''
  const filtered=!!q||chosen().length>0,n=open.length||past.length,what=n===1?o.words[0]:o.words[1]
  count.textContent=filtered?n+' '+what+(n===1?' matches':' match'):long?n+' '+what:'';count.hidden=!count.textContent
  chips.replaceChildren()
  for(const f of chosen()){const name=f.options.find(([v])=>v===at[f.key])[1],b=button(chips,name,()=>{at[f.key]='';if(selects[f.key])selects[f.key].value='';draw();(selects[f.key]?.offsetParent?selects[f.key]:folded).focus()},'chip');b.setAttribute('aria-label','Remove the filter '+f.label+': '+name)}
  if(filtered)button(chips,'Clear all',clear,'quiet')
  folded.textContent=(long?'Filter and sort':o.view?.label||'')+(chosen().length?' · '+chosen().length:'')
  if(!first||mine.size)address();else listLeft[o.name]=location.pathname
  o.drawn?.(open.length?open:past,first)
 }
 find.oninput=()=>{clearTimeout(wait);wait=setTimeout(()=>{if(find.isConnected){at.q=find.value;draw()}},150)}
 find.onkeydown=e=>{if(e.key==='Enter'){clearTimeout(wait);at.q=find.value;draw()}}
 draw(true)
 return {draw}
}
const lately=(a,b)=>(b.changed||'').localeCompare(a.changed||'')
