// Where a device stands, told by the network of its address: on the page of a CI and on the page of the locations.
addAt('missing',(line,row,done)=>{if(row.where)whereItStands(line,row.where,done)})
addAt('locations',whereTheyStand)
// The network of its address says where it stands. One press saves exactly what is shown, or says that the recorded place is right.
function whereItStands(line,w,done){
 const send=(text,answer)=>button(line,text,async()=>{for(const b of line.querySelectorAll('button'))b.disabled=true;try{await api('/inventory/where',{items:{[w.item]:w.mark},answer});done()}catch(e){for(const b of line.querySelectorAll('button'))b.disabled=false;let s=line.querySelector('.tag');s||=add(line,'p','','tag');s.setAttribute('role','alert');s.textContent=e.message}})
 send('It is in '+w.place_name,'there');if(w.kind==='other')send(w.here+' is right','right')
}
// The same for many devices at once, on the page of the locations.
async function whereTheyStand(box,done){
 const {places}=await api('/inventory/where');if(!box.isConnected||!places.length)return
 const el=add(box,'article'),rows=[];add(el,'h3','Their network says where they are · '+places.length);add(el,'p','Untick what is wrong. Nothing is saved before you press the button.')
 for(const p of places){const l=add(el,'label','','tick'),t=add(l,'input'),x=add(l,'span');t.type='checkbox';t.checked=p.kind==='new';t.onchange=()=>count();add(x,'strong',p.name+' → '+p.place_name);add(x,'small','Its address belongs to '+p.network_name+(p.kind==='other'?'. Recorded in '+p.here+' until now':''));rows.push([t,p])}
 const said=add(el,'p');said.setAttribute('role','alert')
 const go=button(add(el,'div','','tools'),'',async()=>{go.disabled=true;try{const r=await api('/inventory/where',{items:Object.fromEntries(rows.filter(([t])=>t.checked).map(([,p])=>[p.item,p.mark]))});done(r.saved===1?'1 location is saved.':r.saved+' locations are saved.')}catch(e){said.textContent=e.message;go.disabled=false}})
 const count=()=>{const n=rows.filter(([t])=>t.checked).length;go.textContent='Save '+n;go.disabled=!n};count()
}
