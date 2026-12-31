// An own version of a lesson, next to the original that comes with Rooksaga.
taskKinds.push({id:'lesson',name:'Rooksaga library',open:t=>show('Knowledge',{library:'rooksaga',lesson:t.lesson})})
function lessonTools(box,lesson,again){
 const own=lesson.own,said=add(box,'p');said.setAttribute('role','status')
 if(own){
  said.textContent='Your organization’s own version since '+date(own.at)+'. It does not follow the updates of Rooksaga.'+(own.changed?' An update changed the original since then.':'')
  if(own.changed)said.className='tag'
  const first=add(box,'details','','invbox');add(first,'summary','Read the original');lessonText(first,own.original)
 }
 if(!lesson.editor)return
 const row=add(box,'div','','tools'),form=add(box,'div')
 const send=async body=>{try{await api('/knowledge/lessons/'+lesson.id,{revision:lesson.revision,original:lesson.original,...body});await again(lesson.id)}catch(e){said.textContent=e.message;said.className='tag'}}
 const mine=()=>({title:lesson.title,intro:lesson.intro,sections:lesson.sections.map(([title,text])=>({title,text}))})
 button(row,own?'Change our version':'Write our own version',()=>{
  row.hidden=true
  const name=add(add(form,'label','Title'),'input'),intro=add(add(form,'label','Introduction'),'textarea'),parts=add(form,'div'),list=[]
  name.value=lesson.title;name.maxLength=200;intro.value=lesson.intro;intro.maxLength=2000
  const part=(title='',text='')=>{
   const p=add(parts,'fieldset'),h=add(add(p,'label','Heading'),'input'),t=add(add(p,'label','Text'),'textarea');h.value=title;h.maxLength=200;t.value=text;t.maxLength=6000;t.rows=5
   const one={h,t};list.push(one);button(p,'Remove this part',()=>{list.splice(list.indexOf(one),1);p.remove()})
  }
  lesson.sections.forEach(s=>part(...s))
  const end=add(form,'div','','tools');button(end,'Add a part',()=>part())
  button(end,'Save our version',()=>send({title:name.value,intro:intro.value,sections:list.map(p=>({title:p.h.value,text:p.t.value}))}),'primary')
  button(end,'Cancel',()=>{form.replaceChildren();row.hidden=false})
  name.focus()
 })
 if(own?.changed)button(row,'Ours is still right',()=>send(mine()))
 if(own)button(row,'Use the original again',async()=>{if(await askFirst('Use the original again? Your version stays in the history but is not shown any more.'))return send({own:false})})
}
// The CI that stands for Rooksaga shows the library that comes with it. Nobody has to link anything.
async function ownLibrary(box,kind,ref){
 if(kind!=='item')return
 let k;try{k=await api('/knowledge')}catch{return}
 if(!box.isConnected||!k.about.includes(ref))return
 const list=add(box,'details','','invbox');add(list,'summary','Comes with Rooksaga · '+k.lessons.length+' articles')
 for(const l of k.lessons)button(list,l.title,()=>show('Knowledge',{library:'rooksaga',lesson:l.id}),'quiet')
}
// The articles that come with Rooksaga and explain this app.
async function appLessons(box,app){
 let k;try{k=await api('/knowledge')}catch{return}
 const own=k.lessons.filter(l=>l.apps?.includes(app))
 if(!box.isConnected||!own.length)return
 add(box,'h3','Articles about this app')
 for(const l of own)button(box,l.title,()=>show('Knowledge',{library:'rooksaga',lesson:l.id}),'quiet')
}
function lessonText(box,l){
 add(box,'h2',l.title);add(box,'p',l.intro,'lead')
 for(const [title,text] of l.sections){add(box,'h3',title);add(box,/\n {2}/.test(text)?'pre':'p',text)}
}
