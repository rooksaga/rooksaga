// Evidence · Sources: what each connected tool said, one line for each. Only for reading. A decision is made under My tasks.
async function sourceFindings(box){
 const note=add(box,'p','Loading…');note.setAttribute('role','status')
 let sources
 try{({sources}=await api('/inventory/findings'))}catch(e){failed(note,e,()=>{box.replaceChildren();return sourceFindings(box)});return}
 if(!box.isConnected)return
 note.textContent=''
 if(!sources.length){note.textContent='No source is connected yet.';button(box,'Open the App Store',()=>show('App Store'),'primary');return}
 const list=add(box,'div','','sources')
 for(const s of sources)sourceLine(list,s)
 const go=button(add(box,'div','','tools'),'Read all now',async()=>{
  go.disabled=true;const failed=[]
  for(const [i,s] of sources.entries()){
   note.textContent='Reading '+sourceName(s)+' · '+(i+1)+' of '+sources.length+' …'
   try{await api('/inventory/discover?provider='+encodeURIComponent(s.provider)+(s.connection?'&connection='+encodeURIComponent(s.connection):''),{})}catch(e){failed.push(sourceName(s)+': '+e.message)}
   if(!box.isConnected)return
  }
  box.replaceChildren();await sourceFindings(box);countTasks()
  const said=document.createElement('p');said.className=failed.length?'tag':'good';said.setAttribute('role','status');said.textContent=failed.length?failed.join(' '):'Everything was read just now.';box.prepend(said)
 },'primary')
 await compared(box)
}
function sourceLine(list,s){
 const title=sourceName(s),line=add(list,'div','','source'),words=add(line,'div'),open=s.findings.length+s.missing.length
 const name=add(words,'strong');withAppIcon(name,s.provider,title);add(name,'span',title)
 add(words,'p',s.run?'Read '+date(s.run.finished_at)+(s.run.trigger==='schedule'?' by itself':'')+(s.run.outcome==='complete'?'':' · not everything could be read'):'Not read yet.')
 if(s.run?.problem)add(words,'p',s.run.problem,'tag')
 if(s.run&&!s.regular){const how=add(words,'p','It is not read by itself. ');button(how,'Read it regularly',()=>{settings.open=true;settings.querySelector('summary').focus()},'quiet')}
 if(open)button(line,open+(open===1?' decision':' decisions')+' in My tasks',()=>show('My tasks'));else add(line,'span',s.run?'Nothing to do':'','hint')
 // What it said, as it was said. The settings of this source are here too, so they are one click away and not in the way.
 if(open){
  const box=add(line,'details');add(box,'summary','What it says')
  for(const m of s.missing)add(box,'p',m.name+' · no longer reported · last seen '+date(m.last_seen),'tag')
  const rows=add(box,'div'),more=button(box,'',()=>page());let shown=0
  function page(){
   for(const f of s.findings.slice(shown,shown+=25)){
    const row=add(rows,'article');add(row,'strong',f.name);add(row,'p',Object.entries(f.fields).map(([k,v])=>measure.label(k)+': '+measure.shown(k,v)).join(' · '))
    add(row,'small',f.feed+' · first seen '+date(f.first_seen)+(f.changed!==f.first_seen?' · changed '+date(f.changed):''))
   }
   more.textContent='Show '+Math.min(25,s.findings.length-shown)+' more';more.hidden=shown>=s.findings.length
  }
  page()
 }
 const settings=add(line,'details');add(settings,'summary','Settings of this source')
 settings.ontoggle=()=>{if(settings.open&&!settings.dataset.read){settings.dataset.read='1';regularBox(settings,title,s.provider,s.connection);autopilotBox(settings,title,s.provider,s.connection)}}
}
// How often this source is read by itself.
function regularBox(root,title,provider,connection){
 const area=add(root,'div'),said=add(root,'p');said.setAttribute('role','status')
 async function plan(change){
  const where='/inventory/schedule'
  try{
   const s=await(change?api(where,{provider,connection,...change}):api(where+'?provider='+provider+(connection?'&connection='+encodeURIComponent(connection):'')))
   area.replaceChildren();said.textContent=''
   add(area,'strong','Read it regularly · '+{off:'Off',on:'On',paused:'Paused',stopped:'Stopped, needs a new approval'}[s.state],s.state==='on'?'good':'')
   if(s.reason)add(area,'p',s.reason)
   if(s.actor&&s.state!=='stopped')add(area,'p',(s.state==='on'?'Allowed':'Paused')+' by '+personName(s.actor)+' · '+date(s.recorded_at)+(s.next?' · next time '+date(s.next):''))
   add(area,'p','Rooksaga reads this source by itself and notes what is new, changed or missing. It never changes the inventory and makes no AI call. A change to the connection or the mappings stops it until you approve again.')
   if(s.state==='on'){button(area,'Pause',()=>plan({action:'pause',minutes:s.minutes,revision:s.revision}));return}
   const every=add(add(area,'label','How often'),'select');for(const m of s.intervals)add(every,'option',m===1440?'Once a day':m===60?'Every hour':'Every '+m/60+' hours').value=String(m)
   every.value=String(s.minutes)
   const on=button(area,'Turn on',()=>plan({action:'on',minutes:Number(every.value),revision:s.revision}));on.disabled=!s.ready
   if(!s.ready){add(area,'p','It has to be read completely once before. Use “Read all now”, then check again here.');button(area,'Check again',()=>plan())}
  }catch(e){said.textContent=e.message}
 }
 plan()
}
async function compared(box){
 const {parts}=await api('/inventory/compared').catch(()=>({parts:[]}))
 if(!parts.length||!box.isConnected)return
 add(box,'h2','Do the sources know the same machines?')
 for(const p of parts){
  const part=add(box,'details','','invbox');add(part,'summary',p.title+' · '+p.rows.length+(p.what==='only'?'':' of '+p.of));add(part,'p',p.text)
  const line=add(part,'div','','tools');for(const r of p.rows)button(line,r.name+(r.use==='test'||r.use==='development'?' · '+r.use:''),()=>r.item?show('Inventory','Items',r.item):show('Inventory','Discovery',{provider:'ansible',connection:'',ref:r.ref}))
 }
}
