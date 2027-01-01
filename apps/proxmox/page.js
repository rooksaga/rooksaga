// The part of the App Store page that is special about Proxmox: the commands that make a user who may only look.
connectForms.proxmox=(card,a,page)=>{
 const guide=add(card,'details')
 add(guide,'summary','Permissions and copyable Proxmox setup')
 add(guide,'p','Run once in a private administrator shell on one Proxmox VE node. Uses a new user and privilege-separated token. Both need the relevant ACL. Stop if any names already exist.')
 add(guide,'p','Sys.Audit on /nodes reads node status and capacity. VM.Audit on /vms reads VM and LXC inventory. PVEAuditor on / alone, without the paths below it, reads the backup jobs. Permissions propagate to all nodes and guests. These audit privileges may expose more configuration than this app reads. No power, console or configuration privileges are required.')
 add(guide,'strong','The first block prints a token secret once. Save it privately and enter it only in the password field.')
 function example(title,code){
  add(guide,'h4',title)
  add(guide,'pre',code)
  const copy=button(guide,'Copy '+title,async()=>{
   try{await navigator.clipboard.writeText(code);copy.textContent='Copied'}catch{copy.textContent='Select the commands and copy manually'}
  })
 }
 example('node and guest commands',a.cli)
 add(guide,'p','Optional Datastore.Audit on /storage reads storage visibility and capacity. Omit these commands to exclude storage.')
 example('storage commands',a.storage_cli)
 add(card,'small','Add one connection for each cluster or standalone server. An alias always stands for the same cluster, so keep it when changing the API node. Use a URL whose hostname matches its TLS certificate.')
 const row=toolForm(card,a,page)
 if(a.enabled)button(row,'Review Proxmox inventory',()=>show('Inventory','Discovery'))
}
