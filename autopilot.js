// Autopilot for one source: what it may do, what it would have done, what it did, and how to take that back.
function autopilotBox(root,title,provider,connection){
 const box=add(root,'details'),area=(box.className='invbox',add(box,'summary','Autopilot for '+title),add(box,'div')),said=add(box,'p')
 said.setAttribute('role','status')
 box.ontoggle=()=>{if(box.open&&!box.dataset.read){box.dataset.read='1';draw()}}
 const where='/inventory/autopilot',names=(under,label,rows)=>{if(!rows.length)return;const d=add(under,'details'),ul=(add(d,'summary',label+' · '+rows.length),add(d,'ul','','plain'));for(const x of rows)add(ul,'li',x)}
 async function draw(path,change){
  try{
   const s=await(change?api(where+path,{provider,connection,...change}):api(where+'?provider='+provider+(connection?'&connection='+encodeURIComponent(connection):'')))
   area.replaceChildren();said.textContent=''
   const waits=s.state==='on'&&!s.regular
   add(area,'strong',waits?'On, but this source is not checked regularly':{off:'Off',on:'On',stopped:'Stopped by itself'}[s.state],s.state==='on'&&!waits?'good':'tag')
   if(s.reason)add(area,'p',s.reason)
   if(s.actor&&s.state==='on')add(area,'p','Turned on by '+personName(s.actor)+' · '+date(s.recorded_at))
   if(s.held){add(area,'p',s.held.text,'tag');names(area,'What it found',s.held.titles)}
   add(area,'p','It adds only what is clear, after a regular check of this source:')
   const ul=add(area,'ul','','plain');for(const r of Object.values(s.rules))add(ul,'li',r)
   add(area,'p','It never writes who is responsible, never adds a service, never retires anything, and asks no AI. Everything else waits for you, as before.')
   const c=s.compared,decided=c.agreed+c.differed.length
   if(s.state!=='on'||decided){
    add(area,'h4','Compared with your decisions')
    add(area,'p',decided?'In '+c.agreed+' of '+decided+' cases you decided what it would have done.':'You have not decided any of these cases yet, so there is nothing to compare.')
    names(area,'You decided differently',c.differed);names(area,'It would add now',s.state==='on'?[]:c.waiting)
   }
   const row=add(area,'div','','tools')
   if(s.state==='on')button(row,'Turn off',()=>draw('',{action:'off',revision:s.revision}))
   else{
    const on=button(row,'Turn on',()=>draw('',{action:'on',revision:s.revision}),'primary')
    on.disabled=!s.regular
    if(!s.regular)add(area,'p','First turn on “Check '+title+' regularly” above. Autopilot works only after such a check.')
   }
   if(s.done.length){
    add(area,'h4','What it added')
    const runs=new Map();for(const x of s.done)runs.set(x.run,[...(runs.get(x.run)||[]),x])
    for(const [run,rows] of runs){
     const part=add(area,'div','','become'),left=rows.filter(x=>!x.undone)
     add(part,'small',date(rows[0].at))
     for(const x of rows){
      const line=add(part,'div','','tools')
      if(x.item&&!x.undone)button(line,x.title,()=>show('Inventory','Items',x.item));else add(line,'span',x.title)
      if(x.undone)add(line,'span','Taken back','tag');else button(line,'Take back',()=>draw('/undo',{change:x.id}))
      add(part,'small',x.rule)
     }
     if(left.length>1)button(part,'Take back all '+left.length,()=>draw('/undo',{run}))
    }
   }
  }catch(e){said.textContent=e.message}
 }
}
