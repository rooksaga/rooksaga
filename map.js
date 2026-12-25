// The service map: its records, its address and its way through the history of the browser. walk.js and layers.js show it.
// It never works out impact itself.
let mapState=null,mapLive=null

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
// A list beside the map is named by its kind and the ID of its CI.
const selectionToken=x=>x.type!=='edge'?nodeToken(x.id):'e'+fingerprint(x.id)
// at: the location that is chosen on the map. It stays while somebody walks on.
const freshState=(centre,at='')=>({centre,at,selected:null})

function mapExplorer(body,g,requested,parts){
 // What a source said stands with the fact it belongs to, and the class stands in each box. As boxes of their own they would hide what depends on what.
 const nodes=Object.fromEntries(Object.entries(g.nodes).filter(([,n])=>!['Observation','class'].includes(n.kind))),edges=g.edges.filter(e=>nodes[e.source]&&nodes[e.target])
 const name=k=>nodes[k]?.name||'Unavailable record',label=k=>typeName(g,nodes[k])+' · '+name(k)
 const keys=Object.keys(nodes).sort((a,b)=>label(a).localeCompare(label(b))),root=add(body,'section');document.body.classList.add('wide')
 if(!keys.length){nothing(root,'The map draws what you record. Add a service and what it needs, then you see here what depends on what.','Open the inventory',()=>show('Inventory'));return}
 function fromAddress(){
  const wanted=new URLSearchParams(location.hash.slice(1))
  if(!wanted.has('map'))return null
  const centre=keys.find(k=>nodeToken(k)===wanted.get('map')),next=freshState(centre||'',wanted.get('at')||''),sel=wanted.get('sel')
  if(sel){
   const node=keys.find(k=>nodeToken(k)===sel),edge=edges.find(e=>'e'+fingerprint(edgeID(e))===sel)
   next.selected=edge?{type:'edge',id:edgeID(edge)}:{type:'node',id:node||sel}
  }
  const list=wanted.get('list');if(next.selected&&Object.hasOwn(COUNTS,list||''))next.selected=next.selected.type==='node'&&nodes[next.selected.id]?.kind==='item'?{type:'list',of:list,id:next.selected.id}:null
  next.lost=!centre&&wanted.get('map')!=='start';return next
 }
 // Arriving from another page: an explicit record wins, then this history entry, then the link, then the last map.
 function begin(enter){
  const entry=history.state
  // The step to this page is in the history already. Only a walk from one place on the map to another is one more, or Back would lead here again.
  if(requested&&nodes[requested])enter(requested,null,entry?.map?entry.n:0,!!(entry?.map&&entry.map.centre!==requested||entry?.item))
  else enter('',entry?.map||fromAddress()||mapState,entry?.n||0,false)
 }
 // The address carries only record identifiers or fingerprints, never names.
 const address=s=>'#map='+(s.centre?nodeToken(s.centre):'start')+(s.at?'&at='+encodeURIComponent(s.at):'')+(s.selected?.type==='list'?'&list='+s.selected.of:'')+(s.selected?'&sel='+selectionToken(s.selected):'')
 mapWalk(root,g,{nodes,edges,keys,name,label,fromAddress,begin,address},parts)
}
addEventListener('popstate',e=>{
 backwards=true
 try{
  if(e.state?.map||location.hash.startsWith('#map=')){
   if(mapLive?.alive())mapLive.restore(e.state?.map,e.state?.n)
   else show('Graph')
  }else if(e.state?.item||location.hash.startsWith('#item='))show('Inventory',e.state?.page||'Items',e.state?.item||location.hash.slice(6))
  else if(!e.state&&location.hash.startsWith('#list='))openList()
  else show(e.state?.tab||'Today',e.state?.focus,e.state?.filter)
 }finally{backwards=false}
})
