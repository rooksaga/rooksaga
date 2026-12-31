// Settings · History: how long it is kept, how much space it takes, and what a choice would remove.
async function keepingView(root,note=''){
 const said=add(root,'p',note||'Loading…',note?'good':'');said.setAttribute('role','status')
 let d;try{d=await api('/settings/history')}catch(e){failed(said,e,()=>{root.replaceChildren();return keepingView(root)});return}
 if(!root.isConnected)return
 said.textContent=note
 const days=n=>n===30?'30 days':n===90?'90 days':n===365?'1 year':n===730?'2 years':'5 years'
 const choice=(label,values,now,best,hint)=>{
  const l=add(root,'label',label),s=add(l,'select')
  add(s,'option','Keep forever'+(best?'':' (recommended)')).value='0'
  for(const v of values)add(s,'option','Remove after '+days(v)+(v===best?' (recommended)':'')).value=String(v)
  s.value=String(now||0);add(l,'small',hint);return s
 }
 const logs=choice('Logs',d.logs,d.choice?.logs,90,'What sources, assistants and name services said, each time they were asked. The newest answer about each thing always stays.'),
  versions=choice('History of CIs',d.versions,d.choice?.versions,0,'Who changed what and when. The current version of each CI always stays, and so does the state of each day inside the limit.')
 if(!d.choice)add(root,'p','Nobody has chosen yet. Until then only calls of assistants go, after 90 days.','hint')
 const effect=add(root,'p');effect.setAttribute('role','status')
 const act=add(root,'div','','tools'),save=button(act,'Save',async()=>{
  const n=await look();if(n===null)return
  if(n&&!await askFirst(n.toLocaleString()+(n===1?' entry goes':' entries go')+' during the next day. This cannot be undone, only with a backup. Save?'))return
  save.disabled=true
  try{const x=await api('/settings/history',{logs:Number(logs.value)||null,versions:Number(versions.value)||null,revision:d.revision});root.replaceChildren();await keepingView(root,x.said)}
  catch(e){effect.textContent=e.message;save.disabled=false}
 },'primary')
 let turn=0
 async function look(){
  const mine=++turn;effect.textContent='Counting…'
  try{
   const {parts}=await api('/settings/history/would?logs='+logs.value+'&versions='+versions.value);if(mine!==turn)return null
   const all=Object.entries(parts),n=all.reduce((a,[,p])=>a+p.count,0)
   effect.textContent=n?'With this choice '+n.toLocaleString()+(n===1?' entry goes':' entries go')+': '+all.map(([k,p])=>d.parts[k].label.replace(/^[A-Z](?![A-Z])/,c=>c.toLowerCase())+' '+p.count.toLocaleString()).join(', ')+'. The oldest is from '+measure.day(all.map(([,p])=>p.oldest).sort()[0].slice(0,10))+'.':'With this choice nothing goes now.'
   return n
  }catch(e){effect.textContent=e.message;return null}
 }
 logs.onchange=versions.onchange=look;await look()
 add(root,'h2','How much space it takes')
 const size=n=>measure.shown('disk_bytes',n),rows=Object.values(d.parts).filter(p=>p.n).sort((a,b)=>b.bytes-a.bytes),table=add(root,'table','','vals'),head=add(add(table,'thead'),'tr'),body=add(table,'tbody')
 for(const t of ['What','Entries','Oldest','Space'])add(head,'th',t).scope='col'
 for(const p of rows){const r=add(body,'tr');add(r,'th',p.label).scope='row';add(r,'td',p.n.toLocaleString());add(r,'td',measure.day(p.oldest.slice(0,10)));add(r,'td',size(p.bytes))}
 add(root,'p','The whole database takes '+size(d.whole)+'. After something was removed, the space is used again for new entries.','hint')
 add(root,'p',d.last?'Last time something was removed: '+date(d.last.at)+', '+d.last.count.toLocaleString()+' entries.':'Nothing was removed by this setting yet.','hint')
 // Who decided this, newest first.
 if(d.choices.length){add(root,'h2','Who chose this');const list=add(root,'ul','','plain'),kept=n=>n?days(n):'forever';for(const c of d.choices)add(list,'li',date(c.at)+' · '+personName(c.actor)+' · logs '+kept(c.logs)+', history of CIs '+kept(c.versions))}
 add(root,'p','Decisions, articles, assets, answers of people and costs of the language model are not touched by this.','hint')
}
featurePages.push({area:'Settings',group:'Rules',name:'History',draw:keepingView})
