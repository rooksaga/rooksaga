// What was out of service in the past, on the page of a CI. The tools write it down, nobody enters anything here.
const lasted=s=>{const m=Math.round(s/60),h=Math.floor(m/60),d=Math.floor(h/24);return d>1?d+' days'+(h%24?' '+h%24+' h':''):h?h+' h'+(m%60?' '+m%60+' min':''):m+' min'}

async function outagesOf(box,id){
 let d;try{d=await api('/outages/'+encodeURIComponent(id))}catch(e){add(box,'p',e.message);return ''}
 if(!box.isConnected)return ''
 // Nobody looked is something else than nothing happened.
 if(!d.watched&&!d.rows.length){add(box,'p','No connected tool watches '+(d.own?'it':'the machines it needs')+'. So nothing is known about earlier outages.');return 'not watched'}
 const whole=!d.since||Date.now()-Date.parse(d.since)>(d.days-1)*864e5,span=whole?'in the last '+d.days+' days':'since '+measure.day(measure.typed(d.since).slice(0,10))
 if(!d.rows.length){add(box,'p','No outages '+span+'.');return 'none'}
 add(box,'p',(d.count===1?'One outage ':d.count+' outages ')+span+(d.own?', '+lasted(d.seconds)+' in all.':', of machines that it needs.'))
 const same=measure.typed,tools=new Set(d.rows.map(r=>r.tool)),list=add(box,'ul','','plain'),rows=d.rows.map(r=>{
  const li=add(list,'li');add(li,'strong',lasted(r.seconds)+(d.own?'':' · '+r.name));add(li,'span',' · '+date(r.starts)+' to '+(same(r.starts).slice(0,10)===same(r.ends).slice(0,10)?measure.clock(r.ends):date(r.ends)))
  const more=[r.along.length?'Silent at the same time, and needed by it: '+r.along.map(a=>a.name).join(', '):'',tools.size>1?'Noticed by '+r.tool:''].filter(Boolean)
  if(more.length)add(li,'p',more.join(' · '))
  return li})
 if(rows.length>5){for(const r of rows.slice(5))r.hidden=true;const all=button(add(box,'div','','tools'),'Show all '+rows.length,()=>{for(const r of rows)r.hidden=false;all.remove()})}
 add(box,'p',(tools.size===1?'Noticed by '+d.rows[0].tool+'. ':'')+'Only the time in which it was meant to run counts. What is happening now stands at the top of the page.','hint')
 return d.count===1?'one':String(d.count)
}

ciCards.push({id:'outages',title:'Outages',draw(box,id){headed(box,'','outage');const how=add(box.firstChild,'small','','inside');outagesOf(box,id).then(text=>{how.textContent=text})}})
