// Names and values the way a person says them. The server keeps the exact number in one fixed unit.
// What a person chooses here changes only what they see.
const measure=(()=>{
 let list={},want={},key=''
 const start=()=>({measures:/-(US|LR|MM)$/.test(navigator.language||'')?'inch':'metric',
                   temperature:/-(US|LR|BS|BZ|KY|PW)$/.test(navigator.language||'')?'F':'C',numbers:'',dates:'',zone:''})
 const here=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC',zones=[...new Set(['UTC',here,...(Intl.supportedValuesOf?.('timeZone')||[])])]
 const choices={
  measures:['Measures',[['metric','Metric · 1.2 m, 5 kg'],['inch','Inches and pounds · 3 ft 11 in, 11 lb']]],
  temperature:['Temperature',[['C','°C'],['F','°F']]],
  numbers:['Numbers',[['','Follow the browser'],['en-US','1,234.5'],['de-DE','1.234,5']]],
  dates:['Dates',[['','In words · today, 22 Dec 2026'],['en-GB','22/12/2026, 14:05'],['en-US','12/22/2026, 2:05 PM'],['iso','2026-12-22 14:05']]],
  zone:['Time zone',[['','Follow the browser · '+here.replaceAll('_',' ')],...zones.map(z=>[z,z.replaceAll('_',' ')])]]}
 function load(rows,person){
  if(rows)list=rows
  key='rooksaga-display:'+person
  want=start()
  try{
   const saved=JSON.parse(localStorage.getItem(key))||{}
   for(const k in choices)if(choices[k][1].some(([v])=>v===saved[k]))want[k]=saved[k]
  }catch{}
 }
 function choose(values){
  want={...want,...values}
  try{localStorage.setItem(key,JSON.stringify(want));return true}catch{return false}
 }
 const saved=()=>{try{return !!localStorage.getItem(key)}catch{return false}}
 const row=name=>Object.hasOwn(list,name)?list[name]:null
 const label=name=>row(name)?.label||name
 // Names that people type to get to this machine. The model says which facts are that.
 const leadsHere=name=>!!row(name)?.leads_here
 const num=(n,extra=0)=>n.toLocaleString(want.numbers||undefined,{maximumFractionDigits:Math.min(20,(Math.abs(n)>=100?0:Math.abs(n)>=10?1:2)+extra)})
 function steps(n,base,names,extra){
  let i=0,left=Math.abs(n)
  while(left>=base&&i<names.length-1){left/=base;i++}
  return (n<0?'-':'')+num(left,extra)+' '+names[i]
 }
 const BYTES=['bytes','KB','MB','GB','TB','PB'],BITS=['bit/s','kbit/s','Mbit/s','Gbit/s','Tbit/s']
 const TIME=[['day',86400],['hour',3600],['minute',60],['second',1]]
 const say={
  byte:(n,r,x)=>steps(n,r.base,BYTES,x),
  'bit per second':(n,r,x)=>steps(n,1000,BITS,x),
  second:(n,r,x)=>{
   const parts=[];let left=Math.abs(n)
   for(const [word,size] of TIME){
    const count=Math.floor(left/size);left%=size
    if(count)parts.push(num(count)+' '+word+(count===1?'':'s'))
   }
   return (n<0?'-':'')+(parts.slice(0,2+x).join(', ')||'0 seconds')
  },
  millimetre:(n,r,x)=>{
   if(want.measures==='metric')return n<10?num(n)+' mm':n<1000?num(n/10,x)+' cm':num(n/1000,x)+' m'
   const inches=n/25.4,feet=Math.floor(inches/12),rest=+(inches-feet*12).toFixed(1+x)
   if(inches<24)return num(inches,x)+' in'
   return rest>=12?num(feet+1)+' ft':num(feet)+' ft'+(rest?' '+num(rest,x)+' in':'')
  },
  gram:(n,r,x)=>want.measures==='metric'?(n<1000?num(n)+' g':num(n/1000,x)+' kg'):
   n<453.59237?num(n/28.349523125,x)+' oz':num(n/453.59237,x)+' lb',
  watt:(n,r,x)=>n<1000?num(n)+' W':num(n/1000,x)+' kW',
  percent:n=>num(n)+' %',
  'thousandth of a degree Celsius':(n,r,x)=>{
   const c=n/1000,t=want.temperature==='F'?c*9/5+32:c
   return t.toLocaleString(want.numbers||undefined,{maximumFractionDigits:1+x})+' °'+want.temperature
  }}
 function shown(name,value,extra=0){
  if(value===null||value===undefined)return 'unknown'
  if(typeof value==='boolean')return value?'Yes':'No'
  const r=row(name)
  // The own zone goes without saying.
  if(r?.form==='hours')return String(value).replace(' ('+zone()+')','')
  return r?.unit&&typeof value==='number'?say[r.unit](value,r,extra):String(value)
 }
 const exact=(name,value)=>{
  const r=row(name)
  return r?.unit&&typeof value==='number'?value.toLocaleString(want.numbers||undefined)+' '+r.unit+(Math.abs(value)===1||r.unit==='bit per second'||r.unit==='percent'?'':r.unit.startsWith('thousandth')?'':'s'):String(value)
 }
 // Different values never look the same.
 function apart(name,values){
  const all=new Set(values.map(v=>JSON.stringify(v))).size
  for(let extra=0;extra<6;extra++)if(new Set(values.map(v=>shown(name,v,extra))).size===all)return v=>shown(name,v,extra)
  return v=>exact(name,v)
 }
 // The label a person types, or the technical name, to the name in the list.
 function named(text){
  const said=text.trim(),low=said.toLowerCase()
  if(row(said))return said
  return Object.keys(list).find(k=>list[k].label.toLowerCase()===low)||said
 }
 const other=text=>list[text]?.replaced_by?[list[text].replaced_by]:Object.keys(list).filter(k=>k!==text&&(list[k].aliases||[]).includes(text.trim().toLowerCase()))
 function plain(text){
  const parts=new Intl.NumberFormat(want.numbers||undefined).formatToParts(12345.6),pick=t=>parts.find(p=>p.type===t)?.value
  const point=pick('decimal')||'.',group=pick('group')
  let s=text.trim().replace(/[\s\u00a0\u202f]/g,'')
  if(group&&group.trim()){
   // "1,5" with a comma as group sign is a mistake, not 15.
   const [whole]=s.split(point)
   if(whole.includes(group)&&!whole.replace(/^[-−]/,'').split(group).every((p,i)=>i?p.length===3:p.length>0&&p.length<4))return NaN
   s=s.split(group).join('')
  }
  s=s.replace(point,'.').replace('−','-')
  return /^-?\d+(\.\d+)?$/.test(s)?Number(s):NaN
 }
 const SIZES=r=>{
  const b=r.base,o={byte:1,bytes:1,b:1}
  ;['kb','mb','gb','tb','pb'].forEach((u,i)=>{o[u]=b**(i+1);o[u[0]+'ib']=1024**(i+1)})
  return o
 }
 const WORDS={
  byte:SIZES,
  'bit per second':()=>({'bit/s':1,'kbit/s':1e3,'mbit/s':1e6,'gbit/s':1e9,'tbit/s':1e12}),
  second:()=>({s:1,second:1,seconds:1,min:60,minute:60,minutes:60,h:3600,hour:3600,hours:3600,d:86400,day:86400,days:86400}),
  millimetre:()=>({mm:1,cm:10,m:1000,in:25.4,'"':25.4,ft:304.8,"'":304.8}),
  gram:()=>({g:1,kg:1000,oz:28.349523125,lb:453.59237,lbs:453.59237}),
  watt:()=>({w:1,kw:1000}),
  percent:()=>({'%':1,percent:1})}
 const HINT={byte:'8 GB','bit per second':'2.5 Gbit/s',second:'2 hours',millimetre:'40 cm or 16 in',gram:'5 kg or 11 lb',watt:'65 W',percent:'40 %','thousandth of a degree Celsius':'21 °C or 70 °F'}
 // Text a person typed to the exact value that is stored. Throws a sentence they can act on.
 function read(name,text){
  const r=row(name),said=text.trim()
  // A week of times without a zone means the zone of the person who types it.
  if(r?.on_demand&&/^on[\s-]*demand$/i.test(said))return 'On demand'
  if(r?.form==='hours'&&said&&!said.includes('('))return said+' ('+zone()+')'
  if(!r||r.type==='string')return said
  if(r.type==='boolean'){
   if(/^(yes|true)$/i.test(said))return true
   if(/^(no|false)$/i.test(said))return false
   throw Error('Write Yes or No for “'+r.label+'”.')
  }
  if(!r.unit){
   if(!/^-?\d+$/.test(said)||!Number.isSafeInteger(+said))throw Error('Write a whole number for “'+r.label+'”.')
   return +said
  }
  const wrong=Error('Write “'+r.label+'” with a number and a unit, such as '+HINT[r.unit]+'.')
  let total
  if(r.unit.startsWith('thousandth')){
   const m=said.match(/^(.+?)\s*°?\s*([CF])$/i),n=m?plain(m[1]):NaN
   total=(m?.[2].toUpperCase()==='F'?(n-32)*5/9:n)*1000
  }else{
   const words=WORDS[r.unit](r),parts=[...said.replaceAll(/,\s+/g,' ').matchAll(/([-−]?\d[\d.,\u00a0\u202f]*)\s*([^\d\s,.]+)\s*/g)]
   if(!parts.length||parts.map(p=>p[0]).join('')!==said.replaceAll(/,\s+/g,' '))throw wrong
   total=parts.reduce((sum,p)=>sum+plain(p[1])*(Object.hasOwn(words,p[2].toLowerCase())?words[p[2].toLowerCase()]:NaN),0)
  }
  total=Math.round(total)
  if(!Number.isSafeInteger(total)||total<0&&!r.unit.startsWith('thousandth'))throw wrong
  return total
 }
 // The server keeps and sends every moment in UTC. Here it gets the zone that the person chose.
 const zone=()=>want.zone||here
 function wall(d,where=zone()){
  const p=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:where,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(d).map(x=>[x.type,x.value]))
  return {day:p.year+'-'+p.month+'-'+p.day,time:p.hour+':'+p.minute}
 }
 const today=()=>wall(new Date()).day,apartBy=(a,b)=>Math.round((Date.parse(a)-Date.parse(b))/864e5)
 // A day some days from today, for a date that is sent.
 const dayIn=n=>new Date(Date.parse(today())+n*864e5).toISOString().slice(0,10)
 const clock=t=>new Date(t).toLocaleTimeString(want.dates==='iso'?'en-GB':want.dates||navigator.language||undefined,{timeZone:zone(),hour:'2-digit',minute:'2-digit'})
 // A day without a time, such as the end of a warranty. It is the same day everywhere.
 function day(t){
  const d=String(t).slice(0,10),at=new Date(d+'T12:00:00Z')
  if(!want.dates)return {0:'today','-1':'yesterday',1:'tomorrow'}[apartBy(d,today())]||at.toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'})
  return want.dates==='iso'?d:at.toLocaleDateString(want.dates,{timeZone:'UTC'})
 }
 function date(t){
  const d=new Date(t);if(isNaN(d))return String(t)
  if(!want.dates)return day(wall(d).day)+', '+clock(d)
  if(want.dates!=='iso')return d.toLocaleString(want.dates,{timeZone:zone(),year:'numeric',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})
  const w=wall(d);return w.day+' '+w.time
 }
 // What a person types as day and time, in their zone, as a moment. Twice, because the zone can change in that night.
 function moment(typed){
  const goal=Date.parse(typed+'Z');if(isNaN(goal))return null
  let at=goal;for(let i=0;i<2;i++){const w=wall(new Date(at));at+=goal-Date.parse(w.day+'T'+w.time+'Z')}
  return new Date(at).toISOString()
 }
 const typed=t=>{const w=wall(new Date(t));return w.day+'T'+w.time}
 // The server writes UTC as Z in its sentences and as +00:00 in a field of its own. Both are the same moment.
 // Moments inside of a sentence, such as "starts 2026-12-23T16:00Z": at 17:00, tomorrow at 04:00, Sat at 04:00.
 const words=text=>String(text??'').replace(/(\S+ )?(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|\+00:00))/g,(all,before='',t)=>{
  const d=new Date(t),off=apartBy(wall(d).day,today()),name=off===0?'':off===1?'tomorrow ':off===-1?'yesterday ':Math.abs(off)<7?d.toLocaleDateString('en-GB',{timeZone:zone(),weekday:'short'})+' ':day(wall(d).day)+' '
  return before+(name||!/^(since|until|about|start|is) $/i.test(before)?name+'at ':'')+clock(d)
 })
 return {load,choose,saved,choices,get:()=>({...want}),label,shown,exact,apart,named,leadsHere,other,read,date,day,today,dayIn,clock,words,zone,moment,typed,known:()=>Object.entries(list),row}
})()
