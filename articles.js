// Organization documents are separate from the bundled reference library.
// What a person can start with. It names no real place.
const RULES='## Where things are\n\n- Addresses that begin with 192.0.2 are in the observatory.\n- Addresses that begin with 198.51.100 are in the club house.\n- If an address fits none of these, ask me.\n\n## Names\n\n- A virtual machine is named after what it does, with a number: gallery-01.\n\n## What we do not record\n\n- Phones and laptops of guests.\n'
let articleEditor=null
// Unsaved text stays in this browser until it is saved, discarded or the person signs out.
const keptText={
 prefix(){return profile?.subject?'rooksaga-text:'+encodeURIComponent(profile.subject)+':':null},
 write(id,value){
  const prefix=this.prefix()
  if(!prefix)return false
  try{localStorage.setItem(prefix+id,JSON.stringify(value));return true}catch{return false}
 },
 read(id){
  try{const value=JSON.parse(localStorage.getItem(this.prefix()+id));return typeof value?.markdown==='string'&&Array.isArray(value.links)?value:null}catch{return null}
 },
 drop(id){try{localStorage.removeItem(this.prefix()+id)}catch{}},
 all(){
  const prefix=this.prefix(),found=[]
  try{for(const key of Object.keys(localStorage))if(prefix&&key.startsWith(prefix)){
   const id=key.slice(prefix.length),value=this.read(id)
   if(value)found.push([id,value])
  }}catch{}
  return found.sort((a,b)=>b[1].at-a[1].at)
 },
 clear(){for(const [id] of this.all())this.drop(id)},
}
// Asks first when something typed would be lost.
const dropArticle=async()=>(!articleEditor?.dirty||await askFirst('Discard unsaved article changes?'))&&leaveArticle(true)
// A picture as a paragraph of its own. Everything else in the text stays as it is.
function withPicture(text,at,picture){
 const rows=text.split('\n'),before=rows.slice(0,at.end),after=rows.slice(at.end),out=[' '.repeat(at.indent||0)+picture]
 if(before.length&&before.at(-1).trim())out.unshift('')
 if(after.length&&after[0].trim())out.push('')
 return [...before,...out,...after].join('\n')
}
// A photo of a phone is far larger than a page needs. Drawing it again also leaves out what is hidden in the file, such as the place.
async function smaller(file,most=2000){
 const photo=await createImageBitmap(file),by=Math.min(1,most/Math.max(photo.width,photo.height)),canvas=document.createElement('canvas'),pen=canvas.getContext('2d')
 canvas.width=Math.max(1,Math.round(photo.width*by));canvas.height=Math.max(1,Math.round(photo.height*by))
 pen.drawImage(photo,0,0,canvas.width,canvas.height);photo.close()
 const png=file.type==='image/png'?canvas.toDataURL('image/png'):''
 if(png&&png.length<2800000)return png
 // A photo has no see-through parts. Without a white ground they would turn black.
 pen.globalCompositeOperation='destination-over';pen.fillStyle='white';pen.fillRect(0,0,canvas.width,canvas.height)
 return canvas.toDataURL('image/jpeg',.88)
}
// Leaving keeps the text. Only when the browser cannot keep it, ask first. This has to answer at once, so it is the one question of the browser itself.
function leaveArticle(discard=false){
 if(!articleEditor)return true
 if(articleEditor.dirty){
  if(!discard&&!articleEditor.keep()&&!confirm('This browser cannot keep your unsaved text. Discard it?'))return false
 }
 if(discard)articleEditor.forget()
 articleEditor.dispose()
 articleEditor=null
 return true
}
window.addEventListener('beforeunload',event=>{
 if(articleEditor?.dirty&&!articleEditor.keep()){event.preventDefault();event.returnValue=''}
})
const docsURL='/knowledge/articles'
// What an article starts with. The last one says what people get from a service, and the service shows it. entitled.py looks for its first heading.
const OUTLINES={Procedure:['Purpose','Prerequisites','Steps','Verification','Escalation'],Architecture:['Service outcome','Components','Dependencies','Data flow','Failure impact'],Recovery:['Trigger','Safety checks','Recovery steps','Validation','Rollback','Escalation'],Offer:['What you get','How you get it','Limits']}
const outline=k=>OUTLINES[k].map(h=>'## '+h+'\n').join('\n')
function contextLabel(data,kind,ref){
 const tree=data[kind],names=[]
 while(tree[ref]){
  names.unshift(tree[ref].name)
  ref=tree[ref].parent
 }
 return names.join(' / ')
}
function documentationFor(data,docs,kind,ref){
 const obj=data[kind][ref],matches=[]
 for(const doc of docs){
  const origins=[]
  if(kind==='item'&&doc.scope?.replaceAll('-','')===ref&&!doc.links.some(l=>l.kind==='item'&&l.ref===ref))origins.push('Offering')
  for(const link of doc.links){
   if(link.kind===kind&&link.ref===ref){origins.push('Direct');continue}
   if(!link.inherit||link.kind==='item')continue
   let id=kind==='item'?(link.kind==='class'?obj.category:obj.place):kind===link.kind?obj.parent:null
   while(id){
    if(id===link.ref){
     origins.push('Inherited from '+contextLabel(data,link.kind,id))
     break
    }
    id=data[link.kind][id].parent
   }
  }
  if(origins.length)matches.push({doc,origins})
 }
 return matches
}
function contextDocs(box,data,docs,kind,ref){
 for(const {doc,origins} of documentationFor(data,docs,kind,ref)){
  const b=button(box,'',()=>show('Knowledge',{article:doc.article}),'item')
  add(b,'small',origins.join(' · ')+(doc.overdue?' · Review due':''),'good')
  add(b,'strong',doc.title)
 }
 ownLibrary(box,kind,ref)
}
function markdownView(box,html){
 // Trusted server renderer only, with raw HTML disabled and local image paths validated.
 const view=add(box,'div','','markdown')
 view.innerHTML=html
 return view
}
async function articleSpace(parent,page,focus){
 const root=add(parent,'section','','artspace'),phone=()=>matchMedia('(max-width:900px)').matches
 let data,docs
 const message=add(root,'p','','good')
 message.setAttribute('role','status')
 const content=add(root,'section')
 async function refresh(id,notice=''){
  try{
   ;[data,docs]=await Promise.all([api('/inventory'),api(docsURL)])
   if(!root.isConnected)return
   message.textContent=notice
   content.replaceChildren()
   if(page==='Service ownership')ownership()
   else if(page==='Quality')await quality()
   else library(id)
  }catch(e){message.textContent=e.message}
 }
 const fail=e=>{message.textContent=e.message;message.scrollIntoView({block:'nearest'})}
 const run=fn=>async()=>{try{await fn()}catch(e){fail(e)}}
 const version=a=>docsURL+'/'+a.article+(a.revision?'?revision='+a.revision:'')
 function panel(box,label){
  const el=add(box,'details','','invbox')
  add(el,'summary',label)
  return el
 }
 function input(box,label,value='',type='text'){
  const el=add(add(box,'label',label),'input')
  el.type=type;el.value=value
  return el
 }
 function select(box,label,options,initial){
  const s=add(add(box,'label',label),'select')
  for(const [id,title] of options)add(s,'option',title).value=id
  if(initial)s.value=initial
  return s
 }
 // Title, one line, text. Only what a reader must know first stands before the text, and everything about the article below it.
 function printArticle(box,a,{asked=false,tools}={}){
  add(box,'h2',a.title)
  add(box,'p',a.status==='published'?'Changed '+date(a.recorded_at):a.status[0].toUpperCase()+a.status.slice(1)+' · version '+a.revision+' · '+date(a.recorded_at),'when')
  if(a.type==='rules')add(box,'p','Rules for assistants. Every assistant that may suggest something here gets this text first. Guests never see it.','hint')
  if(a.expired)add(box,'p','Expired'+(a.expires?' on '+measure.day(a.expires):'')+' · verify before use','tag')
  if(a.overdue)add(box,'p','Review overdue since '+measure.day(a.review_on),'tag')
  const others=(docs.translations?.[a.article]?.others||[]).filter(o=>[...docs.published,...docs.latest].some(x=>x.article===o.article))
  if(others.length){const row=add(box,'p','Also in ');for(const o of others)button(row,languageName(o.language),()=>show('Knowledge',{article:o.article,latest:!docs.published.some(x=>x.article===o.article)}))}
  markdownView(box,a.html)
  const row=add(box,'div','','tools')
  if(a.status==='published'){
   feedbackButton(row,'article',a.article,a.revision)
   button(row,'Show on the map',()=>show('Graph',{key:'article:'+a.article}))
  }
  tools?.(row)
  const about=add(box,'section','','aboutit'),source=docs.scopes[a.scope],keeps=steward(owner(a)),then=a.approved_by&&steward(a.steward)
  add(about,'h3','About this article')
  if(!asked)add(about,'p','Knowledge steward · '+keeps+(source?' · follows '+scopeName(source)+(source.offering&&!source.steward?' (service default)':''):''))
  add(about,'p','Version '+a.revision+' · written by '+personName(a.author)+(a.approved_by?' · approved by '+personName(a.approved_by)+(then===keeps?'':' · looked after by '+then+' then'):''))
  if(a.review_on&&!a.overdue)add(about,'p','Review by '+measure.day(a.review_on))
  if(a.expires&&!a.expired)add(about,'p','Valid until '+measure.day(a.expires))
  if(a.decision_id)add(about,'p','Reviewed interview #'+a.decision_id)
  const items=a.links.filter(l=>l.kind==='item'&&data.item[l.ref]),wider=a.links.filter(l=>l.kind!=='item')
  if(items.length){add(about,'p','It is about');const list=add(about,'div','','tools');for(const l of items)button(list,data.item[l.ref].name,()=>show('Inventory','Items',l.ref))}
  for(const l of wider)add(about,'small',contextLabel(data,l.kind,l.ref)+(l.inherit?' · includes descendants':''),'context-chip')
 }
 function library(id){
  // On a phone an opened article has the page for itself, and without one the list has it.
  root.classList.toggle('alone',!!id)
  const controls=add(content,'div','','tools')
  const views=[['published','Published']]
  const edits=data.manager||!!docs.keeps?.length||docs.writes
  if(edits)views.push(['latest',data.manager?'All latest revisions':'Those you look after'],['draft','Drafts'],['archived','Archived'])
  // A link opens the article it names, also when only a draft of it exists.
  const wanted=id&&(focus?.latest&&docs.latest.some(a=>a.article===id)||!docs.published.some(a=>a.article===id))
  const first=id&&edits&&(wanted||!focus?.article)?'latest':'published'
  const fresh=data.manager||docs.writes?button(controls,'New article',()=>editor(),'primary'):null
  if(edits)for(const [key,kept] of keptText.all()){
   const box=add(content,'div','','guidance')
   add(box,'p','Unsaved text: “'+(kept.title||'No title yet')+'” · '+date(kept.at)+' · kept in this browser only')
   const tools=add(box,'div','','tools')
   button(tools,'Continue writing',()=>editor({},kept.head||{},false,key),'primary')
   button(tools,'Discard',async()=>{if(await askFirst('Discard “'+(kept.title||'No title yet')+'”? This cannot be undone.')){keptText.drop(key);box.remove()}})
  }
  // Over a draft: who keeps it up to date, and one press to publish it as it is. Then the next draft stands there.
  function publishBar(bar,a,shelf){
   const theirs=!data.manager,follows=docs.scopes[a.scope]?.effective,who=select(bar,'Knowledge steward',[['','Choose who keeps it up to date'],...options().map(([id])=>[id,steward(id)])],follows||a.steward||docs.me||'')
   who.disabled=theirs||!!follows;who.setAttribute('aria-describedby','publishing')
   const go=button(bar,'Publish',async()=>{
    if(!who.value){said.textContent='Choose who keeps this article up to date.';who.focus();return}
    if(a.type==='rules'&&!await askFirst('Publish these rules? Every assistant that may suggest something here gets them.'))return
    const body={...payload(a),steward:who.value,status:'published',note:'',...(shelf?.edits?{library:shelf.of[a.article]||shelf.first}:{})}
    go.disabled=true
    try{
     try{await api(docsURL,body)}
     catch(e){if(!/^This opens the article to/.test(e.message)||!await askFirst(e.message.replace(' Confirm it on the page.','')+' Continue?'))throw e;await api(docsURL,{...body,opens:true})}
     await onward(a,'Published “'+a.title+'”.',a.article)
    }catch(e){said.textContent=e.message;go.disabled=false}
   },'primary')
   const said=add(bar,'small','The whole team can read it then.');said.id='publishing';said.setAttribute('role','status')
  }
  let shown=[]
  // One draft is decided, so the next one stands there.
  async function onward(a,words,last=null){
   const left=shown.filter(x=>x.status==='draft'&&x.article!==a.article),at=shown.findIndex(x=>x.article===a.article),next=left.find(x=>shown.indexOf(x)>at)||left[0]
   await refresh(next?next.article:last,words+(next?' '+(left.length===1?'One draft is':left.length+' drafts are')+' left. Here is the next one.':''));message.scrollIntoView({block:'nearest'})
  }
  const top=add(content,'section'),grid=add(content,'div','','reading'),list=add(grid,'div','','panel'),reader=add(grid,'article')
  let turn=0
  async function open(current){
   const index=++turn
   const a=await api(version(current))
   const head=docs.latest.find(row=>row.article===a.article),waits=!!head&&(head.type!=='rules'||isAdmin())&&head.status==='draft'&&head.revision===a.revision
   const shelf=waits?await api('/knowledge/libraries').catch(()=>null):null
   if(turn!==index)return
   reader.replaceChildren()
   for(const b of list.children)b.classList.toggle('selected',b.dataset.id===a.article)
   const top=add(reader,'div','','row artbar');button(top,'← All articles',()=>backToList('articles'),'quiet crumb')
   const edits=head&&(head.type!=='rules'||isAdmin())
   if(edits)button(top,head.status==='archived'?'Restore as draft':head.revision>a.revision?'Edit latest draft':'Edit',
     run(async()=>editor(await api(version(head)),head)))
   if(waits)publishBar(add(reader,'div','','row publish'),a,shelf)
   if(edits)fresh?.classList.toggle('primary',!waits)
   printArticle(reader,a,{asked:waits,tools:row=>{
    if(!edits||head.status==='archived')return
    button(row,'Archive',run(async()=>{
     if(!await askFirst('Archive this article and withdraw its published version?'))return
     const item=await api(version(head))
     await api(docsURL,{...payload(item),status:'archived',note:'Archived'})
     const words='Archived “'+a.title+'”. Earlier versions are kept.'
     if(waits)await onward(a,words);else{await refresh(null,words);message.scrollIntoView({block:'nearest'})}
    }))
   }})
   if(head){
    libraryOf(add(reader,'div'),a.article)
    const history=panel(reader,'Version history')
    const versions=await api(docsURL+'/'+a.article+'/history')
    for(const entry of versions){
     const row=panel(history,'v'+entry.revision+' · '+entry.status+' · '+date(entry.recorded_at))
     add(row,'p',personName(entry.author)+' · '+(entry.note||entry.title))
     button(row,'Read version',run(async()=>{
      const past=await api(version(entry))
      row.replaceChildren(row.firstChild)
      printArticle(row,past)
      button(row,'Use as new draft',async()=>{
       if(keptText.read(a.article)&&!await askFirst('You have unsaved text for this article. Replace it with version '+past.revision+'?'))return
       editor(past,head,true)
      })
     }))
    }
   }
  }
  // Where an article belongs: where the CIs and places are that it is linked to.
  const spot=placeFacet(data.place),where=a=>[...new Set(a.links.flatMap(l=>l.kind==='place'?[l.ref]:l.kind==='item'?data.item[l.ref]?.where||[]:[]))]
  const listed=view=>(view==='published'?docs.published:docs.latest).filter(a=>view==='latest'||a.status===view).map(a=>({id:a.article,name:a.title,a,where:where(a),changed:a.recorded_at,next:a.review_on||'9999',
   lacks:[['Nothing is linked',!a.links.length],['No review date',!a.review_on],['Review is overdue',a.overdue]].filter(([,x])=>x).map(([t])=>t),
   text:[a.title,...a.links.map(l=>contextLabel(data,l.kind,l.ref))].join(' ').toLowerCase()}))
  // How the list was left stays, so that the way back from an article finds its search and filters.
  const left=id&&listLeft.articles
  listBar(controls,top,{name:'articles',words:['article','articles'],rows:listed,list,search:focus?.search,view:edits?{label:'Show',options:views,value:first}:{options:[['published','']],value:'published',only:true},
   facets:[spot,{key:'missing',label:'Something missing',all:'Any',gap:true,of:r=>r.lacks,name:v=>v}],
   groups:[{key:'none',label:'Nothing'},{key:'place',label:'Location',of:r=>r.where.length>1?'several':r.where[0]||NOWHERE,name:v=>v==='several'?'Several locations':v===NOWHERE?'No location':spot.name(v)}],
   sorts:[{key:'changed',label:'Last changed',order:lately},{key:'name',label:'Name'},{key:'next',label:'Next review',order:(a,b)=>a.next.localeCompare(b.next)}],
   row(box,{a},sort){
    const b=button(box,'',run(()=>phone()?show('Knowledge',{article:a.article,...(a.status==='published'?{}:{latest:true})}):open(a)),'item')
    b.dataset.id=a.article
    add(b,'small',(a.type==='rules'?'rules · ':'')+a.status+' · v'+a.revision+(a.overdue?' · Review due':sort==='next'&&a.review_on?' · Review by '+measure.day(a.review_on):''))
    add(b,'strong',a.title)
   },
   drawn(rows,begins){
    turn++;reader.replaceChildren();shown=rows.map(r=>r.a)
    const named=shown.find(a=>a.article===id)
    // Never show another article instead of the one that was asked for.
    if(id&&!named&&begins){add(reader,'h2','This article cannot be shown');add(reader,'p',data.manager?'It no longer exists.':'It is a draft or was withdrawn. Whoever keeps it, editors and administrators can open drafts.')}
    else if(shown.length&&(id||!phone()))open(named||shown[0]).catch(fail)
    else if(shown.length)add(reader,'p','Choose an article.')
    else{
     if(!list.children.length)add(list,'p','No matches','item')
     add(reader,'h2','No articles in this view')
     add(reader,'p',data.manager?'Create a Markdown article or select another status. Only editors and administrators see drafts.':'Published guidance for your organization will appear here.')
    }
   }})
  if(left)listLeft.articles=left
 }
 function payload(a){
  const {article,revision,title,markdown,links,review_on,decision_id,scope,steward,cadence,expires}=a
  return {article,revision,title,markdown,links,review_on,decision_id,scope,steward,cadence,expires}
 }
 function editor(a={},head={},restoring=false,key=head.article||'new-'+crypto.randomUUID()){
  content.replaceChildren()
  message.textContent=''
  const kept=restoring?null:keptText.read(key),saved=a
  if(kept){a={...a,...kept};head=kept.head||head}
  head={article:head.article,revision:head.revision}
  let keeping
  const session=articleEditor={dirty:restoring||!!kept,
   dispose(){clearTimeout(timer);clearTimeout(keeping)},
   keep(){return keptText.write(key,{...current(),head,at:Date.now()})},
   forget(){keptText.drop(key)}}
  const actions=add(content,'div','','tools')
  add(actions,'strong',restoring?'Restore v'+a.revision+' as a draft':a.article?'Edit article':'New article','grow')
  if(kept){
   const box=add(content,'div','','guidance')
   add(box,'p','Your unsaved text from '+date(kept.at)+' is back.'+(/\/knowledge\/images\//.test(kept.markdown)?' Pictures you had not saved yet must be inserted again.':''))
   if(saved.article)button(box,'Use the saved version instead',async()=>{if(await dropArticle()){content.oninput=null;editor(saved,saved)}})
  }
  const title=input(content,'Article title',a.title||'')
  title.maxLength=200
  const type=select(content,'What are you writing?',[['article','An article · explains something to people'],...(isAdmin()?[['rules','Rules for assistants · how things are here']]:[])],a.type||'article')
  const about_rules=add(content,'div','','guidance')
  const shelf=libraryChoice(add(content,'section'),{article:head.article,library:a.library,team:a.team_only,dirty:()=>dirty()})
  const files=new Map()
  let decision=a.decision_id||null,timer,sequence=0
  const state=add(actions,'small')
  function dirty(){
   session.dirty=true
   clearTimeout(keeping)
   keeping=setTimeout(()=>{state.textContent=session.keep()?'Not saved yet · kept in this browser':'Not saved yet · this browser cannot keep a copy'},400)
  }
  let typed=()=>{}
  // Who keeps an article through a responsibility writes it. Whom it follows and who keeps it are changed by an editor.
  const theirs=!data.manager
  const rulesPart=()=>{
   content.classList.toggle('as-rules',type.value==='rules');about_rules.replaceChildren();about_rules.hidden=type.value!=='rules';if(about_rules.hidden)return
   add(about_rules,'p','Write in your own words what is true at your place, such as which network is where or how you name machines. Every assistant that may suggest something gets this text first and names the rule it followed. Nothing is saved until a person accepts. Guests never see it.')
   if(!text.value.trim())button(about_rules,'Start with an example',()=>{if(!title.value.trim())title.value='Our places and names';text.value=RULES;changed();rulesPart()})
  }
  type.onchange=()=>{dirty();rulesPart()}
  content.oninput=()=>{dirty();typed()}
  const help=panel(content,'Markdown and image options')
  add(help,'p','Use headings, lists, links, tables, block quotes and fenced code. HTML is shown as text. For a picture press “Picture here” in the preview, or paste it into the text. It stands on its own, between two paragraphs or below a point of a list. A large photo is made smaller here, and hidden details such as the place are not sent. Pictures of other websites are not loaded.')
  add(help,'pre','## Recovery steps\n\n1. Check **power**\n2. Read the [guide](https://example.org)\n\n> Record the outcome.')
  // What only makes sense for people is left out of the form for rules.
  const forPeople=el=>el.classList.add('for-people')
  const attach=add(content,'div','','tools');forPeople(attach);forPeople(help.closest('details')||help)
  const upload=input(attach,'Insert a picture where the cursor stands','','file')
  upload.accept='image/png,image/jpeg,image/webp'
  const grid=add(content,'div','','edit-grid')
  const label=add(grid,'label','Markdown')
  const text=add(label,'textarea');text.rows=16;text.maxLength=80000;text.value=a.markdown||''
  const side=add(grid,'section')
  add(side,'strong','Preview')
  const preview=add(side,'div','','panel preview')
  let spots=[],into=null
  const choose=at=>{into=at;upload.click()}
  // A thin line between the paragraphs of the preview, and below each point of a list.
  function lines(view){
   const line=(at,where,how)=>{const b=document.createElement('button');b.type='button';b.className='spot';b.textContent='Picture here';b.onclick=()=>choose(at);where[how](b)}
   const blocks=[...view.children];if(!blocks.length||blocks.length!==spots.length)return
   blocks.forEach((el,i)=>{const s=spots[i],points=[...el.children];if(s.points.length===points.length)s.points.forEach((p,j)=>line(p,points[j],'append'));line(s,el,'after')})
   line({end:0,indent:0},blocks[0],'before')
  }
  async function render(){
   const index=++sequence,source=text.value
   try{
    const result=await api('/knowledge/preview',{markdown:source})
    if(index!==sequence||text.value!==source)return
    preview.replaceChildren()
    const template=document.createElement('template')
    template.innerHTML=result.html
    for(const image of template.content.querySelectorAll('img')){
     const id=image.getAttribute('src').split('/').pop()
     if(files.has(id))image.src=files.get(id)
    }
    const view=add(preview,'div','','markdown')
    view.append(template.content);spots=result.spots;lines(view)
    if(!source)add(view,'small','Your formatted article will appear here.')
   }catch(e){if(index===sequence)preview.textContent=e.message}
  }
  function changed(){dirty();typed();offers();clearTimeout(timer);timer=setTimeout(render,300)}
  text.oninput=changed
  rulesPart()
  // at: the place that was pressed. Without one the picture stands after the paragraph or the point with the cursor, never inside it.
  async function insert(file,at=null){
   if(!file)return
   let data;try{data=await smaller(file)}catch{fail(Error('This picture cannot be read. Choose a photo or a screenshot that does not move.'));return}
   const alt=await askFirst('Describe the picture for readers who cannot see it.','What it shows')
   if(!alt||!alt.trim())return
   const id=crypto.randomUUID().replaceAll('-','')
   if(!at){
    await render();const here=text.value.slice(0,text.selectionStart).split('\n').length-1,holds=s=>s.start<=here&&here<s.end,block=spots.find(holds)
    at=block?.points.find(holds)||block||{end:here,indent:0}
   }
   files.set(id,data)
   text.value=withPicture(text.value,at,'!['+alt.replace(/[\\[\]\r\n]/g,' ').trim()+'](/knowledge/images/'+id+')')
   changed()
  }
  upload.onchange=()=>{const at=into;into=null;insert(upload.files[0],at);upload.value=''}
  upload.oncancel=()=>{into=null}
  text.onpaste=e=>{
   const image=[...e.clipboardData.files].find(f=>f.type.startsWith('image/'))
   if(image){e.preventDefault();insert(image)}
  }
  const about=add(content,'article','','aboutbox for-people'),notAbout=[],marks=[]
  const scope=panel(content,'Related inventory and inheritance')
  forPeople(scope.closest('details')||scope)
  add(scope,'p','Choose where to show the article. Inheritance follows class or location descendants and their CIs. All signed-in readers in this organization can read published articles.')
  const targetOptions=[['','Select a record'],...itemChoices(data).map(([ref,title])=>['item:'+ref,title])]
  for(const [kind,caption] of [['place','Location'],['class','Class']]){
   targetOptions.push(...Object.keys(data[kind]).map(ref=>[kind+':'+ref,contextLabel(data,kind,ref)+' · '+caption]).sort((a,b)=>a[1].localeCompare(b[1])))
  }
  const links=structuredClone(a.links||[])
  const target=select(scope,'Related record',targetOptions)
  const linksBox=add(scope,'div')
  function listLinks(){
   linksBox.replaceChildren()
   links.forEach((link,i)=>{
    const row=add(linksBox,'div','','tools')
    add(row,'strong',contextLabel(data,link.kind,link.ref))
    if(link.kind!=='item'){
     const inherited=input(row,'Include descendants','','checkbox')
     inherited.checked=link.inherit
     inherited.onchange=()=>{link.inherit=inherited.checked;dirty()}
    }
    button(row,'Remove link',()=>{links.splice(i,1);dirty();listLinks()})
   })
  }
  listLinks()
  button(scope,'Attach record',()=>{
   if(!target.value)return
   const [kind,ref]=target.value.split(':')
   if(!links.some(l=>l.kind===kind&&l.ref===ref)){links.push({kind,ref,inherit:false});dirty();listLinks()}
  })
  // Finding what a text names reads everybody's articles, so it is for those who edit all of them.
  about.hidden=theirs
  if(!theirs)typed=aboutArticle(about,{current:()=>({article:head.article,title:title.value,markdown:text.value,known:[...links,...notAbout]}),
   link:rows=>{for(const r of rows)if(!links.some(l=>l.kind===r.kind&&l.ref===r.ref))links.push(r);dirty();listLinks()},
   refuse:r=>{notAbout.push({...r,inherit:false});dirty()},
   mark:m=>{const i=marks.findIndex(x=>x.name===m.name);if(i>=0)marks.splice(i,1);marks.push(m);dirty()},
   selected:()=>text.value.slice(text.selectionStart,text.selectionEnd).trim()})
  const info=add(content,'div','','invpair')
  const controls=add(content,'div','','invpair')
  const template=select(controls,'Start from a template',[['','Choose a template'],['Procedure','Operating procedure'],['Architecture','Architecture'],['Recovery','Recovery instructions'],['Offer','What people get from a service']])
  forPeople(template.closest('label')||template)
  const offered=add(text.parentElement,'small','Do not name the groups that may use it. They stand on the service, and there they stay correct.','hint'),offers=()=>{offered.hidden=!text.value.includes('## '+OUTLINES.Offer[0])};offers()
  template.onchange=()=>{
   if(!template.value)return
   text.value+=(text.value?'\n\n':'')+outline(template.value)
   template.value='';changed()
  }
  const assignment=select(controls,'Review responsibility',[['','Assign directly'],...Object.values(docs.scopes).map(s=>[s.id,'Follow '+scopeName(s)])],a.scope)
  const person=select(controls,'Direct steward',[['','Choose a user or group'],...options()],a.steward)
  const newcomer=panel(content,'Add a person or group as steward')
  if(theirs&&!a.steward&&!a.scope)person.value=docs.me
  assignment.disabled=theirs;newcomer.hidden=theirs
  add(newcomer,'p','The steward keeps this article up to date. An entry here gives nobody access.')
  const kind=select(newcomer,'Type',[['user','Person'],['group','Group']])
  const who=input(newcomer,'Display name')
  who.maxLength=120
  const added=add(newcomer,'p')
  added.setAttribute('role','status')
  const create=button(newcomer,'Add and choose',async()=>{
   if(!who.value.trim()){added.textContent='Enter a name.';return}
   create.disabled=true
   try{
    const entry={kind:kind.value,name:who.value.trim(),active:true,members:[],...(kind.value==='group'?{purposes:['knowledge']}:{})}
    const made=await api('/directory',entry)
    docs.directory[made.id]={...entry,...made}
    add(person,'option',entry.kind+' · '+entry.name).value=made.id
    assignment.value='';person.value=made.id;explain();dirty()
    added.textContent=entry.name+' was added and chosen as steward.'
    who.value=''
   }catch(e){added.textContent=e.message}
   finally{create.disabled=false}
  })
  const explanation=add(content,'p')
  function explain(){
   const s=docs.scopes[assignment.value]
   person.disabled=theirs||!!s
   explanation.textContent=s?'Follows '+scopeName(s)+' · '+steward(s.effective)+'. The service will be linked on save.':'Choose who keeps this article up to date before publishing. Without a steward it can only be saved as a draft.'
  }
  assignment.onchange=explain;explain()
  const cycle=input(controls,'Review interval in days',a.cadence||'','number')
  cycle.min=1;cycle.max=3650
  const expires=input(controls,'Expires on',a.expires||'','date')
  add(content,'small','An interval resets the review date on approval. Expired guidance stays visible with a warning and is excluded from current coverage.')
  const due=input(info,'Review by',a.review_on||'','date')
  const note=input(info,'Change note',restoring?'Restore version '+a.revision:kept?.note||'')
  note.maxLength=500
  const provenance=add(content,'p',decision?'Reviewed interview #'+decision:'')
  const confirmed=rows.map(latest).filter(r=>r?.confirmed)
  if(confirmed.length){
   const ai=panel(content,'Draft from a confirmed interview')
   forPeople(ai.closest('details')||ai)
   const source=select(ai,'Confirmed review',confirmed.map(r=>[String(r.id),'#'+r.id+' · '+r.proposal.slice(0,90)]))
   const request=add(ai,'section')
   source.onchange=()=>request.replaceChildren()
   button(ai,'Preview AI request',run(async()=>{
    const decision_id=Number(source.value)
    const p=await api('/knowledge/proposal',{decision_id})
    request.replaceChildren()
    add(request,'p',p.app+' · '+p.model+' · Review the exact text below. Do not send sensitive information. Provider charges may apply.')
    add(request,'pre',p.prompt)
    const send=button(request,'Send to '+p.app,run(async()=>{
     if(!await askFirst('Send this exact prompt and append the proposal to your unsaved draft?'))return
     send.disabled=true
     try{
      const answer=await api('/knowledge/proposal',{decision_id,prompt:p.prompt,revision:p.revision,confirmed:true})
      text.value+=(text.value?'\n\n':'')+answer.markdown
      decision=decision_id
      provenance.textContent='Proposed from interview #'+decision+' · Check accuracy before publishing.'
      changed()
      request.replaceChildren()
      if(answer.cost)add(request,'p',answer.cost)
     }finally{send.disabled=false}
    }))
   }))
  }
  if(decision)button(content,'Detach interview',()=>{decision=null;provenance.textContent='';dirty()})
  add(content,'small','Never include credentials.')
  forPeople(add(content,'small','Published text and images can be read by the whole team, and by guests if the library is open to them.'))
  const feedback=add(content,'p')
  feedback.setAttribute('role','alert')
  // Everything a person entered, also while it is incomplete.
  function current(){
   return {type:type.value,title:title.value,markdown:text.value,links,scope:assignment.value||null,steward:person.value,
    cadence:Number(cycle.value)||null,expires:expires.value||null,review_on:due.value||null,note:note.value,decision_id:decision,...shelf.value()}
  }
  async function commit(status){
   if(!title.value.trim()||!text.value.trim()){feedback.textContent='Enter both a title and Markdown.';return}
   await shelf.ready
   const unowned=status==='published'&&!docs.scopes[assignment.value]?.effective&&!person.value
   if(unowned)status='draft'
   if(status==='published'&&!await askFirst(type.value==='rules'?'Publish these rules? Every assistant that may suggest something here gets them.':'Approve this revision and publish it? It can be read by '+shelf.readers()+'.'))return
   const uploads={}
   for(const [id,url] of files)if(text.value.includes('/knowledge/images/'+id))uploads[id]=url.split(',')[1]
   const s=docs.scopes[assignment.value]
   const related=[...links]
   if(s&&!related.some(l=>l.kind==='item'&&l.ref===s.service))related.push({kind:'item',ref:s.service,inherit:false})
   if(s?.offering){
    const ref=s.id.replaceAll('-','')
    if(!related.some(l=>l.kind==='item'&&l.ref===ref))related.push({kind:'item',ref,inherit:false})
   }
   const body={type:type.value,article:head.article,revision:head.revision||0,title:title.value,markdown:text.value,links:related,not_about:notAbout.slice(0,50),marks:marks.slice(-50),
      scope:s?.id||null,steward:s?.effective||person.value,cadence:Number(cycle.value)||null,expires:expires.value||null,
      review_on:due.value||null,note:note.value,status,uploads,decision_id:decision,...shelf.value(),...(status==='published'?{opens:true}:{})}
   content.inert=true
   try{
    let result
    try{result=await api(docsURL,body)}
    // A draft of an article that is published already can move it to other readers.
    catch(e){if(!/^This opens the article to/.test(e.message)||!await askFirst(e.message.replace(' Confirm it on the page.','')+' Continue?'))throw e;result=await api(docsURL,{...body,opens:true})}
    session.dirty=false
    clearTimeout(keeping)
    session.forget()
    if(unowned&&articleEditor===session){
     // Stay here: the draft is safe and only the steward is missing.
     head=result
     keptText.drop(key);key=head.article
     files.clear();state.textContent=''
     feedback.textContent='Saved as a draft, not published yet. Choose who keeps this article up to date, then publish.'
     newcomer.open=!options().length
     content.inert=false
     person.focus()
     return
    }
    if(articleEditor===session){leaveArticle();content.oninput=null;await refresh(result.article,status==='draft'?'Draft saved.':'Published.')}
   }catch(e){feedback.textContent=e.message;feedback.scrollIntoView({block:'nearest'})}
   finally{content.inert=false}
  }
  for(const tools of [actions,add(content,'div','','tools')]){
   button(tools,'Cancel',async()=>{if(await dropArticle()){content.oninput=null;refresh()}})
   button(tools,'Save draft',()=>commit('draft'))
   if(!restoring)button(tools,'Publish',()=>commit('published'),'primary')
  }
  render()
 }
 function retired(item){return item.life?.state==='retired'}
 function services(){
  return Object.entries(data.item).filter(([,item])=>{
   if(retired(item))return false
   let cls=item.category
   while(data.class[cls].parent)cls=data.class[cls].parent
   return cls==='Service'
  })
 }
 function steward(id){
  const person=docs.directory[id]
  if(!person)return 'Unassigned'
  const members=person.members.map(m=>docs.directory[m]).filter(m=>m?.active)
  return person.name+(!person.active?' (inactive)':'')+(person.kind==='group'?' · '+(members.map(m=>m.name).join(', ')||'No active members'):'')
 }
 function owner(a){return docs.scopes[a.scope]?.effective||a.steward}
 function options(){
  return Object.values(docs.directory).filter(x=>x.active&&x.revision!==0&&(x.kind==='user'||!x.purposes?.length||x.purposes.includes('knowledge'))).map(x=>[x.id,x.kind+' · '+x.name])
 }
 function scopeName(s){return data.item[s.service].name+(s.offering?' / '+s.offering:'')}
 function ownership(){
  dutiesView(add(content,'section'))
  if(!services().length)return
  const more=panel(content,'Articles and variants of a service')
  add(more,'p','A variant of a service, such as bookings at the weekend, has the same Knowledge steward until you choose another one. Only articles that follow the service change with it.')
  for(const [id,item] of services().filter(([,item])=>!item.service)){
   const box=panel(more,item.name)
   const assignments=Object.values(docs.scopes).filter(s=>s.service===id)
   function edit(s,newOffering=false){
    const row=add(box,'article')
    add(row,'h4',newOffering?'New offering':s.offering||'Service default')
    if(s.id)add(row,'p',steward(s.effective)+(s.steward?'':' · inherited'))
    for(const a of docs.published.filter(a=>a.scope===s.id&&s.id))button(row,a.title,()=>show('Knowledge',{article:a.article}))
    if(!isAdmin())return
    const name=newOffering?input(row,'Offering name'):null
    const who=select(row,'Knowledge steward',[['',newOffering||s.offering?'Inherit service steward':'Choose user or group'],...options()],s.steward)
    button(row,newOffering?'Add offering':'Save assignment',run(async()=>{
     if(name&&!name.value.trim())throw Error('Enter an offering name.')
     await api('/knowledge/scopes',{service:id,offering:name?name.value:s.offering,revision:s.revision,steward:who.value||null})
     await refresh(null,'Assignment saved.')
    }))
   }
   edit(assignments.find(s=>!s.offering)||{offering:''})
   for(const s of assignments.filter(s=>s.offering))edit(s)
   if(assignments.length&&isAdmin())edit({},true)
  }
 }
 function assess(){
  if(!data.manager||!docs.published.length)return
  const box=panel(content,'AI review · questions and potential contradictions')
  if(!data.ai){add(box,'p','Connect a language model in the App Store to use optional analysis.');return}
  add(box,'p','Use one article for gap questions or two for comparison. Check the exact text before sharing with the configured provider. Only the first 10,000 characters per article are considered.')
  const choices=docs.published.map(a=>[a.article,a.title+' · v'+a.revision])
  const first=select(box,'Article',choices),second=select(box,'Compare with',[['','Ask about gaps'],...choices])
  const preview=add(box,'div')
  first.onchange=second.onchange=()=>preview.replaceChildren()
  button(box,'Preview request',run(async()=>{
   preview.replaceChildren()
   const articles=[first.value,second.value].filter(Boolean)
   const route='/knowledge/analysis'
   const result=await api(route,{articles})
   const request=add(preview,'article')
   add(request,'pre',result.prompt,'way')
   const send=button(request,'Send to '+result.model,run(async()=>{
    send.disabled=true
    const response=await api(route,{...result,articles,confirmed:true})
    add(request,'h4','Unverified suggestions · check against the sources')
    add(request,'p',response.suggestion,'asis')
    if(response.cost)add(request,'small',response.cost)
   }))
  }))
 }
 function coverage(box,id){
  const matches=key=>documentationFor(data,docs.published,'item',key).map(x=>x.doc)
  const targets=[...new Set([id,...Object.values(data.relation).filter(e=>e.active&&e.subject===id&&['depends-on','runs-on'].includes(e.name)).map(e=>e.target)])]
  const valid=a=>{
   const user=docs.directory[owner(a)]
   return !a.expired&&!a.overdue&&a.review_on&&user?.active&&
    (user.kind==='user'||user.members.some(k=>docs.directory[k]?.active))&&
    (!a.decision_id||rows.some(row=>latest(row)?.id===a.decision_id&&latest(row).confirmed))
  }
  const gaps=targets.filter(key=>!matches(key).some(valid))
  add(box,'p',(targets.length===1?(gaps.length?'It has no':'It has an'):gaps.length===targets.length?'The service and what it needs directly, '+targets.length+' CIs, have no':(targets.length-gaps.length)+' of '+targets.length+' CIs, the service and what it needs directly, have an')+' article that is up to date and that somebody looks after.')
  if(gaps.length)add(box,'small','Still missing · '+gaps.map(k=>data.item[k].name).join(', '))
  for(const s of Object.values(docs.scopes).filter(s=>s.service===id)){
   add(box,'p',(s.offering||'Service')+' → '+steward(s.effective)+' · '+matches(id).filter(a=>a.scope===s.id&&valid(a)).length+' current articles following this assignment')
  }
 }
 async function quality(){
  assess()
  const summary=panel(content,'Service coverage')
  summary.open=true
  if(!services().length)add(summary,'p','Add reviewed services in Inventory to measure coverage.')
  for(const [id,item] of services()){
   const box=add(summary,'article')
   button(box,item.name,()=>show('Inventory','Items',id))
   coverage(box,id)
  }
  let found
  try{found=await api('/knowledge/gaps')}catch(e){add(content,'p','The list of gaps could not be loaded. '+e.message,'tag');return}
  if(!content.isConnected)return
  const {missing,conflicts,unmapped,reviews}=found
  const metrics=add(content,'div','','stats')
  function group(label,values){
   const section=add(content,'section')
   const heading=add(section,'h2',label)
   const card=button(metrics,'',()=>heading.scrollIntoView({block:'center'}))
   add(card,'b',String(values.length));add(card,'span',label)
   if(!values.length)add(section,'p','Nothing here.')
   return section
  }
  const dates=group('Articles to review',reviews)
  for(const r of reviews)button(dates,r.name+' · '+r.reasons.join(' · '),()=>show('Knowledge',{article:r.article}),'item')
  const gaps=group('CIs without an article',missing)
  for(const r of missing)button(gaps,r.name+' · '+r.kind,()=>show('Inventory','Items',r.item),'item')
  const issues=group('Conflicting fields',conflicts)
  for(const {name,field,facts} of conflicts){
   const box=panel(issues,name+' · '+measure.label(field)),say=measure.apart(field,facts.map(f=>f.value))
   for(const f of facts)add(box,'p',f.source+' · '+say(f.value)+' · '+date(f.observed))
  }
  const alone=group('Services without dependencies',unmapped)
  for(const r of unmapped)button(alone,r.name,()=>show('Inventory','Items',r.item),'item')
 }
 await refresh(focus?.article)
 if(focus?.draft&&data.manager&&!focus.article)editor({title:focus.draft.title,markdown:focus.draft.markdown,links:focus.draft.links})
 if(focus?.write&&data.manager&&!focus.article)editor({title:focus.write.trim().slice(0,200)})
}
