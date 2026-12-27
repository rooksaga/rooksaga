// The page about the person who is signed in.
async function myPage(root,note=''){
 const message=add(root,'p',note,'good');message.setAttribute('role','status')
 let d
 try{d=await api('/me')}catch(e){failed(message,e);return}
 if(!root.isConnected)return
 const word=r=>r?r[0].toUpperCase()+r.slice(1):'No role',time=t=>date(t)
 const part=title=>{const box=add(root,'section','','invbox');add(box,'h2',title);return box}
 const again=text=>{root.replaceChildren();return myPage(root,text)}

 const you=part(d.person?.name||d.account)
 add(you,'p','Your role: '+word(myRole)+'. '+(roleText[myRole]||'Ask an administrator for access.'))
 const from=[...d.access,...(d.from_sign_in?['the groups in the sign-in app']:[])]
 if(from.length)add(you,'p','You have it through '+from.join(' and ')+'.')
 add(you,'p',d.person?'You are '+d.person.name+' in Users and groups. Tasks and responsibilities use this record.':'Your sign-in is not connected to a user record yet. '+(myRole==='administrator'?'You can do that on the People page.':'An administrator does that. Until then no task can reach you.'))
 if(d.person)add(you,'p',d.groups.length?'Your groups: '+d.groups.map(g=>g.name).join(', ')+'.':'You are in no group for work.')
 const tools=add(you,'div','','tools')
 button(tools,'What I look after',()=>show('Today'))
 button(tools,'My tasks',()=>show('My tasks'))
 if(!d.person&&myRole==='administrator')button(tools,'Open People',()=>show('People'))

 const sign=part('Your sign-in')
 if(d.provider){
  add(sign,'p','Connected account: '+d.account+' at '+d.provider+(d.since?', known here since '+time(d.since):'')+'.')
  if(profile?.until)add(sign,'p','Signed in until '+clock(profile.until)+'. After that '+d.provider+' is asked again, and your groups there count again.')
  if(d.opens.length)add(sign,'p','Your groups at '+d.provider+' that open something here: '+d.opens.join(', ')+'. They only put your services first when you report that something does not work.')
  const others=d.sessions.filter(s=>!s.you)
  add(sign,'p',others.length?'Also signed in in '+others.length+' other '+(others.length===1?'browser':'browsers')+', latest since '+time(others[0].since)+'.':'You are signed in only here.')
  const row=add(sign,'div','','tools')
  if(others.length)button(row,'Sign out the others',async()=>{try{await api('/me/sessions/end',{});await again('The other browsers are signed out here. If they are still signed in at '+d.provider+', they can come back without a password.')}catch(e){message.textContent=e.message}})
  button(row,'Sign out',signOut)
 }else add(sign,'p','You use the local account '+d.account+'. No access provider is connected. Close the browser to sign out.')

 const access=part('Personal access')
 add(access,'p','Assistants such as Claude or ChatGPT can ask for you. They see what you see, never more. Look at which ones do, limit them or disconnect them.')
 button(add(access,'div','','tools'),'Open personal access',()=>show('Personal access'))

 const see=part('How you want to see things'),picks={},now={...measure.get(),overview:localStorage.getItem('overview:'+profile.subject)||'mine',start:startPage().replace(/^Overview$/,''),look:worn()}
 const extra={look:['Day or night',LOOKS],overview:['Today lists what you look after, or',Object.entries(VIEWS)],start:['Start page',[['','Today'],...['My tasks','Inventory','Map','Knowledge'].map(x=>[x,x])]]}
 for(const [key,[label,options]] of Object.entries({...measure.choices,...extra})){
  const s=picks[key]=add(add(see,'label',label),'select')
  for(const [v,text] of options)add(s,'option',text).value=v
  s.value=now[key]??''
  if(key==='look')s.onchange=()=>wear(s.value)
 }
 add(see,'small',d.person?'Saved with your user record, so it is the same in every browser. It changes only what you see.':'Kept in this browser until your sign-in is connected to a user record. It changes only what you see.')
 const said=add(see,'p');said.setAttribute('role','alert')
 button(see,'Save',async()=>{
  if(articleEditor?.dirty){said.textContent='Save or close your article first.';return}
  const values=Object.fromEntries(Object.entries(picks).map(([k,s])=>[k,s.value]))
  try{
   if(d.person)await api('/me/preferences',values)
   const kept=adopt(values)
   await again(kept||d.person?'Saved.':'Used until you close this page. This browser does not keep it.')
  }catch(e){said.textContent=e.message}
 },'primary')
}
const startPage=()=>{try{return localStorage.getItem('start:'+profile?.subject)||''}catch{return ''}}
// Puts choices to use in this browser. True if the browser keeps them.
function adopt(values){
 const kept=measure.choose(Object.fromEntries(Object.keys(measure.choices).filter(k=>k in values).map(k=>[k,values[k]])))
 try{
  if(values.overview)localStorage.setItem('overview:'+profile.subject,values.overview)
  if('look' in values)wear(values.look)
  if('start' in values)localStorage.setItem('start:'+profile.subject,values.start)
 }catch{return false}
 return kept
}
// What is saved for the person wins. A choice made in a browser before that is taken over once.
function settle(user){
 if(user.preferences)return adopt(user.preferences)
 if(user.person?.state!=='linked'||!measure.saved())return
 api('/me/preferences',{...measure.get(),start:startPage(),look:worn()}).catch(()=>{})
}
