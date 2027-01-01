// The mail records of each domain, on the page of the CI on which the mail domains stand. Any other CI does not have the card.
const FORGED={reject:'forged mail is refused',quarantine:'forged mail goes to spam',none:'forged mail is only watched'}

async function mailRecords(box,id,fresh=null,note=''){
 let d=fresh;if(!d)try{d=await api('/mail-records/'+encodeURIComponent(id))}catch{return ''}
 if(!box.isConnected||!d.rows.length)return ''
 while(box.children.length>1)box.lastChild.remove()
 const names=kinds=>kinds.map(k=>k.toUpperCase()).join(' and '),seen=d.rows.filter(r=>r.on),bad=d.rows.filter(r=>r.missing.length||r.refused.length),open_=seen.filter(r=>r.dmarc==='')
 add(box,'p','MX says where mail arrives, SPF who may send it, and DMARC what others do with forged mail. Everybody can read these records.','hint')
 if(!d.on)add(box,'p','Public DNS is not asked. Switch on “Public names” in the App Store, it needs no account.','tag')
 // Domains that say the same are one block. What somebody should look at stands first.
 const about=r=>{
  const good=Object.keys(r.says).filter(k=>r.says[k]===true),lines=[]
  if(r.on)lines.push(['p',[r.mx.length?'Mail arrives at '+r.mx[0]:'No MX, so no mail arrives',r.spf===1?'SPF is there':r.spf?'SPF stands there '+r.spf+' times, only one is allowed':'No SPF',FORGED[r.dmarc]?'DMARC: '+FORGED[r.dmarc]:'No DMARC'].join(' · ')])
  else if(d.on)lines.push(['p','Public DNS has not answered yet.'])
  if(r.refused.length)lines.push(['p',r.by+' does not accept '+names(r.refused)+', although public DNS has '+(r.refused.length>1?'them':'it')+'. Let it check again there.','tag'])
  if(r.believed.length)lines.push(['p',r.by+' still calls '+names(r.believed)+' in order, so it has not looked again.','tag'])
  if(good.length)lines.push(['small',r.by+' calls '+good.map(k=>k.toUpperCase()).join(', ')+' in order'])
  if(r.stale)lines.push(['small','Public DNS did not answer the last time. This is from '+measure.day(r.on)+'.'])
  return lines
 }
 const same=new Map();for(const r of [...bad,...d.rows.filter(r=>!bad.includes(r))]){const lines=about(r),key=JSON.stringify(lines);same.has(key)?same.get(key).shown.push(r.shown):same.set(key,{lines,shown:[r.shown]})}
 const list=add(box,'div','','mailrecords');for(const {lines,shown} of same.values()){const el=add(list,'div');add(el,'strong',shown.join(', '));for(const [tag,text,look=''] of lines)add(el,tag,text,look)}
 const said=add(box,'p',note,'good');said.setAttribute('role','status')
 if(d.on&&d.may){const again=button(add(box,'div','','tools'),'Check again',async()=>{
  again.disabled=true;said.textContent='Asking public DNS and the provider. This takes a few seconds.'
  try{await mailRecords(box,id,await api('/mail-records/'+encodeURIComponent(id),{}),'Checked just now.')}catch(e){said.textContent=e.message;again.disabled=false}
 })}
 return bad.length?bad.length+(bad.length===1?' needs a look':' need a look'):!seen.length?'not checked yet':open_.length?open_.length+' without DMARC':'in order'
}

ciCards.push({id:'mailrecords',title:'Mail records',draw(box,id){const how=add(box.firstChild,'small','','inside');box.hidden=true;mailRecords(box,id).then(text=>{how.textContent=text;box.hidden=!text})}})
taskKinds.push({id:'mailrecords',name:'Mail records',
 row(row,t,act){button(row,t.plain?'Leave it so':'This is intended',act('You are not asked about this again.',()=>api('/tasks/mailrecords',{key:t.key,version:t.version})))}})
