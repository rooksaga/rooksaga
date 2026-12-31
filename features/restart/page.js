// “Can I restart it?” One answer in large words, the reason, whom it touches, and how to do it. The server works it out, nothing is restarted here.
const RESTART={yes:['Yes','good'],no:['Not now','bad'],ask:['Ask first','care'],look:['Look first','care']}
const restartable=(d,o)=>{let c=o.category;while(c){if(['Compute','Software','Network'].includes(c))return true;c=d.class[c]?.parent}return false}
async function restartView(root,id){
 const wait=add(root,'p','Loading…','wait');wait.setAttribute('role','status')
 let d;try{d=await api('/restart/'+encodeURIComponent(id))}catch(e){return failed(wait,e,()=>{root.replaceChildren();return restartView(root,id)})}
 if(!root.isConnected)return
 wait.remove();const heading=$('main>h1');heading.textContent='Can I restart '+d.name+'?';$('main>.about')?.remove()
 heading.before(button(main,'← '+d.name,()=>show('Inventory','Items',id),'quiet crumb'))
 // The moments a person can choose from. The first one that fits is offered by itself.
 const times=[['Now',d.now],...(d.better?[[measure.words(d.better.at),d.better]]:[])],bar=add(root,'div','','tools when'),result=add(root,'div','','verdict');result.setAttribute('role','status')
 bar.setAttribute('role','group');bar.setAttribute('aria-label','When')
 const chips=times.map(([text,a])=>button(bar,text,()=>draw(a),'chip'))
 const other=button(bar,'Another time',()=>{pick.hidden=!pick.hidden;other.setAttribute('aria-expanded',String(!pick.hidden));if(!pick.hidden)field.focus()},'chip');other.setAttribute('aria-expanded','false')
 const pick=add(root,'div','','tools');pick.hidden=true;bar.after(pick)
 const field=add(add(pick,'label','Start'),'input'),said=add(pick,'p');field.type='datetime-local';said.setAttribute('role','alert')
 button(pick,'Look',async()=>{said.textContent='';if(!field.value){said.textContent='Choose a day and a time.';return}try{draw((await api('/restart/'+encodeURIComponent(id)+'?at='+encodeURIComponent(measure.moment(field.value)))).chosen)}catch(e){said.textContent=e.message}})
 function draw(a){
  chips.forEach((b,i)=>b.setAttribute('aria-pressed',String(times[i][1]===a)));other.setAttribute('aria-pressed',String(!times.some(t=>t[1]===a)))
  result.replaceChildren();const [word,look]=RESTART[a.verdict],now=a===d.now
  add(result,'p',a.verdict==='yes'?(now?'Yes, now':'Yes, '+measure.words(a.at)):a.verdict==='no'&&!now?'No, not then':word,'answer '+look)
  add(result,'p',measure.words(a.why))
  if(a.verdict!=='yes'&&d.better)add(result,'p','The next time that fits is '+measure.words(d.better.at)+'.')
  // One press plans exactly this. Whoever may only read does not see the button.
  if(d.manager&&!now){const row=add(result,'div','','tools'),go=button(row,'Plan it',async()=>{
   go.disabled=true
   try{const starts=new Date(a.at);await api('/planned',{starts:starts.toISOString(),ends:new Date(+starts+Math.max(d.minutes,5)*6e4).toISOString(),why:'Restart',items:[id]});row.remove();const ok=add(result,'p','Planned. It stands under Planned outages, and nobody is alarmed then.','good');ok.setAttribute('role','status');button(add(result,'div','','tools'),'Open Planned outages',()=>show('Inventory','Planned'))}
   catch(e){go.disabled=false;add(row,'p',e.message,'tag')}
  },'primary')}
 }
 const cols=add(root,'div','','answers'),line=(box,name,detail,go,flag='')=>{const b=go?button(box,'',go,'item'):add(box,'p');add(b,'strong',name);if(flag)add(b,'span',flag,'tag');if(detail)add(b,'small',detail,'block')}
 const hit=add(cols,'section');add(hit,'h2',d.services.length?(d.services.length===1?'1 service stops':d.services.length+' services stop')+' with it':'No service stops with it')
 add(hit,'p',d.known?'For about '+d.minutes+(d.minutes===1?' minute.':' minutes.'):'How long it takes to start is not recorded. This page counts with '+d.minutes+' minutes.')
 for(const s of d.services)line(hit,s.name,(s.switch?'Stops until somebody switches · ':'')+(s.times?'Used '+measure.shown('operating_times',s.times).replace(/^Daily/,'daily'):'Nobody said when it is used'),()=>show('Inventory','Services',s.item))
 if(d.others.length){const more=add(hit,'details');add(more,'summary','Also stops · '+d.others.length);for(const o of d.others)line(more,o.name,'',()=>show('Inventory','Items',o.item))}
 // Enough others do the same work. What nobody tried, and what no tool can see, stands beside it.
 const guides=new Set()
 if(d.kept.length){
  const stay=add(hit,'div','','stay');add(stay,'h3',d.kept.every(k=>k.by_itself)?'Keeps running':'Can go on with another one')
  for(const k of d.kept){
   const b=add(stay,'div','','enough');add(b,'strong',k.name);add(b,'p',k.says)
   add(b,'small',k.tried?'Seen to work on '+measure.day(k.tried)+'.':'Nobody tried yet whether that works.','block')
   if(!k.by_itself){const how=add(b,'div');if(k.article)guides.add([k.article,how]);else add(how,'small','No article says how to switch.','block')}
  }
 }
 for(const x of d.down)add(hit,'p',x.name+': '+measure.words(x.says)+'. So this page does not count on it.','tag')
 if(d.unclear.length)add(hit,'p','Not sure whether these stop, too: '+d.unclear.map(u=>u.name).join(', ')+'.','tag')
 if(d.later)add(hit,'p',d.later,'hint')
 affected(hit,d.may_use)
 const right=add(cols,'section','','hit'),how=add(right,'div');add(how,'h2','How to do it');const list=add(how,'div')
 add(list,'p','Loading…','wait')
 api(docsURL).then(x=>{
  if(!list.isConnected)return
  for(const [ref,how] of guides){const a=x.published.find(a=>a.article===ref);if(a)button(how,a.title,()=>show('Knowledge',{article:ref}),'quiet')}
  list.replaceChildren();const found=x.published.filter(a=>a.links.some(l=>l.kind==='item'&&l.ref===id))
  if(!found.length){add(list,'p','No article says how to restart it.');if(d.manager)button(add(list,'div','','tools'),'Write one',()=>show('Knowledge',{page:'Articles',about:id}))}
  for(const a of found.slice(0,5))line(list,a.title,'Article',()=>show('Knowledge',{article:a.article}))
 }).catch(e=>{list.replaceChildren();add(list,'p',e.message,'tag')})
 const who=add(right,'div','','next');add(who,'h2','Who should know')
 if(!d.tell.length)add(who,'p',d.services.length?'No service that stops with it has an owner.':'Nobody, as far as recorded.')
 for(const t of d.tell)line(who,t.name,'Owner of '+t.services.join(', '))
 if(d.helps.length){add(who,'h3','If it does not come back');for(const h of d.helps)line(who,h.name,h.why)}
 draw(d.now)
}
featurePages.push({name:'Restart',draw:restartView})
addAt('ci-buttons',(bar,d,id)=>{const o=d.item[id];if(o.life?.state!=='retired'&&restartable(d,o))button(bar,'Can I restart it?',()=>show('Restart',id))})
addAt('incident-ways',(box,r)=>{if(r.cause&&r.restart)button(add(box,'div','','tools'),'Can I restart it?',()=>show('Restart',r.cause.id))})
