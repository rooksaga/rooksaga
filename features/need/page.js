// The title of the first page is the question of this box.
addAt('first-question',(root,title)=>{title.textContent='What do you need?';needBox(root)})
addAt('what-you-use',whatYouUse)
// The box at the top of the first page. One word or a whole sentence, and the next step under every answer.
function needBox(root){
 const box=add(root,'section','','need'),input=add(box,'input'),out=add(box,'div'),note=add(box,'p');note.setAttribute('role','status')
 input.type='search';input.maxLength=200;input.placeholder='For example: the internet is slow';input.setAttribute('aria-label','What do you need?');input.autocomplete='off'
 let turn=0,wait=null
 function group(title,rows,go){
  if(!rows.length)return 0
  add(out,'h2',title);const list=add(out,'div','','panel')
  for(const r of rows){const b=button(list,'',()=>go(r),'item');add(b,'strong',r.name);add(b,'small',r.about)}
  return rows.length
 }
 async function look(){
  const mine=++turn,text=input.value.trim();if(!text){out.replaceChildren();note.textContent='';return}
  let d;try{d=await api('/need?text='+encodeURIComponent(text))}catch(e){if(mine===turn)note.textContent=e.message;return}
  if(mine!==turn||!box.isConnected)return
  out.replaceChildren()
  const n=group('This may help',d.helps,r=>show('Knowledge',{article:r.id}))+group('Services and CIs',d.items,r=>show('Inventory',r.service?'Services':'Items',r.id))+group('People',d.people,()=>show('People'))
  note.textContent=n?'':'Nothing found. Try other words'+(visiting()?'.':', or report it.')
  if(visiting())return
  button(add(out,'div','','tools'),d.service?'Report that '+d.service.name+' does not work':'Report that something does not work',()=>show('Incidents',{report:d.service?.id||'',said:text}))
 }
 input.oninput=()=>{clearTimeout(wait);wait=setTimeout(look,250)}
 input.onkeydown=e=>{if(e.key==='Enter'){clearTimeout(wait);look()}else if(e.key==='ArrowDown'&&out.querySelector('button')){e.preventDefault();out.querySelector('button').focus()}}
}
// Whether the services of this person work. The names stand there at once, the tools need a moment.
async function whatYouUse(box){
 let d;try{d=await api('/need/services')}catch(e){add(box,'h2','What you use');return add(box,'p',e.message,'tag')}
 if(!box.isConnected)return
 add(box,'h2',d.mine?'What you use':'Services')
 const said=add(box,'p',d.rows.length?'Looking whether they work…':'No service is recorded yet.'),list=add(box,'div');said.setAttribute('role','status')
 if(!visiting())button(add(box,'div','','tools'),'Report what does not work',()=>show('Incidents',{report:''}))
 if(!d.rows.length)return
 let states={},failed=[],asked=false;draw()
 try{({states,failed}=await api('/live/states'))}catch{failed=['']}
 if(!box.isConnected)return
 asked=true;draw()
 const bad=d.rows.filter(ill),known=d.rows.filter(r=>states[r.id]&&states[r.id].state!=='unknown'),n=d.rows.length
 said.textContent=bad.length?bad.length+' of '+n+(bad.length===1?' has a problem.':' have a problem.')
  :!known.length?'Nobody reported a problem. No tool can say whether they work.':known.length<n?'No problem is known. No tool can say it for '+(n-known.length)+' of them.':'No problem is known.'
 if(failed.length)said.textContent+=' Not every tool answered.'
 function ill(r){const s=states[r.id];return r.since&&!r.works||!!s&&!s.rests&&['problem','warning','off'].includes(s.state)}
 function draw(){
  list.replaceChildren();const rows=[...d.rows].sort((a,b)=>ill(b)-ill(a)),panel=add(list,'div','','panel')
  const line=(to,r)=>{
   const s=states[r.id],how=measure.words(r.now||(s?s.says:asked&&!r.since?'Not known':'')),b=button(to,'',()=>r.report?show('Incidents',{record:r.report}):show('Inventory','Services',r.id),'item now '+(ill(r)?s&&s.state!=='working'&&s.state!=='unknown'?s.state:'problem':s?.state||'unknown'))
   const name=add(b,'strong',r.name);if(r.since)sign(name,r.works?'working':'problem');else if(s)sign(name,s.rests?'off':s.state,s.sure)
   add(b,'small',[r.since?(r.works?'Works again':'Somebody reported a problem')+' · since '+date(r.since):'',how].filter(Boolean).join(' · '))
  }
  for(const r of rows.slice(0,8))line(panel,r)
  if(rows.length>8){const more=add(list,'details');add(more,'summary',(rows.length-8)+' more');for(const r of rows.slice(8))line(more,r)}
 }
}
