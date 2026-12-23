// Every long list in the app can be searched. The field stays the ordinary one, so labels, values and what happens
// after a choice do not change. Only what opens is different: a search box with the entries that fit.
const PICK_FROM=12,PICK_SHOWN=100
// Å is found with a, ø with o, and capital letters do not matter.
const pickFold=t=>String(t).toLowerCase().replace(/ø/g,'o').replace(/æ/g,'ae').replace(/ß/g,'ss').normalize('NFKD').replace(/\p{M}/gu,'').replace(/\s+/g,' ').trim()
function pickMatch(options,text){
 const words=pickFold(text).split(' ').filter(Boolean);if(!words.length)return options
 return options.map((o,i)=>{
  const t=pickFold(o.text)
  if(!words.every(w=>t.includes(w)))return null
  // The exact name comes first, then names that begin like this, then words that do.
  const first=words[0],said=words.join(' '),name=pickFold(o.text.split(' · ')[0]),rank=name===said?0:t.startsWith(said)?1:t.startsWith(first)?2:t.split(/[^\p{L}\p{N}]+/u).some(x=>x.startsWith(first))?3:4
  return [rank,i,o]
 }).filter(Boolean).sort((a,b)=>a[0]-b[0]||a[1]-b[1]).map(r=>r[2])
}
// Items by name with their class. The short ID is shown only where two of them would look the same.
function itemChoices(d,keep=()=>true,more=()=>''){
 const rows=Object.entries(d.item).filter(([id,o])=>keep(o,id)).map(([id,o])=>[id,o.name+' · '+(d.class[o.category]?.name||o.category)+more(o,id)]),n=new Map()
 for(const [,t] of rows)n.set(t,(n.get(t)||0)+1)
 return rows.map(([id,t])=>[id,n.get(t)>1?t+' · '+id.slice(0,6):t]).sort((a,b)=>a[1].localeCompare(b[1]))
}
let picking=null
function openPick(select,typed=''){
 closePick()
 const make=(tag,parent,cls='')=>{const el=document.createElement(tag);if(cls)el.className=cls;parent?.append(el);return el}
 const all=[...select.options].filter(o=>!o.disabled).map(o=>({text:o.textContent,value:o.value,option:o,group:o.parentElement.label||''}))
 const label=(select.getAttribute('aria-label')||[...(select.labels||[])].map(l=>[...l.childNodes].filter(n=>n.nodeType===3||n.nodeType===1&&!n.contains(select)).map(n=>n.textContent).join(' ')).join(' ')).trim()||'Choose'
 // Inside a window of its own, so that what surrounds it stays usable.
 const box=make('div',select.closest('dialog')||document.body,'pick'),input=make('input',box),list=make('div',box),said=make('small',box),id='pick-list'
 box.setAttribute('role','dialog');box.setAttribute('aria-label',label)
 Object.assign(input,{type:'text',placeholder:'Search '+all.filter(o=>o.value).length+' entries',autocomplete:'off',spellcheck:false,value:typed})
 for(const [k,v] of Object.entries({role:'combobox','aria-label':'Search · '+label,'aria-expanded':'true','aria-controls':id,'aria-autocomplete':'list',autocapitalize:'off',enterkeyhint:'done'}))input.setAttribute(k,v)
 list.id=id;list.setAttribute('role','listbox');list.setAttribute('aria-label',label);said.setAttribute('role','status')
 let found=[],at=-1
 const mark=(n,scroll=true)=>{
  list.children[at]?.classList.remove('on');at=n;const el=list.children[at]
  if(!el)return input.removeAttribute('aria-activedescendant')
  el.classList.add('on');input.setAttribute('aria-activedescendant',el.id);if(scroll)el.scrollIntoView({block:'nearest'})
 }
 const draw=()=>{
  found=pickMatch(all,input.value);list.replaceChildren();at=-1
  found.slice(0,PICK_SHOWN).forEach((o,n)=>{
   const el=make('div',list),[name,...rest]=o.text.split(' · ');el.id=id+'-'+n;el.setAttribute('role','option');el.setAttribute('aria-selected',String(o.value===select.value))
   make('span',el).textContent=name||'Nothing chosen';if(o.group||rest.length)make('small',el).textContent=[...rest,o.group].filter(Boolean).join(' · ')
   el.onclick=()=>choose(o)
   el.onpointermove=()=>{if(at!==n)mark(n,false)}
  })
  said.textContent=!found.length?'Nothing fits. Try fewer letters.':found.length>PICK_SHOWN?'The first '+PICK_SHOWN+' of '+found.length+'. Type more to narrow it down.':input.value.trim()?found.length+(found.length===1?' entry':' entries'):''
  mark(input.value.trim()?0:Math.max(0,found.slice(0,PICK_SHOWN).findIndex(o=>o.value===select.value)))
 }
 const choose=o=>{
  const same=o.value===select.value;closePick();select.focus()
  if(same)return
  o.option.selected=true
  for(const type of ['input','change'])select.dispatchEvent(new Event(type,{bubbles:true}))
 }
 input.oninput=draw
 input.onkeydown=e=>{
  const n=list.children.length,go={ArrowDown:at+1,ArrowUp:at-1,PageDown:Math.min(at+8,n-1),PageUp:Math.max(at-8,0)}[e.key]
  if(go!==undefined){e.preventDefault();if(n)mark((go+n)%n)}
  else if(e.key==='Enter'&&!e.isComposing){e.preventDefault();if(found[at])choose(found[at])}
  else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closePick();select.focus()}
  else if(e.key==='Tab'){closePick();select.focus()}
 }
 const place=()=>{
  if(!select.isConnected)return closePick()
  const r=select.getBoundingClientRect(),v=window.visualViewport,high=v?.height||innerHeight,wide=document.documentElement.clientWidth,top=v?.offsetTop||0,below=top+high-r.bottom,above=r.top-top
  const w=Math.min(wide-16,Math.max(r.width,320)),up=below<260&&above>below,room=Math.max(160,Math.min(440,(up?above:below)-14))
  Object.assign(box.style,{width:w+'px',left:Math.max(8,Math.min(r.left,wide-w-8))+'px',maxHeight:room+'px',top:up?'auto':Math.max(top+6,Math.min(r.bottom+4,top+high-room-6))+'px',bottom:up?innerHeight-r.top+4+'px':'auto'})
 }
 const away=e=>{if(!box.contains(e.target)&&e.target!==select)closePick()}
 const moved=e=>{if(!box.contains(e.target))place()}
 document.addEventListener('pointerdown',away,true);document.addEventListener('scroll',moved,true);addEventListener('resize',place);window.visualViewport?.addEventListener('resize',place)
 picking={select,end(){document.removeEventListener('pointerdown',away,true);document.removeEventListener('scroll',moved,true);removeEventListener('resize',place);window.visualViewport?.removeEventListener('resize',place);box.remove()}}
 draw();place();input.focus({preventScroll:true})
}
function closePick(){const p=picking;picking=null;p?.end()}
if(typeof window!=='undefined'){
 const long=e=>{const s=e.target.closest?.('select');return s&&!s.multiple&&s.size<2&&!s.disabled&&s.options.length>PICK_FROM?s:null}
 document.addEventListener('mousedown',e=>{const s=e.button===0&&long(e);if(!s)return;e.preventDefault();if(picking?.select===s){closePick();s.focus()}else openPick(s)})
 // A finger that moves is scrolling. Only a tap opens the list.
 let touch=null
 document.addEventListener('touchstart',e=>{touch=e.touches.length===1?[e.touches[0].clientX,e.touches[0].clientY]:null},{passive:true})
 document.addEventListener('touchend',e=>{const s=long(e),t=e.changedTouches[0];if(!s||!touch||Math.hypot(t.clientX-touch[0],t.clientY-touch[1])>10)return;e.preventDefault();openPick(s)},{passive:false})
 document.addEventListener('keydown',e=>{
  const s=e.target.tagName==='SELECT'&&long(e);if(!s||e.ctrlKey||e.metaKey||e.isComposing)return
  if(['Enter',' ','ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();openPick(s)}
  else if(e.key.length===1&&!e.altKey){e.preventDefault();openPick(s,e.key)}
 })
}
