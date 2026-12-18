// Only private facts come in. No report, hidden state, action log or truth lookup.
export function privateLines(info,u,ids,s){
  // Derive a public phrasebook once per projection from authored channels.
  const lexicon=new Map()
  for(const [actor,seat] of Object.entries(s.actors)){
    for(const a of s.actions||[]){
      if(a.signal==null||seat.actions&&!seat.actions.includes(a.id))continue
      for(const group of s.runtime?.channels?.[a.id]||[]){
        const route=s.runtime.observed_routes?.[group]
        if(route)lexicon.set([route,actor,a.signal].join('/'),u.stage?.voices?.[actor]?.[a.signal])
      }
    }
  }
  const stage=u.stage||{}
  const priority=stage.priority?.[ids[info.actor]]||[]
  const rank=e=>priority.includes(ids[e.sender])?priority.indexOf(ids[e.sender]):priority.length
  const events=info.events??info.observations.map(([turn,sender,symbol],i)=>({turn,sender,symbol,id:String(i)}))
  return events.filter(e=>e.symbol!=='∅').sort((a,b)=>a.turn-b.turn||rank(a)-rank(b)).map(e=>{
    const {id,turn,sender,symbol}=e
    const route=stage.routes?.[e.route]
    const actor=ids[sender],name=u.roles[actor],missing=symbol==='⊥'
    const witness=e.witness&&route?.witness&&Object.hasOwn(u.roles,e.partner)
    const channel=witness?'路过时看见':route?.title||({group:'群聊',private:'私聊',broadcast:'广播',ambient:'现场'})[e.scope]||'现场'
    const line=witness?route.witness.replaceAll('{sender}',()=>name).replaceAll('{partner}',()=>u.roles[e.partner])
      :route?.missing||'你看到对方在说话，没能听清内容。'
    // A decoded symbol from another channel must not reconstruct a private quote.
    const words=stage.lines?.[e.route]?.[actor]?.[symbol]??(e.route?lexicon.get([e.route,actor,symbol].join('/')):stage.voices?.[actor]?.[symbol])??stage.fragments?.[symbol]
    const kind=route?.kind||(e.scope==='private'?'private':'report')
    return {id,turn,sender,symbol,name,channel,kind,missing,text:missing?line:e.text??words??u.values[symbol]}
  })
}


export function portraitURL(view,index,symbol,resolve){
  const {ids,info,copy:{stage}}=view
  const id=ids[index]
  if(index===info?.actor&&symbol===undefined){
    for(const [key,states] of Object.entries(stage.poses?.[id]||{})){
      if(Object.hasOwn(info.visible||{},key)){
        const img=resolve(states[info.visible[key]])
        if(img)return img
      }
    }
  }
  return resolve(stage.reactions?.[id]?.[symbol])||resolve(stage.faces[id])
}
