import {planMenu} from './action_menu.js'
import React,{useState} from 'react'

// Remount by (session, turn, actor). Do not leave the preceding seat's DOM behind.
export function PrivateTurn({seats,role,children}){
  const [open,show]=useState(false)
  if(!open&&seats.filter(x=>x==='human').length>1)
    return <button className="stPrimary" onClick={()=>show(true)}>请把屏幕交给 {role} · 查看自己的消息</button>
  return children
}

export function ActionPlan({view,busy,submit,detail,draft,focus}){
  const local=useState([])
  const [picks,choose]=draft||local
  const {legal,info,actions,labels,copy:u}=view
  const combinable=!!view.capabilities.planSpace||legal.some(row=>row.length>1)
  const multiple=combinable||u.stage?.presentation?.immersive||u.stage?.presentation?.renderer==='extension'
  const {next,exact}=planMenu(legal,picks,view.capabilities.planSpace)
  const ids=[...new Set(legal.flat())].sort((a,b)=>Number(a==='idle')-Number(b==='idle'))
  const [family,filter]=useState('')
  const families=view.capabilities.families||{}
  const candidates=focus?.length?ids.filter(id=>focus.includes(id)):ids
  const visible=families[family]?candidates.filter(id=>families[family].includes(id)):candidates
  const amount=(id,k)=>actions[id]?.cost[k]||0
  const resources=(info.resource_names||[]).map((k,i)=>{
    const used=picks.reduce((sum,id)=>sum+amount(id,k),0)
    return used?(u.stage?.resources[k]||k)+' '+Number(used.toFixed(6))+' / '+info.budget[i]+' · 余 '+Number((info.budget[i]-used).toFixed(6)):null
  }).filter(Boolean)
  const title=x=>labels[x]||x
  return <>
    {multiple&&<div className="draft">
      <strong>本轮安排</strong>　{picks.length?'点已选项可撤回':combinable?'可组合多项，选好后一起提交':'选一项，确认后执行'}
      <div>{picks.map((x,i)=><button disabled={busy} key={i} onClick={()=>choose(picks.filter((_,j)=>i!==j))}>{title(x)} ×</button>)}</div>
      <small aria-live="polite">{resources.join('　')}</small>
      <button className="confirmPlan" disabled={busy||!exact} onClick={()=>submit(exact)}>提交本轮安排{picks.length?' · '+picks.length+' 项':''}</button>
    </div>}
    {multiple&&picks.length>0&&view.publicRules&&<small className="exposure" aria-live="polite">
      {picks.map(id=>{
        const edges=view.publicRules.rates[id]||[]
        const seen=edges.some(([p])=>p>0),trace=edges.some(([p,q])=>p*q>0)
        return <span key={id}>{title(id)} · {seen?trace?'可能留下往来痕迹 ⊥':'可能被看见':'不对外发信'}</span>
      })}
    </small>}
    {Object.keys(families).length>0&&<div className="row">
      <label>动作类别 <select aria-label="动作类别" value={family} onChange={e=>filter(e.target.value)}>
        <option value="">全部 · {candidates.length}</option>
        {Object.entries(families).map(([k,v])=><option key={k} value={k}>{k} · {v.filter(x=>candidates.includes(x)).length}</option>)}
      </select></label>
    </div>}
    {detail?<div className="stActions">{visible.map(x=>button(x))}</div>:visible.map(x=>button(x))}
  </>
  function resourcesFor(x){
    return (info.resource_names||[]).filter((k,i)=>
      picks.reduce((v,id)=>v+amount(id,k),amount(x,k))>info.budget[i]+1e-9
    ).map(k=>u.stage?.resources[k]||k)
  }
  function button(x){
    const shortage=resourcesFor(x)
    const reason=shortage.length?shortage.join('、')+'不足':'与当前安排互斥或不在可选组合中'
    return <button key={x} data-action={x} data-picked={picks.includes(x)} disabled={busy||!next.has(x)} title={!next.has(x)?reason:undefined}
      onClick={()=>multiple?choose([...picks,x]):submit(legal.find(row=>row[0]===x))}>
      {detail?detail(x):title(x)}{detail&&!next.has(x)&&<small>{reason}</small>}
    </button>
  }
}
