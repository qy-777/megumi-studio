import React from 'react'
import {download} from './api'

export const configFor=(u,v)=>u.tuning?
  {seed:v.master_seed??u.tuning.master_seed??20261215,settings:Object.fromEntries(Object.entries(u.tuning.controls)
    .map(([k,d])=>[k,v[k]??d.default]))}:{overrides:v}

export function projectRoster(s,u,values){
  const entry=Object.entries(u.tuning?.controls||{}).find(([,d])=>d.kind==='multi_select')
  if(!entry)return {s,u}
  const [key,d]=entry,mask=values[key]??d.default
  const keep=id=>!d.options.includes(id)||Math.floor(mask/2**d.options.indexOf(id))%2
  const filter=obj=>Object.fromEntries(Object.entries(obj).filter(([id])=>keep(id)))
  return {s:{...s,actors:filter(s.actors)},u:{...u,roles:filter(u.roles)}}
}

export function Dials({spec,values,adjust,roles}){
  function control([k,d]){
    const value=values[k]??d.default
    const change=v=>adjust({...values,[k]:v})
    if(d.kind==='select')return <label key={k}>{d.label}
      <select aria-label={d.label} value={value} onChange={e=>change(+e.target.value)}>
        {d.options.map((name,i)=><option key={name} value={i}>{name}</option>)}
      </select></label>
    if(d.kind==='multi_select')return <fieldset key={k}><legend>{d.label}</legend>
      {d.options.map((id,i)=><label key={id}><input type="checkbox" aria-label={roles[id]}
        checked={!!(Math.floor(value/2**i)%2)} onChange={e=>change(value+(e.target.checked?1:-1)*2**i)}/>{roles[id]}</label>)}
    </fieldset>
    return <label key={k}>{d.label}
      {d.kind==='switch'?<input type="checkbox" checked={!!value} onChange={e=>change(+e.target.checked)}/>:
        <><output>{value}</output><input type="range" min={d.min??0} max={d.max??1} step={d.step??0.01}
          value={value} onChange={e=>change(+e.target.value)}/></>}
    </label>
  }
  const entries=Object.entries(spec.controls)
  const advanced=([,d])=>d.path?.includes('noise')
  return <>
    {Object.entries(spec.presets||{}).map(([k,p])=><button key={k} onClick={()=>adjust({...p})}>{k}</button>)}
    {entries.filter(x=>!advanced(x)).map(control)}
    <details><summary>精细参数</summary>
      {entries.filter(advanced).map(control)}
      <label>主种子<input type="number" min="0" max="4294967295" value={values.master_seed??spec.master_seed??20261215}
        onChange={e=>adjust({...values,master_seed:+e.target.value})}/></label>
    </details>
  </>
}

export function Inbox({view}){
  const {info,roles,copy,lines}=view
  const turn=info.logical_round??info.turn
  return <section>
    <h3>第 {turn+1} 轮 · {roles[info.actor]}</h3>
    {info.private_goal&&<p>仅自己可见 · {info.private_goal}</p>}
    {Object.entries(info.labels||{}).map(([k,v])=><p key={k}>{k} · {v}</p>)}
    {Object.entries(info.estimates||{}).map(([k,v])=><p key={k}>{k} · 根据已收信息估计 {Number(v.toPrecision(4))}</p>)}
    {info.phase&&<p>阶段 · {info.phase}</p>}
    <p>剩余资源 {info.budget.map((v,i)=>[info.resource_names?.[i],v].join(' ')).join(' / ')}</p>
    {copy.narrative?.rounds?.[turn+1]&&<blockquote>{copy.narrative.rounds[turn+1]}</blockquote>}
    {lines.map(e=><p key={e.id}>第 {e.turn+1} 步 · {e.name} · {e.channel}　{e.text}</p>)}
  </section>
}

function contrast(decision,chain,roles){
  const canvas=document.createElement('canvas')
  canvas.width=1200;canvas.height=540
  const ctx=canvas.getContext('2d')
  ctx.fillStyle='#f4f6fa';ctx.fillRect(0,0,1200,540)
  ctx.fillStyle='#21354b';ctx.font='bold 36px sans-serif'
  ctx.fillText('第 '+(decision.turn+1)+' 轮 · '+roles[decision.actor],54,72,1080)
  ctx.font='bold 28px sans-serif'
  ctx.fillText('当时的判断',54,158);ctx.fillText('实际传递',640,158)
  ctx.font='26px sans-serif'
  const lines=[...decision.rationale].slice(0,140)
  for(let i=0;i<lines.length;i+=18)ctx.fillText(lines.slice(i,i+18).join(''),54,210+i/18*37,510)
  ctx.fillText(roles[chain.sender]+' → '+roles[chain.recipient],640,215,490)
  ctx.fillText('执行动作 '+decision.actions.join(' + '),640,270,490)
  ctx.fillText('观测 '+chain.symbol+' · '+statusText[chain.status],640,325,490)
  ctx.fillText('MEGUMI Studio',640,470)
  canvas.toBlob(b=>download(b,'contrast.png'),'image/png')
}
const statusText={missing:'仅知接触',accurate:'准确',distorted:'失真'}
export function Review({report,u,roles}){
  const panel=u.relationships
  const ids=Object.keys(panel?.keys||{}).filter(i=>Object.hasOwn(u.roles,i))
  const columns=[...new Set(ids.flatMap(i=>Object.keys(panel.keys[i])))].filter(i=>Object.hasOwn(u.roles,i))
  const metrics={internal_fraction:report.telemetry.effort.internal_fraction,
    score:report.scores[0],remaining:report.remaining[0].reduce((a,b)=>a+b,0)}
  const ending=u.endings?.find(x=>({lt:metrics[x.metric]<x.value,gt:metrics[x.metric]>x.value,eq:metrics[x.metric]===x.value})[x.op])
  const pairs=report.messages.map(m=>[report.decisions.find(d=>d.actor===m.sender&&d.turn===m.turn&&d.rationale&&!d.fallback),m])
  const pick=pairs.find(([d,m])=>d&&m.status!=='accurate')||pairs.find(([d])=>d)
  return <>
    {ending&&<h2>{ending.title}</h2>}
    {report.model_usage?.decisions>0&&<p>模型决策 {report.model_usage.decisions} 次 · 发生重试 {(100*report.model_usage.retry_rate).toFixed(1)}% · 降级 {(100*report.model_usage.fallback_rate).toFixed(1)}%</p>}
    {panel&&ids.length>0&&columns.length>0&&<div style={{overflow:'auto'}}><table><caption>{panel.title}</caption>
      <thead><tr><th>发送方 / 接收方</th>{columns.map(i=><th key={i}>{u.roles[i]}</th>)}</tr></thead>
      <tbody>{ids.map(i=><tr key={i}><th>{u.roles[i]}</th>{columns.map(j=>
        <td key={j}>{report.state_values[panel.keys[i][j]]??'—'}</td>)}</tr>)}</tbody></table></div>}
    {u.narrative?.contrast_card&&pick&&<button onClick={()=>contrast(...pick,roles)}>导出反差名场面</button>}
    {report.messages.some(m=>m.text||m.status!=='accurate')&&<details><summary>传递复盘</summary>
      {report.messages.map((m,i)=><p key={i}>第 {m.turn+1} 轮 · {roles[m.sender]} → {roles[m.recipient]} · {statusText[m.status]} · {m.text??m.symbol}</p>)}</details>}
  </>
}
