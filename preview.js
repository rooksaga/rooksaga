// An article where it is needed. It opens in place, so nobody loses what they are doing. One part for every page:
//  articleHere(box,{title,article|lesson,note})  one folded line, the text is read when it opens for the first time
//  guideHere(card,lesson,{open,again})           the steps of a guide, each one folded
//  solvedBy(place,guide)                         while the place says what a step of the guide solves, a button beside it opens that step
const fullArticle=what=>show('Knowledge',what.lesson?{library:'rooksaga',lesson:what.lesson}:{article:what.article})
// A text of the library. An empty line divides it into paragraphs, lines to follow, and commands, which are indented.
function lessonPart(box,text){
 for(const part of text.split('\n\n')){
  if(!part.trim())continue
  const lines=part.split('\n')
  if(lines.slice(lines.length>1).some(l=>l.startsWith('  '))){
   const code=(lines[0].startsWith('  ')?lines.map(l=>l.replace(/^ {2}/,'')):lines).join('\n'),pre=add(box,'pre',code,'commands')
   // A line that is longer than the box is moved, never broken. So the box can be reached with the keyboard.
   pre.tabIndex=0
   const copy=button(add(box,'div','','tools'),'Copy',async()=>{try{await navigator.clipboard.writeText(code);copy.textContent='Copied'}catch{getSelection().selectAllChildren(pre);copy.textContent='Select the text and copy it'}})
  }else if(lines.length>1){const list=add(box,'ul','','plain');for(const l of lines)if(l.trim())add(list,'li',l)}
  else add(box,'p',part)
 }
}
function lessonText(box,l,title=l.title){
 if(title)add(box,'h2',title)
 add(box,'p',l.intro,'lead')
 for(const [heading,text] of l.sections){add(box,'h3',heading);lessonPart(box,text)}
}
function articleHere(box,what){
 const part=add(box,'details','','invbox article');const line=add(add(part,'summary'),'span');add(line,'span',what.title)
 if(what.note)add(line,'small',what.note,'block')
 const inside=add(part,'div');let read=false
 part.ontoggle=async()=>{
  if(!part.open||read)return
  read=true;inside.replaceChildren();const wait=add(inside,'p','Loading…','wait')
  try{
   if(what.lesson){
    const lesson=(await api('/knowledge')).lessons.find(l=>l.id===what.lesson);if(!lesson)throw Error('This article is not there any more.')
    wait.remove();lessonText(inside,lesson,'')
   }else{const a=await api(docsURL+'/'+encodeURIComponent(what.article));wait.remove();markdownView(inside,a.html)}
   button(add(inside,'div','','tools'),'Open full article',()=>fullArticle(what))
  }catch(e){read=false;wait.textContent=e.message;wait.className='tag'}
 }
 return part
}
function guideHere(card,lesson,{open=false,again}={}){
 add(card,'p',lesson.intro)
 const steps=lesson.sections.map(([title,text],n)=>{
  const part=add(card,'details','','invbox');add(part,'summary',(n+1)+'. '+title)
  const said=add(part,'p','This step solves the message.','tag');said.hidden=true;lessonPart(part,text);part.open=open
  return {title,part,said}
 })
 button(add(card,'div','','tools'),'Open in the library',()=>fullArticle({lesson:lesson.id}))
 lessonTools(add(card,'div'),lesson,again)
 return {
  solves:lesson.solves||{},
  // An own version may call the step something else. Then there is no number, and the whole guide is the answer.
  step:title=>steps.findIndex(s=>s.title===title)+1,
  show(n){
   steps.forEach((s,i)=>{s.part.open=!n||i===n-1;s.said.hidden=i!==n-1})
   const to=n?steps[n-1].part:card;to.scrollIntoView({block:'center'});to.querySelector('summary')?.focus({preventScroll:true})
  }
 }
}
function solvedBy(place,guide){
 let help
 const look=()=>{
  help?.remove();help=null
  const hit=Object.entries(guide.solves).find(([words])=>place.textContent.includes(words));if(!hit)return
  const n=guide.step(hit[1]);help=document.createElement('div');help.className='tools';place.after(help);button(help,n?'Show me step '+n:'Read the guide',()=>guide.show(n))
 }
 new MutationObserver(look).observe(place,{childList:true,characterData:true,subtree:true});look()
}
