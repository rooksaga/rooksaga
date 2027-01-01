const assert=require('node:assert/strict')
const nodes={},document={getElementById:k=>nodes[k]??={close(){}}}
let saved
const localStorage={getItem:()=>saved,setItem:(k,v)=>saved=v}
const code=require('fs').readFileSync('Rooksaga.html','utf8').split('<script>')[1].split('</script>')[0]
eval(code+`
assert.match(nodes.app.innerHTML,/Names differ/)
assert.throws(()=>validate([{}]))
assert.throws(()=>validate([{source:'Test',serviceId:'A',service_id:'B',name:'A'}]))
el('data').value=JSON.stringify([sample[0]])
ingest();assert.equal(db.rows.length,5)
for(let a of ['We contact the club volunteers.', 'We escalate to the equipment coordinator.', 'New images are missing.']){
 el('answer').value=a;review();assert.equal(saved,JSON.stringify(db))
 el('value').value=propose(a,draft.field);approve()
}
assert.equal(db.history[0].value,'club volunteers')
assert.equal(db.history[1].value,'equipment coordinator')
assert.ok(nodes.app.innerHTML.includes("3 / 3 confirmed"))
current='WEB-02';render();assert.ok(!nodes.app.innerHTML.includes('New images are missing'))
assert.equal(JSON.parse(saved).history[2].answer,'New images are missing.')
assert.equal(esc('<script>'),'&lt;script&gt;')
`)
console.log('Smoke tests passed')

// Sentences and words the dashboard shows for connections.
const source=name=>require('fs').readFileSync(name,'utf8')
new Function('addEventListener','assert',source('detail.js')+`
 const g={nodes:{a:{name:'Sky gallery'},b:{name:'Star club'}}}
 assert.equal(sentence(g,{source:'a',target:'b',relation:'depends on'}),'“Sky gallery” depends on “Star club”.')
 assert.equal(sentence(g,{source:'a',target:'b',relation:'knowledge steward'}),'“Star club” is the knowledge steward of “Sky gallery”.')
 assert.deepEqual(marks({inherited:true,origin:'inferred'}),['inherited','suggested'])
 assert.deepEqual(marks({review:{stale:true}}),['verify again'])
 assert.equal(statusText({life:'retired',active:false}),'Retired. Kept for history; its connections are not counted.')
 assert.match(statusText({active:false}),/^Inactive/)
`)(()=>{},assert)
console.log('Panel tests passed')

// A picture between two paragraphs or below a point of a list. The rest of the text stays as it is.
new Function('assert',source('articles.js').match(/function withPicture[\s\S]*?\n}\n/)[0]+`
 const text='One\\n\\nTwo\\n',pic='![Lens](/x)'
 assert.equal(withPicture(text,{end:1},pic),'One\\n\\n![Lens](/x)\\n\\nTwo\\n')
 assert.equal(withPicture(text,{end:0},pic),'![Lens](/x)\\n\\nOne\\n\\nTwo\\n')
 assert.equal(withPicture('1. Open\\n2. Wait',{end:1,indent:3},pic),'1. Open\\n\\n   ![Lens](/x)\\n\\n2. Wait')
 assert.equal(withPicture('',{end:0},pic),'![Lens](/x)\\n')
`)(assert)

// A feature draws only at a place that a page names, and the guide lists every one.
{
 const fs=require('fs'),core=fs.readdirSync('.').filter(n=>/\.(js|html)$/.test(n)&&n!=='look.js').map(source).join('\n'),own=fs.readdirSync('features').filter(n=>fs.existsSync('features/'+n+'/page.js')).map(n=>source('features/'+n+'/page.js')).join('\n')
 const all=(text,word)=>[...new Set([...text.matchAll(new RegExp('\\b'+word+"\\('([^']+)'",'g'))].map(m=>m[1]))].sort(),guide=source('ARCHITECTURE.md')
 assert.ok(all(own,'addAt').length);assert.deepEqual(all(own,'addAt').filter(x=>!all(core,'drawAt').includes(x)),[],'no page names this place')
 assert.deepEqual(all(core,'drawAt').filter(x=>!guide.includes('| `'+x+'` |')),[],'the guide does not list this place')
}

// What is special about an app on the App Store page stands in its folder, for this app only, and the page knows none of them by name.
{
 const fs=require('fs'),own=fs.readdirSync('apps').filter(n=>fs.existsSync('apps/'+n+'/page.js'))
 assert.ok(own.length)
 for(const n of own)assert.deepEqual([...source('apps/'+n+'/page.js').matchAll(/connectForms\.(\w+)=/g)].map(m=>m[1]),[n],n+' brings a form for itself and for no other')
}

// The places for features: each one draws, one that breaks is left out and named, and the page learns whether there was anything.
{
 const told=[],{addAt,drawAt}=new Function('console',source('look.js').match(/const placed=[\s\S]*?\n}\n/)[0]+';return {addAt,drawAt}')({error:x=>told.push(x)}),seen=[]
 assert.equal(drawAt('shelf','a'),false)
 addAt('shelf',()=>{throw TypeError('private words')});assert.equal(drawAt('shelf','a'),false)
 addAt('shelf',(...x)=>seen.push(x));assert.equal(drawAt('shelf','a',2),true);assert.deepEqual(seen,[['a',2]])
 assert.deepEqual(told,Array(2).fill('The part of a feature failed at shelf: TypeError'))
 // The pages of features stand in their group, and nowhere for somebody who does not see that group.
 const groupsOf=(role,pages)=>new Function('myRole','visiting','featurePages',source('dashboard.html').match(/function coreGroups[\s\S]*?\nconst EARLIER/)[0].replace('const EARLIER','')+';return groupsOf')(role,()=>false,pages)
 const page=[{area:'Settings',group:'Rules',name:'Star rules'}]
 assert.deepEqual(groupsOf('administrator',page)('Settings').find(([n])=>n==='Rules')[1],['Tasks','Star rules'])
 for(const role of ['reviewer','reader'])assert.ok(!JSON.stringify(groupsOf(role,page)('Settings')).includes('Star rules'))
 assert.ok(!JSON.stringify(groupsOf('administrator',page)('Inventory')).includes('Star rules'))
}

// The map as text. A name stays a name, whatever is in it.
new Function('assert',source('takeaway.js')+`
 const rows=[{key:'a',name:'Star "party" [x] #1; end',kind:'Business service'},{key:'b',name:'1. Dome\\n click n0 "https://x.example"',kind:'Host'}]
 const said=MERMAID.of([{name:'Services',rows:[rows[0]]},{name:'Machines',rows:[rows[1]]}],[{from:'a',to:'b',says:'depends on',open:false},{from:'b',to:'a',says:'part of',open:true},{from:'a',to:'gone',says:'supports'}],'b','2030-03-03')
 assert.equal(said,['\`\`\`mermaid','%% As recorded on 2030-03-03','flowchart TB',' subgraph l0["Services"]','  n0["Star #34;party#34; #91;x#93; #35;1#59; end<br>Business service"]',' end',' subgraph l1["Machines"]',
  '  n1["1#46; Dome click n0 #34;https#58;//x.example#34;<br>Host"]',' end',' n0 -->|"depends on"| n1',' n1 -.->|"part of"| n0',' style n1 stroke-width:4px','\`\`\`'].join('\\n'))
 for(const [name,want] of [['\`\`\`','#96;#96;#96;'],['<b>x</b>','#60;b#62;x#60;/b#62;'],['- list','#45; list'],['web-01 (old), æ','web-01 (old), æ'],['www.club.example','www#46;club.example'],['a_b*c','a#95;b#42;c'],['fa:fa-ban','fa#58;#8288;fa-ban'],['$$','#36;#8288;#36;'],['🔭','#128301;']])assert.equal(MERMAID.text(name),want)
`)(assert)

// The lines of the map run beside each box that they do not touch, and no two of them lie on each other.
new Function('assert',source('layers.js')+`
 const box=(key,left,top)=>({key,left,right:left+200,x:left+100,top,bottom:top+80}),row=(top,all)=>({top,bottom:top+80,boxes:Object.entries(all).map(([k,l])=>box(k,l,top))})
 const rows=[row(0,{a:60,b:300,c:540}),row(130,{d:60,e:300,f:540}),row(260,{g:180,h:420})],all=rows.flatMap(r=>r.boxes),of=k=>all.find(b=>b.key===k)
 const links=[['a','g'],['b','g'],['c','g'],['a','h'],['b','h'],['c','f'],['g','d'],['d','e'],['c','d']].map(([from,to])=>({from,to,kind:'x'})),ways=cables(rows,links,800)
 const parts=w=>w.slice(1).map((q,i)=>[w[i],q]).filter(([p,q])=>Math.hypot(p[0]-q[0],p[1]-q[1])>1)
 links.forEach((l,i)=>{
  const w=ways[i],a=of(l.from),b=of(l.to),[x,y]=w[0],[u,v]=w.at(-1)
  assert.ok(x>a.left&&x<a.right&&(y===a.top||y===a.bottom),l.from+' '+w[0]);assert.ok(u>b.left&&u<b.right&&(v===b.top||v===b.bottom),l.to+' '+w.at(-1))
  for(const [p,q] of parts(w)){assert.ok(Math.abs(p[0]-q[0])<.6||Math.abs(p[1]-q[1])<.6,'a line runs aslant');for(const k of all)assert.ok(Math.max(p[0],q[0])<=k.left||Math.min(p[0],q[0])>=k.right||Math.max(p[1],q[1])<=k.top||Math.min(p[1],q[1])>=k.bottom,l.from+l.to+' runs through '+k.key)}
 })
 const over=(a,b,c,d)=>Math.min(Math.max(a,b),Math.max(c,d))-Math.max(Math.min(a,b),Math.min(c,d))
 links.forEach((l,i)=>links.forEach((m,j)=>{if(j<=i||l.to===m.to)return;for(const [p,q] of parts(ways[i]))for(const [r,s] of parts(ways[j]))for(const n of [0,1])assert.ok(!(Math.abs(p[n]-q[n])<.6&&Math.abs(r[n]-s[n])<.6&&Math.abs(p[n]-r[n])<3&&over(p[1-n],q[1-n],r[1-n],s[1-n])>3),l.from+l.to+' lies on '+m.from+m.to)}))
 // A cable ends exactly at its port, a little above the box.
 const [plug]=cables(rows,[{from:'b',to:'e',kind:'x',at:333,rise:12}],800);assert.deepEqual(plug.at(-1),[333,118]);assert.ok(wayOf(plug).startsWith('M333 118'),'a line starts at its arrow')
 // A line without a port ends beside the signs of the ports.
 const signs=[[385,415]],busy=[row(0,{a:60,b:300}),{top:130,bottom:210,boxes:[{...box('s',300,130),signs}]}];for(const w of cables(busy,[{from:'a',to:'s',kind:'x'},{from:'b',to:'s',kind:'y'}],800)){const x=w.at(-1)[0];assert.ok(x>300&&x<500&&(x<380||x>420),'a line ends behind a port: '+x)}
 assert.equal(portWords([4]),'Port 4');assert.equal(portOf({ports:[2,7],name:'Hall switch'}),'Ports 2, 7 of Hall switch')
`)(assert)
new Function('addEventListener','assert',source('map.js')+`
 assert.equal(nodeToken('item:'+'a'.repeat(32)),'item:'+'a'.repeat(32))
 assert.match(nodeToken('class:Secret gallery'),/^h[0-9a-f]{16}$/)
`)(()=>{},assert)
console.log('Map tests passed')
// The phone sheet locks scrolling. Every change of page must release it.
{
 const page=require('fs').readFileSync('dashboard.html','utf8'),change=page.slice(page.indexOf('\nfunction show('))
 assert.match(change.slice(0,change.indexOf('\n}')),/classList\.remove\('sheet-open'\)/)
}
console.log('Page change test passed')
// Leaving the article editor must never lose text without a question.
{
 const store={},asked=[]
 const make=new Function('profile','localStorage','confirm','window',require('fs').readFileSync('articles.js','utf8')+';return {keptText,leaveArticle,open(x){articleEditor=x},isOpen:()=>!!articleEditor}')
 const local=(full)=>new Proxy(store,{get:(t,k)=>k==='setItem'?(a,b)=>{if(full)throw Error();t[a]=b}:k==='getItem'?a=>t[a]??null:k==='removeItem'?a=>{delete t[a]}:t[k]})
 const app=(subject,full)=>make({subject},local(full),x=>{asked.push(x);return false},{addEventListener(){}})
 const a=app('sky'),text={title:'Dome',markdown:'Turn the key',links:[],at:1}
 const session=(x,id)=>({dirty:true,keep:()=>x.keptText.write(id,text),forget:()=>x.keptText.drop(id),dispose(){}})
 a.open(session(a,'one'))
 assert.equal(a.leaveArticle(),true);assert.equal(asked.length,0)
 assert.equal(a.keptText.all()[0][1].markdown,'Turn the key')
 assert.equal(app('moon').keptText.all().length,0)
 const full=app('sky',true);full.open(session(full,'two'))
 assert.equal(full.leaveArticle(),false);assert.equal(asked.length,1);assert.equal(full.isOpen(),true)
 a.keptText.clear();assert.equal(Object.keys(store).length,0)
}
console.log('Unsaved text test passed')

// Values the way a person says them. The stored number never changes.
{
 const store={},list=JSON.parse(source('model/catalog.json')).attributes
 const fake={getItem:k=>store[k]??null,setItem:(k,v)=>{store[k]=v}}
 const measure=new Function('localStorage','navigator',source('units.js')+';return measure')(fake,{language:'en-GB'})
 measure.load(list,'sky')
 const use=v=>measure.choose({measures:'metric',temperature:'C',numbers:'en-US',dates:'',...v})
 use({})
 // Every moment comes in UTC and is written in the zone that the person chose. A day without a time never moves.
 {
  const RealDate=Date,now=t=>{globalThis.Date=class extends RealDate{constructor(...a){super(...(a.length?a:[t]))}static now(){return +new RealDate(t)}}}
  const m=new Function('localStorage','navigator','Date',source('units.js')+';return measure')
  const at=(t,zone,dates='')=>{now(t);const x=m({getItem:()=>null,setItem(){}},{language:'en-GB'},globalThis.Date);x.load(list,'z');x.choose({measures:'metric',temperature:'C',numbers:'',dates,zone});return x}
  const winter='2026-12-23T14:00:00Z',plan='Off as planned, starts 2026-12-23T16:00Z'
  assert.equal(at(winter,'Europe/Copenhagen').words(plan),'Off as planned, starts at 17:00')
  assert.match(at(winter,'America/New_York').words(plan),/starts at 11:00/);assert.match(at(winter,'Asia/Tokyo').words(plan),/starts tomorrow at 01:00/);assert.match(at(winter,'UTC').words(plan),/starts at 16:00/)
  assert.match(at(winter,'Europe/Copenhagen').words('Should be running since 2026-12-23T16:00Z, 6 missed'),/^Should be running since 17:00, 6 missed$/)
  assert.equal(at(winter,'Europe/Copenhagen').words('The next time that fits is 2026-12-27T01:00:00.000Z.'),'The next time that fits is Sun at 02:00.')
  assert.match(at(winter,'Europe/Copenhagen').words('Runs until 2026-12-26T22:00Z'),/until Sat at 23:00/);assert.equal(at(winter,'UTC').words('Version 2026-12 is new'),'Version 2026-12 is new');assert.equal(at(winter,'UTC').words(null),'')
  // The same moment, two people. The day can differ, the end of a warranty cannot.
  const late='2026-12-23T23:30:00Z';assert.equal(at(late,'Europe/Copenhagen','iso').date(late),'2026-12-24 00:30');assert.equal(at(late,'America/New_York','iso').date(late),'2026-12-23 18:30')
  assert.equal(at(late,'Europe/Copenhagen').today(),'2026-12-24');assert.equal(at(late,'America/New_York').today(),'2026-12-23')
  for(const zone of ['Pacific/Auckland','America/Los_Angeles','UTC']){assert.equal(at(late,zone,'iso').day('2027-01-31'),'2027-01-31');assert.equal(at(late,zone).day('2027-01-31'),'31 Jan 2027')}
  assert.equal(at(late,'Europe/Copenhagen').day('2026-12-24'),'today');assert.equal(at(late,'America/New_York').day('2026-12-24'),'tomorrow')
  // The night of the change to summer time: the clock on the wall jumps, the moment does not.
  assert.equal(at(winter,'Europe/Copenhagen','iso').date('2026-03-29T00:59:00Z'),'2026-03-29 01:59');assert.equal(at(winter,'Europe/Copenhagen','iso').date('2026-03-29T01:00:00Z'),'2026-03-29 03:00')
  // A week of times keeps its zone. The own one goes without saying, and without a zone the own one is meant.
  const w='Mon-Fri 17:00-23:00 (Europe/Copenhagen)';assert.equal(at(winter,'Europe/Copenhagen').shown('operating_times',w),'Mon-Fri 17:00-23:00');assert.equal(at(winter,'UTC').shown('operating_times',w),w);assert.equal(at(winter,'Europe/Copenhagen').read('operating_times','Mon-Fri 17:00-23:00'),w)
  globalThis.Date=RealDate
 }
 assert.equal(measure.shown('memory_bytes',8589934592),'8 GB')
 assert.equal(measure.shown('capacity_bytes',4000000000000),'4 TB')
 assert.equal(measure.shown('disk_bytes',68719476736),'64 GB')
 assert.equal(measure.shown('link_speed_bits',2500000000),'2.5 Gbit/s')
 assert.equal(measure.shown('ttl',273600),'3 days, 4 hours')
 assert.equal(measure.shown('power_watts',65),'65 W')
 assert.equal(measure.shown('template',true),'Yes')
 assert.equal(measure.shown('vmid',9000),'9000')
 assert.equal(measure.shown('made_up',5),'5')
 assert.equal(measure.shown('constructor','x'),'x')
 assert.equal(measure.exact('memory_bytes',8589934592),'8,589,934,592 bytes')
 // Two people, one value.
 const warm=21500
 assert.equal(measure.shown('max_temperature_millicelsius',warm),'21.5 °C')
 use({temperature:'F',measures:'inch'})
 assert.equal(measure.shown('max_temperature_millicelsius',warm),'70.7 °F')
 assert.equal(measure.read('max_temperature_millicelsius','70 °F'),21111)
 assert.equal(measure.shown('max_temperature_millicelsius',21111),'70 °F')
 assert.equal(measure.shown('height_mm',1200),'3 ft 11.2 in')
 assert.equal(measure.shown('weight_grams',5000),'11 lb')
 use({})
 assert.equal(measure.shown('max_temperature_millicelsius',21111),'21.1 °C')
 assert.equal(measure.read('height_mm','3 ft 11.2 in'),1199)
 assert.equal(measure.read('height_mm','1.2 m'),1200)
 // Small differences stay visible.
 const values=[8589934592,8589934593+20000000],say=measure.apart('memory_bytes',values)
 assert.notEqual(say(values[0]),say(values[1]))
 const near=[8589934592,8589934593],tell=measure.apart('memory_bytes',near)
 assert.notEqual(tell(near[0]),tell(near[1]))
 // What a person types.
 for(const [text,n] of [['8 GB',8589934592],['8gb',8589934592],['8 GiB',8589934592],['8,192 MB',8589934592],['0.5 GB',536870912]])assert.equal(measure.read('memory_bytes',text),n,text)
 assert.equal(measure.read('capacity_bytes','4 TB'),4e12)
 for(const text of ['8','8 GX','GB','8 GB maybe','-8 GB','1,5 GB','8 constructor'])assert.throws(()=>measure.read('memory_bytes',text),/such as 8 GB/,text)
 assert.throws(()=>measure.read('cpu_count','four'),/whole number/)
 assert.equal(measure.read('cpu_count','4'),4)
 assert.equal(measure.read('template','no'),false)
 assert.equal(measure.read('x-colour',' Red '),'Red')
 use({numbers:'de-DE'})
 assert.equal(measure.read('memory_bytes','1,5 GB'),1610612736)
 assert.equal(measure.read('memory_bytes','8.192 MB'),8589934592)
 assert.equal(measure.shown('link_speed_bits',2500000000),'2,5 Gbit/s')
 // Typing back what is shown gives the same text.
 for(const numbers of ['en-US','de-DE'])for(const measures of ['metric','inch'])for(const temperature of ['C','F']){
  use({numbers,measures,temperature})
  for(const [k,r] of Object.entries(list))if(r.unit)for(const n of [1,37,999,1024,86399,2500000,8589934592]){
   const text=measure.shown(k,n)
   if(text.startsWith('0 '))continue
   assert.equal(measure.shown(k,measure.read(k,text)),text,[k,n,text,numbers,measures].join())
  }
 }
 use({})
 assert.equal(measure.named('memory'),'memory_bytes')
 assert.deepEqual(measure.other('ram_mb'),['memory_bytes'])
 assert.deepEqual(measure.other('type'),[])
 use({dates:'iso'})
 assert.match(measure.date('2026-12-22T13:05:00Z'),/^2026-12-2\d \d\d:05$/)
 measure.load(null,'moon');assert.equal(measure.get().dates,'','Each person has their own choice')
 console.log('Unit tests passed')
}
{
 const {pickMatch,pickFold,itemChoices}=new Function(require('fs').readFileSync('pick.js','utf8')+';return {pickMatch,pickFold,itemChoices}')()
 const list=['Select','Night mast · Host','Mast light · Host','Færge camera · Connected device','Sundial, mast','Åse box · Host'].map(text=>({text})),find=t=>pickMatch(list,t).map(o=>o.text.split(' · ')[0])
 assert.deepEqual(find('mast'),['Mast light','Night mast','Sundial, mast']);assert.deepEqual(find('HOST mast'),['Night mast','Mast light']);assert.deepEqual(find('faerge'),['Færge camera']);assert.deepEqual(find('ase'),['Åse box']);assert.deepEqual(find('zzz'),[]);assert.equal(find(' ').length,6)
 assert.equal(pickFold('  SØ  Å '),'so a')
 const d={class:{h:{name:'Host'}},item:{bbbbbbbb:{name:'Box',category:'h'},aaaaaaaa:{name:'Box',category:'h'},c:{name:'Arm',category:'h'}}}
 assert.deepEqual(itemChoices(d),[['c','Arm · Host'],['aaaaaaaa','Box · Host · aaaaaa'],['bbbbbbbb','Box · Host · bbbbbb']]);assert.deepEqual(itemChoices(d,(o,id)=>id==='c'),[['c','Arm · Host']])
}

// Whatever a person types becomes a short name that every app accepts.
{
 const shortName=new Function(source('connect.js')+';return shortName')(),allowed=/^[a-z0-9][a-z0-9_-]{0,62}$/
 for(const [typed,kept] of [['Dømë','doeme'],[' Café Mond ','cafe-mond'],['Dome 2 (old)','dome-2-old'],['gate_1','gate_1'],['Straße','strasse']])assert.equal(shortName(typed),kept)
 for(const typed of ['Ærø','-- hut --','x'.repeat(62)+' yz','_9'])assert.match(shortName(typed),allowed)
 assert.equal(shortName(' -- '),'')
}
