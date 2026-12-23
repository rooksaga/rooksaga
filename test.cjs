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

// What the map shows and where: cycles, shared records, large groups and stable places.
new Function('addEventListener','assert',source('map.js')+`
 const nodes={},edges=[]
 for(const k of ['booking','weekend','weeknight','software','lonely','hub'])nodes[k]={name:k}
 const link=(source,target,relation='uses')=>edges.push({source,target,relation})
 link('booking','weekend');link('booking','weeknight');link('weekend','software');link('weeknight','software');link('software','booking')
 for(let i=0;i<200;i++){nodes['guest'+i]={name:'guest '+i};link('guest'+i,'hub','visits')}
 const state=freshState('booking')
 let model=mapModel(nodes,edges,state)
 assert.deepEqual(model.keys,['booking','software','weekend','weeknight'])
 assert.equal(model.edges.length,3)
 Object.assign(state.pos,mapPlaces(model,state).placed);state.last=model.keys
 const before=JSON.stringify(state.pos)
 state.open.push('weekend','weeknight','software')
 model=mapModel(nodes,edges,state)
 assert.equal(model.keys.filter(k=>k==='software').length,1)
 assert.equal(model.edges.length,5)
 assert.equal(JSON.stringify(mapPlaces(model,state).placed),before)
 assert.equal(mapModel(nodes,edges,{...freshState('booking'),direction:'in'}).keys.length,2)
 assert.deepEqual(mapModel(nodes,edges,freshState('lonely')).keys,['lonely'])
 const hub=freshState('hub')
 model=mapModel(nodes,edges,hub)
 assert.equal(model.keys.length,9);assert.equal(model.more[0].hidden,192)
 const places=Object.values(mapPlaces(model,hub).placed).map(String)
 assert.equal(new Set(places).size,9)
 hub.limit.hub=28
 assert.equal(mapModel(nodes,edges,hub).more[0].hidden,172)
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
