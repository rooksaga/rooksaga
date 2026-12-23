// Everything that waits for a decision, in one list. Each kind keeps its own rules and rights, the server checks them.
const KINDS={Proposals:'Proposals',Duplicates:'Reconciliation','From automation':'From automation','From articles':'From articles'}
// A list tells the page around it how many entries are open, also after each decision.
const openHere=(root,count)=>root.tell?.(count)
function duplicatesView(root){
 const counts=[0,0,0],tell=(i,n)=>{counts[i]=n;openHere(root,counts[0]+counts[1]+counts[2])},boxes=[0,1,2].map(i=>{const box=add(root,'div');box.tell=n=>tell(i,n);return box})
 return Promise.all([
  successors(boxes[0]),
  api('/identity').then(pairs=>showMatches(boxes[1],rows,pairs)).catch(e=>{add(boxes[1],'p',e.message);button(boxes[1],'Try again',load)}),
  myRole==='administrator'?graphView(boxes[2],{page:'Reconciliation',bare:true}):null,
 ])
}
const DECIDE={Proposals:proposalsView,Duplicates:duplicatesView,'From automation':installedView,'From articles':toldView}
// The chosen kind stays after a decision.
let deciding=''
async function decideView(root,only=''){
 deciding=only
 const kinds=Object.keys(DECIDE).filter(k=>k!=='From automation'||myRole==='administrator'),count={},parts={}
 let settled=false
 const bar=add(root,'div','','chips'),none=add(root,'p','Loading…'),body=add(root,'div','','decide');bar.setAttribute('role','group');bar.setAttribute('aria-label','Which kind')
 none.setAttribute('role','status')
 const total=()=>kinds.reduce((n,k)=>n+(count[k]||0),0)
 function draw(){
  const ready=kinds.every(k=>k in count),kept=document.activeElement?.dataset?.kind
  bar.replaceChildren()
  for(const [k,text] of [['','Everything'],...kinds.map(k=>[k,KINDS[k]])]){
   const n=k?count[k]:total(),b=button(bar,text+(n===undefined?'':' · '+n),()=>{only=deciding=k;draw()},'chip');b.dataset.kind=k;b.setAttribute('aria-pressed',String(only===k));if(kept===k)b.focus()
  }
  body.classList.toggle('all',!only)
  for(const k of kinds)parts[k].hidden=only?only!==k:!count[k]&&!parts[k].touched
  none.hidden=ready&&!!(only||total());none.textContent=ready?'Nothing waits for a decision.':'Loading…'
 }
 for(const k of kinds){
  const part=parts[k]=add(body,'section');add(part,'h2',KINDS[k]);add(part,'p',WORDS.pages[k].says,'hint')
  const box=add(part,'div');box.tell=n=>{part.touched||=settled;count[k]=n;if(root.isConnected)draw()}
 }
 draw()
 // One kind that fails does not take the others with it. Its own message says what happened.
 await Promise.all(kinds.map(async k=>{try{await DECIDE[k](parts[k].lastChild)}catch(e){add(parts[k].lastChild,'p',e.message,'tag')}if(!(k in count))parts[k].lastChild.tell(0),parts[k].touched=true}))
 settled=true
 if(root.isConnected)draw()
}
