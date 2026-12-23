// Libraries: ways through articles by service, place and kind of thing. Nobody sorts anything by hand.
// `lessons` draws the library that comes with the application.
async function librariesView(root,lessons,focus){
 let d
 try{d=await api('/knowledge/libraries')}catch{d=null}
 if(!root.isConnected)return
 if(!d?.libraries)return lessons(root,focus?.lesson)
 const key='library:'+profile?.subject,remember=v=>{try{localStorage.setItem(key,v)}catch{}}
 let now=focus?.library
 if(now===undefined){try{now=localStorage.getItem(key)}catch{}}
 const own=d.libraries,any=own.some(l=>l.count)
 if(now!=='rooksaga'&&!own.some(l=>l.library===now))now=any?(own.find(l=>l.count)).library:'rooksaga'
 const bar=add(root,'div','','tools');bar.setAttribute('role','group');bar.setAttribute('aria-label','Libraries')
 const message=add(root,'p','','good');message.setAttribute('role','status')
 const body=add(root,'section')
 const go=(library,note='')=>{root.replaceChildren();remember(library);return librariesView(root,lessons,{library}).then(()=>{const p=root.querySelector('p[role=status]');if(p)p.textContent=note})}
 for(const l of own)if(l.active||l.count){const b=button(bar,l.name+' · '+l.count,()=>go(l.library),l.library===now?'primary':'');if(l.library===now)b.setAttribute('aria-current','page')}
 const b=button(bar,'Rooksaga',()=>go('rooksaga'),now==='rooksaga'?'primary':'');if(now==='rooksaga')b.setAttribute('aria-current','page')
 if(now==='rooksaga'){add(body,'p','How Rooksaga works. This library comes with the application and changes with each version.');lessons(body,focus?.lesson)}
 else await browseLibrary(body,own.find(l=>l.library===now),d,{})
 if(!d.manager)return
 const box=add(root,'details','','invbox');add(box,'summary','Manage libraries')
 add(box,'p','A library is a collection of articles. Where an article appears inside follows from its links, so there are no categories. The team reads every library. Guests read only what you open to them.')
 for(const l of [...own,null]){
  const row=add(box,'article'),name=add(add(row,'label',l?'Library':'New library'),'input'),text=add(add(row,'label','What it is for'),'input')
  name.maxLength=80;text.maxLength=300;name.value=l?.name||'';text.value=l?.description||''
  const helper=add(add(row,'label','Whom guests can ask, for example “Call Robin in the club house”'),'input');helper.maxLength=300;helper.value=l?.contact||''
  const open=add(row,'fieldset');add(open,'legend','Besides the team, also open to')
  const picks=(d.audiences||[]).map(a=>{const line=add(open,'label','','tick'),c=add(line,'input');c.type='checkbox';c.checked=!!l?.audience?.includes(a.id);add(line,'span',a.name+' · '+(a.people?a.people+' signed in so far':'nobody signed in so far'));return [a,c]})
  if(picks.length<2)add(open,'small','For a certain group of guests, add a group with the purpose Audience under People.')
  if(l?.active&&l.audience?.length){const see=add(row,'div','','tools');for(const id of l.audience){const a=d.audiences.find(x=>x.id===id);if(a)button(see,'See it as '+a.name,()=>window.open('/read?as='+encodeURIComponent(id),'_blank','noopener'))}}
  const said=add(row,'p',l&&!l.active?'Retired.':'');said.setAttribute('role','alert')
  const save=(active,note)=>async()=>{if(!name.value.trim()){said.textContent='Enter a name.';name.focus();return}
   const audience=picks.filter(([,c])=>c.checked).map(([a])=>a.id),more=active?audience.filter(id=>!l?.active||!l.audience.includes(id)):[],less=l?.active?l.audience.filter(id=>!active||!audience.includes(id)):[],called=ids=>ids.map(id=>d.audiences.find(a=>a.id===id)?.name||'a former audience').join(', ')
   if((more.length||less.length)&&!confirm([more.length&&called(more)+' can read '+(l?.count?'the '+l.count+' articles':'everything')+' in “'+name.value+'” from now on.',less.length&&called(less)+' can no longer read it.'].filter(Boolean).join('\n')))return
   try{const made=await api('/knowledge/libraries',{library:l?.library||null,revision:l?.revision||0,name:name.value,description:text.value,active,audience,contact:helper.value,opens:!!more.length});await go(l?now:made.library,note)}catch(e){said.textContent=e.message}}
  const tools=add(row,'div','','tools')
  button(tools,l?(l.active?'Save library':'Use it again'):'Add library',save(true,'Library saved.'))
  if(l?.active&&l.library!==d.first)button(tools,'Retire',()=>{if(confirm('Retire “'+l.name+'”? Its '+l.count+' articles stay readable, and no new ones can be moved there.'))save(false,'Library retired.')()})
 }
}
async function browseLibrary(root,library,d,at,by=''){
 let r
 const message=add(root,'p');message.setAttribute('role','alert')
 try{r=await api('/knowledge/browse?'+new URLSearchParams({library:library.library,by,...at}))}catch(e){
  message.textContent=e.message
  if(Object.keys(at).length)button(root,'Back to '+library.name,()=>{root.replaceChildren();browseLibrary(root,library,d,{})})
  return
 }
 if(!root.isConnected)return
 const go=(next,way=r.by)=>{root.replaceChildren();return browseLibrary(root,library,d,next,way).then(()=>root.querySelector('h2')?.focus())}
 const without=way=>Object.fromEntries(Object.entries(at).filter(([k])=>k!==way))
 if(library.description&&!r.chosen.length)add(root,'p',library.description)
 // The way here. Each step can be opened, each choice can be taken back.
 for(const c of r.chosen){
  const nav=add(root,'div','','tools');nav.setAttribute('role','navigation');nav.setAttribute('aria-label',c.label?'Chosen by '+c.label.toLowerCase():'Chosen')
  button(nav,library.name,()=>go(without(c.way),c.way))
  c.path.forEach((p,i)=>{if(i<c.path.length-1)button(nav,p.name,()=>go({...at,[c.way]:p.key},c.way));else add(nav,'strong',p.name)})
  if(r.chosen.length>1)button(nav,'Remove “'+c.path.at(-1).name+'”',()=>go(without(c.way)))
 }
 const title=add(root,'h2',r.chosen.length?r.chosen.map(c=>c.path.at(-1).name).join(' · '):library.name);title.tabIndex=-1
 if(r.about)add(root,'p',r.about)
 const find=add(add(root,'label','Search here'),'input');find.type='search'
 if(r.ways.length>1){
  const ways=add(root,'div','','tools');ways.setAttribute('role','group');ways.setAttribute('aria-label',r.chosen.length?'Narrow by':'Browse by');add(ways,'span',r.chosen.length?'Narrow by':'Browse by')
  for(const w of r.ways){const b=button(ways,w.label,()=>go(at,w.way),w.way===r.by?'primary':'');b.setAttribute('aria-pressed',w.way===r.by)}
 }
 const list=add(root,'section'),plural=n=>n+(n===1?' article':' articles')
 const branch=(key,name,count)=>{const b=button(list,'',()=>go({...at,[key==='general'?'service':r.by]:key}),'item');add(b,'strong',name);add(b,'small',plural(count))}
 for(const b of r.branches)branch(b.key,b.name,b.count)
 if(r.general)branch('general','General',r.general)
 for(const [group,label] of [['direct',''],['part','From its parts'],['above','Applies more widely']]){
  const rows=r.articles.filter(a=>a.group===group)
  if(rows.length&&label)add(list,'h3',label)
  for(const a of rows){const b=button(list,'',()=>show('Knowledge',{article:a.article}),'item');add(b,'strong',a.title);add(b,'small',[a.why,a.expired?'Expired':a.overdue?'Review due':''].filter(Boolean).join(' · '))}
 }
 if(!r.total)add(list,'p',d.manager?'This library is empty. Open an article and choose “Library” there to move it here.':'This library is empty.')
 const none=add(root,'p');none.setAttribute('role','status')
 find.oninput=()=>{
  const q=find.value.trim().toLowerCase();let n=0
  for(const el of list.children){if(el.tagName==='H3'){el.hidden=!!q;continue}el.hidden=!!q&&!el.textContent.toLowerCase().includes(q);if(!el.hidden)n++}
  none.replaceChildren()
  if(q&&!n){none.append('Nothing here fits. ');button(none,'Search all articles',()=>show('Knowledge',{page:'Articles',search:find.value}));none.append(' ');feedbackButton(none,'library',library.library,0,{text:'Ask the team',only:'question',words:()=>find.value})}
 }
}
// While writing: where the article goes and who can read it there. One library needs no question.
function libraryChoice(box,{article,library,team,dirty}){
 let d,now=library||'',held=team
 const of=id=>d.libraries.find(l=>l.library===id),names=()=>!d||held?[]:(of(now)?.audience||[]).map(id=>d.audiences.find(x=>x.id===id)?.name||'a former audience')
 const readers=()=>['the whole team',...names()].join(', ').replace(/, ([^,]*)$/,' and $1')
 const ready=api('/knowledge/libraries').then(x=>{
  if(!box.isConnected||!x.manager)return
  d=x
  const before=d.of[article]||d.first;held??=(d.team_only||[]).includes(article)
  if(!of(now)||!of(now).active&&now!==before)now=before
  const list=d.libraries.filter(l=>l.active||l.library===before),line=document.createElement('label'),tick=add(line,'input'),told=document.createElement('small')
  if(list.length>1){
   const pick=add(add(box,'label','Library'),'select')
   for(const l of list)add(pick,'option',l.name+(l.active?'':' · retired')).value=l.library
   pick.value=now;pick.onchange=()=>{now=pick.value;dirty();say()}
  }
  line.className='tick';tick.type='checkbox';tick.checked=held;add(line,'span','Keep this article with the team');tick.onchange=()=>{held=tick.checked;dirty();say()}
  const say=()=>{line.hidden=!of(now).audience?.length;told.textContent=(list.length>1?'':'Goes into “'+of(now).name+'”. ')+'Can be read by '+readers()+'. Where it appears in the library follows from the related records below.'}
  box.append(line,told);say()
 }).catch(()=>{})
 return {ready,readers,value:()=>now?{library:now,team_only:!!held}:{}}
}
// On an article, for administrators.
async function libraryOf(box,article){
 let d
 try{d=await api('/knowledge/libraries')}catch{return}
 if(!box.isConnected||!d.manager||d.libraries.filter(l=>l.active).length<2&&!d.libraries.some(l=>l.audience?.length))return
 const before=d.of[article]||d.first,pick=add(add(box,'label','Library'),'select'),said=add(box,'small');said.setAttribute('role','status')
 for(const l of d.libraries)if(l.active||l.library===before)add(pick,'option',l.name+(l.active?'':' · retired')).value=l.library
 pick.value=before
 const line=add(box,'label','','tick'),team=add(line,'input'),held=(d.team_only||=[]).includes(article);team.type='checkbox';team.checked=held;add(line,'span','Keep this article with the team')
 const readers=(library,only)=>only?[]:(d.libraries.find(l=>l.library===library)?.audience||[])
 line.hidden=!readers(before,false).length
 team.onchange=pick.onchange=async()=>{
  const more=readers(pick.value,team.checked).filter(a=>!readers(before,held).includes(a)).map(id=>d.audiences.find(a=>a.id===id)?.name||'a former audience')
  if(more.length&&!confirm(more.join(', ')+' can read this article from now on.')){pick.value=before;team.checked=held;return}
  try{await api('/knowledge/articles/'+article+'/library',{before,library:pick.value,team_only:team.checked,opens:!!more.length});said.textContent='Saved. The text and its approval stay as they are.';d.team_only=[...d.team_only.filter(x=>x!==article),...(team.checked?[article]:[])];d.of[article]=pick.value;box.replaceChildren();libraryOf(box,article)}catch(e){said.textContent=e.message;pick.value=before;team.checked=held}}
}
