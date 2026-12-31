// Monitoring that does not know the plan: its task under My tasks. Nobody has to enter anything in the tool to get rid of it.
taskKinds.push({id:'alerts',name:'Alerts that are expected',row(row,t,act){button(row,'Leave it so',act('You are not asked about this again.',()=>api('/tasks/alerts',{key:t.key})))}})
