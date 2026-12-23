// Typical services that Rooksaga suggests from what it already knows. One list, one click.
async function starterList(box,done){
 let d
 try{d=await api('/starter')}catch{return}
 if(!d.proposals?.length)return
 const panel=add(box,'details','','invbox'),sure=d.proposals.filter(p=>p.sure||p.same.length).length
 add(panel,'summary','Services you probably offer · '+d.proposals.length)
 panel.open=!!sure
 add(panel,'p','Worked out from names and settings, without AI. Untick what is wrong. What you leave open stays here and asks nothing.')
 const doubt=d.proposals.filter(p=>!p.sure&&!p.same.length).length,less=doubt?add(panel,'details'):null
 if(less)add(less,'summary','Less certain, only a general word speaks for it · '+doubt)
 const rows=d.proposals.map(p=>{
  const line=add(p.sure||p.same.length?panel:less,'div','','tick'),tick=add(line,'input'),text=add(line,'div')
  tick.type='checkbox';tick.checked=p.sure||p.same.length===1
  tick.setAttribute('aria-label','Accept '+p.name)
  const name=add(text,'input');name.value=p.name;name.setAttribute('aria-label','Name of '+p.name);name.maxLength=255
  let which
  if(p.same.length){
   which=add(text,'select');which.setAttribute('aria-label','Is it one of these')
   for(const s of p.same)add(which,'option','It is “'+s.name+'”').value=s.id
   add(which,'option','No, add it as a new service').value=''
   which.onchange=()=>{name.hidden=!!which.value};which.onchange()
  }
  add(text,'small',p.kind+' · '+p.purpose)
  add(text,'small','Because of '+p.because.map(b=>b.name+' ('+(b.strong?b.sign:'the word “'+b.sign+'”')+')').join(', ')+(p.more?' and '+p.more+' more':''))
  if(p.new.length)add(text,'small','You declined this before. New since then: '+p.new.map(x=>x.split(' · ')[1]).join(', '),'tag')
  const no=button(text,'Not this',()=>{no.dataset.no=no.dataset.no?'':'1';no.textContent=no.dataset.no?'Declined. Undo':'Not this';if(no.dataset.no)tick.checked=false;tick.disabled=!!no.dataset.no;count()})
  tick.onchange=()=>count()
  return {p,tick,name,which,no}
 })
 if(less)panel.append(less)
 const said=add(panel,'p');said.setAttribute('role','status')
 const go=button(panel,'',async()=>{
  const choices=rows.filter(r=>r.tick.checked||r.no.dataset.no).map(r=>r.no.dataset.no?{service:r.p.service,outcome:'declined'}:
   r.which?.value?{service:r.p.service,outcome:'exists',item:r.which.value}:{service:r.p.service,outcome:'added',name:r.name.value})
  go.disabled=true;said.textContent='Saving…'
  try{
   const x=await api('/starter',{revision:d.revision,choices})
   done([x.added&&x.added+' added',x.connected&&x.connected+' recognized',x.declined&&x.declined+' declined'].filter(Boolean).join(', ')+'. Next: say who looks after them, under People.')
  }catch(e){said.textContent=e.message;go.disabled=false}
 },'primary')
 function count(){
  const yes=rows.filter(r=>r.tick.checked).length,no=rows.filter(r=>r.no.dataset.no).length
  go.textContent=[yes&&'Accept '+yes,no&&'decline '+no].filter(Boolean).join(', ')||'Nothing chosen'
  go.disabled=!yes&&!no
 }
 count()
}
