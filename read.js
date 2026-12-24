// The page for guests: ask in own words, read, and say whether it helped. It shows only what the server allows.
const page=document.querySelector('#page'),as=new URLSearchParams(location.search).get('as')||''
const add=(box,tag,text='',look='')=>{const el=document.createElement(tag);el.textContent=text;if(look)el.className=look;box.append(el);return el}
const button=(box,text,run,look='')=>{const b=add(box,'button',text,look);b.type='button';b.onclick=run;return b}
const at=(path,more={})=>path+'?'+new URLSearchParams({...more,...(as?{audience:as}:{})})
async function api(path,data){
 const zone={'X-Rooksaga-Zone':Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'},r=await fetch(path,{redirect:'manual',...data?{method:'POST',headers:{'Content-Type':'application/json','X-Rooksaga':'1',...zone},body:JSON.stringify(data)}:{headers:zone}}).catch(()=>null)
 if(!r)throw Error('Rooksaga does not answer. Look at your connection. If it is being updated, it is back in a minute.')
 // A sign-in in front of Rooksaga has ended. Only a new page gets there. Not twice in a row, so that nothing turns in circles.
 if(r.type==='opaqueredirect'){if(Date.now()-(sessionStorage.getItem('gate')||0)<30000)throw Error('Your sign-in has ended. Load this page again.');sessionStorage.setItem('gate',Date.now());location.reload();return new Promise(()=>{})}
 if(r.status===401){location.assign('/auth/login');return new Promise(()=>{})}
 const result=await r.json()
 if(!r.ok)throw Error(typeof result.detail==='string'?result.detail:'This did not work. Try again.')
 return result
}
const helpers=(box,rows)=>{for(const c of rows)add(box,'p',(rows.length>1?c.library+': ':'')+c.contact,'help')}
const row=(box,a,small)=>{const b=button(box,a.title,()=>open(a.article),'row');if(small)add(b,'small',small)}
function start(title){
 page.replaceChildren()
 if(as)add(page,'p','Preview. This is what this audience sees.','help')
 const h=add(page,'h1',title);h.tabIndex=-1
 return h
}
function ask(value=''){
 const form=add(page,'form'),field=add(form,'input');field.type='search';field.value=value;field.placeholder='What do you want to know?';field.maxLength=300
 field.setAttribute('aria-label','What do you want to know?')
 const go=add(form,'button','Search','go');go.type='submit'
 form.onsubmit=e=>{e.preventDefault();if(field.value.trim())show('q='+encodeURIComponent(field.value.trim()))}
}
async function home(){
 const d=await api(at('/reading'));start('How can we help?');ask()
 if(!d.libraries.length)add(page,'p','Nothing is open to you yet. Ask the person who gave you this address.')
 for(const l of d.libraries){add(page,'h2',l.name);if(l.description)add(page,'p',l.description,'soft');for(const a of l.articles)row(page,a)}
 helpers(page,d.contacts)
 if(!d.guest&&!as)button(add(page,'div','','tools'),'Back to Rooksaga',()=>location.assign('/'))
}
async function find(text){
 const d=await api(at('/reading/search',{text}));start(d.found.length?'This may help':'Not described yet');ask(text)
 for(const a of d.found)row(page,a,a.library)
 if(!d.found.length)add(page,'p','There is no article about this. Try other words, or ask a person.')
 helpers(page,d.contacts)
 if(!as)await question(text,!d.found.length)
 button(add(page,'div','','tools'),'All articles',()=>show(''))
}
// Nothing fits: the question goes to the people who keep the articles.
async function question(text,open){
 const {libraries}=await api('/reading');if(!libraries.length)return
 const box=add(page,'details');box.open=open;add(box,'summary','Send this question to the team')
 const f=add(box,'form'),t=add(f,'textarea');t.rows=3;t.maxLength=1000;t.value=text;t.setAttribute('aria-label','Your question')
 let to=libraries[0].library
 if(libraries.length>1){const s=add(f,'select');s.setAttribute('aria-label','What is it about?');for(const l of libraries)add(s,'option',l.name).value=l.library;s.onchange=()=>{to=s.value}}
 const go=add(f,'button','Send','go'),said=add(page,'p');go.type='submit';said.setAttribute('role','status')
 f.onsubmit=async e=>{e.preventDefault();if(!t.value.trim())return;go.disabled=true;try{await api('/feedback',{kind:'question',target_kind:'library',target:to,revision:0,text:t.value});box.remove();said.textContent='Thank you. Somebody will look at it.'}catch(x){said.textContent=x.message;go.disabled=false}}
}
async function wordsIn(text){
 let list;try{list=Object.values((await api('/words')).terms)}catch{return}
 const low=' '+text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ')+' ',here=list.filter(t=>[t.name,...t.also].some(w=>low.includes(' '+w.toLowerCase()+' ')||low.includes(' '+w.toLowerCase()+'s ')))
 if(!here.length)return
 const box=add(page,'details');add(box,'summary','What some words here mean')
 for(const t of here){add(box,'h2',t.name);add(box,'p',t.says);add(box,'p','Example: '+t.example,'soft')}
}
async function article(key){
 const a=await api(at('/reading/articles/'+key));start(a.title)
 // The server turns the text into safe HTML.
 add(page,'div','','text').innerHTML=a.html
 if(a.others?.length){const row=add(page,'p','Also in ','soft');for(const o of a.others){let n=o.language;try{n=new Intl.DisplayNames([navigator.language||'en'],{type:'language'}).of(o.language)||n}catch{}button(row,n||o.title,()=>open(o.article))}}
 await wordsIn(a.html.replace(/<[^>]*>/g,' '))
 add(page,'p','Checked on '+new Date(a.checked).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'}),'soft')
 if(!as){
  const box=add(page,'div'),said=add(page,'p');said.setAttribute('role','status')
  const send=async(kind,text='')=>{try{await api('/feedback',{kind,target_kind:'article',target:key,revision:a.revision,text});box.replaceChildren();said.textContent=kind==='thanks'?'Good to hear. Thank you.':'Thank you. Somebody will look at it.'+(a.contact?' If you need help now: '+a.contact:'')}catch(e){said.textContent=e.message}}
  add(box,'h2','Did this help?')
  const line=add(box,'div','','tools');button(line,'Yes',()=>send('thanks'))
  button(line,'No',()=>{line.hidden=true;const f=add(box,'form'),t=add(f,'textarea');t.rows=3;t.maxLength=1000;t.setAttribute('aria-label','What is missing?');t.placeholder='What did you try, and what happened?';const go=add(f,'button','Send','go');go.type='submit';f.onsubmit=e=>{e.preventDefault();if(t.value.trim())send('problem',t.value.trim())};t.focus()})
 }
 if(a.contact)add(page,'p',a.contact,'help')
 button(add(page,'div','','tools'),'← Back',()=>history.length>1?history.back():show(''))
}
const open=key=>show('a='+key)
function show(where){if(location.hash.slice(1)===where)draw();else location.hash=where}
async function draw(){
 const p=new URLSearchParams(location.hash.slice(1))
 try{await(p.get('a')?article(p.get('a')):p.get('q')?find(p.get('q')):home());page.querySelector('h1').focus({preventScroll:true});scrollTo(0,0)}
 catch(e){start('This is not available');add(page,'p',e.message);button(page,'All articles',()=>show(''))}
}
addEventListener('hashchange',draw);draw()
