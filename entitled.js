// Who may use a service, and who may be affected when it stops. "May" is meant: nobody knows here who really does.
const andMore=(names,n=3)=>names.length>n+1?names.slice(0,n).join(', ')+' and '+(names.length-n)+' more':names.join(', ')
function affected(box,m,tag='h3'){
 if(!m||!m.groups.length&&!m.unknown.length)return
 add(box,tag,'Who may be affected')
 for(const g of m.groups){const p=add(box,'p');add(p,'strong',g.name);add(p,'small',andMore(g.services),'block')}
 if(m.unknown.length)add(box,'p','Nobody wrote down yet who may use '+andMore(m.unknown)+'.','hint')
}
// On the page of a machine or a program: whoever may use what stops with it.
async function noticing(box,id){
 let m;try{m=await api('/may-use/'+encodeURIComponent(id))}catch{return}
 if(box.isConnected&&m.groups.length)affected(box,m)
}
async function mayUse(box,id,name,docs){
 const wait=add(box,'p','Loading…','wait');wait.setAttribute('role','status')
 let m;try{m=await api('/may-use/'+encodeURIComponent(id))}catch(e){return failed(wait,e,()=>{box.replaceChildren();return mayUse(box,id,name,docs)})}
 if(!box.isConnected)return
 wait.remove();const {read,said,revision}=m.own,again=()=>{box.replaceChildren();return mayUse(box,id,name,docs)}
 const line=(who,from)=>{const p=add(box,'p');add(p,'strong',who);add(p,'small',from,'block')}
 for(const r of read){
  const from='through '+r.through+', read from the sign-in'
  if(r.everyone)line('Everyone who can sign in',from)
  for(const g of r.groups)line(g,from)
  if(r.people)line(r.people+(r.people===1?' person':' people')+' directly',from)
  if(r.more)line('More rules apply at the sign-in','for '+r.through)
 }
 if(said)for(const who of said.everyone?['Everyone here']:said.groups.map(g=>g.name))line(who,'entered by '+personName(said.by,'somebody')+', '+measure.day(measure.typed(said.at).slice(0,10)))
 if(!read.length&&!said)add(box,'p','Nobody wrote down yet who may use it.')
 if(read.length)add(box,'p',[...new Set(read.map(r=>r.source))].join(', ')+' was read '+date(read.map(r=>r.at).sort()[0])+'.'+(m.problem?' It did not work since then: '+m.problem:''),'hint')
 // The article that says what people get stands here, too. The page of the article checks who may read it.
 const offers=docs.filter(a=>m.offers.includes(a.article))
 for(const a of offers){const b=button(box,'',()=>show('Knowledge',{article:a.article}),'item');add(b,'strong',a.title);add(b,'small','What you get and how you get it','block')}
 if(!m.manager)return
 const bar=add(box,'div','','tools'),panel=sidePanel(box,'Who may use '+name,form=>{
  add(form,'p','Only for what no sign-in says. It gives nobody access.')
  const how=add(add(form,'label','Who may use it'),'select');for(const [v,t] of [['','Not written down'],['everyone','Everyone here'],['groups','These groups']])add(how,'option',t).value=v
  how.value=said?said.everyone?'everyone':'groups':''
  const part=add(form,'div'),chosen=partyForm(part,{label:'Groups',ask:'Add a group …'},said?said.groups.map(g=>g.id):[],m.choices.map(c=>[c.id,c.name]))
  if(!m.choices.length){add(part,'p','There is no group yet.','hint');button(add(part,'div','','tools'),'Open Users and groups',()=>show('Users and groups'))}
  const settle=()=>{part.hidden=how.value!=='groups'};how.onchange=settle;settle()
  const wrong=add(form,'p');wrong.setAttribute('role','alert')
  button(add(form,'div','','tools'),'Save',async()=>{
   const groups=how.value==='groups'?chosen():[]
   if(how.value==='groups'&&!groups.length){wrong.textContent='Choose at least one group.';return}
   try{await api('/may-use/'+encodeURIComponent(id),{everyone:how.value==='everyone',groups,revision});panel.box.close();await again()}catch(e){wrong.textContent=e.message}
  },'primary')
 })
 button(bar,said?'Change':'Write it down',()=>panel.open())
 if(!offers.length)button(bar,'Write what people get',()=>show('Knowledge',{page:'Articles',draft:{title:'What you get: '+name,markdown:outline('Offer'),links:[{kind:'item',ref:id,inherit:false}]}}),'quiet')
}
