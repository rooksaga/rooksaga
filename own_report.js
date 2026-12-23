// A computer tells what it is. Beside its attributes, for administrators.
function ownReport(card,ref,done){
 const box=add(card,'details'),body=add(box,'div');add(box,'summary','Let this computer tell what it is').parentElement.prepend(box.lastChild)
 const copyable=(parent,text)=>{const pre=add(parent,'pre',text,'way'),b=button(parent,'Copy',async()=>{try{await navigator.clipboard.writeText(text);b.textContent='Copied'}catch{getSelection().selectAllChildren(pre);b.textContent='Select the text and copy it'}});return pre}
 async function draw(fresh=''){
  const d=await api('/own-report/'+encodeURIComponent(ref));if(!box.isConnected)return
  body.replaceChildren()
  // The browser fetches it, because it is signed in. That also works where a sign-in gate stands in front of Rooksaga.
  const program=()=>{button(add(body,'div','','tools'),'Download the program',()=>{const a=document.createElement('a');a.href='/report/computer.sh';a.download='computer.sh';a.click()})}
  add(body,'p','A small program for macOS and Linux reads maker, model, serial number, processor, memory, system and network cards. It shows everything first. Nothing about files, users or programs.')
  if(d.last)add(body,'p','Last report · '+date(d.last),'good')
  add(body,'h4','Once');add(body,'small','Open this page on the computer, download the program, run this in its terminal, and paste what it shows.');program();copyable(body,'sh ~/Downloads/computer.sh')
  const label=add(body,'label','The report'),text=add(label,'textarea');text.rows=5;const said=add(body,'p');said.setAttribute('role','alert')
  button(body,'Save the report',async()=>{
   if(missing([text]))return
   let report;try{report=JSON.parse(text.value)}catch{said.textContent='Paste everything from the first to the last bracket.';text.focus();return}
   try{const r=await api('/own-report/'+encodeURIComponent(ref)+'/paste',report);if(!r.refused.length)return done();said.textContent='Saved. Left out: '+r.refused.map(x=>x.why.endsWith('.')?x.why:x.attribute+' '+x.why+'.').join(' ')}catch(e){said.textContent=e.message}
  })
  add(body,'h4','Again and again')
  if(fresh){add(body,'p','This token is shown only now. It can report for this computer and do nothing else.','tag');copyable(body,fresh);add(body,'small','The program asks for it once and keeps it for you only.');copyable(body,'sh ~/Downloads/computer.sh '+location.origin);add(body,'small','For a report every day, start the same with --yes at the end from your scheduler. If a sign-in gate stands in front of Rooksaga, it has to let the address /report through.')}
  else button(body,'Create a token',async()=>{const r=await api('/own-report/'+encodeURIComponent(ref)+'/token',{});await draw(r.token)})
  for(const t of d.tokens){const row=add(body,'div','','tools');add(row,'span','Token of '+date(t.recorded_at)+' · '+(t.used?'last used '+date(t.used):'not used yet'));button(row,'End',async()=>{await api('/own-report/'+encodeURIComponent(ref)+'/token/'+t.id+'/end',{});await draw()},'stop')}
 }
 box.ontoggle=()=>{if(box.open&&!body.children.length)draw().catch(e=>failed(add(body,'p'),e,()=>draw()))}
}
