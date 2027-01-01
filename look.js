// What every page shares: the menu, day and night, and how sure something is.
const LOOKS=[['','Follow the device'],['day','Day'],['night','Night']]
function wear(look){
 if(look)document.documentElement.dataset.look=look
 else delete document.documentElement.dataset.look
 try{localStorage.setItem('look',look||'')}catch{}
}
const worn=()=>document.documentElement.dataset.look||''

// A line in front of a statement says how sure it is, so it also works without colour.
const SURE={confirmed:['Confirmed','','A person checked it.'],observed:['Observed','13 7','A system reported it.'],reported:['Reported','5 7','Somebody told us.'],
            inferred:['Inferred','.1 7','Concluded, to be checked.'],unknown:['Unknown','12 22','A gap.']}
function sure(parent,kind,text=SURE[kind][0]){
 const box=add(parent,'span','','sure '+kind),svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),line=document.createElementNS('http://www.w3.org/2000/svg','path')
 svg.setAttribute('viewBox','0 0 46 8');svg.setAttribute('aria-hidden','true')
 line.setAttribute('d','M2 4H44');if(SURE[kind][1])line.setAttribute('stroke-dasharray',SURE[kind][1])
 svg.append(line);box.append(svg);box.title=SURE[kind][2];add(box,'span',text)
 return box
}

// What a fact or a connection stands on. A connection of the structure itself, such as a class, needs no mark.
const factSure=v=>v.conflict&&!v.decided||v.value===null||v.value===undefined?'unknown':v.facts.every(f=>f.feed==='Manual')?'reported':'observed'
const edgeSure=e=>e.review?(e.review.stale?'unknown':'confirmed'):e.stale?'unknown':e.origin==='confirmed'?'confirmed':e.origin==='discovered'?'observed':
 ['inferred','derived'].includes(e.origin)||e.inherited?'inferred':e.origin==='declared'?'reported':''

// One search for everything. Pages and terms are known here, the rest is asked from the server, which knows what the person may see.
function findAnything(){
 const box=document.createElement('dialog');box.id='finder';box.setAttribute('aria-label','Find anything');document.body.append(box)
 const input=add(box,'input'),list=add(box,'div'),note=add(box,'p','CIs, articles, people, pages and terms');note.setAttribute('role','status')
 input.type='search';input.placeholder='Find anything';input.setAttribute('aria-label','Find anything');input.maxLength=100
 let asked=0,wait=null
 const pages=[...AREAS.flatMap(a=>viewsOf(a).map(p=>[p,()=>openPage(a,p),a])),['You',()=>show('You'),''],...(visiting()?[]:[['Personal access',()=>show('Personal access'),'']])]
 const rows=()=>[...list.querySelectorAll('button')]
 function group(title,found,total){
  if(!found.length)return
  add(list,'h2',title+(total>found.length?' · '+total:''))
  for(const [name,about,go] of found){const b=button(list,'',()=>{box.close();go()},'item');add(b,'strong',name);if(about)add(b,'small',about)}
 }
 function draw(d){
  const text=input.value.trim().toLowerCase();list.replaceChildren();if(!text){note.textContent='CIs, articles, people, pages and terms';return}
  const has=(...w)=>w.join(' ').toLowerCase().includes(text),named=pages.filter(([p])=>has(p,titleOf(p))).slice(0,5),terms=Object.entries(WORDS.terms).filter(([,t])=>has(t.name,...t.also)).slice(0,4)
  if(d){
   group('Configuration items',d.items.rows.map(r=>[r.name,r.about,()=>show('Inventory','Items',r.id)]),d.items.total)
   group('Articles',d.articles.rows.map(r=>[r.name,r.about,()=>show('Knowledge',{article:r.id})]),d.articles.total)
   group('People',d.people.rows.map(r=>[r.name,r.about,()=>show('People')]),d.people.total)
   group('How Rooksaga works',d.lessons.rows.map(r=>[r.name,r.about,()=>show('Knowledge',{library:'rooksaga',lesson:r.id})]),d.lessons.total)
  }
  group('Pages',named.map(([p,go,a])=>[titleOf(p),a,go]),named.length)
  group('Terms',terms.map(([id,t])=>[t.name,t.says,()=>show('Knowledge',{page:'Glossary',term:id})]),terms.length)
  const n=rows().length;note.textContent=n?'Arrow keys choose, Enter opens':d?'Nothing found. Try another word.':'Searching…'
 }
 input.oninput=()=>{
  const mine=++asked,text=input.value.trim();draw(null);clearTimeout(wait);if(!text)return
  wait=setTimeout(async()=>{try{const d=await api('/find?text='+encodeURIComponent(text));if(mine===asked)draw(d)}catch(e){if(mine===asked)note.textContent=e.message}},150)
 }
 box.onkeydown=e=>{
  const all=rows(),at=all.indexOf(document.activeElement)
  if(e.key==='ArrowDown'&&all.length){e.preventDefault();all[Math.min(at+1,all.length-1)].focus()}
  else if(e.key==='ArrowUp'&&at>=0){e.preventDefault();(all[at-1]||input).focus()}
  else if(e.key==='Enter'&&document.activeElement===input&&all[0]){e.preventDefault();all[0].click()}
 }
 box.onclick=e=>{if(e.target===box)box.close()}
 box.onclose=()=>box.remove()
 box.showModal();input.focus()
}
addEventListener('keydown',e=>{
 if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey||e.target.closest?.('input,textarea,select,[contenteditable]')||document.querySelector('dialog[open]')||!myRole)return
 e.preventDefault();findAnything()
})

// Simple line drawings for the menu, in the same line as the logo of the project.
const ICONS={Today:'M3 3h5.500v5.500H3zM11.500 3H17v5.500h-5.500zM3 11.500h5.500V17H3zM11.500 11.500H17V17h-5.500z',
 Inventory:'M3 6.500L10 3l7 3.500v7L10 17l-7-3.500zM3 6.500l7 3.500 7-3.500M10 10v7',Map:'M7 9l6-3.200M7 11l6 3.200M7 10a2.300 2.300 0 1 1-4.600 0 2.300 2.300 0 0 1 4.600 0zM17.600 4.700a2.300 2.300 0 1 1-4.600 0 2.300 2.300 0 0 1 4.600 0zM17.600 15.300a2.300 2.300 0 1 1-4.600 0 2.300 2.300 0 0 1 4.600 0z',
 Knowledge:'M10 5.500C8 4 5.500 3.500 2.500 3.500v12c3 0 5.500.500 7.500 2 2-1.500 4.500-2 7.500-2v-12c-3 0-5.500.500-7.500 2zM10 5.500v12',
 People:'M13 6.500a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM4 17c.500-3.500 2.800-5 6-5s5.500 1.500 6 5',Settings:'M3 6h7.500M15.500 6H17M3 14h1.500M9.500 14H17M15 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM9 14a2 2 0 1 1-4 0 2 2 0 0 1 4 0z',Find:'M15 9a6 6 0 1 1-12 0 6 6 0 0 1 12 0zM13.500 13.500l4 4'}
// How something is, as one sign. look.css draws it, the same on every page. It never stands without its word.
// sure: the word for a conclusion in the answers of the server, so its sign is dotted. A note of a tool says nothing about how it is.
function sign(el,state,sure){
 if(state==='noted')return
 const i=document.createElement('i');i.className='sign';i.dataset.state=state;i.toggleAttribute('data-sure',!!sure);i.setAttribute('aria-hidden','true');el.prepend(i)
}
function icon(b,name,path=ICONS[name]){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),line=document.createElementNS('http://www.w3.org/2000/svg','path')
 svg.setAttribute('viewBox','0 0 20 20');svg.setAttribute('aria-hidden','true');line.setAttribute('d',path);svg.append(line);b.prepend(svg)
}

// The icon of an app, or its first letter. The name stands beside it, so a screen reader does not need it.
function appMark(parent,name,path){
 const mark=add(parent,'span',path?'':name[0],'mark');mark.setAttribute('aria-hidden','true');if(path)icon(mark,'',path);return mark
}
let appIcons=null
const withAppIcon=(el,id,name)=>{appIcons||=api('/apps/icons').catch(()=>({}));appIcons.then(all=>{if(el.isConnected&&all[id])el.prepend(appMark(el,name,all[id]))})}

// Forms open in a panel at the side, on a phone on the whole screen. Closing keeps what was typed, so nothing is lost by looking behind it.
function sidePanel(parent,title,fill){
 const box=add(parent,'dialog','','sheet'),head=add(box,'div','','sheethead'),body=add(box,'div');box.setAttribute('aria-label',title)
 add(head,'h2',title);button(head,'Close',()=>box.close())
 box.onclick=e=>{if(e.target===box)box.close()}
 return {box,body,open(){if(fill&&!body.children.length)fill(body);box.showModal();body.querySelector('input,select,textarea,summary')?.focus()}}
}
// A question before something that cannot simply be taken back. It is part of the page: a browser may suppress its own questions, and then a button seems to do nothing.
function askFirst(text,answer=''){
 return new Promise(done=>{
  const box=add(document.body,'dialog','','asks'),[first,...rest]=text.split('\n').filter(Boolean);let yes=false
  box.setAttribute('role','alertdialog');box.setAttribute('aria-label',first);add(box,'p',first,'ask');for(const line of rest)add(box,'p',line)
  // With a name for the field it asks for words, and gives them back.
  const words=answer&&add(add(box,'label',answer),'input');if(words)words.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();yes=true;box.close()}}
  const tools=add(box,'div','','tools');button(tools,'Continue',()=>{yes=true;box.close()},'primary');const no=button(tools,'Cancel',()=>box.close())
  box.onclose=()=>{box.remove();done(words?yes&&words.value:yes)};box.showModal();(words||no).focus()
 })
}
// The usual way to add something: a button, and the form beside the page.
function addPanel(parent,title,fill,{open=false,look='primary',row}={}){
 const panel=sidePanel(parent,title,fill);button(row||add(parent,'div','','tools'),title,()=>panel.open(),look);if(open)panel.open()
 return panel
}
// Says at the field itself what is missing, and goes there. The other entries stay.
function missing(fields){
 for(const f of fields){f.removeAttribute('aria-invalid');f.parentElement.querySelector('.wrong')?.remove()}
 const empty=fields.filter(f=>!f.disabled&&!f.value.trim())
 for(const f of empty){const w=add(f.parentElement,'span','Please fill this in.','wrong');w.id='wrong-'+Math.random().toString(36).slice(2);f.setAttribute('aria-invalid','true');f.setAttribute('aria-describedby',w.id)}
 empty[0]?.focus();return empty.length>0
}
function need(fields){if(missing(fields))throw Error('Please fill in what is marked.')}

// Nothing here yet: what belongs here, and the first step for those who may take it. All others learn whom to ask.
function nothing(box,text,step,go){
 const el=add(box,'div','','nothing');add(el,'p',text)
 if(step&&keepsRecords())button(el,step,go);else if(step)add(el,'p','An administrator can add it.')
 return el
}

// Something could not be loaded. Says what happened, that nothing was changed, and offers to try again.
function failed(box,e,again=load){
 box.textContent='';box.className='';const el=add(box,'span','','failed');el.setAttribute('role','alert')
 add(el,'strong',e.message);add(el,'span',' Nothing was changed. ');button(el,'Try again',again)
}

// Words of a person look different from everything the application says.
function quote(parent,words,from){
 const box=add(parent,'figure','','words');add(box,'blockquote',words);if(from)add(box,'figcaption',from)
 return box
}

// Where something can be looked up. A link opens only when a person clicks it, and only an encrypted one is a link.
function lookedUp(parent,where){
 if(!where)return
 const p=add(parent,'small','Where it stands · ')
 let safe=null;try{const u=new URL(where);if(u.protocol==='https:'&&!u.username&&!/\s/.test(where))safe=u}catch{}
 if(!safe){p.append(where);return}
 const a=add(p,'a',safe.hostname+(safe.pathname.length>1?safe.pathname.slice(0,40)+(safe.pathname.length>40?'…':''):''));a.href=safe.href;a.target='_blank';a.rel='noopener noreferrer';a.title=safe.href
}

// The menu. The pages of the current area stand below it, on small screens in a row above the content.
let here='',pageList=[]
const menuAreas=()=>[...document.querySelectorAll('nav [data-area]')]
function buildMenu(){
 const look=$('#find');add(look,'span','Find anything');add(look,'kbd','/');icon(look,'Find');look.setAttribute('aria-label','Find anything');look.onclick=()=>myRole&&findAnything()
 const list=add($('nav'),'ul')
 for(const name of AREAS){
  const line=add(list,'li'),b=button(line,name,()=>{$('#msg').textContent='';show(name)})
  b.dataset.area=name;icon(b,name)
  // It opens from the menu of the person, and stands here only while somebody is in it.
  if(name==='Settings'){line.id='settings-tab';line.hidden=true}
 }
}
const leadTo=(area,views)=>()=>{$('#msg').textContent='';openPage(area,views[0])}
function openArea(area,view){
 pageList=groupsOf(area)
 for(const b of menuAreas()){
  const on=b.dataset.area===area,old=b.parentElement.querySelector('.sub')
  if(b.dataset.area==='Settings')b.parentElement.hidden=!on
  if(on)b.setAttribute('aria-current','true');else b.removeAttribute('aria-current')
  const key=JSON.stringify(pageList)
  if(old&&(!on||old.dataset.key!==key))old.remove()
  if(!on||pageList.length<2||old?.isConnected)continue
  const sub=add(b.parentElement,'ul','','sub');sub.dataset.key=key
  for(const [name,views] of pageList)button(add(sub,'li'),name,leadTo(area,views)).dataset.page=views[0]
 }
 markPage(view)
}
function markPage(view){
 here=view||''
 const first=pageList.find(([,views])=>views.includes(here))?.[1][0]
 for(const b of document.querySelectorAll('[data-page],[data-view]')){
  const on=b.dataset.view?b.dataset.view===here:b.dataset.page===first
  if(on){b.setAttribute('aria-current','page');if(b.offsetParent)b.scrollIntoView({block:'nearest',inline:'center'})}else b.removeAttribute('aria-current')
 }
 const title=$('main>h1'),about=$('main>.about');if(title)title.textContent=pageTitle()
 if(about)about.textContent=WORDS.pages[here||tab]?.says||''
}
// On a phone the explanation of a page would take the first third of it, so it opens with this mark. With the explanation it goes away.
function pageHelp(){
 const b=button(main,'?',()=>{const on=$('#about').classList.toggle('open');b.setAttribute('aria-expanded',on)},'why whatfor');b.setAttribute('aria-label','What is this page for?');b.setAttribute('aria-expanded','false')
}
const titleOf=page=>WORDS.pages[page]?.title||page
const pageTitle=()=>titleOf(here||tab)

// A page that needs longer says so. It is never just empty.
let patience=0
function waiting(){
 const filled=()=>[...main.children].some(e=>!e.matches('h1,.whatfor,.pages,.sides,.about,.loading')&&e.innerText.trim())
 clearTimeout(patience)
 patience=setTimeout(()=>{
  if(filled())return
  const p=add(main,'p','Loading…','loading'),seen=new MutationObserver(()=>{if(filled()||!p.isConnected){p.remove();seen.disconnect()}})
  p.setAttribute('role','status');seen.observe(main,{childList:true,subtree:true,characterData:true})
 },400)
}

// One list of words for the whole application: what a page is for, and what a term means.
let WORDS={pages:{},terms:{},links:{}}
function meaning(parent,term){
 add(parent,'p',term.says)
 add(add(parent,'p'),'strong','Example').after(' '+term.example)
 if(term.also.length)add(parent,'small','Also called '+term.also.join(', '))
}
// What a connection means between these two, in plain words, and what happens if one fails. The same sentences as in core/words.py.
function inWords(parent,label,a,b,names=''){
 const said=WORDS.links[label];if(!said)return
 const told={a,b,names},fill=text=>text.replace(/\{(a|b|names)\}/g,(_,k)=>told[k])
 add(parent,'p',fill(names&&said.named||said.says));add(parent,'p',fill(said.fails),'hint')
}
// The word of architects for the same thing. It stands where a connection is explained, not where one is decided.
function architects(parent,label,a,b){const said=WORDS.links[label];if(said)add(parent,'p',said.architects.replace(/\{(a|b)\}/g,(_,k)=>({a,b})[k]),'hint')}
// A heading with a question mark that explains the word where it stands.
function headed(parent,title,id,tag='h3'){
 // Without a title only the question stands there, for a fold that has its title already.
 const line=add(parent,'div','','headed');if(title)add(line,tag,title)
 const term=WORDS.terms[id];if(!term)return line
 const b=button(line,title?'?':'What does “'+term.name+'” mean?',()=>{
  const old=line.nextElementSibling?.matches('.meaning')&&line.nextElementSibling
  b.setAttribute('aria-expanded',!old)
  if(old)return old.remove()
  const box=document.createElement('div');box.className='meaning';line.after(box)
  add(box,'strong',term.name);meaning(box,term);button(box,'Open the glossary',()=>show('Knowledge',{page:'Glossary',term:id}),'quiet')
 },title?'why':'quiet')
 b.setAttribute('aria-label','What does “'+term.name+'” mean?');b.setAttribute('aria-expanded','false')
 return line
}
function glossary(root,wanted){
 const search=add(add(root,'div','','tools'),'input');search.type='search';search.placeholder='Search a word, also by another name for it';search.setAttribute('aria-label',search.placeholder)
 const list=add(root,'section','','glossary'),none=add(root,'p','No term with this word. Tell us through Feedback which one is missing.')
 for(const [id,term] of Object.entries(WORDS.terms).sort((a,b)=>a[1].name.localeCompare(b[1].name))){
  const box=add(list,'article');box.dataset.term=id;add(box,'h2',term.name);meaning(box,term)
  const near=add(box,'p','See also ');for(const other of term.see)button(near,WORDS.terms[other].name,()=>go(other),'quiet')
  box.dataset.text=[term.name,...term.also,term.says].join(' ').toLowerCase()
 }
 function go(id){search.value='';draw();const box=list.querySelector('[data-term="'+id+'"]');if(!box)return;const h=box.querySelector('h2');h.tabIndex=-1;box.scrollIntoView({block:'center'});h.focus({preventScroll:true})}
 function draw(){for(const box of list.children)box.hidden=!box.dataset.text.includes(search.value.trim().toLowerCase().replace(/s$/,''));none.hidden=[...list.children].some(b=>!b.hidden)}
 search.oninput=draw;draw();if(wanted)go(wanted)
}
function pageRow(){
 const row=(look,label)=>{const bar=add(main,'div','',look);bar.setAttribute('role','group');bar.setAttribute('aria-label',label);return bar}
 if(pageList.length>1){const bar=row('pages',tab);for(const [name,views] of pageList)button(bar,name,leadTo(tab,views)).dataset.page=views[0]}
 // A page with more than one view has them right below its title.
 const [name,views=[]]=pageList.find(([,x])=>x.includes(here))||[]
 if(views.length>1){const bar=row('sides',name);for(const v of views)button(bar,titleOf(v),leadTo(tab,[v])).dataset.view=v}
 markPage(here)
}

// What features add to the page, each from its own script. A card on the page of a CI: {id,title,draw(box,ref)}.
const ciCards=[]
// A page of its own: {area,group,name,draw(box,focus)}. It stands in the menu of that area, in the group with that name.
// Without an area it stands in no menu, and a button leads there with show(name,focus).
const featurePages=[]
// A kind of task brings its name, its button and how it is opened: {id,name,open,button,anyone,closed,first,row,apart}. ARCHITECTURE.md explains each one.
const taskKinds=[]
// Tasks whose decision has a list of its own that opens inside of the task, by the key of the task: box=>…
const taskLists={}
// A part on a page of the core. The page names the place with drawAt, a feature says with addAt what it draws there.
const placed={}
const addAt=(place,draw)=>(placed[place]=placed[place]||[]).push(draw)
// Says whether anybody drew something. A part that breaks is left out, and the page goes on.
function drawAt(place,...args){
 let drawn=false
 for(const draw of placed[place]||[]){
  const failed=e=>console.error('The part of a feature failed at '+place+': '+e.name)
  try{const later=draw(...args);drawn=true;if(later&&later.catch)later.catch(failed)}catch(e){failed(e)}
 }
 return drawn
}
