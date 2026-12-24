const assert = require('node:assert/strict')
const script = require('node:fs').readFileSync('dashboard.html','utf8').split('<script>')[1].split('</script>')[0]
new Function(script)
const match = script.slice(script.indexOf('function showMatches'),script.indexOf('function show(next'))
let reviewer=true
const render = new Function('add','api','submit','$','canReview','date','const personName=x=>x,openHere=(root,n)=>root.tell?.(n),title=r=>r.observation.name;'+match+';return showMatches')
const posts=[]
const elements=[]
const show=render((parent,tag,text)=>{const el={tag,text};elements.push(el);return el},
    async(path,body)=>posts.push({path,body}),(_,fn)=>fn(),()=>({}),()=>reviewer,t=>new Date(t).toISOString())
const rows=[1,2].map(id=>({id,source:'Club '+id,batch:'1',external_id:'7',received_at:"2026-01-01T10:00:00Z",observation:{name:"Example"}}))
async function test(){
 for(const [history,action,outcome] of [
  [[], 'One thing','link'],
  [[], 'Two things','separate'],
  [[{id:12,outcome:'link',evidence_a:1,evidence_b:2,reviewed_at:'2026-01-01T10:00:00Z'}], 'Undo decision','undo']
 ]){
  elements.length=0
  show({},rows,[{first:1,second:2,history}])
  await elements.find(el=>el.text===action).onclick()
  assert.deepEqual(posts.pop(),{path:'/identity',body:{first:1,second:2,previous_id:history.length?12:0,outcome}})
 }
 reviewer=false
 elements.length=0
 let open
 show({tell:n=>open=n},rows,[{first:1,second:2,history:[]}])
 assert.equal(open,1,'one pair waits')
 assert.ok(!elements.some(el=>el.tag==='button'))
 assert.ok(elements.some(el=>el.text==='“Example” in both sources: one thing or two?'))
}
test().catch(error=>{console.error(error);process.exitCode=1})
