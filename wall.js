// Large screens. A record opens beside its list, and a view for the wall says from a distance what needs somebody.
const ROOMY='(min-width:1800px)'
let railWords='',railAt=0
// The list beside an open record: same order and same search as on the page of its own.
function rail(parent,rows,here,open){
 const box=add(parent,'aside','','rail');box.setAttribute('aria-label','List')
 const query=add(box,'input'),list=add(box,'div','','panel');query.type='search';query.placeholder='Search';query.setAttribute('aria-label','Search this list');query.value=railWords
 for(const [id,name,about] of rows){const b=button(list,'',()=>{railAt=list.scrollTop;open(id)},'item');add(b,'strong',name);add(b,'small',about);if(id===here)b.setAttribute('aria-current','true')}
 query.oninput=()=>{railWords=query.value;for(const b of list.children)b.hidden=!b.textContent.toLowerCase().includes(railWords.trim().toLowerCase())}
 query.oninput();list.scrollTop=railAt
 return box
}
const spelled=n=>['No','One','Two','Three','Four','Five','Six','Seven','Eight','Nine'][n]||String(n)
async function wallView(root){
 document.body.classList.add('wall')
 const heading=$('main>h1'),told=add(root,'p'),columns=add(root,'div','','wallparts'),left=add(columns,'section'),right=add(columns,'section');told.setAttribute('role','status')
 // Nothing here can be pressed by accident. Escape leads back.
 right.inert=true
 let read=null
 async function draw(){
  try{
   const d=await api('/tasks');if(!root.isConnected)return
   const open=d.tasks.filter(t=>!t.later),urgent=[...open].sort((a,b)=>!!b.overdue-!!a.overdue)
   heading.textContent=!open.length?d.missing.length?'Not everything could be read':'Nothing needs anybody':spelled(open.length)+(open.length===1?' thing needs ':' things need ')+(d.manager?'somebody':'you')
   left.replaceChildren();incomplete(left,d.missing);for(const t of urgent.slice(0,6)){const el=add(left,'article');add(el,'h2',t.title);add(el,'p',t.ask+(t.taken?' · '+(t.taken_name||'Somebody')+' works on it':''))}
   if(open.length>6)add(left,'p','And '+(open.length-6)+' more.')
   right.replaceChildren();rightNow(right,'everything')
   read=new Date();told.textContent='Read '+date(read)+'. Escape leads back.';told.className=''
  }catch(e){told.textContent=(read?'Not up to date since '+date(read)+'. ':'')+e.message;told.className='tag'}
 }
 await draw()
 const again=setInterval(()=>{if(!root.isConnected)return clearInterval(again);if(!$('#fresh').hidden)return show('Wall');draw()},60000)
}
addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('wall'))show('Today')})
