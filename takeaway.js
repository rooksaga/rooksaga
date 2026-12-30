// A piece of the map to take along, as text. The format is Mermaid: many wikis draw it as a picture.
// Names are text of others. Everything that could mean something in Mermaid becomes its number, so a name can never add a line, a link or a box.
const MERMAID={
 text:s=>String(s).replace(/\s+/g,' ').trim()
  // An icon code and a formula are read after the numbers, so an invisible sign keeps their parts apart.
  .replace(/:(?=fa-)|\$(?=\$)/g,c=>c+'\u2060').replace(/[^\p{L}\p{M}\p{N} .,()/-]/gu,c=>'#'+c.codePointAt(0)+';')
  // At the beginning a number with a dot or a line would start a list, and www. would start a link.
  .replace(/^(\d+)([.)])/,(_,n,c)=>n+'#'+c.charCodeAt(0)+';').replace(/^-/,'#45;').replace(/\bwww\./gi,x=>x.slice(0,3)+'#46;'),
 // layers: from the top, each with its rows: key, name, kind. links: from, to, says and open (nobody knows whether a fault gets through). middle: the key of the CI it is about.
 of(layers,links,middle,day){
  const id=new Map(layers.flatMap(l=>l.rows).map((r,i)=>[r.key,'n'+i])),text=MERMAID.text,known=links.filter(l=>id.has(l.from)&&id.has(l.to))
  return ['```mermaid','%% As recorded on '+day,'flowchart TB',
   ...layers.flatMap((l,i)=>[' subgraph l'+i+'["'+text(l.name)+'"]',...l.rows.map(r=>'  '+id.get(r.key)+'["'+text(r.name)+'<br>'+text(r.kind)+'"]'),' end']),
   ...known.map(l=>' '+id.get(l.from)+(l.open?' -.->':' -->')+'|"'+text(l.says)+'"| '+id.get(l.to)),
   ...(id.has(middle)?[' style '+id.get(middle)+' stroke-width:4px']:[]),'```'].join('\n')
 }
}
// Closed until somebody wants it. The text is made when it opens, so a phone, which draws no lines, gives the same one.
function takeAlong(box,g,key,edges){
 const el=add(box,'details','','takealong');add(el,'summary','Take this map with you');const body=add(el,'div');let begun=false
 async function fill(){
  body.replaceChildren();const wait=add(body,'p','Loading…');wait.setAttribute('role','status')
  let c;try{c=await chainOf(g,key,edges)}catch(e){return failed(wait,e,fill)}
  const layers=c.order.map(name=>({name,rows:(c.found.get(name)||[]).filter(r=>!r.of).map(r=>({key:'item:'+r.item,name:r.name,kind:typeName(g,g.nodes['item:'+r.item])}))})).filter(l=>l.rows.length)
  const n=layers.reduce((n,l)=>n+l.rows.length,0),groups=enoughIn(c.up,c.down),said=MERMAID.of(layers,c.drawn.map(e=>({from:e.source,to:e.target,says:e.relation+(enoughAt(groups,e.ref)?', '+enoughAt(groups,e.ref).says:''),open:c.unsure(e)})),key,measure.today())
  body.replaceChildren();add(body,'p','GitHub, GitLab and many wikis draw this text as a picture. The format is called Mermaid. Paste it as it is.')
  add(body,'p','It names '+n+(n===1?' CI, its kind':' CIs, their kinds and how they are connected')+', and nothing else. Look at the names before you paste it where others can read them.')
  // Such places draw no more than this many lines.
  if(c.drawn.length>500)add(body,'p','This chain has '+c.drawn.length+' connections. Many places draw at most 500. Take the map of a smaller piece.','tag')
  const act=add(body,'div','','tools'),pre=add(body,'pre',said,'way');pre.tabIndex=0;pre.setAttribute('role','region');pre.setAttribute('aria-label','The map as text')
  const copy=button(act,'Copy',async()=>{try{await navigator.clipboard.writeText(said);copy.textContent='Copied'}catch{getSelection().selectAllChildren(pre);copy.textContent='Select the text and copy it'}})
 }
 el.ontoggle=()=>{if(el.open&&!begun){begun=true;fill()}}
 return el
}
