import {privateLines} from './scene.js'

// World capability selection never receives a presentation document.
export function needsSession(s,manifest){
  return Boolean(s.blueprint||manifest?.engine||manifest?.events||s.signal_count>2||s.runtime||!s.focus||
    Object.values(s.actors).some(a=>!a.budget||typeof a.budget==='object'||a.hidden_objectives?.length))
}

function pick(source,keys){
  return Object.fromEntries(keys.filter(k=>Object.hasOwn(source,k)).map(k=>[k,source[k]]))
}
function immutable(value){
  if(value&&typeof value==='object'){
    Object.values(value).forEach(immutable)
    Object.freeze(value)
  }
  return value
}

// A private operation with optional contact traces has no content audience.
function localOnly(rt,id,owner){
  const channels=rt.channels?.[id]||[]
  return channels.length>0&&channels.every(k=>rt.groups?.[k]?.length===1&&rt.groups[k][0]===owner)
}

// One allowlist for every renderer. Public copy is data, never an evaluator.
// Authorization lives in the server projection. Do not pass through session,
// solver inputs, secrets, continuation patches, private goals of other seats or reports.
export function playerView({s,u,pending,frame,quick,role}){
  const ids=Object.keys(s.actors)
  const roles=ids.map(id=>u.roles[id])
  const runtime=s.runtime||{}
  const copy=pick(u,['title','intro','roles','values','actions','role_actions','stage','narrative','relationships','endings'])
  const source=pending?.info??frame
  const actor=source?.actor??ids.indexOf(role)
  const info=source?pick(source,['actor','turn','phase','logical_round','probes','present','requests','blocked_meetings','previous','visible','labels','estimates','private_goal','resource_names','budget']):null
  const legal=pending?.legal??quick?.actions?.filter(a=>a.legal).map(a=>[a.id])??[]
  const actions={}
  const labels=u.role_actions?.[ids[actor]]||u.actions
  for(const x of new Set(legal.flat())){
    const a=s.actions?.find(item=>item.id===x)??quick?.actions?.find(item=>item.id===x)
    const c=pending?.costs?.[x]??a?.cost??{}
    const cost=Array.isArray(c)?Object.fromEntries(c.map((v,i)=>[(pending?.costs?.[x]?info.resource_names:['time','attention'])[i],v])):c
    const local=localOnly(runtime,x,ids[actor])
    const line=local||a?.signal==null?'':u.stage?.voices?.[ids[actor]]?.[a.signal]
    const channel=(runtime.channels?.[x]||[]).map(k=>u.stage?.channels?.[k]).filter(Boolean).join('、')
    actions[x]={cost,line,channel,note:u.stage?.notes?.[x]}
  }
  const lines=source?privateLines(source,u,ids,s):[]
  const capabilities=pick(runtime,['save_slots','allow_takeover','dialogue','renewable'])
  if(pending?.families)capabilities.families=pending.families
  if(pending?.plan_space)capabilities.planSpace=pending.plan_space
  const publicView={ids,roles,labels,actions,legal,info,lines,copy,capabilities,rounds:s.rounds,
    width:runtime.phases?.length||1,waiting:!!pending,actor}
  if(copy.stage?.advisor?.public_rules&&pending?.public_rules)
    publicView.publicRules=pick(pending.public_rules,['quiet','target','rates','gates','effects','opponents'])
  if(quick)publicView.quick=pick(quick,['actions','inbox','feedback','resources','round','rounds','done','role'])
  return immutable(JSON.parse(JSON.stringify(publicView)))
}

// Terminal authorization is separate. Only invoked after the session has ended.
export function reviewCatalog(s){
  const rt=s.runtime||{}
  const operations=Object.keys(s.actors).map(id=>(s.actions||[]).filter(a=>localOnly(rt,a.id,id)).map(a=>a.id))
  return {operations,actions:(s.actions||[]).map(a=>pick(a,['id','signal','cost'])),
    spaces:Object.values(s.actors).map(a=>a.actions?.map(x=>x.id??x)),
    gated:Boolean(Object.keys(s.runtime?.availability||{}).length)}
}
