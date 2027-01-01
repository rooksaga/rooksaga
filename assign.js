// Who repairs is asked once, on the card of its task, until the rules were saved for the first time.
taskKinds.push({id:'repairs',name:'Assignment rules',first(row,t,{said,again}){
 const form=add(row,'div','','tools')
 api('/assign').then(d=>{
  const pick=add(add(form,'label','Who repairs'),'select')
  for(const [v,name] of [['','Choose …'],...d.parties.map(p=>[p.id,p.name+(p.me?' · you':p.kind==='group'?' · group':'')]),['nobody','The administrators, as now']])add(pick,'option',name).value=v
  const save=button(form,'Save',async()=>{
   save.disabled=true
   try{await api('/assign',{revision:d.revision,first:d.first,lines:d.lines,rest:{...d.rest,party:pick.value==='nobody'?null:pick.value}});await again('Saved. You find it under Settings, Rules.')}
   catch(e){said.textContent=e.message;save.disabled=false}
  },'primary');save.disabled=true;pick.onchange=()=>save.disabled=!pick.value
 }).catch(e=>said.textContent=e.message)
}})
// Settings: who gives first help, once for everything, and who repairs when nobody was chosen more closely. The first line that fits counts.
async function assignView(root,note=''){
 let d;try{d=await api('/assign')}catch(e){return add(root,'p',e.message)}
 if(!root.isConnected)return
 root.replaceChildren()
 const said=add(root,'p',note,'good');said.setAttribute('role','status')
 add(root,'h2','Level 1: first help')
 const one=add(root,'div')
 add(root,'h2','Level 2: repairs')
 add(root,'p','Read from the top. The first line that fits a CI counts. Somebody who was chosen for the CI or its service always comes first.')
 let lines=d.lines.map(l=>({...l})),counts=d.counts,first=d.first,asked=0
 const rest={...d.rest},list=add(root,'ol','','assign'),wrong=add(root,'p');wrong.setAttribute('role','alert')
 const body=()=>({revision:d.revision,first,lines,rest}),ready=()=>lines.every(l=>(l.category||l.place)&&l.party)
 const pick=(box,label,options,value,then)=>{const s=add(add(box,'label',label),'select');for(const [v,t] of options)add(s,'option',t).value=v;s.value=value;if(s.selectedIndex<0){add(s,'option','No longer there').value=value;s.value=value}s.onchange=()=>{then(s.value);touched()};return s}
 const parties=()=>d.parties.map(p=>[p.id,p.name+(p.me?' · you':p.kind==='group'?' · group':'')])
 const covers=(n,l)=>n.empty?'Nobody active is in it, so this line is passed over.':!n.covers?'Covers no CI':'Covers '+n.covers+(n.covers===1?' CI':' CIs')+(n.chosen?', '+n.chosen+' of them '+(n.chosen===1?'has':'have')+' somebody of their own':'')
 function numbers(){[...list.children].forEach((li,i)=>{const n=counts?.[i],s=li.querySelector('.covers');s.textContent=n?covers(n):'Choose what is missing';s.classList.toggle('missing',!!n?.empty)})}
 // What it would cover is asked again after each change, before anything is saved.
 async function touched(){said.textContent='';wrong.textContent='';acts.hidden=false;const mine=++asked;counts=null
  if(ready())try{const got=await api('/assign/count',body());if(mine===asked)counts=got}catch(e){if(mine===asked)wrong.textContent=e.message}
  if(mine===asked)numbers()}
 const move=(i,by)=>{const [l]=lines.splice(i,1);lines.splice(i+by,0,l);draw();touched();const b=list.children[i+by].querySelectorAll('.order button');(b[by<0?0:1].disabled?b[by<0?1:0]:b[by<0?0:1]).focus()}
 function draw(){
  list.replaceChildren()
  for(const [i,l] of [...lines,rest].entries()){
   const li=add(list,'li'),last=l===rest,what=add(li,'div','','what')
   if(last){add(what,'strong','Everything else');add(what,'small','What no line above covers')}
   else{pick(what,'Class',[['','Every class'],...d.classes.map(c=>[c.id,c.name])],l.category||'',v=>l.category=v||null);pick(what,'Location',[['','Every location'],...d.places.map(p=>[p.id,p.name])],l.place||'',v=>l.place=v||null)}
   pick(li,'Who repairs',[['',last?'The administrators':'Choose …'],...parties()],l.party||'',v=>l.party=v||null)
   const foot=add(li,'div','','order');add(foot,'small','','covers')
   if(last)continue
   const up=button(foot,'↑',()=>move(i,-1)),down=button(foot,'↓',()=>move(i,1));up.disabled=!i;down.disabled=i===lines.length-1
   up.setAttribute('aria-label','Move line '+(i+1)+' up');down.setAttribute('aria-label','Move line '+(i+1)+' down')
   button(foot,'Remove',()=>{lines.splice(i,1);draw();touched();plus.focus()},'quiet').setAttribute('aria-label','Remove line '+(i+1))
  }
  numbers()
 }
 const plus=button(root,'Add a line',()=>{lines.push({category:null,place:null,party:null});draw();touched();list.children[lines.length-1].querySelector('select').focus()})
 const acts=add(root,'div','','tools');acts.hidden=true
 const save=button(acts,'Save the rules',async()=>{save.disabled=true;try{await api('/assign',body());await assignView(root,'Saved.');root.querySelector('[role=status]').scrollIntoView({block:'nearest'})}catch(e){wrong.textContent=e.message;save.disabled=false}},'primary')
 button(acts,'Cancel',()=>assignView(root))
 add(one,'p','One answer for everything. Who reports something knows the service, and not what is broken.')
 pick(one,'Who gives first help',[['','Nobody, it goes to level 2 at once'],...d.agents.map(a=>['agent '+a.id,a.name+' · agent']),...parties().map(([v,t])=>['party '+v,t])],first?first.kind+' '+first.id:'',v=>{const [kind,...id]=v.split(' ');first=v?{kind,id:id.join(' ')}:null})
 add(one,'p','It hands over to level 2 when one of these is true:');const why=add(one,'ul');for(const t of d.hand_over)add(why,'li',t+'.')
 draw()
 add(root,'h2','Level 3: the provider')
 add(root,'p','It comes from the contract, if support is part of it. There is nothing to choose here.')
 add(root,'p','A rule says who is asked. It gives nobody the right to decide.','hint')
}
