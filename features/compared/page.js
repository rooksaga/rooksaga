// Which machines one kind of source knows and another does not. Stands below the connected tools.
addAt('sources',async box=>{
 const {parts,automation}=await api('/inventory/compared').catch(()=>({parts:[]}))
 if(!parts.length||!box.isConnected)return
 add(box,'h2','Do the sources know the same machines?')
 for(const p of parts){
  const part=add(box,'details','','invbox');add(part,'summary',p.title+' · '+p.rows.length+(p.what==='only'?'':' of '+p.of));add(part,'p',p.text)
  const line=add(part,'div','','tools');for(const r of p.rows)button(line,r.name+(r.use==='test'||r.use==='development'?' · '+r.use:''),()=>r.item?show('Inventory','Items',r.item):show('Inventory','Discovery',{provider:automation,connection:'',ref:r.ref}))
 }
})
