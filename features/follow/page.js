addAt('follow-up',whatFollows)
// What follows from an answer: connections, missing things and a draft. Each one is decided on its own, and nothing is saved before that.
function whatFollows(parent,question,done){
 const box=add(parent,'div'),start=button(box,'What follows from this?',()=>begin()),talk=add(box,'div','','talk');talk.hidden=true
 const call=body=>api('/interview/'+question+'/follow',body)
 const stop=(text='')=>{talk.replaceChildren();talk.hidden=!text;if(text)add(talk,'p',text).setAttribute('role','status');start.disabled=false}
 async function begin(){
  start.disabled=true;talk.hidden=false;talk.replaceChildren();add(talk,'p','Preparing…').setAttribute('role','status')
  try{
   const d=await call({});if(!talk.isConnected)return
   talk.replaceChildren();add(talk,'p','This goes to '+d.model+'. Names of CIs became letters, names of people and machines are hidden.')
   add(talk,'pre',d.prompt,'way').tabIndex=0
   const row=add(talk,'div','','tools');button(row,'Send',()=>send(d)).focus();button(row,'Cancel',()=>stop())
  }catch(e){stop(e.message)}
 }
 async function send(d){
  talk.replaceChildren();add(talk,'p','Looking what follows…').setAttribute('role','status')
  try{const r=await call({prompt:d.prompt,seal:d.seal,revision:d.revision});if(talk.isConnected)draw(r)}catch(e){stop(e.message)}
 }
 function draw(r){
  talk.replaceChildren();let left=r.links.length+r.missing.length+(r.article?1:0)
  if(!left)return stop('Nothing follows that is not recorded already. '+(r.cost||''))
  add(talk,'p','Proposed by AI. Check each one, nothing is saved yet.')
  // One proposal: what it says, why, and two buttons.
  const one=(title,why,fill,label,save)=>{
   const el=add(talk,'article');add(el,'strong',title);if(why)add(el,'p',why);const more=fill?.(el),said=add(el,'p');said.setAttribute('role','alert')
   const row=add(el,'div','','tools');button(row,label,async()=>{try{const text=await save(more);el.replaceChildren();add(el,'p',text,'good').setAttribute('role','status')}catch(e){said.textContent=e.message}});button(row,'Not this',()=>{el.remove();if(!--left)stop('Done.')})
  }
  const source='From the answer to “'+r.question+'”: '
  const store=async body=>api('/inventory',{revision:(await api('/inventory')).revision,...body})
  for(const l of r.links)one(l.subject_name+' '+l.label+' '+l.target_name,l.because,el=>inWords(el,l.label,l.subject_name,l.target_name),'Accept',async()=>{await store({kind:'relation',subject:l.subject,target:l.target,name:l.name,reason:(source+l.because).slice(0,1000)});done?.();return 'Added: '+l.subject_name+' '+l.label+' '+l.target_name})
  for(const m of r.missing)one('Missing: '+m.name+' · '+m.kind,'',el=>{const f=add(add(el,'label','What is it for?'),'input');f.value=m.because;f.maxLength=300;return f},'Create it',async f=>{need([f]);await store({kind:'item',name:m.name,category:m.category,reason:f.value.trim()});return m.name+' is in the inventory now.'})
  if(r.article)one('Draft: '+r.article.title,'It opens in the editor. Only you decide whether it is published.',el=>{add(el,'pre',r.article.markdown,'way')},'Open as a draft',async()=>{show('Knowledge',{page:'Articles',draft:r.article});return 'Opened.'})
  add(talk,'small',r.cost||'')
 }
}
