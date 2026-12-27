// Planned outages on the time line of a week. Resting is a pale band, an outage is a solid block, and time that was missed has a red frame.
async function plannedView(root,inventory,opened=null,note='',week=0){
 const told=add(root,'p',note||'Loading…',note?'good':'wait');told.setAttribute('role','status')
 // Monday of the week in the zone of the person.
 const today=measure.today(),monday=new Date(Date.parse(today)-((new Date(today+'T12:00:00Z').getUTCDay()+6)%7-7*week)*864e5).toISOString().slice(0,10)
 const dayAt=n=>new Date(Date.parse(monday)+n*864e5).toISOString().slice(0,10),start=measure.moment(monday+'T00:00'),end=measure.moment(dayAt(7)+'T00:00')
 let d;try{d=await api('/planned?start='+encodeURIComponent(start)+'&end='+encodeURIComponent(end))}catch(e){failed(told,e,()=>{root.replaceChildren();return plannedView(root,inventory,opened,'',week)});return}
 if(!root.isConnected)return
 if(!note)told.remove()
 const again=(text='',w=week)=>{root.replaceChildren();return plannedView(root,inventory,null,text,w)}
 const plan=w=>windowForm(root,inventory,w,again)
 if(d.manager)button(add(root,'div','','tools'),'Plan an outage',()=>plan({}),'primary')
 // The list first: it is what a person needs to know.
 add(root,'h2','Next 30 days')
 if(!d.windows.length)add(root,'p','Nothing is planned.')
 for(const w of d.windows)windowCard(root,w,d.manager,plan,again)
 add(root,'h2','Week by week')
 const bar=add(root,'div','','tools');button(bar,'Earlier',()=>again('',week-1));if(week)button(bar,'This week',()=>again('',0));button(bar,'Later',()=>again('',week+1))
 const span=Date.parse(end)-Date.parse(start),NS='http://www.w3.org/2000/svg',at_=x=>Math.min(1,Math.max(0,(Date.parse(x)-Date.parse(start))/span))*100
 const mark=(track,look,from,to,title='')=>{const slim=look==='window'||look==='window over',r=document.createElementNS(NS,'rect'),x=at_(from),w=Math.max(slim?1.3:0,at_(to)-x);r.setAttribute('class',look);r.setAttribute('x',Math.min(x,100-w)+'%');r.setAttribute('width',w+'%');r.setAttribute('y',slim||look==='lost'?6:0);r.setAttribute('height',slim||look==='lost'?24:36);if(slim)r.setAttribute('rx',4)
  if(title){const h=document.createElementNS(NS,'title');h.textContent=title;r.append(h)}track.append(r)}
 const pole=(track,look,x)=>{const l=document.createElementNS(NS,'line');l.setAttribute('class',look);for(const [k,v] of [['x1',x+'%'],['x2',x+'%'],['y1',0],['y2',36]])l.setAttribute(k,v);track.append(l)}
 if(!d.lanes.length){add(root,'p','No CI has operating times yet, and nothing is planned in this week. Operating times are an attribute: “Mon-Fri 17:00-23:00”.');return}
 const key=add(root,'p','','timekey');for(const [c,t] of [['rest','Rests as planned'],['window','Planned outage'],['lost','Should have run']]){const s=add(key,'span');add(s,'i','',c);s.append(t)}
 const hide=add(root,'label','','tick'),box=add(hide,'input');box.type='checkbox';box.checked=true;add(hide,'span','Show when things rest')
 const line=add(root,'div','','timeline');box.onchange=()=>line.classList.toggle('norest',!box.checked);line.setAttribute('role','list')
 const headRow=add(line,'div','','lane head');headRow.setAttribute('aria-hidden','true');add(headRow,'span');const days=add(headRow,'div','','days');for(let n=0;n<7;n++)add(days,'span',new Date(dayAt(n)+'T12:00:00Z').toLocaleDateString('en-GB',{timeZone:'UTC',weekday:'short',day:'numeric'}),dayAt(n)===today?'today':'')
 const lanes={}
 for(const l of d.lanes){
  const row=add(line,'div','','lane');row.setAttribute('role','listitem')
  const who=button(row,'',()=>show('Inventory','Items',l.item),'item');add(who,'strong',l.name);if(l.follow.length)add(who,'small','with '+l.follow.join(', ')+(l.more?' and '+l.more+' more':''))
  const track=document.createElementNS(NS,'svg');track.setAttribute('class','track');track.setAttribute('aria-hidden','true');row.append(track);lanes[l.item]=[track,l]
  let at=start;if(l.runs){for(const [a,b] of l.runs){if(Date.parse(a)>Date.parse(at))mark(track,'rest',at,a);at=b}if(Date.parse(at)<Date.parse(end))mark(track,'rest',at,end)}
  for(let n=1;n<7;n++)pole(track,'grid',n/7*100)
  for(const w of l.windows)mark(track,'window'+(w.state==='over'?' over':''),w.starts,w.ends,w.why+' · '+date(w.starts)+(w.open?', the end is not known':' to '+date(w.ends)))
  if(Date.parse(d.now)>Date.parse(start)&&Date.parse(d.now)<Date.parse(end))pole(track,'now',at_(d.now))
  // The same in words, for those who do not see the picture.
  add(row,'small',(l.times?'Runs '+measure.shown('operating_times',l.times):'No operating times')+l.windows.map(w=>' · '+w.why+' '+date(w.starts)).join(''),'unseen')
 }
 const rest=d.lanes.filter(l=>l.times)
 if(rest.length){add(root,'h3','When things run');for(const l of rest)add(root,'p',l.name+(l.follow.length?' with '+l.follow.join(', '):'')+' · '+measure.shown('operating_times',l.times))}
 // Silence that goes on is known to the tools only. It is asked after the rest is on the screen.
 try{
  const {sources}=await api('/live/now')
  for(const s of sources)api('/live/now/'+s.provider+'?view=everything'+(s.connection?'&connection='+encodeURIComponent(s.connection):'')).then(r=>{
   for(const x of r.rows){const lane=lanes[x.item];if(!x.missed||!lane||!track_(lane)||!lane[1].runs)continue
    lane[2]=true;for(const [a,b] of lane[1].runs){const from=Math.max(Date.parse(a),Date.parse(x.since)),to=Math.min(Date.parse(b),Date.parse(d.now));if(to>from)mark(lane[0],'lost',new Date(from).toISOString(),new Date(to).toISOString(),'Should have run, but did not answer')}
   }
  }).catch(()=>{})
 }catch{}
 function track_(lane){return lane[0].isConnected&&!lane[2]}
}
const windowTime=w=>w.open?(w.state==='running'?'Since ':'From ')+date(w.starts)+', the end is not known · look again on '+measure.day(measure.typed(w.look).slice(0,10)):date(w.starts)+' to '+(measure.typed(w.starts).slice(0,10)===measure.typed(w.ends).slice(0,10)?measure.clock(w.ends):date(w.ends))
function windowEffect(el,w,use){
 // Whether the time is agreed. A warning, never a lock.
 const a=w.allowed
 if(a){
  add(el,'p',a.inside?'Inside the maintenance window.':'Outside of the maintenance window.'+(a.next?' The next time that fits is '+measure.words(new Date(a.next).toISOString())+'.':' In the next two weeks there is no window that is long enough.'),a.inside?'good':'tag')
  if(!a.inside&&a.next&&use)button(add(el,'div','','tools'),'Take that time',()=>use(a.next))
  add(el,'small','Agreed · '+a.by.map(b=>b.name+' '+measure.shown('maintenance_window',b.times)).join(', '))
 }
 if(w.rests)add(el,'p','Nobody notices it: everything rests at that time anyway.','good')
 else if(w.services.length)add(el,'p','Not available then · '+w.services.join(', '),'tag')
 else add(el,'p','No service depends on it, as far as recorded.')
 if(w.later)add(el,'small',w.later)
 if(!w.rests)affected(el,w.may_use)
 if(w.others.length)add(el,'small','Also touched · '+w.others.slice(0,8).join(', ')+(w.others.length>8?' and '+(w.others.length-8)+' more':''))
}
function windowCard(root,w,manager,plan,again){
 const el=add(root,'article');add(el,'h3',w.why);add(el,'p',(w.state==='running'?'Running now · ':'')+windowTime(w))
 const row=add(el,'div','','links');for(const i of w.items)button(row,i.name,()=>show('Inventory','Items',i.item),'item')
 windowEffect(el,w);if(w.who)add(el,'p','Who does it · '+w.who)
 if(!manager)return
 const said=add(el,'p');said.setAttribute('role','alert');const tools=add(el,'div','','tools')
 button(tools,w.state==='running'&&!w.open?'Change the end':'Change',()=>plan(w))
 button(tools,w.state==='running'?'It is done now':'Call it off',async()=>{try{const r=await api('/planned/'+w.record+'/stop',{revision:w.revision});await again(r.state==='over'?'Ended.':'Called off.')}catch(e){said.textContent=e.message}})
}
// One form for a new and for a changed window. Before saving it says whom it touches.
function windowForm(root,inventory,w,done){
 const panel=sidePanel(root,w.record?'Change the outage':'Plan an outage',box=>{
  const field=(label,type,value='')=>{const f=add(add(box,'label',label),'input');f.type=type;f.value=value;return f}
  const why=field('What is done, and why','text',w.why||'');why.maxLength=200;why.placeholder='Replace a disk'
  const base=measure.today(),from=field('From','datetime-local',w.starts?measure.typed(w.starts):base+'T20:00'),to=field('Until','datetime-local',w.ends?measure.typed(w.open?w.look:w.ends):base+'T22:00')
  const unsure=add(box,'label','','tick'),open=add(unsure,'input'),label=to.parentElement.firstChild;open.type='checkbox';open.checked=!!w.open;add(unsure,'span','The end is not known yet')
  const name=()=>{label.textContent=open.checked?'Look again on':'Until'};name();open.onchange=()=>{name();if(open.checked&&!w.open){const later=measure.dayIn(7);to.value=later+'T09:00'}look()}
  from.disabled=w.state==='running';add(box,'small','Times are in your time zone, '+measure.zone().replaceAll('_',' ')+'.')
  const chosen=new Map((w.items||[]).map(i=>[i.item,i.name])),list=add(box,'div','','links'),pick=add(add(box,'label','What is interrupted'),'select')
  add(pick,'option',chosen.size?'Add another CI …':'Choose a CI …').value='';for(const [k,o] of Object.entries(inventory.item).filter(([,o])=>o.life?.state!=='retired').sort((a,b)=>a[1].name.localeCompare(b[1].name)))add(pick,'option',o.name+' · '+inventory.class[o.category].name).value=k
  const draw=()=>{list.replaceChildren();for(const [k,n] of chosen)button(list,n+' ×',()=>{chosen.delete(k);draw();look()}).setAttribute('aria-label','Remove '+n)}
  pick.onchange=()=>{if(pick.value){chosen.set(pick.value,inventory.item[pick.value].name);pick.value='';draw();look()}};draw()
  const who=add(add(box,'label','Who does it'),'select');add(who,'option','Not said').value='';askWhom(who).then(()=>{who.value=w.party||''}).catch(()=>{})
  const effect=add(box,'div'),said=add(box,'p');effect.setAttribute('role','status');said.setAttribute('role','alert');let turn=0
  async function look(){
   const mine=++turn,starts=measure.moment(from.value),ends=measure.moment(to.value);effect.replaceChildren();if(!chosen.size||!starts||!ends)return
   try{const r=await api('/planned/look',{starts,ends:open.checked?new Date(Date.parse(starts)+36e5*24*30).toISOString():ends,items:[...chosen.keys()]});if(mine===turn&&effect.isConnected){effect.replaceChildren();windowEffect(effect,r,w.state==='running'?null:next=>{const long=Date.parse(ends)-Date.parse(starts);from.value=measure.typed(next);if(!open.checked)to.value=measure.typed(Date.parse(next)+long);look()})}}catch(e){if(mine===turn)add(effect,'p',e.message,'tag')}
  }
  from.onchange=to.onchange=look;look()
  button(add(box,'div','','tools'),'Save',async()=>{
   if(missing([why,from,to,...(chosen.size?[]:[pick]),...(open.checked?[who]:[])]))return
   try{await api('/planned',{record:w.record||null,revision:w.revision||0,starts:measure.moment(from.value),ends:measure.moment(to.value),open:open.checked,why:why.value.trim(),party:who.value,items:[...chosen.keys()]});await done(open.checked?'Saved. It starts by itself, and somebody ends it.':'Saved. It starts and ends by itself.')}catch(e){said.textContent=e.message}
  },'primary')
 });panel.open()
}
// On the page of a CI: its windows, the past ones too.
function windowsOf(box,ref,name,inventory,manager,done){
 const part=add(box,'details');add(part,'summary','Planned outages')
 part.ontoggle=async()=>{if(!part.open||part.dataset.read)return;part.dataset.read='1'
  try{const d=await api('/planned/item/'+encodeURIComponent(ref));if(!d.windows.length)add(part,'p','None so far.')
   for(const w of d.windows)add(part,'p',w.why+' · '+windowTime(w)+' · '+w.state,w.state==='running'?'tag':'')
   if(manager)button(add(part,'div','','tools'),'Plan an outage',()=>windowForm(part,inventory,{items:[{item:ref,name}]},done))
  }catch(e){add(part,'p',e.message)}}
}
