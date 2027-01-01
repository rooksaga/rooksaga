// The part of the App Store page that is special about agent access: the list of agents.
connectForms.mcp=(card,a,page)=>{
 agentAccess(add(card,'section'),'',null,async said=>{await page.refresh();page.status.textContent=said})
 readyLine(card,a)
}
