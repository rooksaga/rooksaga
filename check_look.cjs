// Opens every page in a real browser, by day and night, on a phone and on a desk. DESIGN.md has the rules.
// Needs playwright-core and axe-core, a running application and an administrator:
//   LOOK_URL=http://127.0.0.1:8080 LOOK_USER=guide:… LOOK_READER=guest:… LOOK_EDITOR=keeper:… CHROME=/usr/bin/google-chrome node check_look.cjs [folder for pictures]
const {chromium}=require('playwright-core'),fs=require('fs'),axe=fs.readFileSync(require.resolve('axe-core/axe.min.js'),'utf8')
const url=process.env.LOOK_URL||'http://127.0.0.1:8080',[username,password]=(process.env.LOOK_USER||'').split(':'),pictures=process.argv[2]
const WINDOWS={desk:[1280,860,'light'],night:[1280,860,'dark'],phone:[390,800,'light'],phonenight:[390,800,'dark'],small:[320,640,'light'],wide:[2200,1200,'light']}
const wrong=[],say=(where,text)=>{wrong.push(where+' · '+text)}

// An invented observatory, so lists, the map and the page of an item have something to show.
async function fill(p){
 return p.evaluate(async()=>{
  const start=await api('/inventory');if(Object.keys(start.item).length)return
  let revision=start.revision
  const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref}
  const item=(name,category,fields)=>save({kind:'item',name,category,...(fields?{fields}:{})}),link=(subject,name,target)=>save({kind:'relation',subject,name,target})
  const rack=await item('Rack host lyra','Host',{model:'Tower 4'}),gallery=await item('Gallery machine','Virtual machine'),pictures=await item('Picture gallery','Technical service'),store=await item('Storage server with a rather long name for a small screen','Virtual machine')
  await link(gallery,'runs-on',rack);await link(store,'runs-on',rack);await link(pictures,'depends-on',gallery)
  await api('/collections',{source:'Observatory',batch:'1',rows:[{service_id:'1',name:'Weather station',documentation:'A volunteer restarted it.'},{service_id:'2',name:'Camera upload',host:'lyra'}]})
  await api('/collections',{source:'Star club list',batch:'1',rows:[{service_id:'1',name:'Weather mast'},{service_id:'2',name:'Camera upload'}]})
 })
}
// Runs inside the page.
function look(){
 const seen=e=>{const b=e.closest('details:not([open])');return e.checkVisibility()&&(!b||e.closest('summary')?.parentElement===b)&&e.getBoundingClientRect().height>0}
 const all=(s,root=document)=>[...root.querySelectorAll(s)].filter(seen),name=e=>(e.textContent||e.getAttribute('aria-label')||e.tagName).trim().slice(0,30),found=[]
 const main=all('.page .primary, .guest .go');if(main.length>1)found.push(main.length+' main buttons: '+main.map(name).join(', '))
 if(document.querySelectorAll('h1').length!==1)found.push(document.querySelectorAll('h1').length+' titles')
 if(document.documentElement.scrollWidth>innerWidth)found.push('scrolls sideways by '+(document.documentElement.scrollWidth-innerWidth))
 for(const e of all('button,select,summary,input:not([type=checkbox]):not([type=radio])'))if(!e.closest('nav .sub')&&e.getBoundingClientRect().height<43.5)found.push('too small to touch: '+name(e))
 for(const row of all('.tools,.filters,.mapfilters')){
  const heights=new Set(all(':scope>button,:scope>input,:scope>select,:scope>label>input:not([type=checkbox]),:scope>label>select',row).filter(e=>!e.textContent||e.scrollHeight<48).map(e=>Math.round(e.getBoundingClientRect().height)))
  if(heights.size>1)found.push('different heights in a row: '+[...heights]+' '+name(row))
 }
 const first=[...(document.querySelector('main')?.children||[])].find(e=>seen(e)&&e.tagName!=='H1'&&!e.matches('.pages,.crumb,.whatfor'))
 if(first&&first.getBoundingClientRect().top>(innerWidth<350?240:220)+(document.querySelector('h1').getBoundingClientRect().height>50?34:0))found.push('content starts at '+Math.round(first.getBoundingClientRect().top))
 return found
}
// Whoever checks reading aids brings a script along, so only there the browser may run it. Everywhere else the rules of policy.py count.
const rules=(p,where)=>p.on('console',m=>{if(/Content Security Policy/.test(m.text()))say(typeof where==='function'?where():where,'the browser refuses a part of the page: '+m.text().slice(0,160))})
async function open(b,kind,bypassCSP=false,[user,secret]=[username,password]){
 const [width,height,colorScheme]=WINDOWS[kind]
 const c=await b.newContext({viewport:{width,height},colorScheme,bypassCSP,httpCredentials:{username:user,password:secret}}),p=await c.newPage();p.setDefaultTimeout(10000);rules(p,kind)
 p.on('dialog',d=>{say('Questions','the browser asks “'+d.message()+'”, and it may suppress that');d.accept()})
 p.on('pageerror',e=>say(kind,String(e).slice(0,200)))
 p.on('request',r=>{if(!/^(data|blob):/.test(r.url())&&!r.url().startsWith(url))say(kind,'asks another server: '+r.url())})
 await p.goto(url,{waitUntil:'networkidle'})
 return p
}
// The menu behind the name lies over the page. Each button of it can be seen and pressed where it stands.
async function inFront(p,where){
 await p.click('#user summary');await p.waitForTimeout(120)
 const under=await p.evaluate(()=>[...document.querySelectorAll('#user button')].filter(b=>b.checkVisibility()).filter(b=>{const r=b.getBoundingClientRect();return[.1,.5,.9].some(x=>document.elementFromPoint(r.left+r.width*x,r.top+r.height/2)?.closest('button')!==b)}).map(b=>b.textContent))
 if(under.length||!await p.locator('#user button:visible').count())say('Menu of the person on a '+where,'lies under the page: '+under.join(', '))
 await p.click('#user summary')
}
// The first day: nothing is recorded, and every page still says what belongs there. Runs only on an empty installation.
const all=p=>p.evaluate(()=>AREAS.flatMap(a=>{const pages=groupsOf(a).flatMap(x=>x[1]);return pages.length?pages.map(s=>[a,s]):[[a,'']]}))
const go=(p,at)=>p.evaluate(async([a,s])=>a&&s?openPage(a,s):show(a||s),at)
async function firstDay(b){
 const p=await open(b,'desk');if(await p.evaluate(async()=>Object.keys((await api('/inventory')).item).length))return p.context().close()
 for(const at of await all(p)){
  await go(p,at);await p.waitForLoadState('networkidle');await p.waitForTimeout(150)
  const text=await p.evaluate(()=>[...document.querySelector('main').children].filter(e=>!e.matches('h1,.whatfor,.pages,.sides,.about')).map(e=>e.innerText).join(' ').trim())
  if(text.length<12||/not valid JSON|undefined|NaN/.test(text))say('First day · '+at.filter(Boolean).join(' · '),'says nothing useful: '+text.slice(0,60))
  for(const t of await p.evaluate(look))say('First day · '+at.join(' · '),t)
 }
 await p.context().close()
}
// Somebody who may only read sees no control for changing anything.
async function reader(b){
 if(!process.env.LOOK_READER)return
 const [username,password]=process.env.LOOK_READER.split(':'),c=await b.newContext({viewport:{width:1280,height:860},httpCredentials:{username,password}}),p=await c.newPage();rules(p,'reader');p.on('pageerror',e=>say('reader',String(e).slice(0,200)))
 await p.goto(process.env.LOOK_READER_URL||url,{waitUntil:'networkidle'})
 for(const at of [...await all(p),['','one item']]){
  if(at[1]==='one item')await p.evaluate(async()=>{const d=await api('/inventory');show('Inventory','Items',Object.keys(d.item)[0])});else await go(p,at)
  await p.waitForLoadState('networkidle');await p.waitForTimeout(200)
  if(at[1]==='Glossary')continue
  const found=await p.evaluate(()=>[...document.querySelectorAll('main button,main summary')].filter(e=>e.checkVisibility()&&/^(Add|New|Save|Change|Edit|Import|Accept|Not this|Create|Remove|Delete|Set|Turn on|Manage)\b/.test(e.textContent.trim())).map(e=>e.textContent.trim()))
  if(found.length)say('Reader · '+at.filter(Boolean).join(' · '),'can press '+found.join(', '))
 }
 await c.close()
}
// A script that got into a page does not run, and the page for emergencies still has its look.
async function strangers(b){
 const p=await open(b,'desk'),door=await p.context().newPage();rules(door,'Emergency page');await door.goto(url+'/emergency')
 if(await door.evaluate(()=>getComputedStyle(document.querySelector('main')).maxWidth)!=='480px')say('Emergency page','has no look')
 const c=await b.newContext({httpCredentials:{username,password}}),q=await c.newPage();await q.goto(url,{waitUntil:'networkidle'})
 const ran=await q.evaluate(async()=>{const s=document.createElement('script');s.textContent='window.stranger=1';document.body.append(s);const i=document.createElement('div');i.innerHTML='<img src="/nothing" onerror="window.stranger=2">';document.body.append(i);await new Promise(go=>setTimeout(go,800));return window.stranger})
 if(ran)say('Scripts','a script that was put into the page ran')
 await c.close();await p.context().close()
}
// An editor keeps the records. No page asks for something that the server then refuses, and nothing leads to a page for administrators.
async function editor(b){
 if(!process.env.LOOK_EDITOR)return
 const [username,password]=process.env.LOOK_EDITOR.split(':'),c=await b.newContext({viewport:{width:1280,height:860},httpCredentials:{username,password}}),p=await c.newPage();p.setDefaultTimeout(10000)
 let at='start';rules(p,()=>'Editor · '+at);p.on('pageerror',e=>say('Editor · '+at,String(e).slice(0,200)));p.on('response',r=>{if(r.status()===403)say('Editor · '+at,'is refused: '+r.request().method()+' '+new URL(r.url()).pathname)})
 await p.goto(url,{waitUntil:'networkidle'})
 const settled=async()=>{await p.waitForLoadState('networkidle');await p.waitForTimeout(200)}
 const wrongWay=()=>[...document.querySelectorAll('main button')].filter(e=>e.checkVisibility()&&/App Store|Discovery|Undo link|Add class|Add an? (asset|contract|user|group|person)/i.test(e.textContent)).map(e=>e.textContent.slice(0,40))
 for(const [a,s] of await all(p)){
  at=[a,s].filter(Boolean).join(' · ');await go(p,[a,s]);await settled()
  // Closed parts load when somebody opens them.
  await p.evaluate(()=>{for(const d of document.querySelectorAll('main details'))d.open=true});await settled()
  // The glossary only names the pages.
  const found=s==='Glossary'?[]:await p.evaluate(wrongWay);if(found.length)say('Editor · '+at,'shows '+found.join(', '))
 }
 at='one item';await p.evaluate(async()=>{const d=await api('/inventory');show('Inventory','Items',Object.keys(d.item).find(k=>d.item[k].category==='Host'))});await settled()
 await p.getByRole('button',{name:'More',exact:true}).first().click();await p.getByRole('button',{name:'Change',exact:true}).first().click()
 await p.evaluate(()=>{for(const d of document.querySelectorAll('details'))d.open=true});await settled()
 const found=await p.evaluate(wrongWay);if(found.length)say('Editor · one item','shows '+found.join(', '))
 at='add';await p.evaluate(()=>show('Inventory','Items'));await settled();await p.getByRole('button',{name:'Add CI',exact:true}).click()
 if(process.env.LOOK_SHOTS){await p.evaluate(()=>show('My tasks'));await settled();await p.screenshot({path:process.env.LOOK_SHOTS+'/editor-tasks.png'})}
 if(await p.locator('#settings-tab').isVisible())say('Editor','sees the settings')
 await c.close()
}
async function pages(b,kind){
 const p=await open(b,kind,true)
 const list=await p.evaluate(()=>AREAS.flatMap(a=>{const pages=groupsOf(a).flatMap(x=>x[1]);return pages.length?pages.map(s=>[a,s]):[[a,'']]}))
 list.push(['Inventory','one item'],['','You'],['','Personal access'],['guest',''])
 for(const [area,page] of list){
  const where=[kind,area,page].filter(Boolean).join(' · ')
  try{
   if(area==='guest')await p.goto(url+'/read')
   else await p.evaluate(async([a,s])=>{
    if(s==='one item'){const d=await api('/inventory');return show('Inventory','Items',Object.keys(d.item)[0])}
    return a&&s?openPage(a,s):show(a||s)
   },[area,page])
   await p.waitForLoadState('networkidle');await p.waitForTimeout(250)
   if(pictures)await p.screenshot({path:pictures+'/'+where.replace(/[ ·]+/g,'-')+'.png'})
   for(const text of await p.evaluate(look))say(where,text)
   if(kind==='small'||kind==='wide')continue
   await p.evaluate(axe)
   for(const v of await p.evaluate(async()=>(await axe.run()).violations.map(v=>v.id+' '+v.nodes.length+' × '+v.nodes[0].target)))say(where,v)
  }catch(e){say(where,String(e).slice(0,200))}
 }
 await p.context().close()
 return list.length
}
// What a person does with the menu, the choice of day and night, and an impatient finger.
// The card of a chat, in a frame without rights, with an invented chat program around it. Not by srcdoc: Chrome 159 without a window ends at any such frame, even an empty one.
async function card(b){
 const css=fs.readFileSync(__dirname+'/look.css','utf8').match(/:root\{[\s\S]*?\}\n:root\[data-look=day\].*?\n/)[0],html=fs.readFileSync(__dirname+'/card.html','utf8').replace('/*LOOK*/',()=>css)
 for(const theme of ['light','dark'])for(const width of [360,700]){
  const c=await b.newContext({viewport:{width,height:640}}),p=await c.newPage();p.setDefaultTimeout(10000);p.on('pageerror',e=>say('Card',e.message));p.on('crash',()=>console.log('Card '+theme+' '+width+': the page crashed'))
  await p.setContent('<body style="margin:0"><iframe sandbox="allow-scripts" style="border:0;width:100%;height:600px"></iframe>')
  await p.evaluate(([html,theme])=>{
   const frame=document.querySelector('iframe');window.heard=[]
   const items=[{id:'a',name:'Dome',now:'Kim'},{id:'b',name:'Lamp of the observatory with a long name',now:''}]
   addEventListener('message',e=>{const m=e.data;heard.push(m);const reply=r=>frame.contentWindow.postMessage({jsonrpc:'2.0',id:m.id,...r},'*')
    if(m.method==='ui/initialize')reply({result:{hostContext:{theme}}})
    if(m.method==='ui/notifications/initialized')frame.contentWindow.postMessage({jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{content:[{type:'text',text:JSON.stringify({id:'1',seen:'s',status:'waiting',what:'Sky looks after these 2 CIs',person:'Sky',said:'<b>Both</b>',items,card:true,page:'https://club.example.org/#tasks'})}]}},'*')
    if(m.method==='tools/call')reply(window.refuse?{result:{isError:true,content:[{type:'text',text:'Something changed since this was shown.'}]}}:{result:{content:[{type:'text',text:'{"saved":true}'}]}})
    if(['ui/update-model-context','ui/open-link'].includes(m.method))reply({result:{}})
   });frame.src=URL.createObjectURL(new Blob([html],{type:'text/html'}))
  },[html,theme])
  const f=p.frameLocator('iframe');await f.locator('h1:text-is("Sky looks after these 2 CIs")').waitFor()
  const text=await f.locator('main').innerText();if(!text.includes('Now: Kim')||!text.includes('Now: nobody')||!text.includes('<b>Both</b>'))say('Card','does not show what will be saved')
  if(await f.locator('html').evaluate(e=>e.scrollWidth>e.clientWidth))say('Card','is wider than the chat')
  if((await f.locator('body').evaluate(e=>getComputedStyle(e).backgroundColor))!==(theme==='dark'?'rgb(28, 26, 46)':'rgb(255, 255, 255)'))say('Card','does not follow day and night of the chat')
  if(pictures)await p.screenshot({path:pictures+'/card-'+theme+'-'+width+'.png'})
  await p.evaluate(()=>window.refuse=true);await f.locator('button:text-is("Accept")').click();await f.locator('[role=alert]:has-text("Something changed")').waitFor();if(!await f.locator('button:text-is("Accept")').isEnabled())say('Card','stays locked after an error')
  await p.evaluate(()=>window.refuse=false);await f.locator('button:text-is("Accept")').click();await f.locator('h1:text-is("Saved")').waitFor()
  const heard=await p.evaluate(()=>heard),call=heard.filter(m=>m.method==='tools/call').at(-1)?.params;if(JSON.stringify(call)!=='{"name":"answer_card","arguments":{"id":"1","seen":"s","answer":"yes"}}')say('Card','sends something else than it shows')
  if(!heard.some(m=>m.method==='ui/update-model-context'))say('Card','does not tell the assistant what was decided')
  if(!heard.some(m=>m.method==='ui/notifications/size-changed'&&m.params.height>100))say('Card','does not say how high it is')
  // A suggested change: every line of it, and one button that leads to the sign-in and to nothing else.
  await p.evaluate(()=>{heard.length=0;document.querySelector('iframe').contentWindow.postMessage({jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{content:[{type:'text',text:JSON.stringify({id:'2',seen:'t',status:'waiting',what:'Games depends on north/dome',rows:[['Reason','The games run there'],['Evidence','<i>Sky said so</i>']],warn:'',card:false,page:'https://club.example.org/open/2'})}]}},'*')})
  await f.locator('h1:text-is("Games depends on north/dome")').waitFor();if(!(await f.locator('main').innerText()).includes('<i>Sky said so</i>'))say('Card','does not show the evidence as text')
  if(await f.locator('button').count()!==1)say('Card','offers more than the sign-in');if(pictures)await p.screenshot({path:pictures+'/card-change-'+theme+'-'+width+'.png'})
  await f.locator('button:text-is("Sign in and decide")').click();await p.waitForFunction(()=>heard.some(m=>m.method==='ui/open-link'&&m.params.url==='https://club.example.org/open/2'));if(await p.evaluate(()=>heard.some(m=>m.method==='tools/call')))say('Card','decides without the sign-in')
  // A contract has many lines and a price. All of it is on the card, with both buttons.
  await p.evaluate(()=>{document.querySelector('iframe').contentWindow.postMessage({jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{content:[{type:'text',text:JSON.stringify({id:'3',seen:'u',status:'waiting',what:'Add to Club mail: contract',rows:[['CI','Club mail'],['New contract','Letters for everybody · Letter house'],['Contract price','119.88 EUR',{amount:11988,currency:'EUR'}],['Paid for each','year'],['Includes','9 × Mail account'],['Runs','since 1 March 2029 · until 28 February 2030'],['Renewal','by itself · 1 March 2030 · for 1 year'],['Contract pays for','Club mail'],['Reason','We pay for it'],['Evidence','Invoice in the talk']],warn:'',card:true,page:'https://club.example.org/open/3'})}]}},'*')})
  await f.locator('h1:has-text("contract")').waitFor();if(!(await f.locator('main').innerText()).includes('9 × Mail account')||await f.locator('button').count()!==3)say('Card','does not show a contract with its buttons')
  if(await f.locator('main').evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Card','a contract is wider than the card');if(pictures)await p.screenshot({path:pictures+'/card-contract-'+theme+'-'+width+'.png',fullPage:true})
  await c.close()
 }
}
async function habits(b){
 // Everything an assistant asks for can be copied, before the key and after it.
 {const p=await open(b,'phone');let more={direct:false,on:true}
  await p.route('**/me/assistants',async r=>r.fulfill({json:{...await (await r.fetch()).json(),...more}}));await p.route('**/me/assistants/keys',r=>r.fulfill({json:{program:'Desk',kind:'claude',token:'example-key-0000',until:'2027-01-22T12:00:00Z',shown_until:'2026-12-23T12:10:00Z'}}))
  const has=async(when,...names)=>{for(const n of names)if(!await p.locator('input[aria-label="'+n+'"]').isVisible()||!await p.locator('button[aria-label="Copy: '+n+'"]').isVisible())say('Personal access',when+' nobody can copy: '+n)},all=['Address (server URL)']
  await p.evaluate(()=>show('Personal access'));const pick=p.locator('select[aria-label="Which assistant?"]');await pick.waitFor();for(const [way,...names] of [['claude-code','Command'],['other',...all],['claude',...all]]){await pick.selectOption(way);await has(way+': before the key',...names)}
  await pick.selectOption('codex');if(!/bearer_token_env_var/.test(await p.locator('textarea[aria-label="Lines for the settings"]').inputValue()))say('Personal access','codex: the lines are missing')
  await pick.selectOption('claude');if(!/The key is valid for/.test(await p.locator('main').innerText()))say('Personal access','does not say what happens later')
  await p.click('button:text-is("Create key")');await p.locator('input[aria-label="Key"]').waitFor();await has('after the key',...all,'Key')
  // With only the address there is nothing else to copy, and no key in sight.
  more={direct:true,on:true};await p.evaluate(()=>show('Overview'));await p.evaluate(()=>show('Personal access'));await p.locator('text=You copy no key and no password').waitFor()
  await has('with only the address',all[0]);if(await p.locator('input[aria-label="Client ID"],button:text-is("Create key")').filter({visible:true}).count())say('Personal access','asks for more than the address')
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/address.png',fullPage:true})
  // The assistant opened Rooksaga. The page names the address first, and only Allow is a yes.
  const asked={name:'Pen',host:'assistant.example',here:false,asks:true,days:30,before:{},taken:['Pen'],suggests:true,no:url+'/health?no'};let sent=null
  await p.route('**/me/assistants/asked',r=>r.fulfill({json:asked}));await p.route('**/me/assistants/allow',r=>{sent=r.request().postDataJSON();r.fulfill({json:{to:url+'/health?yes'}})})
  for(const [press,to] of [['Allow','yes'],['Do not connect','no']]){
   await p.evaluate(()=>{document.cookie='rooksaga_connect='+btoa('a=1&b=2').replaceAll('=','')+'; Path=/'});await p.goto(url,{waitUntil:'networkidle'});await p.locator('h2:text-is("Pen wants to connect")').waitFor()
   const text=await p.locator('main').innerText();if(!/The access goes to\s+assistant\.example/.test(text)||!/Did you just start this yourself/.test(text)||!/takes the place of your connection/.test(text))say('Connect','does not say who gets the access')
   if(process.env.LOOK_SHOTS&&to==='yes')await p.screenshot({path:process.env.LOOK_SHOTS+'/allow.png',fullPage:true})
   await p.click('button:text-is('+JSON.stringify(press)+')');await p.waitForURL('**/health?'+to);if(to==='yes'?sent?.query!=='a=1&b=2'||sent.program!=='Pen'||sent.state!=='suggest':sent)say('Connect',press+' sends something else');sent=null
  }
  await p.goto(url,{waitUntil:'networkidle'});if(await p.locator('h2:text-is("Pen wants to connect")').count())say('Connect','asks again after the answer')
  // The link of an assistant opens exactly one suggestion, also after the page was loaded anew, and says when nothing waits there.
  const one='11111111-1111-4111-8111-111111111111';let told=null
  await p.route('**/waiting/'+one,r=>r.request().method()==='POST'?(told=r.request().postDataJSON(),r.fulfill({json:{outcome:told.outcome,opens:[{page:'Articles',id:one,name:'One lamp for two'}]}})):r.fulfill({json:{id:one,kind:'article',title:'One lamp for two',reason:'Two people asked for it',linked_to:[{id:'a',name:'Dome'},{id:'b',name:'Tent'}],library:'House',responsible:'Mira',html:'<p>Only one of them has the lamp.</p>',replaces:{title:'The lamp',html:'<p>Look in the dome.</p>'},seen:'s1',may:true}}))
  await p.goto(url+'/open/'+one,{waitUntil:'networkidle'});await p.locator('h2:text-is("One lamp for two")').waitFor();await p.reload({waitUntil:'networkidle'});await p.locator('h2:text-is("One lamp for two")').waitFor()
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/one.png',fullPage:true})
  await p.click('button:text-is("Reject")');if(told||!/Say why/.test(await p.locator('main').innerText()))say('One decision','rejects without a reason')
  await p.click('button:text-is("Accept")');await p.locator('h1:text-is("Saved")').waitFor();if(told?.seen!=='s1'||told.outcome!=='accepted')say('One decision','does not send what was shown')
  {const after=await p.locator('main').innerText();if(/until you accept|suggests|Why not/.test(after))say('One decision','still asks after the answer');if(!after.includes('One lamp for two')||!await p.locator('main button.primary:text-is("Open One lamp for two")').isVisible())say('One decision','does not lead to what was saved')}
  // Several records with one yes: every line, the warning and the text of the article.
  const both='33333333-3333-4333-8333-333333333333';told=null
  await p.route('**/waiting/'+both,r=>r.request().method()==='POST'?(told=r.request().postDataJSON(),r.fulfill({json:{outcome:told.outcome}})):r.fulfill({json:{id:both,kind:'change',what:'New: north/store, with CI, asset, 1 relationship and article',reason:'Bought for the club',evidence:'Order confirmation in the talk',changed_meanwhile:false,
   rows:[['New CI','north/store · Storage system'],['Purpose','Keeps the pictures'],['New asset','Shelf box 9 · Storage'],['Maker','Boxmaker'],['Model','B-9'],['Bought','2 June 2023 · Corner shop'],['Price','1396.01 EUR',{amount:139601,currency:'EUR'}],['Asset is','in use for this CI since today'],['Relationship','north/store depends on Lens box'],['Article','Care of the store']],
   warn:['An asset like this exists already: Old shelf box. Is it the same?'],article:{title:'Care of the store',html:'<p>Dust it <strong>twice</strong> a year.</p>'},seen:'s2',may:true}}))
  await p.goto(url+'/open/'+both,{waitUntil:'networkidle'});await p.locator('h3:text-is("The article")').waitFor()
  const said=await p.locator('main').innerText();for(const w of ['1,396.01 EUR','depends on Lens box','Is it the same?','twice'])if(!said.includes(w))say('One decision','does not show '+w)
  // Every usual way to write a price means the same, in the fields and with the number format of the person.
  const wrong=await p.evaluate(()=>{const own=measure.get,bad=[];for(const [t,v] of [['',null],['0',0],['12,5',1250],['1396.01',139601],['1.396,01',139601],['1,396.01',139601],['1 396,01',139601],['1\u00a0396',139600],["1'396.01",139601],['12.345.678,90',1234567890]])try{if(cents(t)!==v)bad.push(t)}catch{bad.push(t)}
   for(const t of ['-5','12 50','1.39601','1.396.01','0.500','12 EUR','1e3'])try{cents(t);bad.push('guessed '+t)}catch{}
   for(const [n,want,field] of [['de-DE','1.396,01 EUR','1396,01'],['en-US','1,396.01 EUR','1396.01']]){measure.get=()=>({...own(),numbers:n});if(money(139601,'EUR')!==want||plain(139601)!==field||cents(plain(139601))!==139601)bad.push(n)}measure.get=own;return bad.join(' | ')})
  if(wrong)say('Prices',wrong)
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('One decision','is wider than the phone')
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/both.png',fullPage:true})
  await p.click('button:text-is("Accept")');await p.locator('h1:text-is("Saved")').waitFor();if(told?.seen!=='s2')say('One decision','does not send what was shown')
  await p.goto(url+'/open/22222222-2222-4222-8222-222222222222',{waitUntil:'networkidle'});await p.locator('h1:text-is("Nothing to decide here")').waitFor()
  // The link that an assistant gives to an article opens the article.
  const read=await p.evaluate(async()=>{const known=(await api(docsURL)).published[0];if(known)return known;const who=(await api('/directory',{kind:'user',name:'Lamp keeper'})).id;return {title:'Light the lamp',article:(await api(docsURL,{revision:0,status:'published',title:'Light the lamp',markdown:'Turn the knob.',steward:who,links:[]})).article}})
  {await p.goto(url+'/open/'+read.article,{waitUntil:'networkidle'});await p.locator('article h2').filter({hasText:read.title}).first().waitFor({timeout:8000}).catch(()=>say('Link to an article','does not open “'+read.title+'”'))}
  await p.goto(url+'/open/tasks',{waitUntil:'networkidle'});await p.locator('h1:text-is("My tasks")').waitFor()
  await p.context().close()}
 // A question belongs to the page, and only Continue is a yes.
 {const p=await open(b,'phone'),ask=(...a)=>p.evaluate(a=>{window.told=undefined;askFirst(...a).then(x=>window.told=x)},a),told=()=>p.evaluate(()=>window.told),box=p.locator('dialog.asks')
  for(const [how,want] of [[()=>box.locator('button:text-is("Continue")').click(),true],[()=>box.locator('button:text-is("Cancel")').click(),false],[()=>p.keyboard.press('Escape'),false]]){
   await ask('End it now?\nSecond line');if(!await box.locator('p:text-is("Second line")').isVisible())say('Questions','shows only the first line');await how();await p.waitForTimeout(100);if(await told()!==want||await box.count())say('Questions','takes a wrong answer: '+await told())}
  await ask('Describe it','What it shows');await box.locator('input').fill('A dome');await p.keyboard.press('Enter');await p.waitForTimeout(100);if(await told()!=='A dome')say('Questions','loses the words: '+await told())
  await p.context().close()}
 let p=await open(b,'desk')
 const title=()=>p.textContent('main>h1'),want=async(text,what)=>{await p.waitForTimeout(400);const now=await title();if(text.test?!text.test(now):now!==text)say(what,'shows '+now+' instead of '+text)}
 await p.click('nav [data-area=Inventory]');await want('Configuration items','Menu')
 await p.click('nav [data-page=Services]');await want('Services','Page in the menu')
 await p.goBack();await want('Configuration items','Back')
 // Views of one page stand below its title. Settings open from the menu of the person.
 await p.click('nav [data-page=Planned]');await want('Planned outages','Calendar');await p.click('.sides [data-view="Ending soon"]');await want('Renewals and end of life','A view');if(await p.locator('nav [data-page=Planned][aria-current]').count()!==1)say('Menu','loses the page when the view changes')
 if(await p.locator('nav [data-area=Settings]:visible').count())say('Menu','shows the settings to everybody');await inFront(p,'desk');await p.click('#user summary');await p.click('#user button:text-is("Settings")');await want('App Store','Settings');if(!await p.locator('nav [data-page=Agents]').isVisible())say('Settings','does not show its pages')
 // Earlier addresses, from links, notes and the history of the browser.
 for(const [to,title] of [[['Overview'],''],[['Connections'],'All suggestions'],[['Map',{page:'Reconciliation'}],'All suggestions'],[['Graph',{page:'Organization'}],'Organization'],[['Graph',{page:'Agents'}],'Agents'],[['Evidence'],'Sources'],[['Inventory','Discovery'],'Discovery'],[['Inventory','Classes'],'CI classes'],[['Knowledge',{page:'Service ownership'}],'Responsibilities'],[['Knowledge',{page:'Portability'}],'Import and export'],[['Backups'],'Backups'],[['Tasks'],'Assignment rules']]){await p.evaluate(x=>{show(...x)},to);if(title)await want(title,'Earlier address '+JSON.stringify(to));else await p.locator('.sides [data-view=Today][aria-current]').waitFor()}
 await p.evaluate(()=>show('Graph'));await want(/^Around |^Service map$/,'An earlier name')
 await p.evaluate(()=>show('Inventory','Discovery'));await want('Discovery','A link from before the move')
 await p.evaluate(()=>show('Duplicates'));await want('All suggestions','An earlier address');await p.waitForSelector('.decide article:not(.done):visible')
 const waiting=()=>p.textContent('.chip[data-kind=Duplicates]'),before=await waiting();await p.click('.decide article:not(.done):visible >> button:text-is("One thing")');await p.waitForSelector('.decide article.done >> text=Undo decision')
 await p.waitForTimeout(600);if(await waiting()===before)say('Decisions','the number stays at '+before);await p.click('.decide article.done >> text=Undo decision');await p.waitForTimeout(800);if(await waiting()!==before)say('Decisions','undo does not bring it back: '+await waiting())
 // A form with the keyboard alone: open, save empty, see what is missing, fill in, save.
 await p.evaluate(()=>show('Inventory','Items'));await p.waitForTimeout(500);await p.focus('text=Add CI');await p.keyboard.press('Enter');await p.waitForSelector('dialog.sheet[open]')
 const at=()=>p.evaluate(()=>document.activeElement.parentElement.textContent),name='Dome lamp '+Date.now()%100000
 await p.focus('dialog.sheet[open] .primary');await p.keyboard.press('Enter');if(!/^Name.*fill this in/.test(await at()))say('Add CI','does not go to the first missing field: '+await at())
 await p.keyboard.type(name);await p.focus('dialog.sheet[open] .primary');await p.keyboard.press('Enter');if(!/^Purpose/.test(await at()))say('Add CI','does not go on to Purpose: '+await at())
 await p.keyboard.type('Light for the visitors');await p.keyboard.press('Escape');await p.keyboard.press('Enter');await p.waitForSelector('dialog.sheet[open]');if(await p.inputValue('dialog.sheet[open] input')!==name)say('Add CI','closing loses what was typed')
 await p.focus('dialog.sheet[open] .primary');await p.keyboard.press('Enter');await p.waitForSelector('dialog.sheet[open]',{state:'detached'});await p.waitForSelector('.items >> text='+name)
 await p.setViewportSize({width:2560,height:1200});await p.evaluate(async()=>{const d=await api('/inventory');show('Inventory','Items',Object.keys(d.item)[0])});await p.waitForSelector('.rail .item[aria-current]')
 const next=await p.textContent('.rail .item:not([aria-current]) strong');await p.click('.rail .item:not([aria-current])');await want(next,'The list beside a record')
 await p.evaluate(()=>show('Wall'));await p.waitForSelector('.wall h1');if(await p.locator('.wall button:visible').count())say('Wall','has something to press');await p.keyboard.press('Escape');await p.waitForTimeout(300);if(await p.evaluate(()=>document.body.classList.contains('wall')))say('Wall','Escape does not lead back')
 await p.setViewportSize({width:1280,height:860})
 // The same number in the menu and in the list, and one question as the title.
 // In real windows of each size.
 for(const kind of ['desk','phone','small']){
  const p=await open(b,kind),phone=kind!=='desk',width=p.viewportSize().width;let chosenAnswer=null
  await p.route('**/questions/soon',r=>r.fulfill({json:{key:'missing',changes:'An incident about it gets its priority from this.',choices:{hour:'About an hour',day:'About a day',week:'About a week',longer:'Longer'},services:[{item:'x',name:'Club radio',revision:3}]}}));await p.route('**/questions',r=>r.request().method()==='POST'?(chosenAnswer=r.request().postDataJSON(),r.fulfill({json:{saved:true}})):r.continue())
  await p.evaluate(()=>show('Services'));const line=p.locator('details:has(.howlong)');await line.locator('summary').click();for(const t of await p.evaluate(look))say('How long · '+kind,t+' · '+await p.evaluate(()=>[document.querySelector('header'),...document.querySelector('main').children].filter(Boolean).map(e=>e.tagName+'.'+e.className+' '+Math.round(e.getBoundingClientRect().top)+'+'+Math.round(e.getBoundingClientRect().height)).join(', ')))
  const box=await line.locator('button:text-is("Longer")').boundingBox();if(!box||box.x+box.width>width)say('How long · '+kind,'an answer is outside of the screen')
  const mark=p.locator('main>.whatfor'),about=p.locator('main>.about');if(await mark.isVisible()!==phone||await about.isVisible()===phone)say('Explanation · '+kind,'stands in the wrong place')
  if(phone){await mark.click();if(!await about.isVisible())say('Explanation · '+kind,'the question mark does not open it')}
  await line.locator('button:text-is("About a week")').click();await p.locator('summary:has-text("all answered")').waitFor();if(chosenAnswer?.facts?.missing!=='week'||chosenAnswer.item!=='x')say('How long · '+kind,'saves '+JSON.stringify(chosenAnswer))
  await p.context().close()
 }
 // A part of the tasks that cannot be read is named, and no page says that nothing waits.
 {const lost={missing:['Incidents','Backups']},list={...await p.evaluate(()=>api('/tasks')),tasks:[],...lost},startPage=await p.evaluate(()=>api('/overview?view=mine'));Object.assign(startPage.for_you,{total:0,rows:[]},lost)
 await p.route('**/tasks',r=>r.fulfill({json:list}));await p.route('**/overview?view=*',r=>r.fulfill({json:startPage}))
 for(const [page,focus] of [['My tasks'],['My tasks',{one:true}],['Today'],['Wall']]){
  await p.evaluate(([page,focus])=>show(page,focus),[page,focus]);const line=p.locator('p.tag:has-text("Missing here: Incidents, Backups.")').first();await line.waitFor({timeout:4000}).catch(()=>say(page,'does not name the parts that could not be read'))
  const all=await p.evaluate(()=>document.querySelector('main').innerText);if(/Nothing waits for you|Nothing needs (you|anybody)/.test(all))say(page,'says that nothing waits, although a part could not be read')
 }
 await p.keyboard.press('Escape');await p.unroute('**/tasks');await p.unroute('**/overview?view=*');await p.evaluate(()=>countTasks())}
 await p.evaluate(()=>show('Overview'));await p.waitForTimeout(700);const number=await p.evaluate(async()=>({title:document.querySelector('main>h1').textContent,menu:document.querySelector('nav [data-area=Today]').dataset.count||'0',list:String((await api('/tasks')).tasks.filter(t=>t.mine&&!t.later).length)}))
 if(number.menu!==number.list||number.title!=='What do you need?')say('Overview','different numbers, or another title: '+JSON.stringify(number))
 // The box takes a sentence, shows what may help, and hands the words over to the report. A reader sees services and no empty parts.
 for(const kind of ['desk','phone','small'])for(const who of ['guide','reader']){
  const p=await open(b,kind,false,who==='reader'?process.env.LOOK_READER.split(':'):undefined);await p.route('**/need/services',r=>r.fulfill({json:{mine:true,rows:[{id:'x',name:'Star map',since:null,works:false,report:null,now:''},{id:'y',name:'Club radio',since:new Date().toISOString(),works:false,report:null,now:''}]}}))
  await p.evaluate(()=>show('Today'));const box=p.locator('.need input');await box.waitFor();await box.fill('Please look at the rack host lyra');await p.locator('.need button:has-text("Rack host lyra")').first().waitFor()
  if(who==='reader'){
   await p.locator('text=1 of 2 has a problem.').waitFor();if(!(await p.locator('section:has(>h2:text-is("What you use")) .item').first().textContent()).includes('Club radio'))say('What you use · '+kind,'does not begin with what has a problem')
   if(await p.locator('h2:text-is("Needs attention"),h2:text-is("Sources")').count())say('First page · '+kind,'shows a reader parts without content')
  }
  for(const t of await p.evaluate(look))say('What do you need · '+who+' · '+kind,t)
  await box.press('ArrowDown');if(await p.evaluate(()=>!document.activeElement.closest('.need .item')))say('What do you need · '+kind,'cannot be used with the keyboard')
  await p.locator('.need .tools button').click();await p.locator('.report textarea').waitFor();if(await p.locator('.report textarea').inputValue()!=='Please look at the rack host lyra')say('What do you need · '+kind,'the words do not come along')
  await p.context().close()
 }
 // A state is chosen by a person. Nothing is chosen in advance, and a maintenance with a known end leads to a planned outage.
 await p.evaluate(async()=>{const d=await api('/inventory');await show('Inventory','Items',Object.entries(d.item).find(([,o])=>o.name==='Rack host lyra')[0])});await p.click('main button:text-is("Change")');await p.click('dialog[open] summary:has-text("Lifecycle")')
 const chosen=p.locator('dialog[open] label:has-text("New state") select');if(await chosen.inputValue())say('Lifecycle','a state is chosen in advance: '+await chosen.inputValue())
 if((await chosen.textContent()).includes('aintenance'))say('Lifecycle','maintenance follows from the clock and is no state of it')
 await p.click('dialog[open] button:has-text("Plan an outage")');await p.waitForSelector('dialog[open] >> text=What is done, and why');if(!await p.locator('dialog[open] button:has-text("Rack host lyra")').count())say('Lifecycle','the planned outage forgot the CI')
 await p.click('dialog[open] button:text-is("Close")')
 // A device is added as in use for a CI in one form, and its line begins with “Edit”. The same on a phone.
 const lens='Spare lens '+Date.now();await p.evaluate(()=>show('Inventory','Assets'));if((await p.evaluate(()=>api('/owned/suggested'))).assets.length)await p.locator('main summary:has-text("Devices without an asset")').waitFor().catch(()=>say('Assets','does not show the devices without an asset'));else say('Assets','has no device without an asset to show, so nothing is tested');await p.click('main button:has-text("Add asset"):visible');const form=p.locator('dialog[open]');await form.locator('input').first().fill(lens);if(await form.locator('label:has-text("State") select').inputValue()!=='in use')say('Assets','a new device cannot be in use')
 await form.locator('label:has-text("Used for") select').selectOption({label:'Rack host lyra · Host'});await form.locator('.primary').click();await p.waitForSelector('main>h1:text-is('+JSON.stringify(lens)+')')
 const firstButton=await p.evaluate(()=>document.querySelector('main section .tools button')?.textContent);if(firstButton!=='Edit')say('Assets','an opened device does not begin with Edit but '+firstButton)
 // Another device of the same model shares maker and model, and nothing that belongs to one device only.
 if(!(await p.innerText('main')).includes('Rack host lyra')||await p.locator('main h2:has-text("Not recorded yet")').count()!==1)say('Assets','the page of a device says too little about it')
 if(await p.locator('main button:text-is("Add another of this model")').count())say('Assets','offers another of a model that nobody recorded')
 const field=(label,kind='input')=>form.locator('label:has-text('+JSON.stringify(label)+') '+kind).first()
 const roof='Roof radio '+Date.now(),yard='Yard radio '+Date.now(),every=async()=>{await p.click('main>.crumb');await p.waitForSelector('main>h1:text-is("Assets")');await p.locator('main button:has-text("Add asset"):visible').first().waitFor()};await every();await p.click('main button:has-text("Add asset"):visible');await field('Name').fill(roof);await field('Kind','select').selectOption('Network device')
 await form.locator('summary:has-text("Maker, purchase")').click();await field('Maker').fill('Skylink');await field('Model').fill('Radio Pro');await field('Serial number').fill('SN '+roof);await field('Bought on').fill('2024-05-06');await field('Price').fill('90.00');await field('Currency').fill('EUR');await form.locator('.primary').click()
 await p.waitForSelector('main>h1:text-is('+JSON.stringify(roof)+')');const known=await p.innerText('main .answers');if(!['Skylink','Radio Pro','SN '+roof,'90','Warranty, Updates'].every(x=>known.includes(x)))say('Assets','the page of a device leaves out what is known: '+known);await p.click('main button:text-is("Add another of this model")')
 const copied=[];for(const l of ['Name','Maker','Model','Serial number','How many equal ones','Bought on','Price'])copied.push(await field(l).inputValue());copied.push(await field('Kind','select').inputValue())
 if(copied.join('|')!=='|Skylink|Radio Pro||1|||Network device')say('Assets','another of the same model starts with '+copied.join('|'))
 if(!await form.locator('text=Keep 1 for a device with its own serial number').isVisible())say('Assets','does not say when to use a number')
 await field('Name').fill(yard);await field('Serial number').fill('SN '+yard);await form.locator('.primary').click();await p.waitForSelector('main>h1:text-is('+JSON.stringify(yard)+')');await every();const devices=p.getByLabel('Search assets',{exact:true});await devices.fill('sn '+roof);await devices.press('Enter');if(await p.locator('main .item:visible').count()!==1)say('Assets','the search does not find a serial number');await devices.fill('');await devices.press('Enter')
 if(await p.locator('main .item:has-text('+JSON.stringify(roof)+')').count()!==1)say('Assets','the first device of the model is gone')
 // While typing the model, one tap fills in maker and model. Nothing is filled in before.
 await p.route('**/owned/models?*',r=>r.fulfill({json:{on:true,rows:[{maker:'Skylink',model:'Sky-Radio-5',source:'list'},{maker:'Skylink',model:'Sky-Radio-5-Max',source:'list'}]}}))
 await p.click('main button:has-text("Add asset"):visible');await form.locator('summary:has-text("Maker, purchase")').click();await field('Model').pressSequentially('radio 5');const offer=form.locator('button:text-is("Skylink Sky-Radio-5")');await offer.waitFor()
 if(await field('Maker').inputValue()||await field('Model').inputValue()!=='radio 5')say('Assets','fills in a model before somebody chose it')
 await offer.click();if(await field('Maker').inputValue()+'|'+await field('Model').inputValue()!=='Skylink|Sky-Radio-5'||await offer.count())say('Assets','a suggested model does not fill in both fields')
 await form.locator('button:text-is("Close")').click();await p.waitForLoadState('networkidle');await p.unroute('**/owned/models?*')
 // Personal access says how each assistant is connected, and allows it in one step when it is not allowed yet.
 await p.evaluate(()=>show('Personal access'));const kind=p.locator('select[aria-label="Which assistant?"]');await kind.waitFor()
 if(!(await p.locator('input[aria-label="Address (server URL)"]').inputValue()).endsWith('/mcp'))say('Personal access','does not show the address')
 for(const way of await kind.locator('option').evaluateAll(o=>o.map(x=>x.value))){
  await kind.selectOption(way);const ready=await p.locator('button:text-is("Create key")').count(),why=await p.locator('text=cannot send a key').count(),id=await p.locator('input[aria-label="Client ID"]').count()
  if(ready+why+id!==1)say('Personal access','does not say how to connect '+way)
 }
 await p.route('**/me/assistants/keys',r=>r.fulfill({json:{program:'Desk',kind:'claude-code',token:'example-key-0000',until:'2027-01-22T12:00:00Z',shown_until:'2026-12-23T12:10:00Z'}}));await kind.selectOption('claude-code');if(!await p.locator('text=/up to 10, each with its own key/').count())say('Personal access','does not say that several can be connected')
 const make=p.locator('button:text-is("Create key")')
 if(await make.isEnabled()){
  await make.click();const cmd=p.locator('input[aria-label="Command"]'),again=p.locator('dialog.asks button:text-is("Continue")');await cmd.or(again).first().waitFor();if(await again.count())await again.click();await cmd.waitFor()
  if((await cmd.inputValue()).includes('example-key'))say('Personal access','puts the key into the command, where the terminal keeps it')
  await p.click('button:text-is("Done")');await kind.waitFor();if(await p.locator('input[aria-label="Key"]').count())say('Personal access','shows the key a second time')
 }
 await p.unroute('**/me/assistants/keys');const how=p.locator('main details.article:has(summary:has-text("How it works"))').first();await how.locator('summary').click();const full=how.locator('button:text-is("Open full article")');await full.waitFor();if(await how.locator('h3').count()<2)say('Personal access','does not say in place how it works');await full.click();await p.locator('h2:text-is("Connect your assistant"),h1:text-is("Connect your assistant")').first().waitFor();await p.evaluate(()=>show('Inventory','Assets'));await p.waitForLoadState('networkidle')
 // A device without a CI gets one from its own line, with the name and a fitting class filled in.
 const card='Star card '+Date.now();await p.click('main button:has-text("Add asset"):visible');await form.locator('input').first().fill(card);await form.locator('label:has-text("Kind") select').selectOption('Part');await form.locator('.primary').click();await p.waitForSelector('main>h1:text-is('+JSON.stringify(card)+')')
 await p.click('main button:text-is("Create its CI")');if(await form.locator('input').first().inputValue()!==card||await form.locator('label:has-text("Class") select').inputValue()!=='Hardware component')say('Assets','the CI of a part does not start with its name and class')
 await form.locator('label:has-text("Purpose") input').fill('Draws the sky');await form.locator('.primary').click();await p.waitForSelector('main .itemhead');if(!(await p.innerText('main')).includes(card)||await p.locator('main button:text-is("Create its CI")').count())say('Assets','the new CI did not open')
 // A contract starts with its type. A support contract asks how to reach them, and shows only what its promise needs.
 {
  const sizeNow=p.viewportSize(),care='Mount care '+Date.now(),choose=label=>form.locator('label:has-text('+JSON.stringify(label)+') > select'),rowIn=(legend,n)=>form.locator('fieldset').filter({has:p.locator('legend:text-is('+JSON.stringify(legend+' · '+n)+')')})
  await p.evaluate(()=>show('Inventory','Contracts'));await p.click('main button:has-text("Add contract"):visible');await choose('Type').waitFor()
  if(await form.locator('h3:text-is("How to contact")').isVisible())say('Contracts','asks a plain contract how support is reached')
  await choose('Type').selectOption('support');await form.getByLabel('Title',{exact:true}).fill(care);await form.getByLabel('Provider',{exact:true}).fill('Polar Optics');await choose('How it goes on').selectOption('none')
  if(await form.getByText('It includes support').isVisible())say('Contracts','asks a support contract whether it includes support')
  if(await form.locator('h3:text-is("Agreed times")').isVisible())say('Contracts','asks for agreed times without an SLA')
  await form.locator('.primary').click();await form.getByText('Support needs a way to contact').waitFor()
  await form.getByRole('button',{name:'Add one: How to contact'}).click();const way=rowIn('How to contact',1);await way.locator('label:has-text("Number or address") input').fill('+1 555 0100');await way.locator('label:has-text("When to use it") input').fill('Only if the dome cannot close')
  await form.getByRole('button',{name:'Add one: How to contact'}).click();await rowIn('How to contact',2).getByRole('button',{name:'Remove from How to contact'}).click();if(await rowIn('How to contact',2).count())say('Contracts','a way to contact cannot be removed')
  await choose('What is promised').selectOption('sla');await form.getByRole('button',{name:'Add one: Agreed times'}).click();await rowIn('Agreed times',1).locator('label:has-text("Time to answer") input').fill('4 hours')
  await form.getByText('What was bought').click();await form.getByRole('button',{name:'Add one: Lines'}).click();await rowIn('Lines',1).locator('input').first().fill('Gold support');await rowIn('Lines',1).locator('label:has-text("SKU") input').fill('GS-24')
  for(const [width,height] of [[1280,900],[390,844]]){await p.setViewportSize({width,height});if(await form.evaluate(d=>d.scrollWidth>d.clientWidth+1))say('Contracts','the form is wider than '+width);if(process.env.LOOK_SHOTS)await form.locator('h3:text-is("How to contact")').evaluate(h=>h.scrollIntoView());if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/contract-form-'+width+'.png'})}
  await form.locator('.primary').click();await p.locator('main>h1:text-is('+JSON.stringify(care)+')').waitFor();const open=p.locator('main');const says=await open.innerText()
  for(const word of ['Support · Polar Optics','+1 555 0100','Only if the dome cannot close','SLA','answer within 4 hours','1 × Gold support · SKU GS-24'])if(!says.includes(word))say('Contracts','does not show '+word)
  if(await open.locator('a[href="tel:+15550100"]').count()!==1)say('Contracts','a phone number cannot be pressed')
  if(process.env.LOOK_SHOTS)for(const [width,height] of [[1280,900],[390,844]]){await p.setViewportSize({width,height});await open.screenshot({path:process.env.LOOK_SHOTS+'/contract-'+width+'.png'})}
  await p.setViewportSize(sizeNow);await open.getByRole('button',{name:'Edit',exact:true}).click();await way.waitFor()
  if(await way.locator('label:has-text("Number or address") input').inputValue()!=='+1 555 0100'||await rowIn('Agreed times',1).locator('label:has-text("Time to answer") input').inputValue()!=='4 hours'||await rowIn('Lines',1).locator('label:has-text("SKU") input').inputValue()!=='GS-24')say('Contracts','does not open with what was saved')
  await p.keyboard.press('Escape')
  // An owner is no administrator: the price is there, and nothing that only an administrator may see or do.
  await p.route('**/owned',async r=>{const d=await(await r.fetch()).json();d.manager=false;d.contracts=d.contracts.filter(c=>c.name===care).map(({usage,support,...c})=>({...c,amount:1200,currency:'EUR',period:12,cost:{year:1200,month:100,currency:'EUR'}}));d.assets=[];await r.fulfill({json:d})})
  await p.evaluate(()=>show('Inventory','Contracts'));await p.click('main .item:has-text('+JSON.stringify(care)+')');await p.locator('main p:has-text("per year")').waitFor()
  if(await p.locator('main button:text-is("Edit"):visible,main button:has-text("Add contract"):visible').count())say('Contracts','offers changes to an owner')
  await p.unroute('**/owned')
 }
 // A part that two machines take is named once, and a component that moved is offered first.
 const parts={manager:true,left_out:['north/dome · USB port 9-9'],parts:[{places:['north/dome · PCI 03:00','north/dome · PCI 04:00'],spots:['PCI 03:00','PCI 04:00'],host:'north/dome',source:'Machine room',users:[{item:'a',name:'Film machine'},{item:'b',name:'Game machine'}],known:[]},{places:['north/dome · USB port 3-5'],spots:['USB port 3-5'],host:'north/dome',source:'Machine room',users:[{item:'c',name:'Weather station'}],known:[{item:'d',name:'Radio stick',needed:true},{item:'e',name:'Picture card',needed:false}]}]};let sent=null
 // Applications that answer on a machine: the version, the services to choose from and the articles that name it.
 const apps={nowhere:['Night talk'],services:[{item:'s1',name:'Films'},{item:'s2',name:'Photos'},{item:'s3',name:'Club evenings'}],on:true,containers:'',unknown:['north/shed'],manager:true,uses:{production:'Production',test:'Test',development:'Development'},left_out:[{machine:'m2',machine_name:'dome',software:'Star Map'}],applications:[{machine:'m1',machine_name:'observatory/picture-box',software:'Sky Album',versions:['2.1.0'],names:['album.example.org'],source:'Gate',use:'development',name:'Sky Album',purpose:'',clear:false,containers:[],quiet:false,word:'',apart:'',installed_by:null,beside:['Star Map'],services:[{item:'s1',name:'Films',chosen:false},{item:'s2',name:'Photos',chosen:false}],known:[],articles:[{article:'a1',title:'How Sky Album keeps pictures',why:'named in the title'},{article:'a2',title:'The club room',why:'named once in the text'}]},{machine:'m2',machine_name:'observatory/film-box',software:'Star Films',versions:[],names:[],source:'Log house',use:'',name:'Star Films',purpose:'Provides Films',clear:true,containers:['films_db','films_web'],heard:'2026-01-02T10:00:00Z',quiet:true,word:'films',apart:'',installed_by:'films',beside:[],services:[{item:'s1',name:'Films',chosen:true}],known:[],articles:[]}]};let saved,together
 await p.route('**/inventory/applications',async r=>{if(r.request().method()==='GET')return r.fulfill({json:apps});saved=r.request().postDataJSON();apps.applications.shift();return r.fulfill({json:{item:'x',services:1,articles:1}})})
 await p.evaluate(()=>show('Decisions'));const program=p.locator('.decide article:has-text("Sky Album runs on observatory/picture-box")');await program.waitFor();if(!/version 2\.1\.0/.test(await program.innerText()))say('Applications','does not show the version')
 if(process.env.LOOK_SHOTS)await program.screenshot({path:process.env.LOOK_SHOTS+'/apps-'+p.viewportSize().width+'.png'})
 await program.getByLabel('What is it there for?').fill('Keeps the pictures');await program.getByLabel('Photos depends on it').check();const others=program.getByLabel('Another service that depends on it');if((await others.locator('option').allInnerTexts()).join()!=='Choose a service …,Club evenings')say('Applications','offers other services than the ones that are left');await others.selectOption('s3');if(!await program.getByLabel('Club evenings depends on it').isChecked()||await others.isVisible())say('Applications','a chosen service is not ticked');if(await program.locator('details').evaluate(d=>d.open))say('Applications','offers a new service first although there are some');await program.getByText('Create a new service for it').click();await program.getByLabel('Name of the service').fill('Memories')
 const size=p.viewportSize();await p.setViewportSize({width:390,height:844});if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Applications','is wider than a phone')
 if(process.env.LOOK_SHOTS)await program.screenshot({path:process.env.LOOK_SHOTS+'/service-390.png'})
 await p.setViewportSize(size)
 await program.getByRole('button',{name:'Save application'}).click();await p.waitForTimeout(200);if(saved)say('Applications','saves a service without its purpose')
 await program.getByLabel('What would people lose without it?').fill('Old pictures');await program.getByRole('button',{name:'Save application'}).click();await p.getByText('Sky Album is saved. It runs on observatory/picture-box, and 1 service depends on it. 1 article is linked.').waitFor()
 if(!saved||saved.services.join()!=='s2,s3'||saved.articles.join()!=='a1'||saved.use!=='development'||saved.name!=='Sky Album'||saved.new_service?.name!=='Memories'||saved.new_service.kind!=='Business service')say('Applications','sends something else than what was chosen')
 // A term such as "routes to" is never alone. The sentence below says what it means and what happens if one fails.
 const wire=(name,label,names,why)=>({subject:'g',subject_name:'observatory/gate',target:'a'+name,target_name:'observatory/album',name,label,source:'Gate',why,names,instead_of:[]})
 await p.route('**/inventory/connections',r=>r.fulfill({json:{manager:true,connections:[wire('routes-to','routes to','album.example.org','album.example.org'),wire('runs-on','runs on','','Hostname · album'),{...wire('depends-on','depends on','','Signs in at · sign.example.org'),ask:'Accept it only if people cannot get in without this sign-in.'},{...wire('depends-on','depends on','service','People sign in at · sign.example.org'),target_name:'Signing in',names:'',ask:'“Signing in” is the service, “Night door” is the application behind it.',instead_of:['Night door'],moves:['d'],lifted:['d']}]}}))
 await p.evaluate(()=>show('Connections'));const wired=p.locator('.decide article:has-text("observatory/gate routes to observatory/album")');await wired.waitFor();const spoken=await wired.innerText()
 if(!spoken.includes('Visitors of album.example.org reach observatory/gate first. It passes them on to observatory/album.')||!spoken.includes('If observatory/gate fails, nobody gets to observatory/album this way.'))say('Connections','does not explain "routes to": '+spoken)
 if(!(await p.innerText('.decide')).includes('Accept it only if people cannot get in without this sign-in.'))say('Connections','does not ask what decides it')
 const lifted=await p.locator('.decide article:has-text("observatory/gate depends on Signing in")').innerText()
 if(!lifted.includes('Recorded now: Night door. Accepting ends that one, its history stays.')||!lifted.includes('the application behind it')||!await p.getByRole('button',{name:'Accept all 3',exact:true}).count())say('Connections','does not offer to move what leads to the application: '+lifted)
 if(!(await p.innerText('.decide')).includes('observatory/gate is installed on observatory/album and runs there.'))say('Connections','does not explain "runs on"')
 if(process.env.LOOK_SHOTS){const was=p.viewportSize();await p.setViewportSize({width:390,height:844});await p.screenshot({path:process.env.LOOK_SHOTS+'/connections-390.png',fullPage:true});await p.setViewportSize(was)}
 await p.unroute('**/inventory/connections');await p.evaluate(()=>show('Applications'))
 // A connection that looks unusual says what is wrong and what would be better, and a person can say that it is right.
 const twisted={rule:'between',title:'An application is in between',says:'Sky Album runs on observatory/box and does this work. Connect Photos with Sky Album instead.',do:'Use Sky Album instead',mark:'m1',better:{subject:'s',name:'depends-on',target:'p',says:'Photos depends on Sky Album'},ends:[],about:[{item:'s',name:'Photos'},{item:'b',name:'observatory/box'},{item:'p',name:'Sky Album'}],
  subject:'s',name:'depends-on',target:'b',what:'Photos depends on observatory/box',label:'depends on',subject_name:'Photos',target_name:'observatory/box'};let calledRight=null
 const knows={rule:'class',title:'A tool knows the class',says:'Machine room says that orbit01 is a Virtual machine. It is recorded as a Host.',do:'Change the class',mark:'m2',better:{category:'Virtual machine',says:'orbit01 is a Virtual machine'},ends:[],about:[{item:'o',name:'orbit01'}],subject:'o',name:'',target:'',what:'orbit01',label:'',subject_name:'orbit01',target_name:''}
 await p.route('**/inventory/advice',r=>{if(r.request().method()==='POST'){calledRight=r.request().postDataJSON();return r.fulfill({json:{done:'fine'}})}return r.fulfill({json:{manager:true,odd:calledRight?[]:[twisted,knows],fine:calledRight?[{...twisted,by:'guide',at:new Date().toISOString()}]:[]}})})
 await p.evaluate(()=>show('Advice'));const twist=p.locator('.decide article:has-text("Photos depends on observatory/box")').first();await twist.waitFor();const says=await twist.innerText()
 if(!says.includes('Photos needs observatory/box to work.')||!says.includes('Better: Photos depends on Sky Album')||!await twist.locator('button:text-is("Use Sky Album instead")').count())say('Advice','does not say what would be better: '+says)
 const same=await p.locator('.decide article:has-text("orbit01")').first().innerText();if(!same.includes('Better: orbit01 is a Virtual machine')||!same.includes('Change the class')||same.includes('undefined'))say('Advice','does not say what a tool knows better: '+same)
 if(process.env.LOOK_SHOTS){const was=p.viewportSize();await p.setViewportSize({width:390,height:844});if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Advice','is wider than a phone');await twist.screenshot({path:process.env.LOOK_SHOTS+'/advice-390.png'});await p.setViewportSize(was)}
 await twist.locator('button:text-is("It is right like this")').click();await p.locator('text=You said these are right · 1').waitFor();if(calledRight?.answer!=='fine'||calledRight.mark!=='m1')say('Advice','does not remember that it is right')
 await p.unroute('**/inventory/advice')
 // One thing that was written down twice: what stays, what moves, and one button. What cannot be moved is named instead.
 const once=(item,name,kind,runs_on,connections,tools)=>({item,name,kind,purpose:'',runs_on,connections,tools}),album=once('a','Sky Album','Application',[],2,0),onBox=once('b','Sky Album on observatory/box','Application instance',['observatory/box'],3,1)
 let joined=null;await p.route('**/inventory/doubles**',r=>{if(r.request().method()==='POST'){joined=r.request().postDataJSON();return r.fulfill({json:{stays:onBox.name,retired:album.name,moved:['x']}})}
  const way=(goes,stays,moves=[],left=[])=>({goes,stays,moves,along:[],differs:[],left}),lens=once('c','Lens','Host',[],0,0),big=once('d','lens','Host',[],1,2),plan=[{text:'It has a backup plan: machine',page:'Backups'}]
  return r.fulfill({json:{manager:true,pairs:joined?[]:[{...way(album,onBox,['Photos depends on Sky Album on observatory/box']),other:way(onBox,album),why:['the same name, without the machine in it']},{...way(lens,big,[],plan),other:way(big,lens,[],plan),why:[],hint:{by:'Star chat',reason:'Both are the big lens.'}}]}})})
 await p.evaluate(()=>show('Duplicates'));const twice=p.locator('.decide article:has-text("Sky Album and Sky Album on observatory/box")').first(),stuck=p.locator('.decide article:has-text("a backup plan")').first();await twice.waitFor();const both=await twice.innerText()
 if(!both.includes('runs on observatory/box · 3 connections · known to 1 record of your tools')||!/This moves to “Sky Album on observatory\/box”:\s+Photos depends on Sky Album on observatory\/box/.test(both)||!both.includes('you can restore it'))say('Duplicates','does not say what happens: '+both)
 if(!/Pointed out by Star chat “Both are the big lens.” No rule/.test(await stuck.innerText()))say('Duplicates','does not say that an assistant pointed it out')
 if(await stuck.locator('button:has-text("Join them")').count()||!await stuck.locator('button:text-is("Open Backups")').count())say('Duplicates','offers to join although something is left')
 if(process.env.LOOK_SHOTS){const was=p.viewportSize();for(const w of [390,1280]){await p.setViewportSize({width:w,height:844});if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Duplicates','is wider than the window of '+w);await p.screenshot({path:process.env.LOOK_SHOTS+'/doubles-'+w+'.png'})}await p.setViewportSize(was)}
 await twice.locator('button:text-is("Join them, keep Sky Album on observatory/box")').click();await p.locator('text=Joined. “Sky Album on observatory/box” stays').waitFor();if(joined?.goes!=='a'||joined.stays!=='b')say('Duplicates','joins the wrong way')
 await p.unroute('**/inventory/doubles**');await p.evaluate(()=>show('Applications'))
 // The order of the sources: a numbered list, moved by dragging and with the arrows, on a phone and on a computer.
 const ranked=()=>({manager:true,revision:7,providers:['Manual','UniFi','Ansible','Gate / Machines'],fields:[
  {category:'Virtual machine',field:'address',label:'IP address',cis:13,differ:1,sources:{Ansible:13,UniFi:12,'Gate / Machines':13},order:['Manual','Ansible','Gate / Machines','UniFi'],out:[],rule:'',placed:0,classes:[{id:'Virtual machine',name:'Virtual machine'},{id:'Compute',name:'Compute'}],exceptions:[{item:'i',name:'Telescope',way:'locked',source:''}]},
  {category:'Host',field:'mac',label:'MAC address',cis:1,differ:0,best:'UniFi',against:{Ansible:1},sources:{UniFi:1,Ansible:1},order:['UniFi'],out:['Ansible'],rule:'Host',placed:1,classes:[{id:'Host',name:'Host'}],exceptions:[]}]})
 let ordered=null;await p.route('**/inventory/sources/order',r=>{if(r.request().method()==='POST'){ordered=r.request().postDataJSON();return r.fulfill({json:{saved:true}})}return r.fulfill({json:ranked()})})
 for(const w of [390,1280]){
  ordered=null;await p.setViewportSize({width:w,height:844});await p.evaluate(()=>show('Overview'));await p.evaluate(()=>show('Inventory','Field sources'));await want('Authoritative sources','The order of the sources')
  const field=p.locator('details:has(>summary:has-text("IP address"))').first();await field.locator('summary').first().click();await field.locator('.ranks li').first().waitFor()
  const names=()=>field.locator('.ranks li strong').allTextContents(),grip=field.locator('.ranks li:has-text("UniFi") .grip');await grip.evaluate(e=>e.scrollIntoView({block:'center'}))
  if(await field.locator('button:text-is("Save the order"):visible').count())say('Order of the sources','offers to save although nothing changed')
  const a=await grip.boundingBox(),b=await field.locator('.ranks li').first().boundingBox();await p.mouse.move(a.x+a.width/2,a.y+a.height/2);await p.mouse.down();await p.mouse.move(a.x+a.width/2,a.y-20,{steps:6});await p.mouse.move(a.x+a.width/2,b.y+4,{steps:12});await p.mouse.up()
  if((await names()).join()!=='UniFi,Entered by hand,Ansible,Gate / Machines')say('Order of the sources','dragging gave '+(await names()).join())
  await field.locator('.ranks li:has-text("Ansible") .up').click();if((await names())[1]!=='Ansible')say('Order of the sources','the arrow does not move it');if(await field.locator('.ranks li').first().locator('.place').textContent()!=='1')say('Order of the sources','wrong number')
  await field.locator('.ranks li:has-text("Gate") button:text-is("Leave out")').click();if(!(await field.innerText()).includes('Left out'))say('Order of the sources','nothing says what is left out')
  if(!(await field.innerText()).includes('locked by a person'))say('Order of the sources','the exception does not stand out')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Order of the sources','is wider than the screen at '+w)
  const known=p.locator('details:has(>summary:has-text("MAC address"))').first();await known.locator('summary').first().click();await known.locator('.ranks li').first().waitFor();if(!/UniFi\s*recommended/.test(await known.innerText())||!(await known.innerText()).includes('knows this first hand'))say('Order of the sources','does not say which source is recommended')
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/ranks-'+w+'.png',fullPage:true})
  await field.locator('button:text-is("Save the order")').click();await p.locator('text=The order for IP address is saved.').waitFor()
  if(JSON.stringify([ordered?.order,ordered?.out,ordered?.category])!==JSON.stringify([['UniFi','Ansible','Manual'],['Gate / Machines'],'Virtual machine']))say('Order of the sources','saves '+JSON.stringify(ordered))
 }
 await p.unroute('**/inventory/sources/order')
 // Every attribute of a class: who can fill it and how it is written. Assets have no order.
 for(const w of [390,1280]){
  await p.setViewportSize({width:w,height:844});await p.evaluate(()=>show('Overview'));await p.evaluate(()=>show('Inventory','Field sources'));const pick=p.locator('label:has-text("Show") select').first();await pick.selectOption({label:'All of Compute / Virtual machine'})
  const memory=p.locator('details:has(>summary strong:text-is("Memory"))').first();await memory.locator('summary').first().click();await memory.locator('h4:text-is("How it is written")').waitFor();const told=await memory.innerText()
  if(!told.includes('unit byte')||!told.includes('Proxmox')||!told.includes('Which source counts'))say('Attributes of a class','the memory says '+told)
  if(!await p.locator('h3:has-text("Live readings")').isVisible()||!/Power/.test(await p.locator('div:has(>h3:has-text("Live readings"))').innerText()))say('Attributes of a class','the readings do not stand apart')
  const how=p.locator('details:has(>summary:has-text("How the sources find their CI"))');await how.locator('summary').click();if(!(await how.innerText()).includes('It never creates one'))say('Attributes of a class','does not say how a source finds its CI')
  if(!await p.locator('summary:has-text("Only by hand")').count())say('Attributes of a class','the ones that only a person fills are missing')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Attributes of a class','is wider than the screen at '+w)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/class-'+w+'.png',fullPage:true})
  await p.locator('input[placeholder="Find an attribute or a source"]').fill('width');if(!await p.locator('strong:text-is("Width")').isVisible())say('Attributes of a class','the search does not find one that is folded away')
  await pick.selectOption('assets');const model=p.locator('details:has(>summary strong:text-is("Model"))').first();await model.locator('summary').first().click();await model.locator('text=Device catalogue ·').waitFor()
  if(await model.locator('.ranks').count())say('Attributes of a class','an asset has an order')
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/assets-'+w+'.png',fullPage:true})
  await p.locator('label:has-text("Show") select').first().selectOption('')
 }
 // From the guide of the classes straight to the attributes of one.
 await p.evaluate(()=>{classAt='';show('Knowledge',{page:'Class guide'})});const host=p.locator('details:has(>summary:text-is("Compute / Host"))').first();await host.locator('summary').click();await host.locator('button:text-is("All attributes and who fills them")').click()
 await p.locator('summary:has-text("How the sources find their CI")').waitFor();if(await p.locator('label:has-text("Show") select').first().inputValue()!=='Host')say('CI class guide','the button opens another class');await p.evaluate(()=>{classAt=''})
 // A machine with a new name: before it is retired the page asks whether it was only renamed, and the name comes first in the panel.
 {let ref='',sent=null;await p.route('**/inventory',async r=>{if(r.request().method()==='POST'){sent=r.request().postDataJSON();return r.fulfill({json:{}})}const got=await r.fetch(),j=await got.json();ref=Object.keys(j.item).find(k=>j.item[k].category==='Virtual machine'&&!j.item[k].life)||Object.keys(j.item).find(k=>!j.item[k].life&&!j.item[k].service);j.called={[ref]:{name:'north-dome',by:['Gate','Watch']}};return r.fulfill({json:j})})
 for(const w of [390,1280]){
  await p.setViewportSize({width:w,height:844});await p.evaluate(()=>show('Overview'));await p.evaluate(async()=>{await api('/inventory')});await p.evaluate(k=>show('Inventory','Items',k),ref)
  await p.locator('button:text-matches("^Change ?")').first().click();const panel=p.locator('dialog[open]');if(await panel.locator('summary').first().innerText()!=='Name, class, location and purpose')say('New name','the name does not come first: '+await panel.locator('summary').first().innerText())
  await panel.locator('summary').first().click();await panel.locator('button:text-is("Use this name")').click();if(await panel.locator('label:has-text("Name") input').first().inputValue()!=='north-dome')say('New name','the field does not take it')
  await panel.locator('summary:has-text("Lifecycle")').click();await panel.locator('label:has-text("New state") select').selectOption('retired');const ask=panel.locator('.guidance:has-text("Was it only renamed?")');await ask.waitFor();if(!(await ask.innerText()).includes('Gate, Watch call it “north-dome” now'))say('New name','does not say who uses it: '+await ask.innerText())
  await ask.scrollIntoViewIfNeeded();if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/only-renamed-'+w+'.png'})
  // The page draws itself again after saving. What comes next has to wait for that.
  sent=null;const again=p.waitForResponse(r=>r.url().endsWith('/inventory')&&r.request().method()==='GET');await ask.locator('button').click();await again;await p.waitForFunction(()=>!document.querySelector('dialog[open]'));await p.waitForTimeout(400);if(sent?.name!=='north-dome'||sent.ref!==ref||!sent.category||sent.action)say('New name','sends '+JSON.stringify(sent))
 }await p.unroute('**/inventory')}
 // A picture between two paragraphs, and below a step of a list. A photo of a phone is made smaller before it is sent.
 for(const w of [390,1280]){
  await p.setViewportSize({width:w,height:844});await p.evaluate(()=>show('Overview'));await p.evaluate(()=>show('Knowledge',{page:'Articles'}));await p.locator('button:text-is("New article")').click()
  const body=p.locator('.edit-grid textarea'),spots=p.locator('.preview .spot');await body.fill('First words\n\nSecond words\n\n1. Open it\n2. Wait');await p.waitForFunction(()=>document.querySelectorAll('.preview .spot').length===6)
  const photo=Buffer.from(await p.evaluate(()=>{const c=document.createElement('canvas');c.width=4032;c.height=3024;const x=c.getContext('2d');x.fillStyle='teal';x.fillRect(0,0,4032,1500);return c.toDataURL('image/jpeg').split(',')[1]}),'base64')
  const put=async(press,what)=>{const [pick]=await Promise.all([p.waitForEvent('filechooser'),press()]);await pick.setFiles({name:'photo.jpg',mimeType:'image/jpeg',buffer:photo});const ask=p.locator('dialog[open] input').last();await ask.waitFor();await ask.fill(what);await ask.press('Enter');await p.locator('.preview img[alt="'+what+'"]').waitFor()}
  await put(()=>spots.nth(1).click(),'The lens');if(!/^First words\n\n!\[The lens\]\(\/knowledge\/images\/[0-9a-f]{32}\)\n\nSecond words\n\n1\. Open it\n2\. Wait$/.test(await body.inputValue()))say('Pictures','it stands in the wrong place: '+await body.inputValue())
  const size=await p.locator('.preview img').evaluate(async i=>{await i.decode();return [i.naturalWidth,i.naturalHeight]});if(size.join()!=='2000,1500')say('Pictures','the photo has '+size)
  await put(()=>p.locator('.preview li .spot').first().click(),'The lid');if(!/1\. Open it\n\n {3}!\[The lid\]\(\S+\)\n\n2\. Wait$/.test(await body.inputValue())||await p.locator('.preview ol').count()!==1)say('Pictures','the step falls apart: '+await body.inputValue())
  await body.evaluate(e=>e.setSelectionRange(3,3));await put(()=>p.locator('label:has-text("Insert a picture where the cursor stands") input').click(),'The dome');if(!(await body.inputValue()).startsWith('First words\n\n![The dome]('))say('Pictures','it stands inside a sentence')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Pictures','is wider than the screen at '+w)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/pictures-'+w+'.png',fullPage:true})
  await p.evaluate(()=>{articleEditor?.forget();articleEditor.dirty=false})
 }
 // On the CI: how many sources, which one is shown and why, and an exception that stands out.
 await p.evaluate(()=>{const box=document.createElement('section');box.id='why-test';document.querySelector('main').append(box);const at='2026-01-02T10:00:00Z',f=(feed,value)=>({feed,value,observed:at}),dl=add(box,'dl','','factlist')
  const put=(v,own)=>{add(dl,'dt','IP address');const dd=add(dl,'dd','192.0.2.1',own?'own':''),all=(own&&add(dd,'span','Exception','tag apart'),add(dd,'details'));sure(add(all,'summary'),factSure(v),sourcesWord(v));sourcesOf(all,v,{field:'address',item:'i',category:'Host',name:'Telescope',say:x=>x,seen:false,manager:true,revision:7,again:()=>{}});all.open=true}
  const facts=[f('UniFi','192.0.2.1'),f('Ansible','192.0.2.7')]
  put({value:'192.0.2.1',priority:'UniFi',leads:'Gate',rule:'Host',facts,conflict:true,decided:true,provisional:false})
  put({value:'192.0.2.1',priority:'Manual',leads:'Gate',rule:'',facts,unused:[f('Gate','192.0.2.9')],conflict:true,decided:true,provisional:false,own:{way:'locked',value:'192.0.2.1',reason:'It has two network cards'}},true)})
 const reasons=await p.locator('#why-test').innerText()
 for(const x of ['2 sources · values differ, UniFi is shown','Gate says nothing here','A person locked this value: It has two network cards','192.0.2.9 · not used','End the exception','Make an exception for Telescope'])if(!reasons.includes(x))say('Sources of a value','does not say: '+x)
 if(process.env.LOOK_SHOTS){const was=p.viewportSize();for(const w of [390,1280]){await p.setViewportSize({width:w,height:844});await p.locator('#why-test').screenshot({path:process.env.LOOK_SHOTS+'/why-'+w+'.png'})}await p.setViewportSize(was)}
 await p.evaluate(()=>document.querySelector('#why-test').remove());await p.evaluate(()=>show('Applications'))
 // Names that only lead somewhere are no question. They are not ticked, not counted and folded away.
 await p.evaluate(()=>{const box=document.createElement('section');box.id='names-test';document.querySelector('.decide').append(box)
  const r=(ref,name,source,raw)=>({ref,name,source,raw,category:'Proxy route',fields:raw,state:{}})
  offersList(box,{batch:'b',rows:[r('m','telescope','hosts',{address:'192.0.2.9'}),...[1,2,3].map(i=>r('n'+i,'sky'+i+'.example.org','names',{domains:'sky'+i+'.example.org'}))],
   offers:{m:{action:'link',target:'i',sure:true,why:'Same address'},...Object.fromEntries([1,2,3].map(i=>['n'+i,{action:'create',target:'',sure:false,known:true,why:'Nothing here has its name'}]))}},
   {item:{i:{name:'Telescope'}},class:{},feeds:{hosts:'Gate / Machines',names:'Gate / Names'}},{provider:'gate',connection:'',title:'Gate',done:()=>{}})})
 const led=p.locator('#names-test'),folded=led.locator('details:has-text("Known, no decision needed · 3")')
 if(!(await led.innerText()).includes('Decide together · 1')||!await led.locator('button:text-is("Accept 1")').count()||/Not needed: the other/.test(await led.innerText()))say('Discovery','web names are counted as open: '+await led.innerText())
 if(await folded.evaluate(e=>e.open)||await folded.locator('input:checked').count())say('Discovery','web names are open or ticked')
 await folded.locator('summary').click();if(!(await folded.innerText()).includes('to find connections'))say('Discovery','does not say what the names are for')
 if(process.env.LOOK_SHOTS){const was=p.viewportSize();await p.setViewportSize({width:390,height:844});await led.screenshot({path:process.env.LOOK_SHOTS+'/known-390.png'});await p.setViewportSize(was)}
 await p.evaluate(()=>document.querySelector('#names-test').remove())
 // Many questions go one after the other. The first is open with its buttons, and a decision opens the next one.
 const kept=apps.applications,ask=(machine,software)=>({...kept[0],machine,machine_name:'observatory/'+machine,software,name:software,purpose:'',clear:false,services:[]});let gone
 apps.applications=[ask('b1','Night Radio'),ask('b2','Old Clock'),ask('b3','Star Notes'),ask('b4','Garden Log'),ask('b5','Moon Diary')]
 await p.route('**/inventory/applications/leave',async r=>{gone=r.request().postDataJSON();apps.applications.shift();return r.fulfill({json:{done:true}})})
 // The advice above arrives late, and must not push away what is said about the decision.
 const late='**/inventory/advice';await p.route(late,async r=>{await new Promise(x=>setTimeout(x,1500));await r.continue().catch(()=>{})})
 await p.setViewportSize({width:390,height:844});await p.evaluate(()=>{show('Decisions')})
 const turn=n=>p.locator('details[open]:has(> summary:text-is('+JSON.stringify(n)+'))'),wide=()=>p.evaluate(()=>document.documentElement.scrollWidth>innerWidth)
 await turn('Night Radio runs on observatory/b1').getByRole('button',{name:'Save application'}).waitFor();if(await p.getByRole('button',{name:'Save application'}).count()!==1||await wide())say('Applications','does not open exactly the first of many')
 if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/turn-390.png',fullPage:true})
 // The hard case on purpose: a list above grows in the same picture in which the page goes to the message.
 await p.evaluate(()=>{const real=Element.prototype.scrollIntoView;Element.prototype.scrollIntoView=function(...how){Element.prototype.scrollIntoView=real;for(const [where,height] of [['prepend','900px'],['append','3000px']]){const list=document.createElement('div');list.className='late-list';list.style.height=height;document.querySelector('.decide')[where](list)}return real.apply(this,how)}})
 await turn('Night Radio runs on observatory/b1').getByRole('button',{name:'Not needed'}).click();await turn('Old Clock runs on observatory/b2').getByRole('button',{name:'Not needed'}).waitFor()
 const said=()=>p.getByText('Noted. It is not asked again.').evaluate(e=>{const r=e.getBoundingClientRect(),at=y=>document.elementFromPoint(r.left+20,y);return e.contains(at(r.top+2))&&e.contains(at(r.bottom-2))})
 const where=()=>p.getByText('Noted. It is not asked again.').evaluate(e=>{const r=e.getBoundingClientRect(),h=document.elementFromPoint(r.left+20,r.top+2);return 'the message is at '+Math.round(r.top)+' to '+Math.round(r.bottom)+' of '+innerHeight+', scrolled '+Math.round(scrollY)+', there is '+(h?h.outerHTML.slice(0,120):'nothing')})
 let seen=false;for(let i=0;i<15&&!(seen=await said());i++)await p.waitForTimeout(200);if(gone?.machine!=='b1'||!seen)say('Applications','does not lead to the next one: '+gone?.machine+', '+await where())
 await p.waitForFunction(()=>!document.querySelector('main p.wait:not([hidden])'));await p.waitForTimeout(200);if(!await said())say('Applications','loses the message when other lists arrive: '+await where())
 await p.unroute(late)
 if(await p.locator('.late-list').count()!==2)say('Applications','the late list was not there, so nothing was tested');await p.evaluate(()=>{for(const x of document.querySelectorAll('.late-list'))x.remove()})
 if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/next-390.png'})
 await p.setViewportSize(size);await p.unroute('**/inventory/applications/leave');apps.applications=kept;await p.evaluate(()=>{show('Decisions')})
 // The usual service is filled in. What is here already is one press away, and an unknown program can be asked about.
 const usual={key:'collaboration',name:'Collaboration',purpose:'People share files',kind:'Business service',item:'',here:'',near:[{item:'s3',name:'Club evenings'}]}
 apps.ai={model:'club/owl',question:'What is this?\n- …'};apps.applications=[{...ask('b1','Sky Office'),typical:usual},{...ask('b2','Star Office'),typical:{...usual,item:'s2',here:'Photos'}},{...ask('b3','Moon Diary'),typical:null,private:false}]
 let asked;await p.route('**/inventory/applications/typical',async r=>{asked=r.request().postDataJSON();return r.fulfill({json:{typical:{...usual,key:'',name:'Diary',purpose:'Members write',near:[]},cost:'Less than a cent.'}})})
 await p.setViewportSize({width:390,height:844});await p.evaluate(()=>{show('Decisions')})
 const box=n=>p.locator('.decide article:has(h3:text-is('+JSON.stringify(n)+'))'),office=box('Sky Office runs on observatory/b1'),its=(b,l)=>b.getByLabel(l,{exact:true}).inputValue();await office.waitFor()
 if(await its(office,'Name of the service')!=='Collaboration'||await its(office,'What is it there for?')!=='People share files'||!(await office.innerText()).includes('You do not have it yet'))say('Applications','does not fill in the usual service')
 if(await wide())say('Applications','the proposal is wider than a phone');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/usual-390.png',fullPage:true})
 await office.getByRole('button',{name:'Use Club evenings'}).click();if(!await office.getByLabel('Club evenings depends on it').isChecked()||await office.getByLabel('Name of the service').evaluate(e=>e.value))say('Applications','keeps the new service beside the one that was chosen')
 if(!await box('Star Office runs on observatory/b2').getByLabel('Photos depends on it').isChecked()||await box('Star Office runs on observatory/b2').getByLabel('Name of the service').evaluate(e=>e.value))say('Applications','does not tick the service that is here')
 const diary=box('Moon Diary runs on observatory/b3');if(asked)say('Applications','asks a model by itself');if(!(await diary.innerText()).includes('Sends only the name “Moon Diary” to club/owl'))say('Applications','does not say what is sent')
 if(process.env.LOOK_SHOTS)await diary.screenshot({path:process.env.LOOK_SHOTS+'/unknown-390.png'})
 await diary.getByRole('button',{name:'Ask AI what it is'}).click();await diary.getByText('Proposed by AI, check it. Less than a cent.').waitFor();if(asked.software!=='Moon Diary'||await its(diary,'Name of the service')!=='Diary')say('Applications','does not use the answer of the model')
 saved=null;apps.applications.length=3;await diary.getByRole('button',{name:'Save application'}).click();for(let n=0;n<20&&!saved;n++)await p.waitForTimeout(50);if(saved?.new_service?.name!=='Diary'||saved.new_service.typical!=='')say('Applications','sends something else than the proposal')
 await p.unroute('**/inventory/applications/typical');delete apps.ai;apps.applications=kept;await p.setViewportSize(size)
 // Another list still loads while the last program is saved. The message about it stays.
 let slow;const held=new Promise(r=>slow=r);await p.route('**/inventory/connections',async r=>{await held;await r.continue().catch(()=>{})});await p.evaluate(()=>{show('Decisions')})
 // What needs no question is one line and one yes for all.
 await p.route('**/inventory/applications/several',async r=>{together=r.request().postDataJSON();apps.applications.shift();return r.fulfill({json:{saved:1}})})
 const line=p.locator('.decide label:has-text("Films → Star Films → observatory/film-box")');await line.waitFor();if(!/2 containers: films_db, films_web · last heard 2 Jan 2026.* · installed by the automation role films/.test(await line.innerText()))say('Applications','does not say where a container was heard: '+await line.innerText())
 if(!(await p.innerText('.decide')).includes('One machine has containers but no clear CI: north/shed'))say('Applications','hides a machine without a CI')
 await line.locator('input').uncheck();if(await p.getByRole('button',{name:'Save 0'}).isEnabled())say('Applications','can save nothing');await line.locator('input').check();await p.getByRole('button',{name:'Save 1'}).click();await p.getByText('1 application is saved, with its machine and its service.').waitFor();slow();await p.unroute('**/inventory/connections')
 if(JSON.stringify(together)!==JSON.stringify({applications:[{machine:'m2',software:'Star Films',services:['s1'],articles:[]}]}))say('Applications','sends something else for the list')
 await p.unroute('**/inventory/applications/several');await p.unroute('**/inventory/applications')
 await p.route('**/inventory/parts',async r=>{if(r.request().method()==='GET')return r.fulfill({json:parts});sent=r.request().postDataJSON();parts.parts.shift();return r.fulfill({json:{item:'x',connected:2}})})
 await p.evaluate(()=>show('Decisions'));const first=p.locator('.decide article:has-text("2 machines use the same part of dome")');await first.waitFor();if(!/Only one of them can have it at a time/.test(await first.innerText()))say('Components','does not say that only one can have it')
 const moved=p.locator('.decide article:has-text("Weather station uses a part of dome")');if(await moved.locator('select').inputValue()!=='d'||await moved.locator('input').first().isVisible())say('Components','a component that moved is not offered first')
 await first.locator('input').first().fill('Picture card 2');await first.locator('input[type=checkbox]').last().uncheck();await first.locator('.primary').click();await p.waitForSelector('text=Picture card 2 is saved, and 2 machines depend on it.')
 if(!sent||sent.places.length!==1||sent.users.join()!=='a,b'||sent.name!=='Picture card 2')say('Components','sends something else than what was chosen');await p.unroute('**/inventory/parts')
 // The map gets most of the space beside the menu.
 await p.setViewportSize({width:1440,height:900});await p.evaluate(async()=>{const d=await api('/inventory');show('Map',{key:'item:'+Object.keys(d.item)[0]})});await p.locator('.layers .box.centre').waitFor();const part=await p.evaluate(()=>document.querySelector('.layers').clientWidth/(innerWidth-document.querySelector('.side').getBoundingClientRect().right))
 if(part<.8)say('Map','fills only '+Math.round(part*100)+' percent of the width beside the menu')
 // A tablet shows the boxes sideways and the list upright. The CI in the middle stays, every line ends at a box, and details move none of them. A phone held sideways has the list.
 await p.evaluate(()=>{const real=window.matchMedia.bind(window);window.realMedia=real;window.matchMedia=q=>/pointer:coarse/.test(q)?{matches:true,addEventListener(){}}:real(q)});const around=await p.innerText('main>h1')
 for(const [w,h,boxes,hint] of [[1180,820,true,false],[820,1180,false,true],[1133,744,true,false],[844,390,false,false],[1180,820,true,false]]){
  await p.setViewportSize({width:w,height:h});await p.waitForSelector(boxes?'.layers .box.centre':'.hang.me',{timeout:5000}).catch(()=>say('Map','has the wrong form at '+w+' × '+h));await p.waitForTimeout(300)
  const now=await p.evaluate(()=>{const R=[...document.querySelectorAll('.layers .box')].filter(b=>b.offsetParent).map(b=>b.getBoundingClientRect()),ends=[...document.querySelectorAll('.lines .line')].flatMap(l=>{const m=l.getScreenCTM();return [0,l.getTotalLength()].map(n=>{const q=l.getPointAtLength(n);return [q.x*m.a+m.e,q.y*m.d+m.f]})});return {name:document.querySelector('main>h1').innerText,boxes:!!document.querySelector('.layers .box.centre'),hint:[...document.querySelectorAll('.walk>.hint')].some(x=>x.offsetParent),loose:ends.filter(([x,y])=>!R.some(r=>x>r.left-14&&x<r.right+14&&y>r.top-24&&y<r.bottom+24)).length,wide:document.documentElement.scrollWidth>innerWidth}})
  if(now.boxes!==boxes||now.hint!==hint||now.loose||now.wide||now.name!==around)say('Map','is wrong at '+w+' × '+h+': '+JSON.stringify(now))
 }
 const stand=()=>p.evaluate(()=>[...document.querySelectorAll('.layers .box')].map(b=>Math.round(b.getBoundingClientRect().left)).join()),stood=await stand(),tabWire=p.locator('.lines [data-edge]').first()
 if(await tabWire.count()){await tabWire.dispatchEvent('click');await p.locator('.detail.open').waitFor();if(await stand()!==stood)say('Map','details move the boxes on a tablet');await p.keyboard.press('Escape')}
 await p.evaluate(()=>{window.matchMedia=window.realMedia})
 // What rests as planned is named and is no problem. A tool that does not know the plan becomes a task that can be left so.
 const calm={provider:'node64',connection:'',title:'Night watcher',at:new Date().toISOString(),error:'',known:5,working:1,asked:5,expected:3,left:0,rows:[{item:'c',name:'Dome lamp',state:'problem',says:'Disk 2 fails',since:null,messages:[],work:'New fan',services:[],more:0,along:[]}],planned:[{item:'a',name:'Game corner',says:'No answer, runs on demand'},{item:'b',name:'Picture store',says:'Off as planned, starts 2026-12-24T16:00Z'},{item:'d',name:'Copy vault',says:'Off as planned, starts 2026-12-24T16:00Z'}]}
 await p.route('**/live/now',r=>r.fulfill({json:{sources:[{provider:'node64',connection:'',title:'Night watcher',slow:0}],seconds:60}}));await p.route('**/live/now/node64*',r=>r.fulfill({json:calm}))
 const nightly=async r=>{try{const d=await (await r.fetch()).json();d.tasks=[{key:'alerts:node64::b',version:'1',kind:'alerts',title:'Picture store',ask:'Night watcher does not know that it rests, and raises an alert each time. Enter a maintenance there for the time outside of: Daily 17:00-23:00 (Europe/Copenhagen). The same for Copy vault. This task goes away by itself when the tool knows it.',since:'2026-12-23',overdue:false,for:'Mira',why:'Mira looks after Picture store',mine:true,shared:false,services:1,item:'b',taken:null,later:null}];d.person=d.person||'Mira';await r.fulfill({json:d})}catch{/* The page counts tasks by itself, also when this part is over. */}}
 await p.route('**/tasks',nightly);let left=null;await p.route('**/tasks/alerts',r=>{left=r.request().postDataJSON();return r.fulfill({json:{saved:true}})})
 await p.setViewportSize({width:390,height:844});await p.evaluate(()=>show('Overview'));const rest=p.locator('.now-part details[data-calm]');await rest.waitFor();const told=await p.locator('.now-part').innerText()
 if(!/1 needs a look · 1 working\s/.test(told)||!/3 expected, nothing to do/.test(told)||!/somebody works on it: New fan/.test(told))say('Overview','does not tell expected silence from a problem: '+told.slice(0,120))
 await rest.locator('summary').click();if(!/Picture store\s*Off as planned, starts/.test(await rest.innerText())||/T16:00Z/.test(await rest.innerText()))say('Overview','does not say when it starts again')
 await p.evaluate(()=>show('My tasks'));await p.locator('button:text-is("Leave it so")').click();await p.waitForSelector('text=You are not asked about this again.');if(left?.key!=='alerts:node64::b')say('My tasks','does not say which alert is left so')
 await p.waitForLoadState('networkidle');for(const at of ['**/live/now','**/live/now/node64*','**/tasks','**/tasks/alerts'])await p.unroute(at)
 // Something that runs by itself keeps failing. Its button opens what the library says about it.
 {const failing=async r=>{try{const d=await (await r.fetch()).json();d.tasks=[{key:'timed:stuck',version:'1',kind:'timed',title:'3 things that run by themselves do not work',ask:'Ends of support (OperationalError), Outages (OperationalError), Reading Node64 · dome (does not end). Rooksaga goes on trying.',since:'2026-12-23',overdue:false,for:'Administrators',why:'Only an administrator looks after the server',mine:true,shared:true,services:0,count:3,priority:'Normal',taken:null,later:null}];d.person=d.person||'Mira';await r.fulfill({json:d})}catch{/* The page counts tasks by itself. */}}
 await p.route('**/tasks',failing)
 for(const width of [390,1440]){
  await p.setViewportSize({width,height:844});/* As the menu does it: what was said on the page before is gone. */await p.evaluate(()=>{$('#msg').textContent='';show('My tasks')});const go=p.locator('button:text-is("What you can do")');await go.waitFor();for(const x of await p.evaluate(look))say('My tasks, work that fails '+width,x)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/timed-'+width+'.png'})
  await go.click();await p.locator('h1:text-is("When something that runs by itself fails"),h2:text-is("When something that runs by itself fails")').first().waitFor({timeout:15000}).catch(()=>say('My tasks','does not open what to do'))
  if(process.env.LOOK_SHOTS){await p.waitForLoadState('networkidle');await p.screenshot({path:process.env.LOOK_SHOTS+'/timed-article-'+width+'.png'})}
 }
 await p.waitForLoadState('networkidle');await p.unroute('**/tasks')}
 // A name that is left over stands first and open. What fits stays closed.
 const named=(name,what,to,more={})=>({name,what,to,via:[],why:'',item:'a',item_name:'Web hut',source:'Club gate',read_at:new Date().toISOString(),stale:false,...more})
 await p.route('**/inventory/names',r=>r.fulfill({json:{on:true,rows:[named('old.example.org','left',['192.0.2.7'],{why:'Club gate no longer answers for it.'}),named('shop.example.org','other',['198.51.100.4'],{via:['shops.example.com'],item_name:'Shop desk'}),named('inside.example.org','inside',[]),named('club.example.org','usual',['192.0.2.7']),named('stars.example.org','usual',['192.0.2.7'])],inside:[{name:'club.example.org',items:[{id:'g',name:'north/gate'}]},{name:'gate.example.org',items:[{id:'g',name:'north/gate'}]}],names:[{name:'club.example.org',item:'a',item_name:'Web hut',source:'Gate',cdn:'yes',inside:['north/gate'],to:null},{name:'stars.example.org',item:'a',item_name:'Web hut',source:'Gate',cdn:'no',inside:[],to:['192.0.2.7']},{name:'a-very-long-name-of-a-website.observatory.example.org',item:'a',item_name:'Web hut of the observatory',source:'Gate',cdn:'no',inside:[],to:['192.0.2.7']}]}}))
 await p.evaluate(()=>show('Sources'));await p.waitForSelector('text=old.example.org');const heads=await p.locator('summary',{hasText:/name/}).allTextContents()
 if(!/^1 name is left over/.test(heads[0])||!heads.some(x=>x==='2 names lead where you expect it'))say('Sources','does not order the public names: '+heads.join(', '))
 if(await p.locator('article:has-text("Leads to 192.") strong:text-is("club.example.org")').isVisible()||!await p.locator('text=Still public. Club gate no longer answers for it.').isVisible())say('Sources','does not open what is left over, and only that');
 const used=p.locator('summary:text-is("3 names in use · 1 through a content network (CDN)")');await used.click();if(!await p.locator('h3:text-is("Without a content network · 2")').isVisible())say('Sources','does not say which names have a content network in front')
 await p.route('**/inventory/names/loose',r=>r.fulfill({json:{names:[{name:'shelf.example.org',source:'Gate',to:['192.0.2.44'],machines:[{name:'Shelf 69:1a',source:'Dish',provider:'dish',connection:'',ref:'x',decided:false}]}],silent:['Rack']}}))
 await p.click('summary:has-text("2 names in your own name service")');if(!await p.locator('strong:text-is("Leads to north/gate")').isVisible())say('Sources','does not show the names inside')
 await p.click('button:text-is("Look for names without a CI")');await p.locator('button:text-is("Decide about Shelf 69:1a")').waitFor();if(!await p.locator('text=1 name leads to a machine that no CI stands for yet').isVisible()||!await p.locator('text=No answer from Rack.').isVisible())say('Sources','does not explain a name without a CI')
 if(!await p.locator('text=Inside: leads to north/gate · Outside: through a content network').isVisible())say('Sources','does not show the way of a name')
 // A name that leads somewhere else can be settled right there, with exactly what was shown.
 {let agreed;await p.route('**/inventory/names/right',r=>{agreed=r.request().postDataJSON();return r.fulfill({json:{said:'“shop.example.org” leads to 198.51.100.4 on purpose.',answers:[3]}})})
 await p.click('summary:has-text("1 name leads somewhere else")');const odd=p.locator('article:has(strong:text-is("shop.example.org")):has(button:text-is("That is right"))');if(!await p.locator('button:text-is("It stays on purpose")').isVisible())say('Sources','a name that is left over takes no answer')
 if(process.env.LOOK_SHOTS)await odd.locator('xpath=..').screenshot({path:process.env.LOOK_SHOTS+'/odd-names-'+p.viewportSize().width+'.png'})
 await odd.locator('button:text-is("That is right")').click();await p.locator('text=“shop.example.org” leads to 198.51.100.4 on purpose.').waitFor();if(JSON.stringify(agreed)!=='{"name":"shop.example.org","to":["198.51.100.4"]}')say('Sources','sends something else than the name: '+JSON.stringify(agreed))
 await p.unroute('**/inventory/names/right');await used.click()}
 if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Sources','the names are wider than the window');if(process.env.LOOK_SHOTS)await used.locator('xpath=..').screenshot({path:process.env.LOOK_SHOTS+'/names-'+p.viewportSize().width+'.png'})
 await p.waitForLoadState('networkidle');await p.unroute('**/inventory/names')
 // One tap walks to a neighbour, a second one opens its details, and Back returns. What a source said is not a box of its own.
 // The App Store says whether the keys are encrypted, and what to do if they cannot be opened.
 for(const [width,height] of [[1280,800],[390,844]])for(const [state,again,words,action] of [['encrypted',[],'are encrypted.','Change the main key'],['none',[],'not encrypted yet',''],['waiting',[],'are being encrypted',''],
  ['partly',['UniFi','Sign-in'],'connect them again: UniFi, Sign-in','Change the main key'],['missing',['UniFi'],'main key is missing','Start with a new main key']]){
  let asked='';await p.setViewportSize({width,height});await p.route('**/apps',async r=>{const got=await r.fetch();r.fulfill({response:got,json:{...await got.json(),keys:{state,again}}})});await p.route('**/apps/keys/*',r=>{asked=r.request().method();r.fulfill({json:{message:'There is a new main key.'}})})
  await p.evaluate(()=>show('App Store'));const line=p.locator('.keys');await line.waitFor();if(!(await line.textContent()).includes(words))say('App Store','says about keys that are '+state+': '+await line.textContent())
  const buttons=await line.locator('button').allTextContents();if(buttons.join()!==action)say('App Store','offers for keys that are '+state+': '+buttons.join())
  if(process.env.LOOK_SHOTS&&width<900)await line.screenshot({path:process.env.LOOK_SHOTS+'/keys-'+state+'.png'})
  if(action){await line.locator('button').click();await p.locator('dialog.asks').waitFor();if(asked)say('App Store','changes the main key without asking');await p.click('dialog.asks button:text-is("Continue")');await p.waitForTimeout(300);if(asked!=='POST')say('App Store','does not change the main key')}
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('App Store','the line about keys is wider than the window');await p.unroute('**/apps');await p.unroute('**/apps/keys/*')
 }
 // Back from the test at an access provider its result is open. Whoever began with a password can switch, is asked first, and nothing else is offered then.
 for(const [width,height] of [[1280,800],[390,844]]){
  let switched=0;const q=await p.context().newPage();await q.setViewportSize({width,height});const ready={active:'local',source:'app',has_secret:true,settings:{issuer:'https://login.example.org/application/o/gallery/',client_id:'gallery',admin_group:'board',origin:'https://gallery.example.org'},problems:[],callback:'https://gallery.example.org/auth/callback',provider:{ok:true,message:'The provider answers.'},can_sign_in:true,can_switch:true,result:{ok:true,role:'administrator',message:'This account would be administrator.',name:'Sky Miller',subject:'x',binding:'APP_STORE_ADMIN=oidc:x',groups:['board']}}
  await q.route('**/auth/check',r=>r.fulfill({json:ready}));await q.route('**/auth/check/switch',r=>{switched++;r.fulfill({status:503,json:{detail:'The server could not keep the settings, so nothing changed.'}})})
  await q.goto(url+'/#sign-in-check');const press=q.locator('main button:text-is("Switch to this sign-in")');await press.waitFor().catch(()=>say('Sign-in','does not open the result of the test'))
  if(await press.count()){const text=await q.locator('main').innerText();if(!text.includes('Sky Miller')||text.includes('APP_STORE_ADMIN')||text.includes('Test sign-in again'))say('Sign-in','shows more or less than the switch needs');if(await q.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Sign-in','is wider than the window')
   if(process.env.LOOK_SHOTS)await q.screenshot({path:process.env.LOOK_SHOTS+'/switch-'+width+'.png',fullPage:true});await press.click();await q.locator('dialog.asks').waitFor();if(switched)say('Sign-in','switches without asking');await q.click('dialog.asks button:text-is("Continue")');await q.locator('main >> text=could not keep the settings').waitFor().catch(()=>say('Sign-in','does not say that it did not work'));if(switched!==1||await press.isDisabled())say('Sign-in','cannot be tried again')}
  await q.close()
 }
 // Each task is one decision: what is recorded now, what would be saved, and the same three answers. One form, whatever it is about.
 for(const [width,height] of [[1280,800],[390,844]]){
  const sentCards=[],deck=(id,what,question,over)=>({id,version:'v-'+id,record:'north',what,question,says:'',by:'Rack · dome',on:'2026-01-02T07:10:00Z',how:'Same MAC',doubt:'',values:[],target:'',sure:true,at:{provider:'proxmox',connection:'dome',ref:id},...over})
  const errand=(key,title,cards,over)=>({key,version:'t1',kind:'finding',title,ask:'Rack says more than your inventory has.',since:'2026-01-02',why:'Nobody is recorded for this',mine:true,shared:true,services:1,count:cards.length,cards,...over})
  const archive=deck('a','details','Update “Archive” with 3 changes?',{item:'i1',target:'i1',values:[{attribute:'model',before:null,after:'TS-900'},{attribute:'memory_bytes',before:4294967296,after:8589934592},{attribute:'version',before:'5.2.1',after:'5.2.1',reported:'5.2.0'},{attribute:'disk_bytes',before:67141394432,after:67111394432}]})
  let pile=[errand('one','Update “Archive” with 3 changes?',[archive]),
   errand('fresh','Add “Chart printer with a rather long name” to your inventory?',[deck('n','new','Add “Chart printer” to your inventory?',{category:'Host',lines:[['Class',null,'Host']],own:true,matches:[],values:[{attribute:'model',before:null,after:'Chart printer 7'}],says:'It is connected and not in your inventory yet.'})]),
   errand('ends','“Camera computer” runs on “Dome host”. Is that right?',[deck('c','connection','“Camera computer” runs on “Dome host”. Is that right?',{at:undefined,on:null,how:'Host · dome-1',says:'Camera computer is installed on Dome host and runs there. If Dome host is off, Camera computer is off too.',instead_of:['Rack host'],ends:{subject:'x',subject_name:'Camera computer',name:'runs-on',label:'runs on',target:'y',target_name:'Dome host'}})],{kind:'connection'}),
   errand('many','Update 3 CIs with what Rack says now?',['north','south','west'].map(n=>deck('m'+n,'details','Update “'+n+'” with 1 new detail?',{item:n,values:[{attribute:'mac',before:null,after:'02:00:00:00:00:01'}]})))]
  await p.setViewportSize({width,height})
  let older='';await p.route('**/tasks',async r=>{const now=pile,got=await r.fetch();if(older==='ask'){older='held';while(older)await new Promise(x=>setTimeout(x,20))}r.fulfill({response:got,json:{...await got.json(),manager:true,lately:[{id:4,said:'“Gate” is updated.',answer:'accept',actor:'guide',at:'2026-01-02T07:10:00Z'}],tasks:now}})})
  let stale=true;await p.route('**/tasks/answer',async r=>{if(stale){stale=false;pile[0].cards=[{...archive,version:'v-b'}];/* The look for news falls exactly between the press and the answer. */await p.evaluate(()=>tasksAgain());return r.fulfill({status:409,json:{detail:'Rack reports something else since this was written. Look at it and answer again.'}})}sentCards.push(r.request().postDataJSON());r.fulfill({json:{said:'“Archive” is updated.',answers:[7]}})})
  await p.route('**/tasks/undo',r=>{sentCards.push(r.request().postDataJSON());r.fulfill({json:{said:'Taken back. It is as before.'}})})
  await p.evaluate(()=>show('My tasks'));const first=p.locator('article:has(h2:has-text("Archive"))');await first.waitFor()
  const reads=(await first.innerText()).replace(/\s+/g,' ')
  for(const text of ['Now','After you accept','empty','TS-900','4 GB','8 GB','Rack · dome says 5.2.0','62.53 GB','62.5 GB','Same MAC'])if(!reads.includes(text))say('My tasks','the card does not show '+text+': '+reads)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/cards-'+width+'.png',fullPage:true})
  if(!(await p.locator('article:has(h2:has-text("Chart printer"))').innerText()).includes('Host'))say('My tasks','does not say which class is saved')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('My tasks','the cards are wider than the window')
  for(const box of await p.locator('main article').all())if(await box.locator('.primary').count()>1)say('My tasks','a card has more than one main button')
  // The source says something else by now: the card shows the new state itself, and the next answer is about that.
  await first.locator('button:text-is("Accept")').click();await first.locator('[role="alert"]:has-text("Rack reports something else since this was written")').waitFor();await p.evaluate(()=>tasksAgain());if(!await first.locator('[role="alert"]:has-text("Rack reports something else")').count())say('My tasks','the look for news takes the message away');if(await first.locator('button:text-is("Accept")').isDisabled())say('My tasks','the renewed card takes no answer')
  // Changed on the card: only what was touched is sent. An empty value is not a value.
  await first.locator('button:text-is("Change")').click();const memo=first.locator('input[aria-label="Memory"]');await memo.waitFor()
  await memo.fill('');await first.locator('button:text-is("Save with my changes")').click();if(sentCards.length||!(await first.innerText()).includes('Write a value for “Memory”'))say('My tasks','saves an empty value')
  await memo.fill('16 GB');if(process.env.LOOK_SHOTS)await first.screenshot({path:process.env.LOOK_SHOTS+'/cards-change-'+width+'.png'})
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('My tasks','the open card is wider than the window')
  await first.locator('button:text-is("Save with my changes")').click();await p.locator('.saved').waitFor()
  const told=sentCards[0]?.replies?.[0];if(told?.version!=='v-b'||JSON.stringify(told.values)!=='{"memory_bytes":17179869184}')say('My tasks','sends something else than the change: '+JSON.stringify(sentCards[0]))
  if(await p.locator('main article:visible').count()!==4)say('My tasks','the other cards went away after one answer')
  // Something new gets another name in the card. A relationship gets another end.
  const printer=p.locator('article:has(h2:has-text("Chart printer"))');await printer.locator('button:text-is("Change")').click();await printer.locator('input[aria-label="Name"]').fill('Printer in the hall')
  await printer.locator('button:text-is("Save my choice")').click();await p.waitForTimeout(300);if(sentCards[1]?.replies[0].name!=='Printer in the hall'||sentCards[1].replies[0].target!=='')say('My tasks','does not send the new name')
  const joint=p.locator('article:has(h2:has-text("Camera computer"))');if(!(await joint.innerText()).includes('Recorded now: Rack host'))say('My tasks','does not say what is recorded now')
  await joint.locator('button:text-is("No")').click();await p.waitForTimeout(300);if(sentCards[2]?.replies[0].answer!=='no')say('My tasks','does not send the no')
  // Several of one kind: a list to look at, and one button for all of them.
  const bundle=p.locator('article:has(h2:has-text("Update 3 CIs"))');await bundle.locator('summary').first().click();await bundle.locator('details[open] .vals').waitFor();if(process.env.LOOK_SHOTS)await bundle.screenshot({path:process.env.LOOK_SHOTS+'/cards-many-'+width+'.png'})
  await bundle.locator('button:text-is("Accept all 3")').click();await p.waitForTimeout(300);if(sentCards[3]?.replies.length!==3)say('My tasks','does not accept all three')
  await p.locator('.saved button').first().click();await p.waitForTimeout(400);if(sentCards[4]?.answers?.[0]!==7||!(await p.locator('main').innerText()).includes('Taken back'))say('My tasks','Undo does not work')
  await p.locator('summary:has-text("Decided in the last days")').click();if(!(await p.locator('.lately').innerText()).includes('“Gate” is updated.'))say('My tasks','does not show what was decided')
  // One after another: the next one comes by itself, a skipped one waits, and the last answer can be taken back.
  pile=[errand('one','Update “Archive” with 3 changes?',[{...archive,version:'v-c'}]),errand('many','Update 3 CIs with what Rack says now?',['north','south','west'].map(n=>deck('m'+n,'details','Update “'+n+'” with 1 new detail?',{item:n,values:[{attribute:'mac',before:null,after:'02:00:00:00:00:01'}]})))]
  await p.route('**/tasks/answer',r=>{const {replies:[a]}=r.request().postDataJSON();pile=pile.map(t=>({...t,cards:t.cards.filter(c=>c.id!==a.card)})).filter(t=>t.cards.length);return r.fulfill({json:{said:'“'+a.card+'” is saved.',answers:[8]}})})
  await p.evaluate(()=>show('My tasks',{one:true}));const at=async(title,text)=>{await p.locator('main h1:text-is('+JSON.stringify(title)+')').waitFor({timeout:4000}).catch(()=>say('One after another','does not say '+title));if(text&&!(await p.locator('main').innerText()).includes(text))say('One after another','does not show '+text)}
  await at('4 to go','Archive');if(await p.locator('main article').count()!==1)say('One after another','shows more than one');for(const x of await p.evaluate(look))say('One after another',x);if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/one-'+width+'.png'})
  // The page looks for news every minute. One look was asked before the answer and arrives after it: the message must not go away for it, not even for a moment.
  older='ask';await p.evaluate(()=>{tasksAgain()});for(let i=0;i<100&&older==='ask';i++)await p.waitForTimeout(20)
  if(older!=='held')say('One after another','does not look for news')
  await p.click('main button:text-is("Accept")');await at('3 to go','“a” is saved.');await p.evaluate(()=>{window.away=0;window.eye=new MutationObserver(()=>{if(!document.querySelector('main .saved'))away++});eye.observe(document.querySelector('main'),{childList:true,subtree:true})})
  older='';await p.waitForTimeout(500);if(await p.evaluate(()=>{eye.disconnect();return away}))say('One after another','an older list takes the message away')
if(!(await p.locator('main').innerText()).includes('Update “north”'))say('One after another','does not go on by itself');if(!await p.locator('.saved button:text-is("Undo")').count())say('One after another','has no way back');for(const x of await p.evaluate(look))say('One after another · 2',x)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/one-next-'+width+'.png'})
  await p.click('main button:text-is("Skip")');await at('2 to go','Update “south”');await p.click('main button:text-is("Accept")');await at('The last one','Update “west”');await p.click('main button:text-is("Accept")');await at('That was the last one','You skipped one. It still waits.');for(const x of await p.evaluate(look))say('One after another · end',x)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/one-end-'+width+'.png'})
  await p.click('main button:text-is("Look at it again")');await at('The last one','Update “north”');await p.click('main button:text-is("All as a list")');await at('My tasks')
  for(const u of ['**/tasks','**/tasks/answer','**/tasks/undo'])await p.unroute(u)
 }
 // A proposal of an assistant has the same card: now, afterwards, a change by the person, and a no with a reason. The other kinds open where they are.
 for(const [width,height] of [[1280,800],[390,844]]){
  const posted=[],pitch={id:'11111111-1111-4111-8111-111111111111',by:'guide',what:'Change “Archive”',recorded_at:'2026-01-02T07:10:00Z',may:true,items:[{id:'i1',name:'Archive'}],similar:[],rows:[],reason:'The label says so',evidence:'A photo',fields:{model:'TS-900'},warn:[],left:[],outcome:null,
   card:{lines:[['Name','Archiv','Archive']],values:[{attribute:'model',before:'TS-9',after:'TS-900'}]}}
  const chore=(key,title,over)=>({key,version:'1',title,ask:'',since:'2026-01-02',why:'Nobody is recorded for this',mine:true,shared:true,services:0,...over})
  await p.setViewportSize({width,height});await p.route('**/proposals',r=>r.fulfill({json:{open:[pitch],done:[],manager:true}}))
  await p.route('**/tasks',async r=>{const got=await r.fetch();r.fulfill({response:got,json:{...await got.json(),manager:true,lately:[],tasks:[chore('proposal:'+pitch.id,'Change “Archive”',{kind:'proposal',page:'Proposals'}),chore('same:evidence','Possible duplicates',{kind:'identity',ask:'1 pair looks alike.',page:'Identity review'})]}})})
  await p.route('**/proposals/*',r=>{posted.push(r.request().postDataJSON());r.fulfill({json:{outcome:'accepted',ref:'i1',answers:[9]}})})
  await p.evaluate(()=>show('My tasks'));const pitched=p.locator('main article:has(h2:has-text("Change “Archive”"))');await pitched.locator('.vals').waitFor()
  const spoken=(await pitched.innerText()).replace(/\s+/g,' ');for(const text of ['Archiv Archive','TS-9 TS-900','The label says so','Proposed by'])if(!spoken.includes(text))say('My tasks','a proposal does not show '+text+': '+spoken)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/cards-proposal-'+width+'.png',fullPage:true});if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('My tasks','a proposal is wider than the window')
  await pitched.locator('button:text-is("No")').click();await pitched.locator('button:text-is("Send my answer")').click();if(posted.length||!(await pitched.innerText()).includes('Write a few words'))say('My tasks','rejects without a reason')
  await pitched.locator('button:text-is("Back")').click();await pitched.locator('button:text-is("Change")').click();await pitched.locator('input[aria-label="Model"]').fill('TS-901');await pitched.locator('button:text-is("Save with my changes")').click();await p.locator('.saved').waitFor()
  if(posted[0]?.outcome!=='accepted'||posted[0].values?.model!=='TS-901')say('My tasks','does not send the corrected proposal: '+JSON.stringify(posted[0]))
  const alike=p.locator('main article:has(h2:has-text("Possible duplicates"))');await alike.locator('summary:text-is("Decide here")').click();await alike.locator('button:text-is("Two things")').first().waitFor()
  for(const u of ['**/tasks','**/proposals','**/proposals/*'])await p.unroute(u)
 }
 // Evidence is only for reading: one line for each source, what it says and its settings one click away.
 for(const [width,height] of [[1280,800],[390,844]]){
  await p.setViewportSize({width,height});const spot={ref:'r1',name:'north',feed:'Rack',action:'create',reason:'New',fields:{mac:'02:00:00:00:00:01'},first_seen:'2026-01-02T07:10:00Z',changed:'2026-01-02T07:10:00Z'},ran={finished_at:'2026-01-02T07:10:00Z',trigger:'schedule',outcome:'complete',problem:''}
  await p.route('**/inventory/findings',r=>r.fulfill({json:{sources:[{provider:'proxmox',connection:'dome',run:{...ran,trigger:'person'},regular:false,findings:[spot],missing:[]},{provider:'unifi',connection:'',run:ran,regular:true,findings:[],missing:[]}]}}))
  await p.evaluate(()=>show('Sources'));const lines=p.locator('.source');await lines.nth(1).waitFor();const text=(await lines.allInnerTexts()).join(' | ')
  if(!text.includes('1 decision in My tasks')||!text.includes('Nothing to do'))say('Sources','does not say what is to do: '+text);const regular=p.locator('.source button:text-is("Read it regularly")');if(await regular.count()!==1||!(await lines.first().innerText()).includes('It is not read by itself.'))say('Sources','does not say which source is not read by itself');else{await regular.click();if(!await lines.first().locator('details[open] summary:text-is("Settings of this source")').isVisible())say('Sources','does not lead to the regular reading')}await lines.first().locator('summary:text-is("What it says")').click()
  if(!(await lines.first().innerText()).includes('02:00:00:00:00:01'))say('Sources','does not show what the source said');if(await p.locator('.sources button:visible').filter({hasText:/Accept|Decide|Link|Create/}).count())say('Sources','a decision is possible in Evidence')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Sources','is wider than the window');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/sources-'+width+'.png'})
  await p.unroute('**/inventory/findings')
 }
 // A tool that is asked over the web has one form. Without encryption a person is asked first, and nothing was sent until then.
 for(const [width,height] of [[1280,800],[390,844]]){
  await p.setViewportSize({width,height});const sent=[];await p.route('**/apps/uptimekuma/connect',r=>{const body=r.request().postDataJSON();sent.push(body);return body.open?r.fulfill({json:{message:'Connected. Uptime Kuma watches 5 addresses.'}}):r.fulfill({status:409,json:{detail:'This address has no encryption. Everybody in the network between here and there could read the key.'}})})
  await p.evaluate(()=>show('App Store','uptimekuma'));const install=p.locator('main button:text-is("Install")'),field=t=>p.locator('main label:has-text('+JSON.stringify(t)+') input:visible');await install.or(field('Short name')).first().waitFor();if(await install.count())await install.click();await field('Short name').waitFor();const main=await p.locator('main').innerText()
  if(!main.includes('Tell us what is missing')||!/reads?/i.test(main))say('Uptime Kuma','does not say that it is new, and what it reads')
  await p.click('main button:text-is("Connect")');if(!(await p.locator('main').innerText()).includes('Still missing: the address, a short name, the API key'))say('Uptime Kuma','does not name what is missing')
  const told=await p.locator('main [role=status]:has-text("Still missing")').boundingBox(),press=await p.locator('main button:text-is("Connect")').boundingBox();if(!told||press.y-told.y-told.height>40||press.y<told.y)say('Uptime Kuma','says what is missing far away from the button')
  await field('Address of Uptime Kuma').fill('http://watch.example.org:3001');await field('Short name').fill('Dômé');await p.locator('main input[type=password]:visible').fill('invented');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/kuma-'+width+'.png',fullPage:true})
  await p.click('main button:text-is("Connect")');const box=p.locator('dialog[open]');await box.waitFor();if(sent.length!==1||sent[0].open)say('Uptime Kuma','did not ask before sending the key');if(sent[0]?.cluster!=='dome'||await field('Short name').inputValue()!=='dome')say('Uptime Kuma','does not make a short name of what was typed');await box.locator('button:text-is("Continue")').click();await p.waitForSelector('main >> text=watches 5 addresses').catch(()=>say('Uptime Kuma','does not say that it is connected'))
  if(!sent[1]?.open||sent[1].secret!=='invented'||await p.locator('main input[type=password]:visible').first().inputValue())say('Uptime Kuma','the key was not sent once, or it stays in the field')
  await p.unroute('**/apps/uptimekuma/connect')
 }
 // What is connected stands first, with its state. The form opens for a change or for another one, and an answer is never hidden in it.
 {
  const all=await p.evaluate(()=>api('/apps')),two=[{cluster:'dome',endpoint:'https://watch.example.org',paused:false},{cluster:'harbour',endpoint:'https://harbour.example.org',paused:true}]
  const answer={...all,apps:all.apps.map(a=>['uptimekuma','snmp'].includes(a.id)?{...a,installed:true,enabled:true,ready:true,connections:two,reach:[],backups:[]}:a)};await p.route('**/apps',r=>r.fulfill({json:answer}))
  for(const [width,height] of [[1280,800],[390,844]])for(const id of ['uptimekuma','snmp']){
   const wrong=what=>say('App Store',id+' '+what+' at '+width),sent=[],main=p.locator('main'),press=t=>main.locator('button:text-is('+JSON.stringify(t)+')').first().click(),name=main.locator('label:has-text("Short name") input')
   const told=(t,what)=>main.locator('text='+t).first().waitFor({timeout:4000}).catch(()=>wrong(what))
   await p.route('**/apps/'+id+'/connection',r=>{sent.push(r.request().postDataJSON());r.fulfill({status:409,json:{detail:'Somebody else changed it.'}})});await p.route('**/apps/'+id+'/test',r=>r.fulfill({json:{message:'It answers.'}}))
   await p.setViewportSize({width,height});await p.evaluate(a=>show('App Store',a),id);await main.locator('text=harbour.example.org').first().waitFor();const text=await main.innerText()
   if(!/dome\s+https:\/\/watch\.example\.org\s+Connected/.test(text)||!/harbour\s+https:\/\/harbour\.example\.org\s+Paused/.test(text)||await name.isVisible())wrong('does not show first what is connected, or shows an empty form')
   await press('Change');if(!await name.isVisible()||await name.inputValue()!=='dome'||!await name.isDisabled()||!(await main.innerText()).includes('Change “dome”'))wrong('does not open the connection that somebody wants to change')
   await press('Change');if(await name.isVisible())wrong('does not close the form again');await press('Test connection');await told('It answers.','hides the answer of a test')
   await press('Connect another one');if(!await name.isVisible()||await name.inputValue()||await name.isDisabled())wrong('has no empty form for another one')
   await press('Pause');await told('Somebody else changed it.','hides why a connection was not paused');await press('Resume');await p.waitForTimeout(200)
   if(JSON.stringify(sent.map(s=>[s.cluster,s.action]))!=='[["dome","pause"],["harbour","resume"]]')wrong('pauses or resumes another one: '+JSON.stringify(sent))
   if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))wrong('scrolls sideways');await p.unroute('**/apps/'+id+'/connection');await p.unroute('**/apps/'+id+'/test')
  }
  await p.unroute('**/apps')
 }
 // A guide stands beside the form of its app, and a message opens the step that solves it. An article opens where somebody needs it.
 {
  const all=await p.evaluate(()=>api('/apps')),library=await p.evaluate(()=>api('/knowledge'));let connected=false,own=false
  const message='This account sees no application. In Authentik give it a role with the permission “Can view Application”.'
  await p.route('**/apps',r=>r.fulfill({json:{...all,apps:all.apps.map(a=>a.id==='authentik'?{...a,installed:true,enabled:connected,ready:connected,connections:connected?[{cluster:'dome',endpoint:'https://login.example.org'}]:[],reach:[],backups:[]}:a)}}))
  await p.route('**/knowledge',r=>r.fulfill({json:{...library,lessons:library.lessons.map(l=>own&&l.id==='connect-authentik'?{...l,title:'Our way',sections:[['Ask Robin','Robin does it.']],own:{at:'2026-01-02T07:10:00Z',changed:false,original:{title:l.title,intro:l.intro,sections:l.sections}}}:l)}}))
  await p.route('**/apps/authentik/connect',r=>r.fulfill({status:502,json:{detail:message}}))
  for(const [width,height] of [[1700,900],[1280,800],[390,844]]){
   const wrong=what=>say('Guide',what+' at '+width),main=p.locator('main'),steps=main.locator('article:has(h3:text-is("Connect Authentik")) .invbox'),open=()=>steps.evaluateAll(l=>l.map(d=>+d.open).join('')),show1=async()=>{await p.evaluate(()=>{show('App Store','authentik')});await main.locator('h3:text-is("Connection and settings")').waitFor()}
   connected=own=false;await p.setViewportSize({width,height});await show1();if(!/^1{8}$/.test(await open()))wrong('does not show its steps to somebody who connects it: '+await open())
   const at=await main.locator('.cockpit article').evaluateAll(l=>Object.fromEntries(l.map(a=>[a.querySelector('h3').textContent,a.getBoundingClientRect()]).map(([t,r])=>[t,[r.left,r.top]]))),form=at['Connection and settings'],guide=at['Connect Authentik'],first=at['What it helps you to answer']
   if(width>=1700?!(first[0]<form[0]&&form[0]<guide[0]&&form[1]===guide[1]):width>=1280?!(guide[0]<form[0]&&form[1]===first[1]):!(first[1]<form[1]&&form[1]<guide[1]))wrong('stands in the wrong place: '+JSON.stringify(at))
   const connect=async()=>{for(const [name,value] of [['Address of Authentik','https://login.example.org'],['Short name','dome'],['API token','0000']])await main.locator('label:has-text("'+name+'") input').first().fill(value);await main.locator('button:text-is("Connect")').click();await main.locator('text=sees no application').first().waitFor()}
   await connect();const help=main.locator('button:text-is("Show me step 2")');await help.click({timeout:4000}).catch(()=>wrong('has no button to the step that solves a message'))
   if(await open()!=='01000000'||await main.locator('text=This step solves the message').evaluateAll(l=>l.filter(x=>x.checkVisibility()).length)!==1||!await steps.nth(1).evaluate(d=>{const r=d.getBoundingClientRect();return r.top<innerHeight&&r.bottom>0}))wrong('does not open exactly the step that solves it, in sight')
   if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/guide-'+width+'.png',fullPage:true});if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))wrong('scrolls sideways')
   await p.evaluate(()=>{document.querySelector('main [role=status].way').textContent='It answers.'});await p.waitForTimeout(100);if(await help.count())wrong('offers help without a message')
   connected=true;await show1();if(await open()!=='00000000')wrong('does not fold its steps when it is connected')
   // An own version with other steps: the whole guide is the answer, never a wrong number.
   connected=false;own=true;await show1();await connect();await main.locator('button:text-is("Read the guide")').click({timeout:4000}).catch(()=>wrong('does not know what to do with an own version'));if(await main.locator('button:has-text("Show me step")').count())wrong('names a step that an own version does not have')
  }
  await p.unroute('**/apps');await p.unroute('**/apps/authentik/connect');own=false
  // The same commands in the library, each block with its own button.
  await p.evaluate(()=>{show('Knowledge',{library:'rooksaga',lesson:'connect-proxmox'})});const code=p.locator('.reading pre.commands');await code.first().waitFor().catch(()=>say('Library','shows no commands'));if(await code.count()!==2||await p.locator('.reading button:text-is("Copy")').count()!==2||!/^\(\n {2}set -e\n/.test(await code.first().textContent()))say('Library','does not show the commands as they have to be typed')
  // On the page of a CI and on the restart page. What goes wrong is said, and the next try asks again.
  const ref=await p.evaluate(async()=>{const d=await api('/inventory');return Object.entries(d.item).find(([,i])=>i.category==='Host'&&i.life?.state!=='retired')?.[0]}),key='0c1de5a0-0000-4000-8000-000000000001',doc={article:key,title:'Restart the dome computer',revision:3,status:'published',links:[{kind:'item',ref}],recorded_at:'2026-01-02T07:10:00Z',flags:[]};let asked=0
  await p.route('**/knowledge/articles',async r=>{const got=await r.fetch().catch(()=>null);if(!got)return;const d=await got.json();await r.fulfill({response:got,json:{...d,published:[...d.published,doc]}}).catch(()=>{})});await p.route('**/knowledge/articles/'+key,r=>++asked%2?r.fulfill({status:503,json:{detail:'Not now.'}}):r.fulfill({json:{...doc,html:'<p>Close the dome first.</p>'}}))
  for(const [page,go] of [['CI',r=>show('Inventory','Items',r)],['Restart',r=>show('Restart',r)]]){
   await p.evaluate(go,ref);const line=p.locator('details.article:has-text("Restart the dome computer")').first();await line.waitFor({state:'attached'}).catch(()=>say(page,'does not show the article in place'));if(!await line.count())continue
   await line.evaluate(d=>{for(let e=d.parentElement;e;e=e.parentElement)if(e.tagName==='DETAILS')e.open=true});const press=line.locator('summary');await press.click();await line.locator('text=Not now.').waitFor().catch(()=>say(page,'does not say why an article cannot be read'));await press.click();await press.click()
   await line.locator('text=Close the dome first.').waitFor().catch(()=>say(page,'does not open the article in place'));if(await line.locator('button:text-is("Open full article")').count()!==1)say(page,'has no way to the full article');const n=asked;await press.click();await press.click();await p.waitForTimeout(150);if(asked!==n)say(page,'reads the same article again')
  }
  await p.unroute('**/knowledge/articles/'+key);await p.unroute('**/knowledge/articles',{behavior:'ignoreErrors'}).catch(()=>{});await p.unroute('**/knowledge')
 }
 // A sign-in in front of Rooksaga has ended: it answers every question with a way to its own page. The page loads again by itself, once.
 {
  const gone=r=>r.fulfill({status:302,headers:{location:'http://127.0.0.1:9/sign-in'}}),back=()=>p.waitForFunction(()=>!window.same,null,{timeout:15000}),items=()=>p.waitForSelector('main .items li, main .items button',{timeout:15000})
  await p.evaluate(()=>{sessionStorage.removeItem('gate');window.same=true;typed=false});await p.route('**/inventory',gone);await p.evaluate(()=>{show('Inventory','Items')})
  await back().catch(()=>say('Ended gate','stays on a page that cannot load'));await p.waitForSelector('#expired:not([hidden])',{timeout:15000}).catch(()=>say('Ended gate','turns in circles, or does not say what to do'))
  await p.unroute('**/inventory',gone);await p.evaluate(()=>{show('Inventory','Items')});await items().catch(()=>say('Ended gate','does not come back'))
  // Something is typed: the page never loads again by itself.
  await p.evaluate(()=>{sessionStorage.removeItem('gate');window.same=true;typed=true});await p.route('**/inventory',gone);await p.evaluate(()=>{show('Inventory','Items')});await p.waitForSelector('#expired:not([hidden])').catch(()=>say('Ended gate','does not say that the sign-in ended'))
  if(!await p.evaluate(()=>window.same))say('Ended gate','throws away what was typed');await p.unroute('**/inventory',gone);await p.evaluate(()=>{typed=false;$('#expired').hidden=true})
  // An update takes some seconds. Nobody has to press anything.
  let asked=0;const restart=r=>++asked<3?(asked<2?r.abort():r.fulfill({status:502,contentType:'text/html',body:'<h1>Bad Gateway</h1>'})):r.continue()
  await p.route('**/inventory',restart);await p.evaluate(()=>{show('Inventory','Items')});await items().catch(()=>say('Restart','the list does not come back by itself'));if(asked<3)say('Restart','was not tried');await p.unroute('**/inventory',restart)
 }
 // A backup needs a recovery key that a person showed once. The page tells the next step and no other.
 for(const [width,height] of [[390,844],[1280,800]]){
  const wide=n=>p.evaluate(()=>document.documentElement.scrollWidth>innerWidth).then(x=>x&&say('Backup',n+' is wider than the window')),shot=n=>process.env.LOOK_SHOTS&&p.screenshot({path:process.env.LOOK_SHOTS+'/backup-'+n+'-'+width+'.png',fullPage:true})
  await p.setViewportSize({width,height});await p.evaluate(()=>show('Backup'))
  if(width===390){await p.locator('main button:text-is("Make a recovery key")').waitFor();if(await p.locator('main button:text-is("Download a backup")').count())say('Backup','offers a file without a key');await wide('the start');await shot('start');await p.click('main button:text-is("Make a recovery key")')}
  else{await p.locator('main button:text-is("Make a new key")').click();await p.locator('dialog[open] button:text-is("Continue")').click()}
  const key=await p.locator('main pre').innerText();if(!/^AGE-SECRET-KEY-1[A-Z0-9]{58}$/.test(key))say('Backup','shows no key');await wide('the key');await shot('key');await p.click('main button:text-is("I have kept it")')
  const field=p.locator('main label:has-text("Recovery key") input[type=password]');await field.waitFor();if((await p.locator('main').innerText()).includes(key))say('Backup','shows the key a second time')
  await field.fill('something');await p.click('main button:text-is("Check the key")');await p.waitForSelector('main >> text=This is no recovery key').catch(()=>say('Backup','takes a wrong key'));await field.fill(key);await p.click('main button:text-is("Check the key")')
  const go=p.locator('main button:text-is("Download a backup")');await go.waitFor();const [file]=await Promise.all([p.waitForEvent('download'),go.click()]);if(!/^rooksaga-.+\.tar\.age$/.test(file.suggestedFilename())||await file.failure())say('Backup','the file does not arrive')
  await p.evaluate(()=>show('Backup'));await p.waitForSelector('main li >> text=/entries/').catch(()=>say('Backup','does not note the file'));await wide('the page');await shot('ready')
  // Three kinds of file, each with its risk beside it. An open one asks first.
  const kind=w=>p.locator('main input[name="backup-way"][value="'+w+'"]'),lines=await p.locator('main .kinds small').allInnerTexts()
  if(lines.length!==3||!lines[0].includes('If you lose the key')||!lines[1].includes('can read your devices')||!lines[2].includes('get into your connected systems'))say('Backup','does not say the risk of each choice');if(!await kind('encrypted').isChecked())say('Backup','is not encrypted at first')
  for(const [way,word,after] of [['open','Passwords are left out','hold no passwords.'],['open-with-passwords','Whoever finds it can use them at once','hold the passwords.']]){
   const was=await p.locator('main input[name="backup-way"]:checked').inputValue(),box=p.locator('dialog[open]')
   await kind(way).click();await box.waitFor();if(!(await box.innerText()).includes(word))say('Backup','does not warn before '+way);await box.locator('button:text-is("Cancel")').click();if(!await kind(was).isChecked())say('Backup','Cancel changed the choice')
   await kind(way).click();await box.locator('button:text-is("Continue")').click();await p.waitForSelector('main >> text='+after);if(!await kind(way).isChecked())say('Backup',way+' is not kept');await wide(way);await shot(way)
  }
  await kind('encrypted').click();await p.waitForSelector('main >> text=New backups are encrypted.')
  // The automatic backup. Nothing is saved for a server that does not answer, and a wrong password is never shown again.
  const auto=p.locator('main section.card:has(h2:text-is("Automatic backup"))'),into=(n,v)=>auto.locator('label:has-text('+JSON.stringify(n)+') input').first().fill(v)
  await auto.locator('summary, button').filter({hasText:'Set up the automatic backup'}).click();await into('Server','127.0.0.1');await into('Share','keep');await into('Account','club');await into('Password','made-up-word');await into('Every day at','05:00')
  await wide('the target');await shot('target');await auto.locator('button:text-is("Test access")').click()
  await p.waitForFunction(()=>[...document.querySelectorAll('main section [role=status]')].some(x=>/answer|reach/.test(x.textContent))).catch(()=>say('Backup','does not say that the server gives no answer'))
  if((await auto.innerText()).includes('made-up-word'))say('Backup','shows the password');await shot('no-answer')
  await auto.locator('select').selectOption('nfs');if(await auto.locator('label:has-text("Password")').isVisible())say('Backup','asks for a password that NFS does not use')
  // How it looks when it runs, with a server that rests at night.
  const rest={kind:'smb',server:'store.example',share:'keep',folder:'rooksaga',account:'club',time:'02:00',zone:'Asia/Kolkata',on:true},day='2031-05-04T20:30:00Z'
  await p.route('**/settings/backup/target',r=>r.fulfill({json:{target:rest,made:{at:day,body:{bytes:5e6,kept:4,name:'rooksaga-1.tar.age'}},failed:null,next:day,rests:{name:'Store',times:'Daily 07:00-23:00 (Asia/Kolkata)'},clash:'Store is off at 02:00. 07:30 fits every day.',first:'05:00'}}))
  await p.evaluate(()=>show('Backup'));await auto.locator('button:text-is("Back up now")').waitFor();const says=await auto.innerText()
  if(!says.includes('\\\\store.example\\keep\\rooksaga')||!says.includes('02:00')||!says.includes('07:30 fits')||!says.includes('4 kept'))say('Backup','does not say where, when and what fits: '+says.slice(0,200))
  await wide('the running target');await shot('running');await p.unroute('**/settings/backup/target')
 }
 // Import and export: three functions share the page, and a file is only looked at until somebody accepts a record.
 await p.evaluate(()=>show('Settings','Import and export'));const files=p.locator('main button:text-is("Try astronomy example")');await files.waitFor().catch(()=>say('Import and export','has no place for a file'))
 if(await files.count()){await files.click();await p.waitForSelector('main >> text=/Preview only/').catch(()=>say('Import and export','shows no preview'));const heard=(await p.locator('main').innerText()).replace(/\s+/g,' ');if(!/Import a collection.*Review a migration.*to review.*Export reviewed inventory/.test(heard))say('Import and export','another order: '+heard.slice(0,300))}
 // How long history is kept: what goes is said before it is saved, and only Continue is a yes.
 for(const [width,height] of [[1280,800],[390,844]]){
  await p.setViewportSize({width,height});const sent=[];await p.route('**/settings/history/would?*',r=>r.fulfill({json:{parts:r.request().url().includes('logs=90')?{agent_call:{count:1200,oldest:'2025-01-02T07:10:00Z'}}:{}}}));await p.route('**/settings/history',r=>r.request().method()==='POST'?(sent.push(r.request().postDataJSON()),r.fulfill({json:{said:'Saved. What is older goes during the next day.'}})):r.continue())
  await p.evaluate(()=>show('History'));const logs=p.locator('main label:has-text("Logs") select');await logs.waitFor();await p.waitForSelector('main >> text=With this choice nothing goes now.');await p.waitForSelector('main >> text=The whole database takes');if(await logs.inputValue()!=='0')say('History','something is chosen already')
  await logs.selectOption('90');await p.waitForSelector('main >> text=/1.200 entries go: calls of assistants 1.200/').catch(()=>say('History','does not say what goes'));if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('History','is wider than the window');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/history-'+width+'.png',fullPage:true})
  await p.click('main button:text-is("Save")');const box=p.locator('dialog[open]');await box.waitFor();if(!(await box.innerText()).includes('cannot be undone')||sent.length)say('History','does not ask first');await box.locator('button:text-is("Cancel")').click();if(sent.length)say('History','Cancel saved it')
  await p.click('main button:text-is("Save")');await p.locator('dialog[open] button:text-is("Continue")').click();await p.waitForSelector('main >> text=Saved.');if(sent.length!==1||sent[0].logs!==90||sent[0].versions!==null)say('History','saves something else: '+JSON.stringify(sent));for(const u of ['**/settings/history/would?*','**/settings/history'])await p.unroute(u)
 }
 // What runs and what the automation asks for are two lines on the page of a CI, and an article shows lines for a settings file as such.
 for(const [w,h] of [[1280,900],[390,844]]){
  await p.setViewportSize({width:w,height:h});await p.evaluate(()=>show('My tasks'));await p.waitForSelector('h1')
  const seen=await p.evaluate(async()=>{
   const main=document.querySelector('main');main.replaceChildren()
   const box=add(main,'div'),d=await api('/inventory'),ref=Object.keys(d.item)[0];staticFacts.forget()
   const answer=await api('/inventory/dots/'+encodeURIComponent(ref)),fetched=window.fetch
   window.fetch=(url,o)=>String(url).includes('/inventory/dots/')?Promise.resolve(new Response(JSON.stringify({...answer,reading:false,versions:[{says:'Runs 3.4.1',by:'told by the application'},{says:'Should be 3.4.2',by:'says the automation, default of the role album'}]}),{headers:{'content-type':'application/json'}})):fetched(url,o)
   try{liveView(box,ref);await new Promise(r=>setTimeout(r,900))}finally{window.fetch=fetched;staticFacts.forget()}
   return [...box.querySelectorAll('article p')].map(x=>x.textContent)
  })
  for(const want of ['Runs 3.4.1 told by the application','Should be 3.4.2 says the automation, default of the role album'])if(!seen.includes(want))say('Version','does not say “'+want+'”: '+seen.join(' / '))
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Version','scrolls sideways at '+w)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/versions-'+w+'.png'})
 }
 // The page of an app names the articles about it, and such an article leads back to the app.
 for(const [w,h] of [[1280,900],[390,844]]){
  await p.setViewportSize({width:w,height:h});await p.evaluate(()=>show('App Store','loki'))
  const link=p.locator('main article:has(h3:text-is("Articles about this app")) details.article:has-text("See which version a container runs")');await link.waitFor({timeout:8000}).catch(()=>say('Article of an app','is not named on the page of the app'))
  await link.locator('summary').click();const full=link.locator('button:text-is("Open full article")');await full.waitFor()
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/app-article-'+w+'.png',fullPage:true})
  await full.click();await p.waitForSelector('article h2:text("See which version a container runs")')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Article of an app','scrolls sideways at '+w)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/article-'+w+'.png',fullPage:true})
  await p.getByRole('button',{name:/^Open the app/}).click();await link.waitFor({timeout:8000}).catch(()=>say('Article of an app','does not lead back to the app'))
 }
 // What is special about an app comes from its folder, and a page that asks for an ability lands at the app that has it.
 {const all=await p.evaluate(()=>api('/apps'));for(const a of all.apps)Object.assign(a,{installed:true,enabled:true,ready:true,endpoint:a.endpoint||'https://dome.example.org'})
  await p.route('**/apps',r=>r.fulfill({json:all}))
  for(const [w,h] of [[1280,900],[390,844]]){
   await p.setViewportSize({width:w,height:h})
   for(const [ask,title,field] of [['proxmox','Proxmox VE','Token secret'],['unifi','UniFi Network','Address of the console'],['snmp','','SNMP version'],['ansible','','repository'],['openrouter','OpenRouter','OpenRouter API key'],['node64','Node64','MCP key'],['logs.read','Loki','Address of the log server'],['dates.read','End dates of software',''],['names.read','Public names','']]){
    await p.evaluate(a=>show('App Store',a),ask);const main=p.locator('main'),there=await p.waitForFunction(([title,field])=>{const t=document.querySelector('main').innerText;return t.includes('Connection and settings')&&t.includes(title)&&t.toLowerCase().includes(field.toLowerCase())},[title,field],{timeout:8000}).catch(()=>null)
    if(!there)say('App Store','“'+ask+'” does not show '+(title||'the app')+' with '+(field||'its page')+' at '+w+': '+(await main.innerText()).slice(0,120))
    if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('App Store','“'+ask+'” scrolls sideways at '+w)
    const tight=await main.locator('.tools').evaluateAll(rows=>rows.some(row=>{const b=[...row.children].filter(e=>e.checkVisibility()).map(e=>e.getBoundingClientRect());return b.some((x,i)=>b.slice(i+1).some(y=>x.right>y.left-4&&y.right>x.left-4&&x.bottom>y.top-4&&y.bottom>x.top-4))}));if(tight)say('App Store','the buttons of “'+ask+'” touch each other at '+w)
   }
  }
  await p.unroute('**/apps')}
 // Questions about a new name: two answers, and the old name is on the second one.
 for(const [w,h] of [[1280,900],[390,844]]){
  await p.setViewportSize({width:w,height:h});await p.evaluate(()=>show('My tasks'));await p.waitForSelector('h1')
  const seen=await p.evaluate(async()=>{
   const main=document.querySelector('main'),box=add(main,'article','','decide'),base={id:'x',version:'x',by:'Sky network',on:null,values:[],doubt:'',how:'Recognised by its MAC address',keeps:'north-ap',item:'i',says:'It is the same thing either way.'},words=[]
   main.replaceChildren(box)
   for(const c of [{what:'renamed',question:'Sky network calls “north-ap” now “attic-ap”. Take the new name?',lines:[['Name','north-ap','attic-ap']]},{what:'other',question:'“Lamp” stands where “north-ap” was. Is it a new machine?',lines:[['Name',null,'Lamp']]},{what:'moved',item:undefined,question:'Is “attic-pi” the new name of “north-pi”?',lines:[['Name','north-pi','attic-pi']]}]){
    const el=add(box,'article');add(el,'h3',c.question);await decisionCard(el,{...base,...c},{task:'x',boss:true,done(){},first:c.what==='renamed'});words.push([...el.querySelectorAll('button')].map(b=>b.textContent).join(' | '))
   }
   return words
  })
  const want=['Take the new name | Keep “north-ap”','Yes, it is new | No, it is still “north-ap”','Yes, it is the new name | Change | I do not need it']
  if(seen.join('\n')!==want.join('\n'))say('New name','offers other answers: '+seen.join(' / '))
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('New name','scrolls sideways at '+w)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/only-renamed-'+w+'.png'})
 }
 // Where people open an application stands on its first page, as a link.
 await p.route('**/inventory/dots/*',r=>r.fulfill({json:{facts:[{attribute:'web_addresses',value:'album.example.org, https://rented.example.net/mail, javascript:alert(1), c.example.org, d.example.org, e.example.org, f.example.org',source:'Gate',how:'said so',state:'seen',last_seen:new Date().toISOString(),glance:0,recorded:false}],twin:{item:'x',name:'Sky Album on observatory/box'},connections:[],unread:[],demand:[]}}))
 for(const [width,height] of [[1440,900]]){
  await p.setViewportSize({width,height});await p.evaluate(async()=>{const d=await api('/inventory');staticFacts.forget();show('Map',{key:'item:'+Object.keys(d.item)[0]})});/* On the name: a number in the middle of the box leads elsewhere. */await p.locator('.box.centre').click({position:{x:60,y:20}})
  await p.locator('text=This looks like the same as “Sky Album on observatory/box”').first().waitFor().catch(()=>say('Details','does not point to the other record at '+width));if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/twin-'+width+'.png'})
  const link=p.locator('dd a[href="https://album.example.org"]').first();await link.waitFor().catch(()=>say('Details','does not show the web address at '+width));const all=await p.locator('dd a[target=_blank]').evaluateAll(x=>x.map(a=>a.getAttribute('href')));if(all.some(h=>!h.startsWith('https://'))||!all.includes('https://rented.example.net/mail')||!await p.locator('dd summary:text-is("2 more")').count())say('Details','writes the addresses wrongly: '+all.join(' '));if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/address-'+width+'.png'})
 }
 await p.unroute('**/inventory/dots/*');await p.evaluate(()=>staticFacts.forget())
 // Names that lead to a machine stand on the map too, although they are no boxes.
 await p.route('**/inventory/dots/*',r=>r.fulfill({json:{facts:[['domains','album.example.org'],['domains','a-rather-long-name-for-a-picture-album.example.org'],['local_names','album.test.example.org'],['memory_bytes',1]].map(([attribute,value])=>({attribute,value,source:'Gate',how:'said so',state:'seen',last_seen:new Date().toISOString(),glance:0,recorded:false})),connections:[],unread:[],demand:[]}}))
 for(const [width,height] of [[1440,900],[1280,800],[390,844]]){
  await p.setViewportSize({width,height});await p.evaluate(async()=>{staticFacts.forget();const d=await api('/inventory');show('Map',{key:'item:'+Object.keys(d.item)[0]})});const ways=p.locator('.ways summary');await ways.waitFor().catch(()=>say('Map','says nothing about names at '+width))
  if(!/^3 names lead to /.test(await ways.textContent()))say('Map','counts the names wrongly: '+await ways.textContent());await ways.click()
  if(!await p.locator('.ways li:text-is("album.example.org")').isVisible()||await p.locator('.ways dt').count()!==2)say('Map','does not list the names')
  if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('Map','the names are wider than the window at '+width);if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/ways-'+width+'.png'})
 }
 await p.unroute('**/inventory/dots/*');await p.evaluate(()=>staticFacts.forget())
 let wrote=0;const watch=r=>{if(r.method()==='POST')wrote++};p.on('request',watch)
 {
  await p.setViewportSize({width:1440,height:900});await p.evaluate(async()=>{const d=await api('/inventory'),used=Object.values(d.relation).find(r=>r.active);show('Map',{key:'item:'+used.subject})});await p.locator('.box.centre').waitFor()
  const at=()=>p.locator('.box.centre strong').innerText(),open=()=>p.evaluate(()=>document.querySelector('.detail.open h2')?.textContent||''),near=p.locator('.box[data-key]:not(.centre):visible').first(),began=await at(),next=await near.locator('strong').innerText(),there=name=>p.waitForFunction(n=>document.querySelector('.box.centre strong')?.textContent===n,name,{timeout:3000}).then(()=>1,()=>0)
  if(await p.evaluate(()=>document.querySelector('.layers').textContent.includes('Observation')))say('Map','draws applied evidence as a box')
  // In the middle of a box the link to its asset can stand, so the press goes to the corner.
  await near.click({position:{x:10,y:10}});if(!await there(next))say('Map','one tap does not walk to '+next)
  if(await open()!==next)say('Map','the details of '+next+' are not open')
  await p.goBack();if(!await there(began))say('Map','Back does not return to '+began)
  await near.evaluate(b=>(b.querySelector('.press')||b).focus());await p.keyboard.press('Enter');if(!await there(next))say('Map','Enter does not walk')
 }
 p.off('request',watch);if(wrote)say('Map','a tap wrote something')
 // A person types what runs on a machine. Known programs join at once, the unknown one gets its questions with the only service chosen.
 const corner='Play corner '+Date.now(),cornerId=await p.evaluate(async n=>{const d=await api('/inventory');return (await api('/inventory',{kind:'item',name:n,category:'Virtual machine',reason:'Games',revision:d.revision})).ref},corner)
 await p.evaluate(id=>show('Inventory','Items',id),cornerId);await p.click('main .itemhead button:text-is("More")');await p.click('main button:has-text("What is this for?")');const why=p.locator('dialog[open]');await why.locator('label:has-text("What else runs here?") input').fill('Sunshine, Lutris, Rocks & Comets');await why.locator('button:text-is("Add to the chain")').click()
 await why.locator('label:has-text("What do people use it for?") select').waitFor();if(await why.locator('label:has-text("What do people use it for?") select').inputValue()!=='games')say('What is this for?','the only service is not chosen for the unknown program')
 await why.locator('label:has-text("Which program here does it need?") select').selectOption('Lutris');await why.locator('button:text-is("Add to the chain")').click();await why.locator('button:text-is("Accept all 4"), button:text-is("Accept all 3")').click();await p.waitForSelector('main >> text=/relationships? (was|were) added/');await p.evaluate(()=>document.querySelector('dialog[open]')?.close())
 await p.setViewportSize({width:1280,height:860})
 let broken=true;await p.route('**/proposals',r=>broken?r.fulfill({status:500,contentType:'application/json',body:'{"detail":"The database does not answer."}'}):r.continue())
 await p.evaluate(()=>show('Proposals'));await p.waitForSelector('.failed >> text=The database does not answer.');if(!/\?$/.test(await p.textContent('.chip[data-kind=Proposals]')))say('Decisions','a failed kind looks empty');await p.route('**/inventory/successors',r=>r.fulfill({status:500,contentType:'application/json',body:'{"detail":"No"}'}));await p.evaluate(()=>show('Duplicates'));await p.waitForTimeout(700);if(!/\?$/.test(await p.textContent('.chip[data-kind=Duplicates]')))say('Decisions','a part that failed looks empty')
 await p.evaluate(()=>show('Proposals'));broken=false;await p.waitForSelector('.failed');await p.click('.failed >> text=Try again');await p.waitForSelector('text=No proposal is waiting.')
 await p.keyboard.press('/');await p.keyboard.type('rack host');await p.waitForSelector('#finder .item');await p.waitForTimeout(500);await p.keyboard.press('Enter');await want('Rack host lyra','Find anything')
 const pressed=await p.evaluate(async()=>{let n=0;const b=button(document.body,'Try',()=>{n++;return new Promise(r=>setTimeout(r,60))});b.click();b.click();await new Promise(r=>setTimeout(r,120));b.click();b.remove();return n})
 if(pressed!==2)say('Two quick presses','ran '+(pressed-1)+' times')
 await p.evaluate(()=>show('You'));await p.waitForTimeout(400)
 await p.selectOption('label:has-text("Day or night") select','night');await p.click('main .primary');await p.waitForTimeout(400);await p.reload({waitUntil:'networkidle'})
 if(await p.evaluate(()=>document.documentElement.dataset.look)!=='night')say('Night','was not kept')
 await p.evaluate(()=>{wear('');return profile?.person?.state==='linked'&&api('/me/preferences',{look:''})})
 await p.context().close();p=await open(b,'phone')
 await inFront(p,'phone')
 if(await p.locator('nav [data-area]:visible').count()!==5)say('Menu','does not show five areas on a phone');await p.click('nav [data-area=People]');await want('Users and groups','Menu on a phone')
 if(await p.evaluate(()=>document.querySelector('nav').classList.contains('open')))say('More on a phone','stays open')
 // A person shows the fixed key of the account, and it can be copied. A local account has none.
 const mine=p.locator('details.invbox:has(> summary:has-text("· you"))').first();await mine.locator('> summary').click();if((await mine.innerText()).includes('Fixed key'))say('A person on a phone','shows a key for a local account')
 const mark='5e'.repeat(32);await p.route('**/people/accounts',async r=>{const x=await r.fetch(),rows=await x.json();for(const a of rows)if(a.you)a.account='https://login.example.org/#'+mark;return r.fulfill({response:x,json:rows})})
 await p.evaluate(()=>show('Users and groups'));await mine.locator('> summary').click();const shown=await mine.innerText()
 if(!shown.includes('Fixed key of the account: 5e5e5e5e…5e5e')||!shown.includes('never by a name or an email address'))say('A person on a phone','does not show the key of the account')
 await mine.getByRole('button',{name:'Copy the key'}).click();await mine.getByRole('button',{name:/^(Copied|Select the key and copy it)$/}).waitFor()
 if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))say('A person on a phone','is wider than the screen')
 if(process.env.LOOK_SHOTS)await mine.screenshot({path:process.env.LOOK_SHOTS+'/person-390.png'})
 // An administrator chooses the account of somebody who has not signed in yet, from the list or by the key.
 const made=await p.evaluate(async()=>api('/directory',{kind:'user',name:'Dome Newcomer'}));let chose=null,list={provider:true,on:true,fits:true,problem:'',hint:'',at:'2026-01-02T07:10:00Z',accounts:[{key:'a1'.repeat(32),name:'Dome Newcomer',active:true,person:null},{key:'b2'.repeat(32),name:'Sky',active:true,person:'x'},{key:'c3'.repeat(32),name:'Old hand',active:false,person:null}]}
 await p.route('**/people/known',r=>r.fulfill({json:list}));await p.route('**/people/ahead',r=>{chose=r.request().postDataJSON();return r.fulfill({json:{state:'linked'}})});await p.evaluate(()=>{profile.mode='oidc'})
 for(const width of [390,1280]){
  await p.setViewportSize({width,height:844});await p.evaluate(()=>show('Users and groups'))
  const one=p.locator('details.invbox:has(> summary:text-is("Dome Newcomer"))');await one.locator('> summary').click();const field=one.locator('label:has-text("Account") select'),names=await field.locator('option').allTextContents()
  if(names.join()!=='Choose,Dome Newcomer')say('Account before the first sign-in '+width,'offers accounts that are taken or off: '+names)
  if(!(await one.innerText()).includes('still comes from the groups at the access provider'))say('Account before the first sign-in '+width,'does not say that it gives no role')
  for(const x of await p.evaluate(look))say('Account before the first sign-in '+width,x)
  if(process.env.LOOK_SHOTS)await one.screenshot({path:process.env.LOOK_SHOTS+'/ahead-'+width+'.png'})
  await field.selectOption('a1'.repeat(32));await one.locator('button:text-is("Connect this account")').click();await p.locator('dialog[open] button:text-is("Continue")').click();await p.locator('[role=status]:has-text("Dome Newcomer is connected to this account.")').waitFor()
  if(chose?.person!==made.id||chose.key!=='a1'.repeat(32))say('Account before the first sign-in '+width,'sends something else: '+JSON.stringify(chose));chose=null
 }
 list={...list,fits:false,accounts:[],hint:'Look at the subject mode.'};await p.evaluate(()=>show('Users and groups'));const other=p.locator('details.invbox:has(> summary:text-is("Dome Newcomer"))');await other.locator('> summary').click()
 if(await other.locator('label:has-text("Account") select').count()||!(await other.innerText()).includes('Look at the subject mode.'))say('Account before the first sign-in','offers keys that do not fit the sign-in')
 await other.locator('summary:text-is("Enter the key instead")').click();await other.getByLabel('Fixed key').fill('d4d4');await other.locator('button:text-is("Connect this key")').click();await p.locator('dialog[open] button:text-is("Continue")').click();await p.locator('[role=status]:has-text("is connected to this account.")').waitFor();if(chose?.key!=='d4d4')say('Account before the first sign-in','does not take a typed key')
 await p.unrouteAll({behavior:'wait'})
 await p.context().close()
}
// The page of a CI answers first, on a phone and on a desk, for a machine, a program, a service and a network device.
async function answers(b){
 const p=await open(b,'phone'),want=(ok,text)=>{if(!ok)say('Page of a CI',text)}
 const made=await p.evaluate(async()=>{
  let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref}
  const item=(name,category,reason,fields={})=>save({kind:'item',name,category,reason,fields}),link=(subject,name,target)=>save({kind:'relation',subject,name,target})
  const dome=await item('Dome computer','Host','ok',{address:'192.0.2.9',processor:'Eight cores',serial:'DX-1'}),box=await item('Music box','Virtual machine','Plays music in the club room',{address:'192.0.2.8',memory_bytes:4294967296}),player=await item('Star player','Application instance','Plays the music',{version:'3.1',web_addresses:'music.example.org'}),music=await item('Club music','Business service','Members listen to music'),hub=await item('Hall switch','Network device','As reported by a tool',{model:'SW 8',address:'192.0.2.7'})
  await link(box,'runs-on',dome);await link(player,'runs-on',box);await link(music,'depends-on',player);return {dome,box,player,music,hub}
 })
 const order=()=>p.evaluate(()=>[...document.querySelectorAll('.answers h2')].filter(e=>e.checkVisibility()).sort((a,b)=>a.getBoundingClientRect().top-b.getBoundingClientRect().top).map(e=>e.textContent.replace(/ · .*/,'')).join(', '))
 const visit=async id=>{await p.evaluate(id=>show('Inventory','Items',id),id);await p.locator('.answers .hang.me').waitFor();await p.locator('.answers .gap').first().waitFor()}
 for(const [width,height] of [[390,844],[1280,900],[320,640]]){
  await p.setViewportSize({width,height})
  for(const [name,id] of Object.entries(made)){
   await visit(id);for(const x of await p.evaluate(look))say('Page of a CI · '+name+' at '+width,x)
   if(process.env.LOOK_SHOTS&&width!==320)await p.screenshot({path:process.env.LOOK_SHOTS+'/answers-'+name+'-'+width+'.png',fullPage:true})
   if(width===390){want((await order()).startsWith('Right now, Impact'),name+' does not answer first: '+await order());want(await p.locator('.answers .hang').first().evaluate(e=>e.getBoundingClientRect().bottom<innerHeight-70),name+' shows the impact only after scrolling')}
  }
 }
 await p.setViewportSize({width:390,height:844})
 const facts=()=>p.locator('.answers dt:visible').allInnerTexts(),gaps=()=>p.locator('.answers .gap').allInnerTexts()
 await visit(made.dome);want((await facts()).join()==='Address,Processor','a machine leads with '+await facts());want(!(await p.locator('.itemhead').innerText()).includes('ok'),'shows a purpose that says nothing');want((await gaps()).length===4,'the machine misses '+(await gaps()).length+' answers')
 // Each button opens the field that closes the line, and the line is gone afterwards.
 await p.click('.gap button:text-is("Write it")');want(await p.evaluate(()=>document.activeElement.closest('label')?.textContent.startsWith('Purpose')),'the button for the purpose leads somewhere else')
 await p.locator('dialog[open] label:has-text("Purpose") input').fill('Opens and turns the dome');await p.click('dialog[open] button:text-is("Save CI")');await p.locator('.itemhead .lead:text-is("Opens and turns the dome")').waitFor();await p.locator('.answers .gap').first().waitFor();want((await gaps()).length===3,'the answer about the purpose does not close its line')
 // Who chooses themselves is not asked: the button saves, and there is no word to write.
 await p.route('**/handover/choices*',r=>r.fulfill({json:[{id:'me',name:'Guide',kind:'person',me:true},{id:'kim',name:'Kim',kind:'person',me:false}]}));await p.click('.gap:has-text("Who looks after it") button');const whom=p.locator('.gap form select'),press=()=>p.locator('.gap form button').innerText();await whom.waitFor()
 await whom.selectOption('me');want(await press()==='Save'&&!await p.locator('.gap form label:has-text("A word to them")').isVisible(),'asks a person who chose themselves');await whom.selectOption('kim');want(await press()==='Ask','does not ask somebody else');await p.unroute('**/handover/choices*')
 await p.click('.gap:has-text("Its backup")>button');await p.locator('h1:has-text("Backups")').waitFor()
 await visit(made.player);want(await p.locator('.itemhead a.primary:text-is("Open music.example.org")').count()===1&&await p.locator('main .primary:visible').count()===1,'a program does not offer to open it');want(!(await gaps()).join().includes('Where it stands'),'asks a program for a place');want(!(await gaps()).join().includes('copied'),'asks a program for a copy of its own')
 await visit(made.music);want(await p.locator('.itemhead a.primary:text-is("Open music.example.org")').count()===1,'a service does not lead to its program');want(/Star player[\s\S]*Music box[\s\S]*Dome computer/.test(await p.locator('.chain').innerText()),'does not go down to the machine')
 await visit(made.hub);want((await facts()).join()==='Address,Model','a network device leads with '+await facts());want((await gaps()).join().includes('What it is for'),'takes the words of a tool for a purpose')
 // Nobody watches a service itself. What it needs says how it probably is, and the page never claims more.
 const near=(k,name,state='working',says='Running')=>({item:made[k],name,how:'it needs this',needed:true,state,says,since:null,readings:{},notes:[],messages:[],settled:[],by:''})
 for(const [says,state,rows] of [['Should work','working',[near('box','Music box'),near('dome','Dome computer')]],['Probably does not work','problem',[near('box','Music box','off','Switched off')]]]){
  await p.route('**/inventory/live/'+made.music,r=>r.fulfill({json:{sources:[{provider:'proxmox',connection:'',title:'Club machines',slow:0}],seconds:30}}))
  await p.route('**/inventory/live/'+made.music+'/proxmox*',r=>r.fulfill({json:{provider:'proxmox',connection:'',title:'Club machines',at:new Date().toISOString(),error:'',item:null,hint:'',around:rows}}))
  await p.route('**/inventory/concluded/'+made.music,r=>r.fulfill({json:{state,says,why:'What it stands on: Music box.',parts:[{item:made.box,name:'Music box'}],sure:'inferred'}}))
  await visit(made.music);await p.locator('.answers .big:has(.sign[data-sure]):text-is('+JSON.stringify(says)+')').waitFor({timeout:8000}).catch(()=>want(false,'does not say “'+says+'”'))
  const now=await p.locator('.answers .live').first().innerText().catch(()=>p.locator('.answers').innerText());want(now.includes('Concluded')&&now.includes('Music box')&&!/\bWorks\b/.test(now),'does not mark a conclusion: '+now.slice(0,160))
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/answers-'+state+'.png',fullPage:true})
  await p.unrouteAll()
 }
 // A tool that does not answer says so, and the button beside it stands apart and asks again.
 let asked=0;await p.route('**/inventory/live/'+made.music,r=>r.fulfill({json:{sources:[{provider:'proxmox',connection:'',title:'Club machines',slow:0}],seconds:30}}))
 await p.route('**/inventory/live/'+made.music+'/proxmox*',r=>{asked++;return r.fulfill({json:{provider:'proxmox',connection:'',title:'Club machines',at:new Date().toISOString(),error:'Club machines · No answer.',item:null,hint:'',around:[]}})})
 await visit(made.music);const broken=p.locator('.live .failed'),again=broken.locator('button:text-is("Try again")');await again.waitFor({timeout:8000}).catch(()=>want(false,'does not say that a tool gave no answer'))
 const space=await broken.evaluate(el=>{const [a,b]=[...el.children].map(x=>x.getBoundingClientRect());return Math.max(b.left-a.right,b.top-a.bottom)});want(space>=8,'“Try again” is glued to its sentence: '+space);const before=asked;await again.click();await p.waitForTimeout(300);want(asked===before+1,'“Try again” does not ask again')
 if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/try-again.png'});await p.unrouteAll()
 await visit(made.hub)
 // Nothing is lost: what stood on the page is one press away.
 for(const [title,inside] of [['All facts','Address'],['Relationships','Nothing is connected yet'],['Knowledge',''],['Assets and contracts','Components'],['Lifecycle and care','production'],['Backups',''],['Sources and history','']]){const f=p.locator('.folds>details:has(>summary:has-text('+JSON.stringify(title)+'))');await f.locator('summary').first().click();want(await f.count()===1&&(await f.innerText()).includes(inside),title+' is missing or empty')}
 await p.click('.itemhead button:text-is("More")');want(await p.locator('.itemhead button:text-is("Ideas or thanks")').isVisible(),'Ideas or thanks is missing behind More');want(await p.locator('button:text-is("Show on the map")').count()===1,'has not one way to the map')
 // What a card loads later stands in this card, and in no other one below it.
 await visit(made.box);await p.locator('.folds>details:has(>summary:has-text("Backups")) button:text-is("All backups")').waitFor({state:'attached',timeout:8000}).catch(()=>want(false,'the way to all backups is not in the card Backups'));await visit(made.hub)
 // The map opens at this CI with one press, and Back returns to it.
 await p.click('.hit .headed button:text-is("Show on the map")');await p.locator('.walk [data-item="'+made.hub+'"],.layers .box.centre').first().waitFor();want((await p.evaluate(()=>location.hash)).startsWith('#map=item:'+made.hub),'the map does not open at this CI');await p.goBack();await p.locator('.hit').waitFor()
 // Where it stands comes from the machine below. It is said once, with a way there, and changed there.
 await p.evaluate(async({dome})=>{const save=async body=>(await api('/inventory',{reason:'Checked',...body,revision:(await api('/inventory')).revision})).ref
  const hall=await save({kind:'place',name:'Music hall',parent:''}),d=(await api('/inventory')).item[dome];await save({kind:'item',ref:dome,name:d.name,category:d.category,place:hall,fields:d.fields,reason:d.reason})
  const part=await save({kind:'item',name:'Dome lamp',category:'Hardware component'});await save({kind:'relation',subject:part,name:'part-of',target:dome});window.lampId=part},made)
 await visit(made.box);const spot=p.locator('.answers .facts>div:has(dt:text-is("Location"))');want(/Music hall\s*through Dome computer/.test(await spot.innerText()),'does not say from where the location is known: '+await spot.innerText())
 want(!(await p.locator('.itemhead').innerText()).includes('Music hall'),'says the location twice');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/stands-390.png',fullPage:true})
 const place=p.locator('dialog[open] label:has-text("Location") select'),edit=async()=>{await p.locator('.itemhead button:text-is("Change")').click();const fold=p.locator('dialog[open] details:has(label:has-text("Location"))').first();if(await fold.count()&&!await fold.evaluate(d=>d.open))await fold.locator('summary').first().click();await place.waitFor()}
 await edit();want(await place.isDisabled()&&(await p.locator('dialog[open]').innerText()).includes('It runs on Dome computer, so it stands where Dome computer stands.'),'lets a machine on a host move by itself');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/stands-edit.png'})
 await p.keyboard.press('Escape');await spot.getByRole('button',{name:'Dome computer'}).click();await p.locator('main>h1:text-is("Dome computer")').waitFor()
 await visit(await p.evaluate(()=>window.lampId));await edit();want(!await place.isDisabled()&&await place.locator('option').first().innerText()==='Where Dome computer stands'&&await place.inputValue()==='','a part cannot follow the whole, or not stand elsewhere');await p.keyboard.press('Escape')
 // Many of one kind are one line, and each is still there.
 await p.evaluate(async dome=>{for(let n=1;n<7;n++){const {revision}=await api('/inventory'),r=await api('/inventory',{kind:'item',name:'Star box '+n,category:'Virtual machine',reason:'Checked',revision});await api('/inventory',{kind:'relation',subject:r.ref,name:'runs-on',target:dome,reason:'Checked',revision:(await api('/inventory')).revision})}},made.dome)
 await visit(made.dome);const many=p.locator('.hang.many details:has-text("Machines · 7")');await many.locator('summary').click();await many.locator('.item').nth(6).waitFor();want(await many.locator('.item').count()===7,'does not show all machines behind one line')
 await p.context().close()
}
// A list of tasks follows what happens elsewhere, but never while a person writes in it.
async function comeBack(b){
 const p=await open(b,'phone'),want=(ok,text)=>{if(!ok)say('My tasks',text)}
 const task=n=>({key:'t'+n,version:'1',kind:'connection',title:'Lamp '+n+' waits',ask:'Look at it.',since:'2026-01-02',mine:true,later:false,overdue:false,services:0,why:'Test'});let list=[task(1),task(2)]
 await p.route('**/tasks',r=>r.fulfill({json:{tasks:list,person:{name:'Robin'},manager:true,can_write:true,lately:[]}}))
 const back=async()=>{await p.evaluate(()=>{freshTasks.left=0;document.dispatchEvent(new Event('visibilitychange'))});await p.waitForTimeout(500)},text=()=>p.locator('main').innerText()
 await p.evaluate(()=>show('My tasks'));await p.getByText('Lamp 2 waits').first().waitFor()
 await p.evaluate(()=>{window.same=document.querySelector('main article')});await back();want(await p.evaluate(()=>window.same?.isConnected),'draws a list again that did not change')
 list=[task(2)];await back();want(!(await text()).includes('Lamp 1 waits')&&(await text()).includes('Lamp 2 waits'),'still shows a task that was done elsewhere')
 await p.evaluate(()=>{const box=document.createElement('input');box.id='begun';[...document.querySelectorAll('main article')].find(a=>a.checkVisibility()&&a.textContent.includes('Lamp 2')).append(box)});await p.fill('#begun','half a word');list=[task(3)];await back()
 want(await p.locator('#begun').inputValue().catch(()=>'')==='half a word','redraws a form that somebody has begun')
 want(await p.getByText('The list changed meanwhile.').count()===1,'does not say that there is a new list');await back();want(await p.getByText('The list changed meanwhile.').count()===1,'says it twice')
 for(const x of await p.evaluate(look))say('My tasks, changed meanwhile',x)
 if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/tasks-changed.png'})
 await p.getByRole('button',{name:'Show the new list'}).click();await p.getByText('Lamp 3 waits').first().waitFor();want(!(await text()).includes('meanwhile'),'keeps the line about the new list')
 await p.context().close()
}
// Two records of one thing: a person sees what moves, chooses which one stays, and joins them with one press.
async function joining(b){
 const p=await open(b,'phone'),want=(ok,text)=>{if(!ok)say('Written down twice',text)}
 await p.evaluate(async()=>{const add=async v=>{const d=await api('/inventory');return (await api('/inventory',{reason:'Test',revision:d.revision,...v})).ref}
  const box=await add({kind:'item',name:'Join box',category:'Host'}),one=await add({kind:'item',name:'Star diary on Join box',category:'Application instance',fields:{version:'2'}}),two=await add({kind:'item',name:'Star diary',category:'Application',fields:{version:'1',domains:'diary.example.org'}})
  for(const s of [one,two])await add({kind:'relation',subject:s,name:'runs on',target:box});await add({kind:'relation',subject:await add({kind:'item',name:'Night notes',category:'Business service'}),name:'depends on',target:one})})
 await p.evaluate(()=>show('Duplicates'));const card=p.locator('article:has(h3:has-text("Star diary"))'),text=()=>card.innerText();await card.waitFor()
 want(/Star diary on Join box · stays/.test(await text())&&/Web address diary\.example\.org/.test(await text()),'does not say what moves: '+(await text()).slice(0,300))
 for(const x of await p.evaluate(look))say('Written down twice',x);if(process.env.LOOK_SHOTS)await card.screenshot({path:process.env.LOOK_SHOTS+'/join-390.png'})
 await card.getByLabel('Which one stays?').selectOption({label:'Star diary'});want(/Star diary · stays/.test(await text())&&await card.getByRole('button',{name:'Join them, keep Star diary',exact:true}).count()===1,'cannot be turned round')
 await card.getByLabel('Which one stays?').selectOption('0');await card.getByLabel('Version').selectOption('version');await card.getByRole('button',{name:'Join them, keep Star diary on Join box'}).click();await p.getByText('Joined. “Star diary on Join box” stays').waitFor()
 const got=await p.evaluate(async()=>Object.values((await api('/inventory')).item).find(i=>i.name==='Star diary on Join box').fields);want(got.version==='1'&&got.web_addresses==='diary.example.org'&&!got.domains,'loses a value: '+JSON.stringify(got))
 await p.context().close()
}
// The first page shows what needs somebody, and nothing else.
async function firstPage(b){
 const p=await open(b,'desk')
 // The question who repairs is a task, and it is answered on its card. The first page has no form for it.
 let rules=null;const other=t=>t.kind!=='repairs',asked={key:'repairs',version:'1',kind:'repairs',title:'Who repairs when nobody was chosen?',ask:'An incident goes there.',since:null,overdue:false,for:'Administrators',why:'Only an administrator can save the rules',mine:true,shared:false,services:0,stays:true,page:'My tasks',taken:null,later:null}
 await p.route('**/tasks',async r=>{try{const d=await (await r.fetch()).json();d.tasks=[...d.tasks.filter(other),...(rules?[]:[asked])];await r.fulfill({json:d})}catch{/* The page counts tasks by itself, also when this part is over. */}})
 await p.route('**/assign',r=>r.request().method()==='POST'?(rules=r.request().postDataJSON(),r.fulfill({json:{saved:true}})):r.fulfill({json:{revision:0,first:null,lines:[],rest:{category:null,place:null,party:null},parties:[{id:'1',name:'Robin',kind:'user'}]}}))
 await p.evaluate(()=>show('My tasks'));const asks=p.locator('main article:has(h2:text-is("Who repairs when nobody was chosen?"))'),answer=asks.locator('label:has-text("Who repairs") select');await answer.waitFor();if(!await asks.locator('button:text-is("Save")').isDisabled())say('Who repairs','can be saved without an answer')
 await answer.selectOption('nobody');await asks.locator('button:text-is("Save")').click();await p.locator('text=Saved. You find it under Settings, Rules.').waitFor();if(await asks.count())say('Who repairs','asks again after the answer')
 if(rules?.rest?.party!==null||!Array.isArray(rules.lines))say('Who repairs','saves something else: '+JSON.stringify(rules))
 await p.evaluate(()=>show('Overview'));await p.locator('h2:text-is("Recent changes")').waitFor();if(await p.locator('main select').count())say('First page','asks a question that is a task');await p.unroute('**/assign');await p.unroute('**/tasks')
 // Sources: what failed, was never read or waits for a decision stands there. All others are one closed line.
 const app=(n,more={})=>({type:'app',provider:'node64',connection:'north '+n,at:'2026-12-20T09:23:00Z',outcome:'complete',problem:'',waiting:0,missing:0,added:0,...more}),list={type:'import',name:'Star club list',at:'2026-12-20T09:23:00Z',records:2}
 for(const [rows,open,line] of [[[app(1),app(2,{outcome:'failed',problem:'No answer'}),...[3,4,5,6,7,8,9].map(n=>app(n)),list],['north 2'],'9 others are fine'],[[app(1,{at:null,outcome:null}),app(2,{missing:1}),app(3,{waiting:1}),app(4)],['north 1','north 2','north 3'],'1 other is fine'],[[app(1),app(2),list],[],'All 3 are fine'],[[app(1,{outcome:'failed',problem:'No answer'})],['north 1'],'']]){
  await p.route('**/overview?view=*',async r=>{const d=await (await r.fetch()).json();r.fulfill({json:{...d,sources:{total:rows.length,rows}}})});await p.evaluate(()=>show('Overview'));const box=p.locator('section:has(>h2:text-is("Sources"))');await box.waitFor()
  const seen=await box.locator('.item:visible').allInnerTexts(),closed=await box.locator('summary').allInnerTexts();if(seen.length!==open.length||!open.every((n,i)=>seen[i].includes(n))||closed.join()!==line)say('Sources on Today','shows '+JSON.stringify([seen,closed]))
  if(line){await box.locator('summary').click();if(await box.locator('.item:visible').count()!==rows.length)say('Sources on Today','leaves one out')}
  await p.unroute('**/overview?view=*')
 }
 await p.context().close()
}
// The mail records stand on the CI with the mail domains, and on no other one. The side to repair is named.
async function mailCard(b){
 for(const kind of ['phone','desk']){
  const p=await open(b,kind),want=(ok,text)=>{if(!ok)say('Mail records · '+kind,text)}
  const [mail,other]=await p.evaluate(async()=>{const made=[];for(const name of ['Club mail','Club hall'])made.push((await api('/inventory',{kind:'item',name:name+' '+Math.random().toString(36).slice(2,7),category:'Service',reason:'Checked',revision:(await api('/inventory')).revision})).ref);return made})
  const row=(shown,more={})=>({name:shown,shown,items:[mail],on:'2026-12-20',stale:false,mx:['mx.post.example.net'],spf:1,dmarc:'reject',missing:[],refused:[],believed:[],by:'Club post',says:{mx:true,spf:true,dkim:true},...more})
  let d={on:true,may:true,rows:[row('books.example.org'),row('star.example.org'),row('moon.example.org',{dmarc:'',refused:['mx','spf'],says:{mx:false,spf:false,dkim:true}}),row('sun.example.org',{mx:[],missing:['mx'],believed:['mx']}),row('new.example.org',{on:null})]},posted=0
  await p.route('**/mail-records/'+mail,r=>{if(r.request().method()==='POST'){posted++;d={...d,rows:[row('books.example.org')]}}r.fulfill({json:d})})
  const card=p.locator('.folds>details:has(>summary:has-text("Mail records")):visible'),visit=async id=>{await p.evaluate(id=>show('Inventory','Items',id),id);await p.locator('.folds>details:has(>summary:has-text("Outages"))').first().waitFor()}
  await visit(mail);await card.waitFor();want((await card.locator('summary').innerText()).includes('2 need a look'),'does not say how many: '+await card.locator('summary').innerText())
  await card.locator('summary').click();const text=await card.innerText()
  want(text.indexOf('moon.example.org')<text.indexOf('books.example.org, star.example.org'),'does not show first what needs a look, or repeats what two domains share')
  for(const part of ['Mail arrives at mx.post.example.net · SPF is there · DMARC: forged mail is refused','Club post does not accept MX and SPF, although public DNS has them.','No MX, so no mail arrives','Club post still calls MX in order','No DMARC','Public DNS has not answered yet.'])want(text.includes(part),'does not say “'+part+'”')
  for(const x of await p.evaluate(look))say('Mail records · '+kind,x);if(process.env.LOOK_SHOTS)await card.screenshot({path:process.env.LOOK_SHOTS+'/mail-'+kind+'.png'})
  await card.locator('button:text-is("Check again")').click();await card.locator('text=Checked just now.').waitFor();want(posted===1&&!(await card.innerText()).includes('moon.example.org')&&await card.locator('button:text-is("Check again")').count()===1,'does not show the new answer')
  d={on:false,may:false,rows:[row('books.example.org',{on:null})]};await visit(other);await p.waitForTimeout(400);want(!await card.count(),'stands on a CI without a mail domain');await visit(mail);await card.waitFor();await card.locator('summary').click();want((await card.innerText()).includes('Switch on “Public names”')&&!await card.locator('button').count(),'does not say what is missing, or offers a question to somebody who may not ask')
  await p.context().close()
 }
}
// An account is connected, and its contract is not clear: one question on a card, with the likely one chosen.
async function whichContract(b){
 const p=await open(b,'phone');let sent=[],waits=true
 const asked=contracts=>({key:'mail:zohomail:club',version:'1',kind:'mail',title:'Which contract pays for Zoho Mail · club?',ask:'It then stands on its page.',since:null,overdue:false,for:'Administrators',why:'Only an administrator sees what is paid',mine:true,shared:true,services:0,stays:true,taken:null,later:null,source:'zohomail',connection:'club',account:'Zoho Mail · club',contracts})
 const card=async contracts=>{waits=true;sent=[];await p.unroute('**/tasks').catch(()=>{});await p.route('**/tasks',async r=>{try{const d=await (await r.fetch()).json();d.tasks=waits?[asked(contracts)]:[];await r.fulfill({json:d})}catch{/* The page counts by itself. */}});await p.evaluate(()=>show('My tasks'));const c=p.locator('main article:has(h2:has-text("Which contract pays"))');await c.waitFor();return c}
 for(const path of ['**/owned/contracts/*/account','**/tasks/mail'])await p.route(path,r=>{sent.push([new URL(r.request().url()).pathname,r.request().postDataJSON()]);waits=false;r.fulfill({json:{saved:true}})})
 const two=[{record:'r1',name:'Mailboxes',fits:true},{record:'r2',name:'Dome insurance',fits:false}]
 let c=await card(two);if(await c.locator('select').first().inputValue()!=='r1')say('Which contract','does not choose the likely one');for(const x of await p.evaluate(look))say('Which contract',x)
 await c.locator('button:text-is("Save")').click();await p.locator('text=Its page shows what Zoho Mail · club says.').waitFor();if(JSON.stringify(sent)!==JSON.stringify([['/owned/contracts/r1/account',{source:'zohomail',connection:'club',on:true}]]))say('Which contract','saves something else: '+JSON.stringify(sent))
 c=await card(two.map(x=>({...x,fits:false})));if(!await c.locator('button:text-is("Save")').isDisabled())say('Which contract','can be saved without a choice');await c.locator('select').first().selectOption('r2');if(await c.locator('button:text-is("Save")').isDisabled())say('Which contract','a choice cannot be saved')
 await c.locator('button:text-is("No contract pays for it")').click();await p.locator('text=You are not asked about this again.').waitFor();if(sent[0]?.[0]!=='/tasks/mail'||sent[0][1].key!=='mail:zohomail:club')say('Which contract','a no goes elsewhere: '+JSON.stringify(sent))
 c=await card([]);if(!await c.locator('button:text-is("Write down the contract")').count()||await c.locator('button:text-is("Save")').count())say('Which contract','offers a choice without a contract')
 await p.context().close()
}
// One sign for each state: the same shape and colour in a list, in a line of the legend, on a box of the map and in the chain of a CI.
async function oneSign(b){
 for(const kind of ['desk','night']){
  const p=await open(b,kind),drawn=await p.evaluate(()=>{
   const room=add(document.querySelector('main'),'div'),how={}
   const of=(el,pseudo)=>{const s=getComputedStyle(el,pseudo),line=s.borderTopWidth!=='0px';return [s.borderTopLeftRadius,s.clipPath,line?s.borderTopStyle+' '+s.borderTopColor:'no line',line&&s.borderTopStyle==='dotted'||s.borderTopColor!==s.backgroundColor&&line?'open':s.backgroundImage==='none'?s.backgroundColor:'dashed'].join(' | ')}
   for(const [state,sure] of [['working',0],['working',1],['warning',0],['warning',1],['problem',0],['problem',1],['off',0],['unknown',0],['unknown',1]]){
    const put=c=>{const el=add(room,'div','',c);el.dataset.state=state;el.toggleAttribute('data-sure',!!sure);return el},line=add(room,'p','Word'),large=add(room,'p','Word','big');sign(line,state,sure);sign(large,state,sure);const hang=put('hang');add(hang,'i')
    how[state+(sure?' concluded':'')]=[of(line.firstChild),of(large.firstChild),of(put('hop'),'::before'),of(put('box hop'),'::before'),of(hang.firstChild)]
   }
   const own=new Set(['working','warning','problem','off'].flatMap(state=>[0,1].map(sure=>{const el=add(room,'div','','hang me');el.dataset.state=state;el.toggleAttribute('data-sure',!!sure);return of(add(el,'i')).replace(/ (dotted|solid) /,' ')})));if(own.size!==1)how['the CI itself']=[...own]
   room.remove();return how})
  for(const [state,all] of Object.entries(drawn))if(new Set(all).size!==1)say('Signs · '+kind,state+' is drawn in different ways: '+[...new Set(all)].join(' and '))
  const kinds=Object.entries(drawn).filter(([s])=>!s.startsWith('unknown')).map(([,all])=>all[0]);if(new Set(kinds).size!==kinds.length)say('Signs · '+kind,'two states look the same: '+JSON.stringify(drawn))
  if(drawn['unknown concluded'][0]!==drawn.unknown[0])say('Signs · '+kind,'what is not known has a second sign that nothing explains')
  const shape=s=>drawn[s][0].split(' | ').slice(0,2).join();if(new Set(['working','warning','problem'].map(shape)).size!==3)say('Signs · '+kind,'only the colour tells two states apart')
  await p.context().close()
 }
}
// The map starts with what matters, is a line on a phone and a drawing on a wide desk, and says how things are.
async function walk(b){
 const p=await open(b,'phone'),want=(ok,text)=>{if(!ok)say('Map',text)};let read=0,wrote=0
 const id=await p.evaluate(async()=>{
  let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref}
  const item=(name,category)=>save({kind:'item',name,category}),link=(subject,name,target)=>save({kind:'relation',subject,name,target})
  const dome=await item('Walk dome','Host'),box=await item('Walk box','Virtual machine'),app=await item('Walk album','Application instance'),club=await item('Walk pictures','Business service'),gate=await item('Walk gate','Network device'),spare=await item('Walk spare','Virtual machine'),net=await item('Walk net','Technical service')
  await link(net,'routes-to',gate)
  await link(box,'runs-on',dome);await link(spare,'runs-on',dome);await link(app,'runs-on',box);await link(club,'depends-on',app);await link(gate,'routes-to',app);await save({kind:'item',ref:app,name:'Walk album',category:'Application instance',fields:{web_addresses:'walk.example.org, xn--mne-ula.example.org, https://walk.example.net/a, b.walk.example.org, c.walk.example.org, d.walk.example.org, e.walk.example.org, javascript:alert(1)'}});const device=await api('/owned/assets',{name:'Walk computer 1',kind:'Computer',maker:'Walkmaker',model:'Model Seven Workstation'});await api('/owned/assets/'+device.record+'/use',{use:0,item:dome,since:new Date().toISOString().slice(0,10)});return {dome,box,app,club,gate,spare}
 })
 // One answer in large words. Nobody said when the pictures are used, so it is never a yes.
 await p.evaluate(x=>show('Inventory','Items',x),id.dome);await p.locator('main button:text-is("Can I restart it?")').click();await p.locator('.verdict .answer').waitFor()
 // A time is written for a person in both forms in which the server sends it, and only the filter in use carries the sign for taking it away.
 want(await p.evaluate(()=>{const [z,plus]=['Z','+00:00'].map(e=>measure.words('2030-03-03T05:00:00'+e));return z===plus&&!/T05/.test(z)}),'writes a raw time');want(await p.locator('.when .chip').evaluateAll(all=>all.length>1&&all.every(b=>getComputedStyle(b,'::after').content==='none')),'has a sign for taking a time away')
 want(await p.locator('.verdict .answer').innerText()==='Ask first'&&(await p.locator('.verdict').innerText()).includes('Walk pictures'),'says yes although nobody said when it is used');want(await p.locator('main h1').innerText()==='Can I restart Walk dome?','has the wrong title on the restart page')
 want(!await p.locator('.verdict button.primary').count(),'offers to plan before a time is chosen');for(const x of await p.evaluate(look))say('Restart',x)
 await p.evaluate(x=>show('Inventory','Items',x),id.club);await p.locator('main h1:text-is("Walk pictures")').waitFor();want(!await p.locator('main button:text-is("Can I restart it?")').count(),'offers to restart a service')
 // Who may use a service: nobody knows it, then a person writes it down, then a sign-in says it as well. Before a restart the same names stand there.
 const use=p.locator('.answers>section:has(h2:text-is("Who may use it"))');await use.locator('text=Nobody wrote down yet who may use it.').waitFor();await use.locator('button:text-is("Write it down")').click()
 const sheet=p.locator('dialog.sheet[open]');for(const x of await p.evaluate(look))if(!/main buttons/.test(x))say('Who may use it · form',x);await sheet.locator('select').first().selectOption('everyone');await sheet.locator('button:text-is("Save")').click();await use.locator('strong:text-is("Everyone here")').waitFor();want(/entered by/.test(await use.innerText()),'does not say who wrote down who may use it')
 await p.route('**/may-use/'+id.club,async r=>{const x=await r.fetch(),m=await x.json(),one={item:id.app,through:'Walk album rehearsal',people:0,more:false,everyone:false,groups:[],source:'Club sign-in',at:'2030-01-02T07:10:00Z'};m.own.read=[{...one,groups:['Observers of the northern hemisphere and their guests'],people:1},{...one,through:'Walk chat',more:true},{...one,through:'Walk lamp',everyone:true}];return r.fulfill({response:x,json:m})})
 await p.evaluate(x=>{show('Today');show('Inventory','Items',x)},id.club);await use.locator('text=through Walk album rehearsal, read from the sign-in').first().waitFor()
 for(const t of ['1 person directly','More rules apply at the sign-in','Everyone who can sign in','Everyone here'])want(await use.locator('strong:text-is('+JSON.stringify(t)+')').count()===1,'does not say: '+t);want(!/\buses\b/.test(await use.innerText()),'claims that somebody uses it');for(const x of await p.evaluate(look))say('Who may use it',x);await p.unroute('**/may-use/'+id.club)
 await p.evaluate(x=>show('Restart',x),id.dome);await p.locator('.answers h3:text-is("Who may be affected")').waitFor();want(await p.locator('.answers strong:text-is("Everyone here")').count()===1,'does not say before a restart who may be affected');for(const x of await p.evaluate(look))say('Restart · who may be affected',x)
 // The template for what people get, with its hint, and nothing is published by it.
 await p.evaluate(x=>show('Inventory','Items',x),id.club);await use.locator('button:text-is("Write what people get")').click();await p.locator('text=Do not name the groups that may use it.').waitFor();want(await p.evaluate(()=>[...document.querySelectorAll('main textarea')].some(t=>/## What you get[^]*## How you get it[^]*## Limits/.test(t.value))),'does not start the article with its three headings');want(await p.locator('main button:text-is("Remove link")').count()===1,'does not connect the article with the service');await p.evaluate(x=>show('Inventory','Items',x),id.club);await p.locator('main h1:text-is("Walk pictures")').waitFor()
 // Pages that were double. Their addresses lead to the page that has the content now.
 const says=p.locator('.folds>details:has(>summary:has-text("What it promises"))');await says.locator('summary').first().click();await says.locator('text=Nobody wrote down yet').waitFor();want(await says.locator('summary:text-is("Write it down")').count()===1,'has no way to write down what a service promises')
 for(const [to,title] of [[['Portfolio'],'Services'],[['Map',{page:'Portfolio'}],'Services'],[['Interviews'],'Observations'],[['Knowledge',{page:'Dependencies'}],'Service map'],[['Knowledge',{item:id.box}],'Walk box'],[['Services'],'Services']]){await p.evaluate(x=>{show(...x)},to);await p.locator('main h1:text-is('+JSON.stringify(title)+')').waitFor({timeout:4000}).catch(()=>say('Earlier address '+JSON.stringify(to),'does not lead to '+title))}
 let hold=null
 await p.route('**/live/states*',async r=>{read++;if(hold)await hold;await r.fulfill({json:{at:new Date().toISOString(),failed:[],tools:2,held:r.request().url().includes('slow')?[]:['Night watcher'],states:{[id.dome]:{state:'problem',says:'No answer',rests:false},[id.box]:{state:'working',says:'Running',rests:false},[id.spare]:{state:'off',says:'Off as planned',rests:true},[id.club]:{state:'problem',says:'Probably does not work',rests:false,sure:'inferred',parts:[id.dome]}}}})})
 p.on('request',r=>{if(r.method()==='POST')wrote++})
 const middle=()=>p.locator('.walk .hang.me strong').innerText(),shot=n=>process.env.LOOK_SHOTS&&p.screenshot({path:process.env.LOOK_SHOTS+'/map-'+n+'.png',fullPage:true})
 // It stands before any tool has answered.
 let free;hold=new Promise(r=>free=r);await p.evaluate(()=>{mapState=null;show('Map')});await p.locator('.walk .box').first().waitFor();want(!await p.locator('.walk .is').count(),'shows a state before anybody was asked');free();hold=null
 await p.locator('.walk .hop:has-text("Walk pictures") .is').waitFor();want((await p.locator('.walk .layer:has-text("Walk pictures") .box').first().innerText()).includes('Walk pictures'),'does not put first what does not work');want((await p.locator('.walk .hop:has-text("Walk dome")').innerText()).includes('4 stop with it'),'does not say what most hangs on');want(!/\bWorks\b/.test(await p.locator('.walk .hop:has-text("Walk pictures")').innerText()),'claims that a service works that nobody watches')
 want(await p.locator('.walk .box[data-state]').evaluateAll(x=>x.length>0&&x.every(r=>r.querySelector('.is').innerText.length>4)),'has a sign without a word')
 await p.click('.walk .signs summary');want((await p.locator('.walk .signs .hop strong').allInnerTexts()).length===7&&/dotted one is a conclusion/.test(await p.locator('.walk .signs').innerText()),'does not explain the signs');for(const x of await p.evaluate(look))say('Map · signs',x);await shot('signs-390');await p.click('.walk .signs summary')
 for(const x of await p.evaluate(look))say('Map · start',x);await shot('start-390')
 // One press walks, and what is above and below stands on the first screen.
 await p.click('.walk .hop:has-text("Walk pictures")');await p.locator('.walk .hang.me').waitFor();await p.locator('.walk .hang button:text-is("Walk album")').click();await p.waitForFunction(()=>document.querySelector('.walk .hang.me strong')?.textContent==='Walk album');await p.locator('.walk .fault:visible').waitFor()
 const seen=await p.evaluate(()=>{const menu=[...document.querySelectorAll('nav')].map(n=>n.getBoundingClientRect()).find(r=>r.bottom>=innerHeight-1&&r.width>300)?.top||innerHeight;return [...document.querySelectorAll('.walk .chain .hang')].map(e=>{const r=e.lastElementChild.getBoundingClientRect();return [e.querySelector('strong,button').textContent,r.top>0&&r.bottom<=menu]})});want(seen.length===4&&seen.slice(0,3).every(x=>x[1]),'does not show its neighbours at once: '+JSON.stringify(seen))
 want((await p.locator('.walk .fault').innerText()).includes('Walk dome'),'does not name the cause');want((await p.locator('.walk .otherlink').allInnerTexts()).join().includes('“Walk gate” routes to “Walk album”'),'does not say its other links')
 want(!/Application instance”/.test(await p.locator('.walk').innerText()),'still shows the class as a record');for(const x of await p.evaluate(look))say('Map · line',x);await shot('line-390')
 for(const name of ['dome','gate','club']){await p.evaluate(k=>show('Map',{key:'item:'+k}),id[name]);await p.waitForFunction(k=>document.querySelector('.walk .hang.me [data-key],.walk .hang.me>div')?.dataset.item===k,id[name]);await p.waitForTimeout(150);for(const x of await p.evaluate(look))say('Map · '+name,x)}
 // The websites of an application stand with it, closed. An address leads to it as well.
 await p.evaluate(k=>show('Map',{key:'item:'+k}),id.club);const sites=p.locator('.walk .opens');await sites.waitFor();want(await sites.locator('summary').innerText()==='7 web addresses','counts the web addresses wrongly');await sites.locator('summary').click();want((await sites.locator('a').allInnerTexts()).includes('måne.example.org')&&(await sites.locator('a').evaluateAll(x=>x.map(a=>a.protocol))).every(x=>x==='https:'),'writes the web addresses wrongly');for(const x of await p.evaluate(look))say('Map · websites',x);await shot('sites-390')
 await p.locator('.walk>input').fill('måne.ex');await p.locator('.walk .results button:has-text("Walk album")').waitFor().catch(()=>want(false,'does not find an application by its address'));await p.locator('.walk>input').fill('')
 // A connection that a tool reports waits on the map as well, so an empty picture explains itself.
 const cable={subject:id.dome,subject_name:'Walk dome',target:id.gate,target_name:'Walk gate',name:'depends-on',label:'depends on',source:'Network plan',names:'Walk gate, port 4',why:'Walk gate, port 4',ask:'',ports:[4],instead_of:[],moves:[]}
 await p.route('**/inventory/dots/'+id.dome,async r=>{const d=await (await r.fetch()).json();return r.fulfill({json:{...d,connections:[cable]}})});let sent=null
 // What receives the visitors first stands on the map too, and each address says whether they come that way.
 await p.route('**/inventory/layers/**',async r=>{const a=await r.fetch(),d=await a.json(),mark=x=>{if(x.opens?.length)x.cdn=x.opens.slice(0,2)};mark(d);for(const l of d.layers)l.rows.forEach(mark);return r.fulfill({json:d})})
 for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.app);await p.waitForFunction(()=>/Walk net/.test(document.querySelector('.walk')?.innerText)).catch(()=>want(false,'does not show the way of the visitors on the '+name))
  const text=await p.locator('.walk').innerText();want(text.includes('2 through a CDN'),'does not say which addresses use a content network on the '+name);if(name==='phone')want(/Reached through\s+Walk net\s+and\s+Walk gate/.test(text),'names the way in the wrong order: '+text),want(await p.evaluate(()=>{const w=document.querySelector('.waysin'),r=document.createRange();r.selectNode(w.firstChild);const mid=x=>(x.top+x.bottom)/2,at=mid(r.getBoundingClientRect());return [...w.querySelectorAll('button')].every(b=>Math.abs(mid(b.getBoundingClientRect())-at)<4)}),'the names in the way in do not stand on the line of its words');else want(await p.locator('.box.sites a:has-text("CDN")').count()===2,'marks the wrong addresses')
  for(const x of await p.evaluate(look))say('Map · visitors '+name,x);await shot('visitors-'+width)
 }
 await p.unroute('**/inventory/layers/**')
 // A contract stands on the CI in the middle. On another CI it stands only when somebody has to decide, and words say what the colour says.
 const plans=await p.evaluate(async x=>{const on=n=>new Date(Date.now()+n*864e5).toISOString().slice(0,10),made=[];for(const [name,ref,v] of [['Walk plan',x.club,{renews_on:on(90),renew_months:12,renewal:'by hand'}],['Walk rent',x.box,{renews_on:on(12),renew_months:12,renewal:'by hand'}],['Walk lease',x.gate,{end:on(-3),renewal:'none'}]]){const c={name,provider:'Pigeon Post',pays_for:[{kind:'item',ref}],...v};made.push({c,...await api('/owned/contracts',c)})}return made},id)
 for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.app);await p.locator('.walk .device:has-text("Walk rent")').first().waitFor().catch(()=>want(false,'does not say that a contract needs a decision on the '+name))
  const text=await p.locator('.walk').innerText();want(/must be renewed .+ · in 1[123] days/.test(text)&&/contract ends .+ · passed/.test(text)&&!text.includes('Walk plan'),'says the wrong things about contracts on the '+name+': '+text);for(const x of await p.evaluate(look))say('Map · contracts '+name,x);await shot('contracts-'+width)
  const [soon,over]=await p.evaluate(()=>['soon','passed'].map(d=>getComputedStyle(document.querySelector('.walk [data-due='+d+'] small')).color));want(soon!==over,'has one colour for soon and passed on the '+name)
  await p.evaluate(k=>show('Map',{key:'item:'+k}),id.club);const plan=p.locator(name==='desk'?'.box.centre [data-list=contracts]':'.walk .device:has-text("Walk plan")').first();await plan.waitFor().catch(()=>want(false,'does not name the contract of the CI in the middle on the '+name));await plan.click();await p.locator('main>h1:has-text("Walk plan")').waitFor().catch(()=>want(false,'does not open the contract on the '+name));await p.goBack();await p.locator('main h1:text-is("Around Walk pictures")').waitFor()
 }
 // A folded layer says it too, otherwise the warning would wait where nobody looks.
 await p.route('**/inventory/layers/**',async r=>{const a=await r.fetch(),d=await a.json(),l=d.layers.find(l=>l.rows.some(x=>x.name==='Walk box'));if(l){const x=l.rows.find(x=>x.name==='Walk box');for(let i=1;i<6;i++)l.rows.push({...x,name:'Copy '+i,contracts:[]})}await r.fulfill({response:a,json:d})})
 await p.setViewportSize({width:390,height:844});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.app);await p.locator('.walk .many summary').first().waitFor();want(/Contract of Walk box: must be renewed .+ · in 1[123] days/.test(await p.locator('.walk .many summary').first().innerText()),'hides a contract that needs a decision in a folded layer');await p.unroute('**/inventory/layers/**')
 await p.evaluate(async made=>{for(const x of made)await api('/owned/contracts',{...x.c,record:x.record,revision:x.revision||1,state:'ended'})},plans)
 // The device in a box and on the line leads to its asset, the rest of the box to the CI. Back returns to the map.
 const memory=r=>r.fulfill({json:{facts:[{attribute:'memory_bytes',value:34359738368,source:'Gate',how:'said so',state:'seen',last_seen:new Date().toISOString(),glance:0,recorded:false}],connections:[],unread:[],demand:[]}});await p.route('**/inventory/dots/'+id.dome,memory);await p.evaluate(()=>staticFacts.forget())
 for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.dome);const link=p.locator(name==='desk'?'.box.centre [data-list=assets]':'.walk .device').first();await link.waitFor().catch(()=>want(false,'has no way to the asset on the '+name));want(name==='desk'?await link.innerText()==='1'&&await link.getAttribute('aria-label')==='Asset: Walkmaker Model Seven Workstation':await link.innerText()==='Walkmaker Model Seven Workstation','does not name the device on the '+name)
  if(name==='desk'){const at=await p.locator('.box.centre').evaluate(b=>{b.scrollIntoView({block:'center'});const r=b.getBoundingClientRect(),d=b.querySelector('[data-list=assets]').getBoundingClientRect(),hit=(x,y)=>document.elementFromPoint(x,y)?.className;return [hit(r.left+60,r.top+20),hit(r.right-20,r.top+20),hit(r.left+60,r.top+42),hit(d.right-8,d.top+d.height/2)]});want(at.slice(0,3).every(x=>x==='press')&&at[3].includes('count'),'a press in the box leads to the wrong place: '+at)}
  await link.click();await p.locator('main>h1:text-is("Walk computer 1")').waitFor().catch(()=>want(false,'does not open the asset on the '+name));const page=await p.innerText('main');want(['Walkmaker','Walk dome','What your tools know about Walk dome','Memory','Not recorded yet'].every(x=>page.includes(x)),'opens an asset that says too little on the '+name+': '+page);for(const x of await p.evaluate(look))say('Asset '+name,x);await shot('asset-'+width);await p.goBack();await p.locator('main h1:text-is("Around Walk dome")').waitFor().catch(()=>want(false,'Back does not return from the asset on the '+name))
 }
 await p.unroute('**/inventory/dots/'+id.dome,memory);await p.evaluate(()=>staticFacts.forget())
 await p.route('**/inventory/connections',r=>{if(r.request().method()!=='POST')return r.continue();sent=r.request().postDataJSON();return r.fulfill({json:{done:1}})})
 for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>{staticFacts.forget();show('Map',{key:'item:'+k})},id.dome);const waits=p.locator('.walk .reports');await waits.locator('button:text-is("Accept")').waitFor().catch(()=>want(false,'does not show a reported connection on the '+name))
  const text=await waits.innerText();want(['Reported, not confirmed yet · 1','depends on Walk gate','Network plan','port 4'].every(x=>text.includes(x)),'says too little about a reported connection: '+text);want(name==='desk'?await p.locator('.box [data-list=assets][aria-label="Asset: Walkmaker Model Seven Workstation"]').count()===1:(await p.locator('.walk').innerText()).includes('Walkmaker Model Seven Workstation'),'does not say which device a machine is, on the '+name);for(const x of await p.evaluate(look))say('Map · reported '+name,x);await shot('reported-'+width)
 }
 await p.locator('.walk .reports button:text-is("Accept")').click();await p.waitForTimeout(400);want(sent?.accept===true&&sent.pairs[0].target===id.gate,'does not save the accepted connection: '+JSON.stringify(sent));wrote=0;await p.unroute('**/inventory/dots/'+id.dome);await p.unroute('**/inventory/connections');await p.setViewportSize({width:390,height:844});await p.evaluate(()=>staticFacts.forget())
 // The mark is a word, too.
 await p.evaluate(k=>show('Map',{key:'item:'+k}),id.box);await p.locator('.walk .hang.me .is').waitFor();want((await p.locator('.walk .hang.me').innerText()).includes('Works'),'does not say how the CI in the middle is')
 // Back returns, and the names on top lead back.
 await p.click('.walk .hang button:text-is("Walk dome")');await p.waitForFunction(()=>document.querySelector('.walk .hang.me strong')?.textContent==='Walk dome');want((await p.locator('.walk .trail').innerText()).includes('Walk box'),'does not say the way here');await p.goBack();await p.waitForFunction(()=>document.querySelector('.walk .hang.me strong')?.textContent==='Walk box').catch(()=>want(false,'Back does not return'))
 want(read===1,'asked the tools '+read+' times');await p.click('.walk .asked button');await p.waitForFunction(()=>!document.querySelector('.walk .asked button'));want(read===2,'the button does not ask the tool that took long')
 // The same link opens the same CI in the drawing, with its marks. A window that is higher than wide turns it into the line again.
 const link=await p.evaluate(()=>location.hash);await p.setViewportSize({width:1440,height:900});await p.locator('.box.centre').waitFor();want(await p.locator('.box.centre strong').innerText()==='Walk box'&&await p.evaluate(()=>location.hash)===link,'opens something else on a desk');await p.locator('.box[data-state=problem]').first().waitFor();want(await p.locator('.box:has(strong:text-is("Walk dome")) [data-list=assets]').getAttribute('aria-label')==='Asset: Walkmaker Model Seven Workstation','does not say which device a machine is')
 // What stops with it stands above, what it needs below, and each link between two boxes is one line that can be read.
 const heights=await p.evaluate(()=>Object.fromEntries([...document.querySelectorAll('.layers .box[data-key]')].map(e=>[e.querySelector('strong').textContent,e.getBoundingClientRect().top])))
 want(heights['Walk pictures']<heights['Walk album']&&heights['Walk album']<heights['Walk box']&&heights['Walk box']<heights['Walk dome'],'has the wrong order: '+JSON.stringify(heights));const lines=await p.locator('.lines .link[role=button]').evaluateAll(x=>x.map(e=>e.getAttribute('aria-label')).sort())
 const box=p.locator('.box.sites');want(await box.locator('a:visible').count()===6,'does not show six addresses');await box.locator('button:text-is("Show 1 more")').click();want(await box.locator('a:visible').count()===7&&await box.locator('a').first().getAttribute('target')==='_blank','does not show the other addresses');want(lines.length===4&&lines[0].includes('Walk album” runs on “Walk box'),'does not draw each link once: '+lines.join(' '));await p.locator('.lines .link[aria-label*="Walk pictures"]').focus();await p.keyboard.press('Enter');await p.locator('.detail.open').waitFor();want(/Architects call this serving/.test(await p.locator('.detail').innerText()),'does not say the word of architects');await shot('desk-1440')
 await p.keyboard.press('Escape');await p.locator('.detail.open').waitFor({state:'detached'}).catch(()=>want(false,'Escape does not close the details'));want(await p.evaluate(()=>document.activeElement.matches('.lines .link')),'forgets which line was open')
 await p.click('button:text-is("Start")');await p.locator('.layer .box').first().waitFor();await shot('start-1440');await p.click('.box:has-text("Walk dome")');await p.locator('.box.centre').waitFor();await p.goBack();await p.locator('main h1:text-is("Service map")').waitFor().catch(()=>want(false,'Back does not lead to the start on a desk'))
 await p.goForward();await p.locator('.box.centre').waitFor();for(const [width,height,sign] of [[1280,800,'.box.centre'],[1024,800,'.box.centre'],[1024,1366,'.walk .hang.me']]){await p.setViewportSize({width,height});await p.locator(sign).waitFor();for(const x of await p.evaluate(look))say('Map · '+width+' × '+height,x)}
 want(!wrote,'a step wrote something')
 // A switch shows its ports. Each cable ends at its number, and no line lies on another one.
 await p.evaluate(async([dome,spare,gate])=>{for(const subject of [dome,spare])await api('/inventory',{revision:(await api('/inventory')).revision,reason:'Checked',kind:'relation',subject,name:'depends-on',target:gate})},[id.dome,id.spare,id.gate])
 const ports={[id.dome]:[4],[id.spare]:[2,7]};await p.route('**/inventory/layers/*',async r=>{const d=await(await r.fetch()).json(),own=k=>ports[k]?[{item:id.gate,name:'Walk gate',ports:ports[k]}]:[];d.plugged=own(new URL(r.request().url()).pathname.split('/').at(-1));for(const l of d.layers)for(const x of l.rows)x.plugged=own(x.item);await r.fulfill({json:d})})
 for(const k of ['gate','dome','box']){
  await p.setViewportSize({width:1440,height:900});await p.evaluate(k=>show('Map',{key:'item:'+k}),id[k]);await p.locator('.box.centre[data-key="item:'+id[k]+'"]').waitFor();await p.waitForTimeout(300)
  const found=await p.evaluate(()=>{
   const lines=[...document.querySelectorAll('.lines .link')].map(g=>{const e=g.querySelector('.line'),m=e.getScreenCTM(),n=e.getTotalLength(),s=[];for(let t=0;t<=n;t+=3){const q=e.getPointAtLength(t).matrixTransform(m);s.push([q.x,q.y])}return {s,to:g.dataset.to,from:g.dataset.from,says:g.getAttribute('aria-label')||''}}),bad=[]
   lines.forEach((a,i)=>lines.forEach((b,j)=>{if(j>i&&a.to!==b.to&&a.s.filter(([x,y])=>b.s.some(([u,v])=>Math.abs(u-x)+Math.abs(v-y)<3)).length>5)bad.push(a.says+' lies on '+b.says)}))
   const ends=lines.filter(l=>/ Ports? \d/.test(l.says)).map(l=>{const n=l.says.match(/ Ports? (\d+)/)[1],r=document.querySelector('.box[data-key="'+l.to+'"] [data-port="'+n+'"]').getBoundingClientRect();return Math.abs(r.left+r.width/2-l.s[0][0])<2&&Math.abs(r.top-l.s[0][1])<4})
    lines.filter(l=>!/ Ports? \d/.test(l.says)).forEach(l=>[l.s[0],l.s.at(-1)].forEach(([x,y])=>document.querySelectorAll('[data-port]').forEach(e=>{const r=e.getBoundingClientRect();if(x>r.left-3&&x<r.right+3&&y>r.top-8&&y<r.bottom+8)bad.push(l.says+' ends behind port '+e.textContent)})))
   return {bad,ends,ports:[...document.querySelectorAll('[data-port]')].map(x=>x.textContent).join()}
  })
  want(!found.bad.length,'draws lines on each other: '+found.bad.join(' and '));want(found.ports===(k==='box'?'4':'2,4,7')&&found.ends.length===(k==='box'?1:2)&&found.ends.every(Boolean),'does not lead a cable to its port around '+k+': '+JSON.stringify(found));for(const x of await p.evaluate(look))say('Map · ports',x);if(k==='gate')await shot('ports-1440')
 }
 await p.setViewportSize({width:390,height:844});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.gate);const face=p.locator('.walk .face li');await face.first().waitFor().catch(()=>want(false,'does not list the ports on the phone'))
 want((await face.allInnerTexts()).map(x=>x.replace(/\s+/g,' ')).join('|')==='2, 7 Walk spare|4 Walk dome','lists the wrong ports: '+await face.allInnerTexts());for(const x of await p.evaluate(look))say('Map · ports on a phone',x);await shot('ports-390')
 await p.evaluate(k=>show('Map',{key:'item:'+k}),id.dome);await p.locator('.walk .me:has-text("Port 4 of Walk gate")').waitFor().catch(()=>want(false,'does not say the port of the CI in the middle on the phone'))
 await p.unroute('**/inventory/layers/*')
 // A machine that still answers runs. The box says that it needs a look, the details beside it say why, and it is not named as the cause of anything.
 const full={[id.dome]:{state:'warning',says:'Needs a look',why:'Storage shelf: used 95 % since 2026-12-20T09:23:00Z',rests:false},[id.club]:{state:'working',says:'Should work',why:'What it stands on works: Walk dome.',rests:false,sure:'inferred',parts:[id.dome]}}
 const shelf=r=>r.fulfill({json:{at:new Date().toISOString(),failed:[],tools:1,held:[],states:full}});await p.route('**/live/states*',shelf);await p.evaluate(()=>mapNow(true).then(()=>0))
 for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.club);await p.locator(name==='desk'?'.walk .box.centre[data-state=working]':'.walk .hang.me .is').first().waitFor().catch(()=>want(false,'says nothing about the CI in the middle on the '+name));want(!await p.locator('.walk .fault:visible').count(),'names a machine that runs as the cause on the '+name)
 }
 for(const [k,says] of [['club',['Should work','What it stands on works: Walk dome.']],['dome',['Needs a look','“Storage shelf: used 95 % since ','”']]]){
  await p.evaluate(k=>show('Map',{key:'item:'+k}),id[k]);const mid='.box.centre[data-key="item:'+id[k]+'"]';await p.locator('button'+mid+','+mid+' .press').click();const how=p.locator('.detail dt:text-is("Right now")+dd');await how.waitFor({timeout:8000}).catch(()=>want(false,'does not say beside the map how it is right now'))
  const text=await how.innerText();want(says.every(x=>text.includes(x))&&!text.includes('T09:23')&&(k==='dome'||!text.includes('“')),'says something else beside the map than the tool: '+text);for(const x of await p.evaluate(look))say('Map · right now '+k,x);await shot('now-'+k);await p.keyboard.press('Escape')
 }
 await p.unroute('**/live/states*',shelf);await p.evaluate(()=>mapNow(true).then(()=>0))
 // What is only a part of a needed machine is named below the map and not drawn. Around the machine itself it stands on the map.
 await p.evaluate(async dome=>{let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref};await save({kind:'relation',subject:await save({kind:'item',name:'Walk card',category:'Hardware component'}),name:'part-of',target:dome})},id.dome)
 for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.club);const beside=p.locator('.walk .beside');await beside.waitFor({timeout:8000}).catch(()=>want(false,'does not say what it leaves out on the '+name))
  want(await beside.locator('summary').innerText()==='Not drawn · 1'&&!await p.locator('.walk .box:has-text("Walk card"),.walk .hang:has-text("Walk card")').count(),'draws what is not needed on the '+name);await beside.locator('summary').click()
  want((await beside.innerText()).includes('“Walk card” is part of “Walk dome”'),'does not say why it leaves something out on the '+name);for(const x of await p.evaluate(look))say('Map · beside '+name,x);await shot('beside-'+width)
  await beside.locator('button:text-is("Walk card")').click();await p.locator('main h1:text-is("Around Walk card")').waitFor({timeout:8000}).catch(()=>want(false,'does not lead to what it leaves out on the '+name))
 }
 // The map as text: the same on both, opened and copied with the keyboard, and the real Mermaid draws it. A hostile name stays a name.
 await p.evaluate(async([dome,club])=>{let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref};await save({kind:'relation',subject:club,name:'depends-on',target:await save({kind:'item',name:'Walk "odd" [x]; #1 <b>end</b>',category:'Host'})})},[id.dome,id.club])
 const texts=[];for(const [width,height,name] of [[390,844,'phone'],[1440,900,'desk']]){
  await p.setViewportSize({width,height});await p.evaluate(k=>show('Map',{key:'item:'+k}),id.club);const take=p.locator('.walk .takealong');await take.waitFor({timeout:8000}).catch(()=>want(false,'cannot be taken along on the '+name));await take.locator('summary').focus();await p.keyboard.press('Enter');await take.locator('pre').waitFor()
  texts.push(await take.locator('pre').textContent());for(const x of await p.evaluate(look))say('Map · as text '+name,x);await shot('text-'+width)
  await p.evaluate(()=>{window.taken=null;Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async x=>{if(window.taken===null)window.taken=x;else throw 0}}})})
  await take.locator('button:text-is("Copy")').focus();await p.keyboard.press('Enter');await take.locator('button:text-is("Copied")').waitFor();want(await p.evaluate(()=>window.taken)===texts.at(-1),'copies something else on the '+name)
  await take.locator('button:text-is("Copied")').click();await take.locator('button:text-is("Select the text and copy it")').waitFor();want((await p.evaluate(()=>getSelection().toString())).trim()===texts.at(-1).trim(),'does not select the text on the '+name)
 }
 want(texts[0]===texts[1],'gives another text on the phone: '+texts.join('\n'));want(!/example\.org|Walkmaker|Walk plan|Walk rent|Works|No answer|Outside/.test(texts[0]),'tells more than names, kinds and connections: '+texts[0])
 const odd=['1. first','2) second','- point','# head','www.club.example','https://club.example','fa:fa-ban','a & b &amp; c','`code` **bold** _soft_','%%{init: {}}%%','end','click n0 href "x"','{{x}} (((y))) |z|','Måne 望遠鏡 🔭','javascript:alert(1)','$$x$$','a\\b #35; #quot;'],made=await p.evaluate(all=>MERMAID.of([{name:'Odd "names"',rows:all.map((name,i)=>({key:String(i),name,kind:'Host'}))}],all.slice(1).map((_,i)=>({from:String(i),to:String(i+1),says:'depends on'})),'0','2030-03-03'),odd)
 const paper=await (await b.newContext()).newPage();await paper.addScriptTag({path:require.resolve('mermaid/dist/mermaid.min.js')});await paper.evaluate(()=>mermaid.initialize({startOnLoad:false}))
 const paint=text=>paper.evaluate(async text=>{try{document.body.innerHTML=(await mermaid.render('m',text.split('\n').slice(1,-1).join('\n'))).svg;return {names:[...document.querySelectorAll('.node .nodeLabel')].map(e=>e.innerText.trim()),lines:document.querySelectorAll('.edgePaths path').length,dashed:document.querySelectorAll('.edgePaths path.edge-pattern-dotted').length,layers:[...document.querySelectorAll('.cluster .nodeLabel')].map(e=>e.innerText.trim()),links:document.querySelectorAll('svg a,svg script,svg img,svg i').length,wrong:''}}catch(e){return {names:[],lines:0,layers:[],links:0,wrong:String(e)}}},text)
 const club=await paint(texts[0]),all=await paint(made),first=x=>x.split('\n')[0].replaceAll('\u2060','').trim();if(process.env.LOOK_SHOTS)await paper.screenshot({path:process.env.LOOK_SHOTS+'/map-mermaid.png',fullPage:true})
 want(!club.wrong&&!all.wrong,'gives a text that Mermaid refuses: '+club.wrong+all.wrong);want(['Walk pictures','Walk album','Walk box','Walk dome','Walk "odd" [x]; #1 <b>end</b>'].every(n=>club.names.filter(x=>first(x)===n).length===1)&&club.lines===texts[0].match(/--?>\||-\.->\|/g).length,'is drawn wrongly by Mermaid: '+JSON.stringify(club))
 want(JSON.stringify(all.names.map(first).sort())===JSON.stringify([...odd].sort())&&all.lines===odd.length-1&&!all.links&&!club.links&&all.layers[0]==='Odd "names"','lets a name change the drawing: '+JSON.stringify(all));await paper.context().close()
 await p.evaluate(k=>show('Map',{key:'item:'+k}),id.dome);await p.locator('.walk .box:has-text("Walk card")').waitFor({timeout:8000}).catch(()=>want(false,'hides a part around its own machine'));want(!await p.locator('.walk .beside').count(),'leaves something out around the machine itself')
 await p.context().close()
}
// One bar for the long lists: what it finds, what it says, and whether its address leads back to the same list.
async function lists(b){
 for(const kind of ['desk','night']){
  const p=await open(b,kind),want=(ok,text)=>{if(!ok)say('List '+kind,text)},T='Shelf '+kind+' ',shot=n=>process.env.LOOK_SHOTS&&p.screenshot({path:process.env.LOOK_SHOTS+'/list-'+n+'-'+kind+'.png'})
  const id=await p.evaluate(async T=>{
   let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Keeps the club going',...body});revision=(await api('/inventory')).revision;return r.ref}
   const place=(name,parent='')=>save({kind:'place',name:T+name,parent,category:'site'}),item=(name,category,place='')=>save({kind:'item',name:T+name,category,place}),needs=(subject,target,name='depends-on')=>save({kind:'relation',subject,name,target})
   const hill=await place('hill'),room=await place('room',hill),yard=await place('yard'),rack=await item('rack','Host',room),shed=await item('shed','Host',yard),sky=await item('sky','Virtual machine'),lamp=await item('lamp','Connected device'),show_=await item('show','Business service'),tour=await item('tour','Business service'),old=await item('old','Host',room)
   await needs(sky,rack,'runs-on');await needs(show_,sky);await needs(tour,sky);await needs(tour,shed)
   await save({kind:'item',ref:old,action:'life',life:'retired',reason:'It broke',anyway:true})
   for(let n=1;n<9;n++)await item('spare '+n,'Host',yard)
   const who=(await api('/directory',{kind:'user',name:T+'keeper'})).id;for(const [title,links] of [['sweep the hill',[rack]],['paint the yard',[shed]],['sing a song',[]],...Array.from({length:10},(_,n)=>['spare '+(n+1),[shed]])])await api('/knowledge/articles',{revision:0,status:'published',title:T+title,markdown:'Take the ladder.',steward:who,links:links.map(ref=>({kind:'item',ref}))})
   return {hill,room,yard,rack,shed,sky,lamp,show:show_,tour,old}
  },T)
  const pick=l=>p.locator('.baroptions [data-choice='+{Type:'type',Location:'place',State:'state','Something missing':'missing','Group by':'group','Sort by':'sort'}[l]+']'),rows=p.locator('main .items .item:visible'),count=p.locator('.barsaid [role=status]'),names=async()=>(await rows.locator('strong').allInnerTexts()).filter(n=>n.startsWith(T)).map(n=>n.slice(T.length)),search=p.locator('.listhead input[type=search]')
  const choose=async(l,v)=>{
   const el=pick(l);if(await el.isVisible())return el.selectOption(v)
   if(l==='Sort by')return p.locator('.colhead>[data-sort='+v+']').click()
   await p.locator('.colhead>[data-menu='+{Type:'type',Location:'place'}[l]+']').click();const menu=p.locator('.headmenu:popover-open');await (v?menu.locator('[data-value="'+v+'"]'):menu.locator('div>button').first()).click()
  }
  const open_=async page=>{await p.evaluate(page=>show('Inventory',page),page);await p.locator('main .items .item').first().waitFor()},type=async t=>{await search.fill(t);await p.waitForTimeout(220)}
  await open_('Items');const every=await rows.count(),heads=(await p.locator('.items>h2').allInnerTexts()).map(t=>+t.split(' · ').pop());want(heads.length>2&&heads.reduce((a,n)=>a+n,0)===every&&await count.innerText()===every+' CIs','does not group by type, or counts wrongly: '+heads+' of '+every+', '+await count.innerText());for(const x of await p.evaluate(look))say('List '+kind,x);await shot('all')
  await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await axe.run()).violations.map(v=>v.id+' '+v.nodes.length+' × '+v.nodes[0].target)))say('List '+kind,v)
  // Search and filters work together, and the number is the number of rows.
  await type(T.trim());const same=async text=>{const n=await rows.count();want(await count.innerText()===n+(n===1?' CI matches':' CIs match'),text+': says '+await count.innerText()+' for '+n)}
  await same('search');await choose('Location',id.hill);want((await names()).sort().join()==='rack,show,sky,tour','finds other CIs inside of a place: '+await names());await same('place')
  await choose('Location',id.yard);want((await names()).includes('tour')&&(await names()).includes('shed')&&!(await names()).includes('show'),'does not find a service at its second place: '+await names())
  await choose('Location','missing');want((await names()).join()==='lamp','names another CI without a location: '+await names());await choose('Location','')
  await choose('Something missing','No location');want((await names()).join()==='lamp','lists other gaps than asked for: '+await names());await choose('Something missing','')
  // What is over stands below, folded, and in the open when somebody asks for it.
  want(!(await names()).includes('old')&&await p.locator('.items details summary').innerText()==='Retired · 1','hides or mixes in what is retired');await choose('State','retired');want((await names()).join()==='old','does not list what is retired: '+await names());await choose('State','')
  // The order says why it is so.
  await choose('Group by','none');await choose('Sort by','impact');want((await names())[0]==='rack'&&/Stops with it: 3/.test(await rows.first().textContent()),'does not begin with the most impact: '+await rows.first().innerText());want(!await p.locator('.items>h2').count(),'groups although nobody asked')
  // A heading sorts, a second press turns the order round, and it says so.
  const head=p.locator('.colhead button:text-is("Stops with it")');await head.click();want((await names()).at(-1)==='rack'&&/other way/.test(await head.getAttribute('aria-label')),'a second press on a heading does not turn the order round');await head.click();want((await names())[0]==='rack'&&await head.getAttribute('aria-pressed')==='true','a heading does not sort')
  await choose('Location',id.hill);await shot('chosen');const hash=await p.evaluate(()=>location.hash),before=(await names()).join();want(/list=items/.test(hash)&&/sort=impact/.test(hash)&&!/hill|room/.test(hash),'has no address, or one with a name of a place: '+hash)
  const again=async text=>{await p.waitForFunction(n=>document.querySelectorAll('main .items>.item').length===n,before.split(',').length,{timeout:6000}).catch(()=>{});want((await names()).join()===before,text+': '+await names())}
  await rows.first().click();await p.locator('main>h1:text-is("'+T+'rack")').waitFor();await p.goBack();await again('Back loses the choice');await rows.first().click();await p.locator('main>.crumb').click();await again('the way back on the page loses the choice')
  await p.reload({waitUntil:'networkidle'});await again('a new start loses the choice');const other=await p.context().newPage();await other.goto(url+'/'+hash,{waitUntil:'networkidle'});await other.waitForFunction(()=>document.querySelectorAll('main .items>.item').length===4,null,{timeout:6000}).catch(()=>want(false,'the address shows another list in a new window'));await other.close()
  // One filter goes with one press, all of them with another. The keyboard is not lost.
  const chip=p.locator('.chip');want(await chip.count()===1&&/^Remove the filter Location: /.test(await chip.getAttribute('aria-label')),'does not show the filter in use');await chip.focus();await p.keyboard.press('Enter');want(await pick('Location').inputValue()===''&&await p.locator('.colhead>[data-menu=place]').evaluate(e=>e===document.activeElement),'does not remove one filter by keyboard')
  // What has a column is chosen in its heading, and stands nowhere twice. The headings stay in sight.
  want((await p.locator('.baroptions label:visible').allInnerTexts()).map(x=>x.split('\n')[0]).join()==='State,Something missing,Group by','shows other choices above the list: '+(await p.locator('.baroptions label:visible').allInnerTexts()).map(x=>x.split('\n')[0]))
  const top=p.locator('.colhead>[data-menu=type]'),menu=p.locator('.headmenu:popover-open');await top.focus();await p.keyboard.press('Enter');await menu.waitFor();await p.waitForTimeout(80);want(await top.getAttribute('aria-label')==='Type: sort and filter','a heading does not say what it does');want(await menu.evaluate(e=>e.contains(document.activeElement)),'the menu of a heading does not take the keyboard');await p.waitForTimeout(80);for(const x of await p.evaluate(look))say('List '+kind+' · menu',x);await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await axe.run()).violations.map(v=>v.id+' '+v.nodes.length+' × '+v.nodes[0].target)))say('List '+kind+' · menu',v);await shot('menu')
  await p.keyboard.press('Escape');want(!await menu.count()&&await top.evaluate(e=>e===document.activeElement),'Escape does not lead back to the heading');await p.keyboard.press('Enter');await menu.locator('[data-value]').first().waitFor();const pickHost=menu.locator('[data-value]:has-text("Host")').first(),said=+await pickHost.locator('small').innerText();await pickHost.focus();await p.keyboard.press('Enter');want(await rows.count()===said&&/shows only Host$/.test(await top.getAttribute('aria-label')),'a filter in a heading says '+said+' and shows '+await rows.count());want(await top.evaluate(e=>e===document.activeElement),'the choice in a heading loses the keyboard')
  await type('nothing is called this');want(await p.locator('.colhead').isVisible(),'the heading with the filter goes when nothing matches');await type('');await choose('Type','');await top.click();await menu.locator('button:text-is("Z to A")').click();const kinds=(await p.locator('.items>.item small:first-of-type').allTextContents()).map(x=>x.replace('Type: ',''));want(kinds.length>12&&[...kinds].sort((a,b)=>b.localeCompare(a)).join()===kinds.join(),'does not sort by type from Z to A')
  await p.locator('.colhead>[data-sort=name]').click();want((await menu.innerText()).includes('Last changed'),'an order without a column is lost');await menu.locator('button:text-is("A to Z")').click();await p.evaluate(()=>scrollTo(0,900));await p.waitForTimeout(60);want(await p.evaluate(()=>scrollY<100||Math.abs(document.querySelector('.colhead').getBoundingClientRect().top)<2),'the headings scroll away');await p.evaluate(()=>scrollTo(0,0))
  await choose('Type','Host');await p.locator('.chips >> text="Clear all"').click();want(await search.inputValue()===''&&await rows.count()===every&&await search.evaluate(e=>e===document.activeElement),'does not clear everything');await type('nothing is called this');want(await count.innerText()==='0 CIs match'&&/Nothing matches/.test(await p.locator('.items').innerText()),'does not say that nothing matches')
  // The menu begins anew. The other lists have the same bar, and a short one has the search only.
  await open_('Items');want(await search.inputValue()===''&&await rows.count()===every,'the menu does not begin anew');await open_('Services');want(await rows.count()<=12||(await p.locator('.items>h2').allInnerTexts()).some(t=>/^Business service · /.test(t)),'does not group the services')
  // Contracts stand in columns, with the next date and what a year costs. What has passed is marked.
  await p.evaluate(async T=>{const on=n=>new Date(Date.now()+n*864e5).toISOString().slice(0,10);for(const [name,provider,days,item] of [['room','Pigeon Post',90,'rack'],['bus','Anthill Tours',12,'tour']])await api('/owned/contracts',{name:T+name,provider,renews_on:on(days),renew_months:12,renewal:'by hand',amount:4700,currency:'EUR',period:1,pays_for:[{kind:'item',ref:Object.entries((await api('/inventory')).item).find(([,o])=>o.name===T+item)[0]}]})},T)
  await p.evaluate(()=>show('Inventory','Contracts'));const deal=n=>p.locator('main .items .item:has(strong:text-is('+JSON.stringify(T+n)+'))');await deal('room').waitFor();want((await p.locator('.colhead>:not(.headmenu)').allInnerTexts()).join()==='Contract,Provider,Pays for,Next date,Per year','has other columns for contracts');const cells=(await deal('room').locator('small').allTextContents()).join('|');want(/^Provider: Pigeon Post\|Pays for: .* rack\|Next date: Must be renewed .*\|Per year: 564.00 EUR/.test(cells),'says other things about a contract: '+cells)
  want(await deal('bus').locator('.late').count()===1&&!await deal('room').locator('.late').count(),'does not mark the date that is near');await p.locator('.colhead button:text-is("Provider")').click();const order=await p.locator('main .items>.item strong').allInnerTexts();want(order.indexOf(T+'bus')<order.indexOf(T+'room'),'does not sort by provider');for(const x of await p.evaluate(look))say('List '+kind+' · contracts',x);await shot('contracts')
  await p.setViewportSize({width:1000,height:800});for(const x of await p.evaluate(look))say('List '+kind+' · contracts 1000',x);await p.setViewportSize({width:390,height:800});for(const x of await p.evaluate(look))say('List '+kind+' · contracts 390',x);want(!await p.locator('.colhead').isVisible()&&/per year/.test(await deal('room').innerText()),'does not say on a phone what the price is for');await shot('contracts-phone');await p.setViewportSize({width:1280,height:860})
  for(const page of ['Assets','Contracts']){await p.evaluate(page=>show('Inventory',page),page);await p.waitForLoadState('networkidle');const n=await p.locator('main .items .item').count();want(n>12||!n||!await p.locator('.baroptions select').count(),page+' has options for '+n+' rows')}
  await p.evaluate(()=>show('Knowledge',{page:'Articles'}));await p.locator('.reading .item').first().waitFor();const titles=async()=>(await p.locator('.reading .item strong').allInnerTexts()).filter(t=>t.startsWith(T)).map(t=>t.slice(T.length));await choose('Location',id.hill);want((await titles()).join()==='sweep the hill','finds other articles at a place: '+await titles());await choose('Location','');await choose('Something missing','Nothing is linked');want((await titles()).join()==='sing a song','finds other articles without a link: '+await titles());for(const x of await p.evaluate(look))say('List '+kind+' · articles',x);await shot('articles')
  // On a phone the options stand behind one button that says how many are in use.
  for(const width of [390,320]){
   await p.setViewportSize({width,height:800});await open_('Items');const more=p.locator('.baropen');want(await more.isVisible()&&!await pick('Type').isVisible(),'shows all options on a phone');await more.click();want(await more.getAttribute('aria-expanded')==='true','does not say that the options are open');await choose('Location',id.hill);want(await more.innerText()==='Filter and sort · 1','does not say how many are in use: '+await more.innerText());for(const x of await p.evaluate(look))say('List '+kind+' · '+width,x);await shot('phone-'+width)
  }
  await p.context().close()
 }
}
// The numbers on the boxes of the map, and the list that each of them opens.
// The map of one location: by day and night, with the keyboard, and on a small phone.
async function placed(b){
 for(const kind of ['desk','night','phone','small']){
  const p=await open(b,kind),T='Place '+kind+' ',want=(ok,text)=>{if(!ok)say('Location '+kind,text)},shot=n=>process.env.LOOK_SHOTS&&p.screenshot({path:process.env.LOOK_SHOTS+'/place-'+n+'-'+kind+'.png'})
  const id=await p.evaluate(async T=>{
   let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref}
   const place=(name,parent='')=>save({kind:'place',name:T+name,parent}),item=(name,category,place='')=>save({kind:'item',name:T+name,category,place}),link=(subject,name,target)=>save({kind:'relation',subject,name,target})
   const hill=await place('hill'),dome=await place('dome',hill),cellar=await place('cellar'),lens=await item('lens','Host',dome),tape=await item('tape','Host',cellar),post=await item('post','Technical service','outside'),lost=await item('lost','Host'),player=await item('player','Application instance'),show_=await item('show','Business service')
   await link(player,'runs-on',lens);await link(player,'depends-on',tape);await link(player,'depends-on',post);await link(show_,'depends-on',player);return {hill,dome,cellar,lens,tape,post,lost,player,show:show_}
  },T)
  const box=n=>p.locator('.layers .box[data-key="item:'+id[n]+'"]'),pick=p.locator('.atplace select'),said=p.locator('.atplace [role=status]'),pale=n=>box(n).evaluate(b=>b.matches('.away'))
  const all=async()=>{await p.waitForFunction(()=>document.querySelector('.layers .box'));for(const more=p.locator('.layer>.quiet:visible');await more.count();)await more.first().click()}
  await p.evaluate(()=>{history.replaceState(null,'','#map=start');mapState=null;show('Map')});await pick.waitFor();await all()
  want(await box('lens').locator('.standsat').innerText()===T+'dome'&&await box('post').locator('.standsat').innerText()==='Outside'&&!await box('lost').locator('.standsat').count(),'does not name the location in a box while all are shown')
  const names=await pick.locator('option').allInnerTexts();want(names[0]==='All locations'&&names.at(-1).startsWith('Location missing · ')&&names.at(-2).startsWith('Outside · ')&&names.some(n=>n===T+'hill / '+T+'dome · 3'),'offers other locations: '+names.join(', '))
  // With the keyboard, and the focus stays on the choice.
  await pick.focus();await pick.selectOption(id.hill);await said.filter({hasText:'3 CIs here, and 2 elsewhere that they need'}).waitFor({timeout:6000}).catch(async()=>want(false,'does not say how many are here: '+await said.innerText()));await all()
  want(!await pale('lens')&&!await pale('show')&&await pale('tape')&&await pale('post')&&!await box('lost').count(),'shows the wrong CIs for a location');want(!await p.locator('.layers .standsat').count(),'names the location although only one is shown');want(await pick.evaluate(e=>e===document.activeElement),'loses the focus after the choice')
  const hash=await p.evaluate(()=>location.hash);want(hash.includes('at='+id.hill)&&!hash.toLowerCase().includes('hill'),'keeps no address, or one with a name: '+hash);for(const x of await p.evaluate(look))say('Location '+kind,x);await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await axe.run()).violations.map(v=>v.id+' '+v.nodes[0].target)))say('Location '+kind,v);await shot('chosen')
  // Walking on keeps the location, Back and a new window too.
  await box('show').locator('.press').or(p.locator('button.box[data-key="item:'+id.show+'"]')).first().click();await p.locator('main h1:text-is("Around '+T+'show")').waitFor();if(kind==='desk'||kind==='night'){await box('tape').waitFor();want(await pale('tape')&&await pale('post')&&!await pale('lens')&&!await pale('player'),'does not keep the location around a CI');for(const x of await p.evaluate(look))say('Location around '+kind,x);await shot('around')}else want(!await pick.count(),'offers a choice around a CI on a phone, where it changes nothing')
  await p.goBack();await p.waitForFunction(k=>document.querySelector('.atplace select')?.value===k,id.hill,{timeout:6000}).catch(()=>want(false,'Back forgets the location'))
  const other=await p.context().newPage();await other.goto(url+'/'+hash,{waitUntil:'networkidle'});await other.waitForFunction(k=>document.querySelector('.atplace select')?.value===k,id.hill,{timeout:6000}).catch(()=>want(false,'the address does not open the location'));await other.close()
  // Outside is no gap, and a gap is not outside.
  await pick.selectOption('outside');await said.filter({hasText:' here'}).waitFor();await all();want(await box('post').count()===1&&!await box('lost').count()&&!await box('lens').count(),'mixes up what is outside');await pick.selectOption('missing');await said.filter({hasText:'without a location'}).waitFor();await all();want(await box('lost').count()===1&&!await box('post').count(),'mixes up what has no location')
  await pick.selectOption('');await p.waitForFunction(()=>document.querySelector('.layers .standsat'));want(!(await p.evaluate(()=>location.hash)).includes('at='),'keeps the location in the address after all were chosen')
  if(kind==='desk'){await p.evaluate(()=>show('Inventory','Locations'));const row=p.locator('main details:has(>summary:has-text("Outside"))').last();await row.locator('summary').first().click();want(/never guesses/.test(await row.innerText())&&!await row.locator('button:has-text("Save changes")').count(),'does not explain the built-in location, or lets somebody change it')}
  await p.close()
 }
}
async function counted(b){
 for(const kind of ['desk','night']){
  const p=await open(b,kind),want=(ok,text)=>{if(!ok)say('Counts '+kind,text)},T='Count '+kind+' ',shot=n=>process.env.LOOK_SHOTS&&p.screenshot({path:process.env.LOOK_SHOTS+'/counts-'+n+'-'+kind+'.png'})
  const id=await p.evaluate(async T=>{
   let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Checked',...body});revision=(await api('/inventory')).revision;return r.ref}
   const item=(name,category)=>save({kind:'item',name:T+name,category}),link=(subject,name,target)=>save({kind:'relation',subject,name,target}),on=n=>new Date(Date.now()+n*864e5).toISOString().slice(0,10)
   const rack=await item('rack','Host'),sky=await item('sky','Virtual machine'),dome=await item('dome','Virtual machine'),album=await item('album','Application instance'),show_=await item('show','Business service'),shed=await item('shed','Host'),lamp=await item('lamp','Application instance')
   await link(sky,'runs-on',rack);await link(dome,'runs-on',rack);await link(album,'runs-on',sky);await link(show_,'depends-on',album);await link(lamp,'runs-on',shed)
   for(const [name,pays] of [['room',[rack]],['power',[rack]],['film',[show_]]])await api('/owned/contracts',{name:T+name,provider:'Pigeon Post',renews_on:on(90),renew_months:12,renewal:'by hand',amount:471100,currency:'EUR',period:12,pays_for:pays.map(ref=>({kind:'item',ref}))})
   const who=(await api('/directory',{kind:'user',name:T+'keeper'})).id;for(const [title,refs] of [['clean the rack',[rack]],['open the rack',[rack]],['move the rack',[rack]],['start the show',[show_]]])await api('/knowledge/articles',{revision:0,status:'published',title:T+title,markdown:'Open the dome first.',steward:who,links:refs.map(ref=>({kind:'item',ref})),review_on:on(30)})
   for(const [name,item] of [['frame',rack],['drawer',rack],['shed box',shed]]){const a=await api('/owned/assets',{name:T+name,kind:name==='drawer'?'Part':'Computer'});await api('/owned/assets/'+a.record+'/use',{use:0,item,since:on(0)})}
   return {rack,sky,dome,album,show:show_,shed,lamp}
  },T)
  // One review is overdue. Nobody can save a day that has passed, so the answer is changed on its way.
  const late=async r=>{const a=await r.fetch(),d=await a.json();for(const x of [d,...d.layers.flatMap(l=>l.rows)]){const m=(x.articles||[]).find(a=>a.title===T+'move the rack');if(m){m.overdue=true;m.review_on='2001-02-03';x.articles.sort((a,b)=>b.overdue-a.overdue)}}return r.fulfill({response:a,json:d})}
  await p.route('**/inventory/landscape',late);await p.route('**/inventory/layers/**',late)
  const box=n=>p.locator('.layers .box[data-key="item:'+id[n]+'"]'),number=(n,of)=>box(n).locator('[data-list='+of+']'),list=p.locator('.detail.open .counted .item'),title=p.locator('.detail.open h2'),around=n=>p.locator('main h1:text-is("Around '+T+n+'")').waitFor({timeout:6000})
  const start=async()=>{await p.evaluate(()=>{history.replaceState(null,'','#map=start');mapState=null;show('Map')});await box('rack').waitFor({state:'attached'});for(const more=p.locator('.layer>.quiet:visible');await more.count();)await more.first().click()}
  await start();const rack=await box('rack').locator('.count').evaluateAll(x=>x.map(b=>[b.dataset.list,b.textContent,b.getAttribute('aria-label')].join()));want(rack.join('|')==='impact,4,4 stop with it|assets,2,2 assets|contracts,2,2 contracts|articles,3,3 articles','counts wrongly or in another order: '+rack.join('|'))
  want(!await box('lamp').locator('.count').count(),'shows a number for nothing');want(!/stops? with it/.test(await box('rack').innerText()),'still writes the words into the box')
  const words=async of=>number('rack',of).evaluate(b=>getComputedStyle(b,'::after').content);await number('shed','assets').hover();want((await number('shed','assets').evaluate(b=>getComputedStyle(b,'::after').content)).includes('Asset: '+T+'shed box'),'does not name the asset to a pointer');await number('rack','contracts').hover();want((await words('contracts')).includes('2 contracts'),'does not say its words to a pointer');await number('rack','articles').focus();await p.keyboard.press('Shift+Tab');await p.keyboard.press('Tab');want((await words('articles')).includes('3 articles'),'does not say its words to the keyboard');await shot('words')
  // Impact: as many rows as the number says, and the rest of the map steps back.
  for(let i=0;i<3;i++)await p.keyboard.press('Shift+Tab');await p.keyboard.press('Enter');await list.nth(3).waitFor().catch(()=>want(false,'does not open the list with the keyboard'))
  const rows=(await list.allInnerTexts()).map(x=>x.replace(/\s+/g,' '));want(rows.length===4&&rows.filter(x=>x.includes('directly')).length===2&&rows.some(x=>x.includes(T+'show')&&x.includes('through '+T+'album')),'lists other CIs than the number says: '+rows.join(' | '));want(await title.innerText()==='4 CIs stop with '+T+'rack','names the list wrongly: '+await title.innerText())
  await p.waitForTimeout(250);const dim=async n=>Number(await box(n).evaluate(b=>getComputedStyle(b).opacity))<.5;want(await dim('shed')&&await dim('lamp')&&!await dim('rack')&&!await dim('sky')&&!await dim('show'),'lets the wrong boxes step back')
  const hash=await p.evaluate(()=>location.hash);want(/list=impact/.test(hash)&&!hash.toLowerCase().includes('count'),'has no address of its own, or one with a name: '+hash);want(await number('rack','impact').getAttribute('aria-expanded')==='true','does not say that the list is open')
  want(await number('rack','impact').evaluate(b=>{const r=b.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}),'moves the number out of sight');for(const x of await p.evaluate(look))say('Counts '+kind+' · list',x);await shot('impact')
  await p.keyboard.press('Escape');await p.waitForTimeout(100);want(!await list.count()&&!await dim('shed')&&await number('rack','impact').evaluate(b=>b===document.activeElement),'Escape does not close the list and return to the number')
  await number('rack','impact').click();await list.first().waitFor();await number('rack','impact').click();await p.waitForTimeout(100);want(!await list.count(),'the same number does not close the list')
  // A row leads on, and Back returns to the list. So does the address in a new window.
  await number('rack','impact').click();await list.filter({hasText:T+'album'}).first().click();await around('album').catch(()=>want(false,'a row does not lead to its CI'));await p.goBack();await list.nth(3).waitFor({timeout:6000}).catch(()=>want(false,'Back does not return to the list'))
  const other=await p.context().newPage();await other.route('**/inventory/landscape',late);await other.goto(url+'/'+hash,{waitUntil:'networkidle'});await other.locator('.detail.open .counted .item').nth(3).waitFor({timeout:6000}).catch(()=>want(false,'the address does not open the list'));await other.close()
  // Two assets behind one CI are a list, one is opened at once.
  await number('rack','assets').click();await p.waitForFunction(n=>document.querySelectorAll('.detail.open .counted .item').length===n,2).catch(()=>want(false,'lists other assets than the number says'));want(await title.innerText()==='2 assets stand behind '+T+'rack'&&(await list.allInnerTexts()).every(x=>/Computer|Part/.test(x)),'names the list of assets wrongly: '+await title.innerText());await list.first().scrollIntoViewIfNeeded();await shot('assets')
  await number('shed','assets').click();await p.locator('main>h1:text-is("'+T+'shed box")').waitFor({timeout:6000}).catch(()=>want(false,'one asset does not open at once'));await p.goBack();await box('rack').waitFor({state:'attached'});for(const more=p.locator('.layer>.quiet:visible');await more.count();)await more.first().click()
  // Contracts and articles, without a price and with the overdue one first.
  await number('rack','contracts').click();await p.waitForFunction(n=>document.querySelectorAll('.detail.open .counted .item').length===n,2).catch(()=>want(false,'lists other contracts than the number says'));const deals=await p.locator('.detail.open').innerText();want(deals.includes('Pigeon Post')&&/must be renewed/.test(deals)&&!/4.?711|EUR|€/.test(deals),'says too little or too much about contracts: '+deals);want(!await dim('shed'),'lets the map step back for contracts');await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await axe.run()).violations.map(v=>v.id+' '+v.nodes.length+' × '+v.nodes[0].target)))say('Counts '+kind,v);await shot('contracts')
  await list.first().click();await p.locator('main>h1:has-text('+JSON.stringify(T)+')').waitFor();await p.goBack();await list.nth(1).waitFor({timeout:6000}).catch(()=>want(false,'Back does not return from a contract to the list'))
  await number('rack','articles').click();await p.waitForFunction(n=>document.querySelectorAll('.detail.open .counted .item').length===n,3).catch(()=>want(false,'lists other articles than the number says'));const texts=await list.allInnerTexts();want(texts[0].includes(T+'move the rack')&&/Review was due/.test(texts[0])&&/Review on/.test(texts[1]),'does not put the overdue article first: '+texts.join(' | '));for(const x of await p.evaluate(look))say('Counts '+kind+' · articles',x);await shot('articles')
  // One entry needs no list.
  await start();await number('show','contracts').click();await p.locator('main>h1:has-text("'+T+'film")').waitFor({timeout:6000}).catch(()=>want(false,'one contract does not open at once'));await start();await number('show','articles').click();await p.locator('text="Open the dome first."').first().waitFor({timeout:6000}).catch(()=>want(false,'one article does not open at once'));await start();await number('album','impact').click();await around('show').catch(()=>want(false,'one CI does not open at once'))
  // In the drawing of one CI the lines step back, too, and the CI in the middle can be a row of the list.
  await p.evaluate(k=>show('Map',{key:'item:'+k}),id.show);await number('rack','impact').click();await list.nth(3).waitFor();await p.waitForTimeout(200);want(!await p.locator('.lines .far').count(),'lets lines of the list step back');await shot('chain')
  await list.filter({hasText:T+'show'}).first().click();await p.waitForFunction(n=>document.querySelector('.detail.open h2')?.textContent===n,T+'show').catch(()=>want(false,'the CI in the middle does not open from the list'));await p.goBack();await list.nth(3).waitFor({timeout:6000}).catch(()=>want(false,'Back does not return to the list from the CI in the middle'))
  await p.evaluate(k=>show('Map',{key:'item:'+k}),id.sky);await number('sky','impact').click();await list.nth(1).waitFor();await p.waitForTimeout(200);want(await p.locator('.lines .far').count()===1&&await dim('rack'),'does not let the line to the rack step back')
  // On a phone the words stay, and the address opens the list over the page.
  for(const width of [390,320]){
   await p.setViewportSize({width,height:800});await p.evaluate(()=>{history.replaceState(null,'','#map=start');mapState=null;show('Map')});await p.locator('.walk .box').first().waitFor();want(!await p.locator('.count').count()&&/stops? with it/.test(await p.locator('.walk').innerText()),'has numbers without words on a phone')
   await p.evaluate(h=>{location.hash='';history.replaceState(null,'',h);mapState=null;show('Map')},hash);await list.nth(3).waitFor({timeout:6000}).catch(()=>want(false,'the address opens no list on a phone'));for(const x of await p.evaluate(look))say('Counts '+kind+' · '+width,x);await shot('phone-'+width);await p.keyboard.press('Escape');want(!await list.count(),'the list does not close on a phone')
  }
  await p.unroute('**/inventory/landscape');await p.unroute('**/inventory/layers/**');await p.context().close()
 }
}
// What real use showed: a slow answer, a quick next tap, and a question that nobody could answer.
async function steady(b){
 const p=await open(b,'phone');let wait=0
 await p.route(u=>/^\/(graph|graph\/manage|knowledge)$/.test(u.pathname),async r=>{if(wait)await new Promise(f=>setTimeout(f,wait));await r.continue().catch(()=>{})})
 // The braces matter: with a returned promise the browser would wait for the whole page.
 wait=1500;for(const [area,page] of [['Knowledge','Reference model'],['People','Organization']]){
  await p.evaluate(([a,s])=>{openPage(a,s)},[area,page]);await p.waitForSelector('.loading',{timeout:1300}).catch(()=>say(page,'stays empty while it loads'));await p.waitForSelector('.loading',{state:'detached'}).catch(()=>say(page,'says Loading for ever'))
  await p.evaluate(()=>{show('History')});await p.waitForTimeout(200);await p.evaluate(([a,s])=>{openPage(a,s)},[area,page]);await p.waitForTimeout(60);await p.evaluate(()=>{show('History')});await p.waitForTimeout(1900);const title=await p.textContent('h1');if(title!=='History')say(page,'puts its title on the next page: '+title)
 }
 wait=0;const role=(role,hosts,more)=>({role,hosts,software:null,guess:role,recorded:false,...more})
 await p.route('**/inventory/installed',r=>r.fulfill({json:{machines:3,gone:[],offers:[],roles:[role('base',['dome','pier']),role('star-map',['dome']),role('gallery',['pier'],{recorded:true})]}}))
 await p.evaluate(()=>show('From automation'));const ask=p.locator('main section:has(h2:text-is("Which of these are programs?"))').last();await ask.waitFor();const says=await ask.innerText()
 if(!/You can skip this/.test(says)||!/“star-map” is a recipe that only dome gets/.test(says))say('From automation','does not explain its question: '+says.slice(0,160))
 if(/gallery/.test(says))say('From automation','asks about a program that is a CI already');if(await ask.locator('text=base · 2 machines').isVisible())say('From automation','puts groundwork first')
 for(const x of await p.evaluate(look))say('From automation',x)
 // Locations are a tree and look like one: what is inside stands further in, and each row counts everything below it.
 const wood='Tree '+Date.now();await p.evaluate(async T=>{const add=async v=>{const d=await api('/inventory');return (await api('/inventory',{reason:'Test',revision:d.revision,...v})).ref};const land=await add({kind:'place',name:T+' land',parent:'',category:'Country'}),town=await add({kind:'place',name:T+' town',parent:land}),room=await add({kind:'place',name:T+' room',parent:town});await add({kind:'place',name:T+' other land',parent:''});await add({kind:'item',name:T+' clock',category:'Host',place:room})},wood)
 for(const [width,height] of [[390,844],[1280,900]]){
  await p.setViewportSize({width,height});await p.evaluate(()=>{openPage('Inventory','Locations')});const row=n=>p.locator('.tree summary:has(>.inside)').filter({hasText:n});await row(wood+' room').waitFor()
  const at=async n=>(await row(n).evaluate(e=>e.getBoundingClientRect().left)),[land,town,room,other]=[await at(wood+' land'),await at(wood+' town'),await at(wood+' room'),await at(wood+' other land')]
  if(!(land+12<town&&town+12<room&&land===other))say('Locations','does not show what is inside of what at '+width)
  if(!/ land\s*Country · 1 CI$/.test(await row(wood+' land').innerText())||!/empty$/.test(await row(wood+' other land').innerText()))say('Locations','counts wrongly: '+await row(wood+' land').innerText())
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/tree-'+width+'.png',fullPage:true})
 }
 await p.locator('.tree summary:has(>.inside)').filter({hasText:wood+' room'}).click();for(const x of await p.evaluate(look))say('Locations',x);await p.locator('.tree button:text-is("'+wood+' clock")').click();await p.locator('main>h1:text-is("'+wood+' clock")').waitFor()
 // The network of its address says where a device stands: a list with ticks, and one button on the page of the device.
 await p.setViewportSize({width:390,height:844});const [mast]=await p.evaluate(async T=>{const add=async v=>{const d=await api('/inventory');return (await api('/inventory',{reason:'Test',revision:d.revision,...v})).ref},d=await api('/inventory'),land=Object.entries(d.place).find(([,v])=>v.name===T+' land')[0];await add({kind:'item',name:T+' net',category:'Network segment',place:land,fields:{address_range:'192.0.2.64/26'}});return [await add({kind:'item',name:T+' mast',category:'Host',fields:{address:'192.0.2.70'}}),await add({kind:'item',name:T+' pump',category:'Host',fields:{address:'192.0.2.71'}})]},wood)
 await p.evaluate(()=>show('History'));await p.evaluate(()=>openPage('Inventory','Locations'));const nets=p.locator('article:has(h3:has-text("Their network says where they are"))');await nets.waitFor();for(const x of await p.evaluate(look))say('Locations',x);if(process.env.LOOK_SHOTS)await nets.screenshot({path:process.env.LOOK_SHOTS+'/nets-390.png'})
 await nets.locator('label',{hasText:wood+' mast'}).locator('input').uncheck();await nets.locator('button:text-is("Save 1")').click();await p.locator('text=1 location is saved.').waitFor()
 await p.evaluate(k=>show('Inventory','Items',k),mast);const its=p.locator('.gap:has-text("Its address belongs to the network")');await its.waitFor();for(const x of await p.evaluate(look))say('Location of a device',x);if(process.env.LOOK_SHOTS)await its.screenshot({path:process.env.LOOK_SHOTS+'/netline-390.png'})
 await its.locator('button:text-is("It is in '+wood+' land")').click();await p.locator('text=Saved.').first().waitFor();if(await p.evaluate(async k=>!(await api('/inventory')).item[k].place,mast))say('Location of a device','is not saved')
 // Only what stands somewhere by itself can lack a location: the host, not its virtual machine and not the service.
 const mark='Lamp '+Date.now();await p.evaluate(async n=>{const add=async v=>{const d=await api('/inventory');return (await api('/inventory',{kind:'item',reason:'Test',revision:d.revision,...v})).ref}
  const host=await add({name:n+' host',category:'Host'}),guest=await add({name:n+' guest',category:'Virtual machine'});await add({kind:'relation',subject:guest,name:'runs on',target:host});await add({name:n+' service',category:'Business service'})},mark)
 await p.evaluate(()=>{openPage('Inventory','Locations')});const lost=p.locator('details:has(> summary:has-text("Without a location"))');await lost.locator('> summary').click();const named=(await lost.locator('button').allInnerTexts()).filter(x=>x.startsWith(mark))
 if(named.join()!==mark+' host')say('Locations','lists '+(named.join()||'nothing')+' as without a location')
 // Rules for assistants have a short form of their own, and an article gets the whole one back.
 await p.evaluate(()=>{openPage('Knowledge','Articles')});await p.click('button:text-is("New article")');const what=p.locator('label:has-text("What are you writing?") select'),people=()=>p.locator('main .for-people:visible').count(),whole=await people()
 await what.selectOption('rules');await p.click('button:text-is("Start with an example")');await p.waitForSelector('.preview h2');if(whole<4||await people()||await p.locator('.spot:visible').count())say('Rules for assistants','the form shows what is only for articles')
 if(!/observatory/.test(await p.locator('main textarea').first().inputValue()))say('Rules for assistants','the example is missing');// Publish stands above and below a long form.
 for(const x of await p.evaluate(look))if(!x.endsWith('Publish, Publish'))say('Rules for assistants',x)
 if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/rules-form.png',fullPage:true})
 await what.selectOption('article');if(await people()!==whole)say('Rules for assistants','an article does not get its form back')
 if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/roles-390.png',fullPage:true})
 await p.context().close()
}
// Outages of the past: nobody looked, nothing happened, and a list with the newest first.
async function gone(b){
 const p=await open(b,'phone'),T=h=>new Date(Date.now()-h*36e5).toISOString(),row=(h,s,along=[])=>({item:'x',name:'Dome host',starts:T(h),ends:T(h-s/3600),seconds:s,tool:'Night watcher',along});let said
 await p.route('**/outages/*',r=>r.fulfill({json:said}));const some=await p.evaluate(async()=>{const d=await api('/inventory');return Object.entries(d.item).find(([,o])=>d.class[o.category].name!=='Service')[0]})
 for(const [name,d,words] of [['unwatched',{own:true,watched:false,since:null,days:90,count:0,seconds:0,rows:[]},/nothing is known about earlier outages/],['calm',{own:true,watched:true,since:T(48),days:90,count:0,seconds:0,rows:[]},/No outages since /],
  ['often',{own:true,watched:true,since:T(2400),days:90,count:7,seconds:58000,rows:[row(20,7200,[{item:'g',name:'Gate'}]),row(90,900),row(200,28000),row(400,3000),row(700,7000),row(800,8000),row(900,3900)]},/7 outages in the last 90 days, 16 h 7 min in all[^]*2 h · [^]*needed by it: Gate[^]*Show all 7/]]){
  said=d;await p.evaluate(i=>show('Inventory','Items',i),some);const box=p.locator('.folds>details').filter({has:p.locator('summary',{hasText:/^Outages/})});await box.waitFor();await box.locator('>summary').click();await box.locator('p').first().waitFor()
  const text=await box.innerText();if(!words.test(text))say('Outages · '+name,'says: '+text.slice(0,200));for(const x of await p.evaluate(look))say('Outages · '+name,x);await p.evaluate(()=>show('History'));await p.waitForTimeout(200)
 }
 await p.context().close()
}
// An opened article begins with its text. On a phone it has the page for itself, and both ways back lead to where the person came from.
async function textFirst(b){
 for(const kind of ['desk','night','phone','small']){
  const p=await open(b,kind),small=['phone','small'].includes(kind),want=(ok,text)=>{if(!ok)say('Opened article · '+kind,text)},T='Star chart '+kind
  const id=await p.evaluate(async T=>{const d=await api('/inventory'),item=Object.keys(d.item).find(i=>d.item[i].name.includes('"'))||Object.keys(d.item)[0],me=(await api('/auth/me')).person.id,save=(title,more)=>api(docsURL,{revision:0,title,markdown:'Look at the dome first.\n\n## Steps\n\nThen close it.',links:[{kind:'item',ref:item,inherit:false}],note:'',steward:me,status:'published',...more})
   return {item,name:d.item[item].name,one:(await save(T,{review_on:'2099-01-01'})).article,late:(await save(T+' late',{review_on:'2099-01-01'})).article}},T)
  // Time passes: the server never publishes with a day that is over.
  await p.route('**/knowledge/articles/'+id.late+'?*',async r=>{const a=await r.fetch();await r.fulfill({response:a,json:{...await a.json(),overdue:true,review_on:'2020-01-02'}})})
  const text=p.locator('.reading>article .markdown'),h1=()=>p.locator('main>h1').innerText(),top=()=>text.evaluate(e=>Math.round(e.getBoundingClientRect().top+scrollY)),listed=p.locator('.reading>.panel')
  await p.evaluate(i=>show('Inventory','Items',i),id.item);await p.locator('.itemhead').waitFor();await p.evaluate(i=>show('Knowledge',{article:i}),id.one);await text.waitFor()
  if(small){want(await top()<=320,'the text begins at '+await top());want(!await listed.isVisible()&&!await p.locator('main input[type=search]').isVisible(),'the list stands above the article')}
  else want(await listed.isVisible(),'the list is not beside the article')
  want(await text.evaluate(e=>!!(e.compareDocumentPosition(document.querySelector('.aboutit'))&4)),'the details stand before the text')
  for(const x of await p.evaluate(look))want(false,x);await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await window.axe.run(document.querySelector('main'),{runOnly:['wcag2a','wcag2aa']})).violations.map(v=>v.id+' '+v.nodes[0].target)))want(false,v)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/opened-'+kind+'.png',fullPage:true})
  await p.goBack();await p.locator('.itemhead').waitFor().catch(()=>want(false,'Back does not lead to the CI it was opened from'))
  await p.evaluate(i=>show('Knowledge',{article:i}),id.late);await text.waitFor();want(await p.locator('.reading>article .tag:has-text("Review overdue")').evaluate(e=>!!(e.compareDocumentPosition(document.querySelector('.reading>article .markdown'))&4)).catch(()=>false),'an overdue review is not named above the text')
  await p.locator('.aboutit button:text-is('+JSON.stringify(id.name)+')').click();await p.locator('main>h1:text-is('+JSON.stringify(id.name)+')').waitFor().catch(()=>want(false,'a linked CI does not open'))
  if(small){
   await p.evaluate(()=>show('Knowledge',{page:'Articles'}));const find=p.locator('main input[type=search]').first();await find.fill(T);await p.locator('.reading .item').nth(1).waitFor();await p.waitForTimeout(300)
   want(!await p.locator('.reading>article').isVisible(),'an article stands below the list although none was opened');if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/opened-list-'+kind+'.png'})
   for(const x of await p.evaluate(look))want(false,x)
   for(const how of ['link','browser']){
    await p.locator('.reading .item').first().click();await text.waitFor();want(!await listed.isVisible(),'a press in the list does not give the article the page')
    how==='link'?await p.locator('button:text-is("← All articles")').click():await p.goBack()
    await listed.waitFor();await p.waitForTimeout(200);want(await p.locator('main input[type=search]').first().inputValue()===T,'the way back ('+how+') loses the search')
   }
  }
  await p.unrouteAll({behavior:'ignoreErrors'});await p.evaluate(async ids=>{for(const id of ids){const a=await api(docsURL+'/'+id);await api(docsURL,{article:a.article,revision:a.revision,title:a.title,markdown:a.markdown,links:a.links,status:'archived',note:'Archived',steward:a.steward})}},[id.one,id.late]);await p.context().close()
 }
}
// A draft is published where it is read: whoever keeps it stands on top, and the next draft follows. Without a steward nothing is published.
async function publishing(b){
 const p=await open(b,'desk'),save=(title,steward='')=>p.evaluate(x=>api(docsURL,{revision:0,title:x[0],markdown:'## Steps\n\nLook at the dome.',links:[],status:'draft',note:'',steward:x[1]}),[title,steward])
 const keeper=await p.evaluate(()=>api('/directory',{kind:'user',name:'Dome keeper',active:true,members:[]})),two=await save('Second dome draft'),one=await save('First dome draft')
 for(const width of [1280,390]){
  await p.setViewportSize({width,height:844});await p.evaluate(id=>show('Knowledge',{article:id,latest:true}),width>400?one.article:two.article)
  const bar=p.locator('.publish'),who=bar.locator('select'),go=bar.locator('button:text-is("Publish")');await go.waitFor()
  if(await p.locator('main .primary:visible').count()!==1)say('Publish '+width,'has more than one main button')
  for(const x of await p.evaluate(look))say('Publish '+width,x)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/publish-'+width+'.png'})
  const title=await p.locator('.reading article h2').first().innerText(),order=await p.evaluate(()=>document.querySelector('.publish').compareDocumentPosition(document.querySelector('.reading article h2'))&4);if(!order)say('Publish '+width,'the steward does not stand above the title')
  await who.selectOption('');await go.click();if(!/Choose who keeps/.test(await bar.innerText()))say('Publish '+width,'does not say that a steward is missing')
  await who.selectOption({label:'Dome keeper'});await go.click();await p.locator('[role=status]:has-text("Published “'+title+'”")').waitFor().catch(()=>say('Publish '+width,'does not say that it is published'))
  const kept=await p.evaluate(t=>api(docsURL).then(d=>d.published.find(a=>a.title===t)),title);if(kept?.steward!==keeper.id)say('Publish '+width,'is not published with the chosen steward')
 }
 if(await p.locator('.publish').count()&&await p.locator('.reading article h2:text-is("First dome draft")').count())say('Publish','offers to publish what is published')
 for(const x of [one,two])await p.evaluate(async id=>{const a=await api(docsURL+'/'+id);await api(docsURL,{article:a.article,revision:a.revision,title:a.title,markdown:a.markdown,links:a.links,status:'archived',note:'Archived',steward:a.steward})},x.article)
 await p.context().close()
}
// A contract that needs a decision is answered on its task. The task says what to do, and the answer ends it.
async function goesOn(b){
 const p=await open(b,'desk'),on=n=>new Date(Date.now()+n*864e5).toISOString().slice(0,10),made=[]
 await p.route('**/tasks',async r=>{if(r.request().method()!=='GET')return r.continue();const a=await r.fetch(),d=await a.json();await r.fulfill({response:a,json:{...d,tasks:d.tasks.filter(t=>/^Dome (news|line)/.test(t.title))}})})
 for(const width of [1280,390]){
  const name='Dome news '+width,save=(name,v)=>p.evaluate(async x=>api('/owned/contracts',{name:x[0],provider:'Pigeon Post',renewal:'automatic',party:(await api(docsURL)).me||null,...x[1]}),[name,v])
  made.push(name,'Dome line '+width);await save(name,{renews_on:on(10),renew_months:12});await save('Dome line '+width,{renews_on:on(3),renew_months:1})
  await p.setViewportSize({width,height:844});await p.evaluate(()=>show('Today'));await p.evaluate(()=>show('My tasks'))
  const card=p.locator('main article:has(h2:text-is('+JSON.stringify(name)+'))'),keep=card.locator('button:text-is("Keep it for another year")');await keep.waitFor().catch(()=>say('Contract task '+width,'has no button that answers it'))
  if(!/cancel it with Pigeon Post/.test(await card.innerText()))say('Contract task '+width,'does not say how it ends')
  // On its own page too: one press, then the button is gone.
  const other='Dome news page '+width;made.push(other);await save(other,{renews_on:on(10),renew_months:12});await p.evaluate(async n=>show('Inventory','Contracts',(await api('/owned')).contracts.find(c=>c.name===n).record),other)
  const there=p.locator('main button:text-is("Keep it for another year")');await there.click();await p.locator('main:has-text("Done, nothing more to do. It goes on until")').waitFor().catch(()=>say('Contract '+width,'does not say that it is done'));if(await there.count())say('Contract '+width,'offers to move the date once more')
  for(const x of await p.evaluate(look))say('Contract '+width,x);if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/done-'+width+'.png'})
  await p.evaluate(()=>show('My tasks'));await keep.waitFor()
  if(await p.locator('main:has-text("Dome line")').count())say('Contract task '+width,'asks about a contract that renews every month')
  for(const x of await p.evaluate(look))say('Contract task '+width,x)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/keep-'+width+'.png'})
  await keep.click();await p.locator('[role=status]:has-text("“'+name+'” goes on")').waitFor().catch(()=>say('Contract task '+width,'does not say that it goes on'));await card.waitFor({state:'detached'}).catch(()=>say('Contract task '+width,'stays after the answer'))
 }
 await p.evaluate(async names=>{for(const c of (await api('/owned')).contracts.filter(c=>names.includes(c.name)))await api('/owned/contracts',{name:c.name,provider:c.provider,renewal:'none',state:'ended',record:c.record,revision:c.revision})},made)
 await p.unrouteAll({behavior:'ignoreErrors'});await p.context().close()
}
// What is saved on another page ends its task in the menu too. And a connected source that nobody read asks for it.
async function trueTasks(b){
 const p=await open(b,'desk'),count=()=>p.evaluate(()=>+(menuAreas().find(b=>b.dataset.area==='Today').dataset.count||0))
 const made=await p.evaluate(async()=>{const x=[];for(const t of ['Dome paper one','Dome paper two'])x.push(await api(docsURL,{revision:0,title:t,markdown:'Look.',links:[],status:'draft',note:'',steward:(await api(docsURL)).me||''}));await countTasks();return x}),before=await count()
 await p.evaluate(id=>show('Knowledge',{article:id,latest:true}),made[0].article);const title=p.locator('.reading article h2');await p.locator('.reading article h2:text-is("Dome paper one")').waitFor()
 await p.locator('main button:text-is("Archive")').click();await p.locator('dialog[open] button:text-is("Continue")').click();await p.locator('[role=status]:has-text("Archived “Dome paper one”")').waitFor().catch(()=>say('Archive','does not say that it is archived'))
 let now=before;for(let i=0;i<20&&(now=await count())===before;i++)await p.waitForTimeout(150);if(now!==before-1)say('Archive','leaves the number of tasks at '+now+', it was '+before)
 if(await title.first().innerText().catch(()=>'')==='Dome paper one')say('Archive','does not go on to the next draft')
 await p.evaluate(async id=>{await api(docsURL,{article:id,revision:1,title:'Dome paper two',markdown:'Look.',links:[],status:'archived',note:'Archived'})},made[1].article)
 let asks=true,sent=[],whole=false
 await p.route('**/tasks',async r=>{if(r.request().method()!=='GET')return r.continue();const a=await r.fetch(),d=await a.json(),t={key:'source:star:dome',version:'new',kind:'source',title:'Star reader · dome was not read yet',ask:'It is connected, and nothing of it is here yet. Reading changes nothing. You decide about each find afterwards.',since:null,overdue:false,mine:true,why:'Only an administrator starts a reading',for:null,services:0,source:{provider:'star',connection:'dome',name:'Star reader · dome',new:true,minutes:360}};await r.fulfill({response:a,json:{...d,tasks:asks?[t]:[]}})})
 await p.route('**/inventory/discover?**',r=>{sent.push('read');asks=!whole;return r.fulfill({json:{outcome:whole?'complete':'partial',problem:'The dome was closed.'}})})
 await p.route('**/inventory/schedule**',r=>{if(r.request().method()==='POST')sent.push(r.request().postDataJSON());return r.fulfill({json:{revision:4,state:'on'}})})
 for(const width of [1280,390]){
  asks=true;whole=false;sent=[];await p.setViewportSize({width,height:844});await p.evaluate(()=>show('Today'));await p.evaluate(()=>show('My tasks'))
  const card=p.locator('main article:has(h2:text-is("Star reader · dome was not read yet"))'),go=card.locator('button:text-is("Read it now and every 6 hours")');await go.waitFor()
  for(const x of await p.evaluate(look))say('Source task '+width,x)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/source-'+width+'.png'})
  await go.click();await card.locator('[role=alert]:has-text("The dome was closed.")').waitFor().catch(()=>say('Source task '+width,'hides that not everything could be read'));if(sent.length!==1)say('Source task '+width,'turns on what could not be read')
  whole=true;await go.click();await p.locator('[role=status]:has-text("Star reader · dome was read")').waitFor().catch(()=>say('Source task '+width,'does not say that it was read'))
  const x=sent.at(-1);if(x?.action!=='on'||x.minutes!==360||x.connection!=='dome'||x.revision!==4)say('Source task '+width,'does not turn on the regular reading: '+JSON.stringify(sent))
 }
 await p.unrouteAll({behavior:'ignoreErrors'});await p.context().close()
}
// Two people with one name: one press answers it, and the question is gone. A CI is never asked about on this list.
async function sameNames(b){
 const p=await open(b,'desk'),made=[]
 for(const width of [1280,390]){
  const name='Dome guest '+width;await p.evaluate(async n=>{await api('/directory',{kind:'user',name:n,active:true,members:[]});await api('/graph/records',{type:'entity',kind:'Person',name:n,evidence:'Club list',authority:'Club'})},name)
  await p.setViewportSize({width,height:844});await p.evaluate(()=>show('Today'));await p.evaluate(()=>show('Duplicates'))
  const box=p.locator('main article:has(h3:text-is('+JSON.stringify(name)+'))'),two=box.locator('button:text-is("Two different ones")');await two.waitFor().catch(()=>say('Same names '+width,'is not asked with two buttons'))
  if(await box.locator('input').count())say('Same names '+width,'asks for more than an answer')
  for(const x of await p.evaluate(look))say('Same names '+width,x);if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/names-'+width+'.png',fullPage:true})
  await two.click();await p.locator('[role=status]:has-text("You are not asked about these two again.")').waitFor().catch(()=>say('Same names '+width,'does not confirm the answer'));if(await box.count())say('Same names '+width,'asks again')
 }
 await p.context().close()
}
// A wireless device from an article: the article is linked with the same yes, and its asset is one more press.
async function writtenFind(b){
 const p=await open(b,'desk');let sent=[],asset=0
 const card={id:'finding:star',version:'v1',record:'Comet Go',at:{provider:'unifi',connection:'dome',ref:'star'},by:'UniFi · dome',on:'2026-01-02T10:00:00Z',how:'',doubt:'',says:'It is on your Wi-Fi and not in your inventory yet.',target:'',sure:false,what:'new',category:'Connected device',own:true,matches:[],
  question:'Is this the “Comet Go” from your article “Charging at the dome”?',lines:[['Class',null,'Connected device'],['Location',null,'Dome yard']],values:[{attribute:'mac',before:null,after:'00:00:5e:00:53:01'}],articles:[{id:'paper',title:'Charging at the dome',why:'named once in the text'}]}
 await p.route('**/tasks',async r=>{if(r.request().method()!=='GET')return r.continue();const a=await r.fetch(),d=await a.json(),t={key:'new:unifi:dome',version:'1',kind:'finding',title:card.question,ask:'',since:'2026-01-02',mine:true,for:'you',why:'New records belong to nobody yet',services:0,count:1,cards:[card]};return r.fulfill({json:{...d,manager:true,can_write:true,tasks:sent.length?[]:[t]}})})
 await p.route('**/tasks/answer',r=>{sent.push(r.request().postDataJSON());return r.fulfill({json:{said:'“Comet Go” is in your inventory. 1 article linked.',answers:[1],made:['comet']}})})
 await p.route('**/owned/suggested',r=>{if(r.request().method()==='POST'){asset++;return r.fulfill({json:{added:1}})}return r.fulfill({json:{assets:[{item:'comet',name:'Comet Go',kind:'Household device',maker:'',model:'',place:''}]}})})
 for(const width of [1280,390]){
  sent=[];asset=0;await p.setViewportSize({width,height:844});await p.evaluate(()=>show('Today'));await p.evaluate(()=>show('My tasks'))
  const box=p.locator('main article:has(h2:text-is('+JSON.stringify(card.question)+'))'),tick=box.locator('label:has-text("Link the article “Charging at the dome”") input');await tick.waitFor()
  if(!await tick.isChecked())say('Written find '+width,'does not offer to link the article')
  for(const x of await p.evaluate(look))say('Written find '+width,x)
  if(process.env.LOOK_SHOTS)await box.screenshot({path:process.env.LOOK_SHOTS+'/find-'+width+'.png'})
  if(width===390)await tick.uncheck()
  await box.locator('button:text-is("Add it")').click();const own=p.locator('button:text-is("Add it as an asset")');await own.waitFor().catch(()=>say('Written find '+width,'does not offer the asset'))
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/found-'+width+'.png'})
  const want=width===390?0:1;if(sent[0]?.replies[0].articles?.length!==want)say('Written find '+width,'links another article than ticked: '+JSON.stringify(sent[0]))
  const back=await p.locator('main article.saved button:text-is("Undo")').boundingBox();if(back&&back.height>60)say('Written find '+width,'squeezes the way back')
  await own.click();await p.locator('[role=status]:has-text("The asset is added.")').waitFor().catch(()=>say('Written find '+width,'does not say that the asset is there'));if(asset!==1)say('Written find '+width,'did not add the asset')
 }
 await p.unrouteAll({behavior:'ignoreErrors'});await p.context().close()
}
// The rules who helps: one answer for first help, and an ordered list for who repairs.
// Something does not work: one sentence is enough, and the record says who has it, on a phone, on a small phone and on a desk.
async function brokenThings(b){
 for(const kind of ['desk','phonenight','small']){
  const p=await open(b,kind),want=(ok,text)=>{if(!ok)say('Incidents · '+kind,text)}
  const id=await p.evaluate(async()=>{
   const d=await api('/inventory');const save=async body=>(await api('/inventory',{revision:(await api('/inventory')).revision,reason:'Members hear the sky talk',...body})).ref
   const old=Object.entries(d.item).find(([,o])=>o.name==='Sky radio')?.[0];if(old)return old
   const ref=await save({kind:'item',name:'Sky radio',category:'Business service'}),steward=Object.keys((await api('/knowledge/articles')).directory)[0]
   await api('/knowledge/articles',{revision:0,status:'published',title:'Wake the sky radio',markdown:'Look at the light.\n\n## Wake it\n\n1. Press the button.\n2. Wait a minute.',steward,links:[{kind:'item',ref,inherit:false}],note:'Checked'});return ref
  })
  await p.evaluate(()=>show('Incidents',{report:''}));const said=p.getByLabel('Say it in your own words');await said.waitFor()
  for(const x of await p.evaluate(look))say('Incidents · '+kind,x)
  want(!/priority|urgen/i.test(await p.innerText('main')),'asks for a priority')
  await p.locator('button:text-is("Send")').click();want((await p.innerText('main')).includes('Please fill this in'),'sends an empty report')
  await said.fill('The sky radio is silent');await p.waitForFunction(id=>[...document.querySelectorAll('main select')].some(s=>s.value===id),id,{timeout:8000}).catch(()=>want(false,'does not suggest the service from the words'))
  const add_=await p.locator('main').innerText();want(add_.includes('Suggested from your words')||add_.includes('Is it one of these?'),'does not say that the service is only suggested')
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/report-'+kind+'.png',fullPage:true})
  await p.locator('button:text-is("Send")').click();await p.locator('main .levels').waitFor();await p.waitForFunction(()=>!document.querySelector('main .answers .wait'),null,{timeout:20000}).catch(()=>want(false,'never says what the tools reported'))
  for(const x of await p.evaluate(look))say('One incident · '+kind,x)
  const text=await p.innerText('main');want(['Level 1','Level 2','What is known','How it went','assumed'].every(t=>text.toLowerCase().includes(t.toLowerCase())),'leaves something out: '+text.slice(0,200))
  want(await p.locator('main .levels [aria-current]').count()===1,'does not say who has it now')
  const way=p.locator('main .fixes details.article').first();want(await way.count()===1,'does not offer the article in place')
  if(await way.count()){await way.locator('summary').click();await way.locator('.markdown li').first().waitFor();const seen=await way.evaluate(d=>({number:getComputedStyle(d.querySelector('.markdown li')).display,wide:d.getBoundingClientRect().width/d.closest('li').getBoundingClientRect().width}));want(seen.number==='list-item'&&seen.wide>.95,'squeezes an article or takes its numbers: '+JSON.stringify(seen));for(const x of await p.evaluate(look))say('An article at an incident · '+kind,x)}
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/incident-'+kind+'.png',fullPage:true})
  // With the keyboard only: what helped, and whether it is repaired.
  await p.locator('button:text-is("Something else helped")').focus();await p.keyboard.press('Enter');await p.keyboard.type('Turned the aerial');await p.locator('button:text-is("Next")').focus();await p.keyboard.press('Enter')
  want(await p.evaluate(()=>document.activeElement.textContent)==='Yes, it is repaired','does not ask whether it is repaired');await p.keyboard.press('Enter')
  await p.locator('text=What should the next person know?').waitFor().catch(()=>want(false,'does not close when who repaired it also reported it'))
  for(const x of await p.evaluate(look))say('A closed incident · '+kind,x);want(await p.locator('button:text-is("Something else helped")').count()===0,'a closed record can still be changed')
  await p.evaluate(()=>show('Incidents'));await p.locator('main .item:has-text("The sky radio is silent")').first().waitFor();for(const x of await p.evaluate(look))say('Incidents, the list · '+kind,x)
  await p.context().close()
 }
}
async function helpRules(b){
 for(const kind of ['desk','night','phone','small']){
  const p=await open(b,kind),want=(ok,text)=>{if(!ok)say('Assignment rules '+kind,text)},T='Rule '+kind+' '
  const id=await p.evaluate(async T=>{
   let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Keeps the club going',...body});revision=(await api('/inventory')).revision;return r.ref}
   const hill=await save({kind:'place',name:T+'hill',parent:''}),mast=await save({kind:'item',name:T+'mast',category:'Host',place:hill}),me=(await api('/auth/me')).person.id,d=await api('/assign')
   const crew=(await api('/agents/access')).groups[0],agent=(await api('/agents/new',{name:T+'helper',party:me,group:crew.group||crew.id||'00000000-0000-4000-8000-000000000001'})).agent
   await api('/assign',{revision:d.revision,first:null,lines:[],rest:{party:null}});return {hill,mast,me,agent}},T)
  await p.evaluate(()=>show('Tasks'));const row=n=>p.locator('.assign>li').nth(n),field=(at,l)=>at.locator('label:has-text('+JSON.stringify(l)+') select'),main=p.locator('main')
  await row(0).locator('.covers:has-text("Covers")').waitFor();want(await p.locator('.assign>li').count()===1&&/Everything else/.test(await row(0).innerText()),'does not begin with one line for everything else');want(!await main.locator('.primary:visible').count(),'offers to save before anything is changed')
  await field(main,'Who gives first help').selectOption({label:T+'helper · agent'});want(!(await field(row(0),'Who repairs').innerText()).includes(T+'helper'),'offers an agent for repairs')
  await main.locator('button:text-is("Add a line")').press('Enter');want(await p.evaluate(()=>document.activeElement===document.querySelector('.assign>li select')),'the keyboard does not go to the new line');want(/Choose what is missing/.test(await row(0).innerText()),'does not say that the line is not finished')
  await field(row(0),'Location').selectOption(id.hill);await field(row(0),'Who repairs').selectOption(id.me);await row(0).locator('.covers:has-text("Covers 1 CI")').waitFor().catch(()=>want(false,'does not count before saving'))
  await main.locator('button:text-is("Add a line")').click();await field(row(1),'Class').selectOption('Host');await field(row(1),'Who repairs').selectOption(id.me);await row(1).locator('.covers:has-text("Covers")').waitFor()
  await row(1).locator('button:text-is("↑")').focus();await p.keyboard.press('Enter');await row(1).locator('.covers:has-text("Covers no CI")').waitFor().catch(()=>want(false,'a line below a wider one still covers something'));want(await field(row(0),'Class').inputValue()==='Host','does not move up with the keyboard')
  want(await p.evaluate(()=>document.activeElement.closest('.assign li')===document.querySelector('.assign>li')),'the keyboard loses the moved line');await row(0).locator('button:text-is("Remove")').click();await row(0).locator('.covers:has-text("Covers 1 CI")').waitFor()
  for(const t of await p.evaluate(look))want(false,t);await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await window.axe.run(document.querySelector('main'),{runOnly:['wcag2a','wcag2aa']})).violations.map(v=>v.id+' '+v.nodes[0].target)))want(false,v)
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/rules-'+kind+'.png',fullPage:true})
  await main.locator('button:text-is("Save the rules")').click();await main.locator('[role=status]:text-is("Saved.")').waitFor();want(await p.locator('.assign>li').count()===2&&await field(main,'Who gives first help').inputValue()==='agent '+id.agent,'does not keep what was saved')
  await p.evaluate(k=>show('Inventory','Items',k),id.mast);const fold=p.locator('main h2:text-is("Ownership")').locator('xpath=../..');const said=fold.locator('text=/Level 1, gives first help/');await said.waitFor().catch(()=>want(false,'the page of a CI does not name first help'));const text=await fold.innerText();want(text.includes(T+'helper · agent')&&text.includes('Level 2, helps through the rule “'+T+'hill”'),'the page of a CI does not say which rule it is: '+text.slice(0,300))
  if(process.env.LOOK_SHOTS)await fold.screenshot({path:process.env.LOOK_SHOTS+'/rules-ci-'+kind+'.png'})
  await p.evaluate(async()=>{const d=await api('/assign');await api('/assign',{revision:d.revision,first:null,lines:[],rest:{party:null}})});await p.context().close()
 }
}
// One of several is enough: said on the page of a CI, and read before a restart, on the map and by a screen reader.
async function enough(b){
 for(const kind of ['desk','night','phone','small']){
  const p=await open(b,kind),want=(ok,text)=>{if(!ok)say('One is enough '+kind,text)},T='Pair '+kind+' ',main=p.locator('main'),wide=!['phone','small'].includes(kind)
  const id=await p.evaluate(async T=>{
   let {revision}=await api('/inventory');const save=async body=>{const r=await api('/inventory',{revision,reason:'Keeps the club going',...body});revision=(await api('/inventory')).revision;return r.ref}
   const item=(name,category)=>save({kind:'item',name:T+name,category}),link=(subject,name,target)=>save({kind:'relation',subject,name,target})
   const club=await item('club names','Business service'),one=await item('first name server','Virtual machine'),two=await item('second name server','Virtual machine'),hall=await item('hall box','Host')
   await link(club,'depends-on',one);await link(one,'runs-on',hall);await link(two,'runs-on',hall);return {club,one,two,hall}},T)
  const page=x=>p.evaluate(x=>show('Inventory','Items',x),x),fold=p.locator('.folds>details:has(>summary:has-text("Relationships"))'),axes=async(what,but=/^$/)=>{for(const x of await p.evaluate(look))if(!but.test(x))want(false,what+': '+x);await p.evaluate(axe);for(const v of await p.evaluate(async()=>(await window.axe.run(document.querySelector('main'),{runOnly:['wcag2a','wcag2aa']})).violations.map(v=>v.id+' '+v.nodes[0].target)))want(false,what+': '+v);if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/enough-'+what.replace(/ /g,'-')+'-'+kind+'.png',fullPage:true})}
  // With one of them there is nothing to choose from.
  await page(id.club);await fold.locator('summary').first().click();await fold.locator('.item:has-text("first name server")').waitFor();await p.waitForTimeout(300);want(!await fold.locator('text=One of several is enough').count(),'offers a reserve where there is only one')
  await p.evaluate(async x=>{const {revision}=await api('/inventory');await api('/inventory',{revision,reason:'Checked',kind:'relation',subject:x.club,name:'depends-on',target:x.two})},id)
  await p.evaluate(()=>show('Today'));await page(id.club);await fold.locator('summary').first().click();await fold.locator('button:text-is("Say that one is enough")').click()
  const sheet=p.locator('dialog.sheet[open]');await sheet.locator('label.tick').first().waitFor();await sheet.locator('button:text-is("Save")').click();want(/at least two/.test(await sheet.locator('[role=alert]').innerText()),'saves without a choice')
  for(const t of await sheet.locator('label.tick input').all())await t.check();await axes('form',/main buttons/);want(await sheet.locator('label:has-text("Article that says how") select').isVisible(),'does not ask for the article if somebody has to switch')
  await sheet.locator('label:has-text("If one of them stops") select').selectOption('itself');want(!await sheet.locator('label:has-text("Article that says how") select').isVisible(),'asks for an article although nobody has to switch');await sheet.locator('button:text-is("Save")').click()
  const card=fold.locator('.enough').first();await card.waitFor();const text=await card.innerText()
  for(const t of ['One of 2 is enough','Never tried','Both need '+T+'hall box. If it fails, both fail.'])want(text.includes(t),'does not say: '+t);await axes('page')
  // Before a restart: the service goes on, and nobody saw that yet. The host takes both with it.
  await p.evaluate(x=>show('Restart',x),id.one);await p.locator('.verdict .answer').waitFor();const hit=await main.innerText();want(await p.locator('.verdict .answer').innerText()==='Look first','says yes although no tool can see the other one')
  for(const t of ['Keeps running on '+T+'second name server','There is no reserve until '+T+'first name server is back','Nobody tried yet'])want(hit.includes(t),'does not say before a restart: '+t);await axes('restart')
  await p.evaluate(x=>show('Restart',x),id.hall);await p.locator('.verdict .answer:text-is("Ask first")').waitFor().catch(()=>want(false,'takes the host of both for harmless'))
  // On the map, in words and for a screen reader.
  await p.evaluate(x=>show('Map',{key:'item:'+x}),id.club);await main.locator('[data-enough]').first().waitFor();want((await main.locator('[data-enough]').first().innerText()).startsWith('One of 2 is enough for '+T+'club names'),'the map does not name the group')
  if(wide){const lines=await main.locator('.lines [data-edge][aria-label*="One of 2 is enough"]').count();want(lines===2,'a screen reader hears it at '+lines+' lines');want((await main.locator('.box:has-text("first name server")').first().innerText()).includes('One of 2 is enough'),'the box does not say it')}
  else want((await main.locator('.chain').innerText()).includes('One of 2 is enough'),'the list does not say it')
  await axes('map');await p.evaluate(x=>show('Map',{key:'item:'+x}),id.one);await main.locator('text=/Keeps running without it/').first().waitFor().catch(()=>want(false,'the map of one of them does not say what goes on'))
  await p.waitForTimeout(300);want(!await main.locator('h2:has-text("Other links")').count(),'names the same link twice')
  if(process.env.LOOK_SHOTS)await p.screenshot({path:process.env.LOOK_SHOTS+'/enough-member-'+kind+'.png',fullPage:true})
  // Taken back, all of them are needed again.
  await page(id.club);await fold.locator('summary').first().click();await card.locator('button:text-is("All are needed")').click();await p.locator('dialog.asks button:text-is("Continue")').click();await fold.locator('button:text-is("Say that one is enough")').waitFor({state:'attached'})
  await p.context().close()
 }
}
(async()=>{
 if(pictures)fs.mkdirSync(pictures,{recursive:true})
 const b=await chromium.launch({executablePath:process.env.CHROME});b.on('disconnected',()=>console.log('The browser ended'))
 await firstDay(b)
 const p=await open(b,'desk');await fill(p);await p.context().close()
 const [n]=await Promise.all([...Object.keys(WINDOWS).map(kind=>pages(b,kind)),reader(b)]);await Promise.all([card(b),steady(b)]);await habits(b);await strangers(b);await editor(b);await answers(b);await comeBack(b);await joining(b);await firstPage(b);await mailCard(b);await whichContract(b);await oneSign(b);await walk(b);await counted(b);await placed(b);await lists(b);await helpRules(b);await enough(b);await brokenThings(b);await gone(b);await textFirst(b);await publishing(b);await goesOn(b);await trueTasks(b);await sameNames(b);await writtenFind(b);await b.close()
 const many={};for(const w of wrong){const parts=w.split(' · '),what=parts.pop();(many[what]||=[]).push(parts.join(' · '))}
 if(wrong.length>40){console.log(Object.entries(many).map(([w,at])=>at.length+' times · '+w+' · first at '+at[0]).join('\n'));process.exit(1)}
 console.log(wrong.length?wrong.join('\n')+'\n'+wrong.length+' findings':'PASS '+n+' pages in '+Object.keys(WINDOWS).length+' windows, menu, day and night')
 process.exit(wrong.length?1:0)
})()
