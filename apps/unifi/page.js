// The part of the App Store page that is special about UniFi: what its key can do.
connectForms.unifi=(card,a,page)=>{
 add(card,'p','Create an API key in the UniFi Network application, under Integrations in its settings. Rooksaga only reads with it.')
 add(card,'p','UniFi does not say that a key can be limited to reading. Treat it like a password for your network, and remove it in UniFi if you stop using this app.','tag')
 add(card,'small','Add one connection for each console. The short name always stands for the same console.')
 const row=toolForm(card,a,page)
 if(a.enabled)button(row,'Review network devices',()=>show('Inventory','Discovery'))
}
