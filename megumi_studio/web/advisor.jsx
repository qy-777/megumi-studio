import React,{useMemo,useState} from 'react'
import {estimate} from './estimator'
import {call} from './api'
import './advisor.css'

const pct=x=>Math.round(x*100)+'%'
const signed=x=>(x>0?'+':'')+Number(x.toFixed(2))
const range=x=>pct(x.p)+'（'+pct(x.low)+'–'+pct(x.high)+'）'

export function Advisor({view,mode,onMode,picks,busy,onDelegate}){
  const [samples,count]=useState(64)
  const [depth,look]=useState(2)
  const active=mode!=='off'
  const run=useMemo(()=>active?estimate(view,{samples,depth,picks}):null,
    [view,picks,active,samples,depth])
  const {labels,info,copy:{stage}}=view
  const title=row=>row.choice.map(x=>labels[x]||x).join(' + ')
  const best=run?.rows[0]
  const second=run?.rows[1]
  const reason=!second?'当前选择只剩这一种合法方案。':
    best.mean!==second.mean?'预计比下一方案多 '+(best.mean-second.mean).toFixed(2)+'。':
    best.lock?.p!==second.lock?.p?'目标同分，沿用当前菜单可能只剩静默的风险较低。':
    best.contact.p!==second.contact.p?'目标同分，内容缺失风险较低。':'前两项估计相同，按菜单顺序列出。'
  return <>
    {!active&&<button className="quickAssist" disabled={busy} title="当前视角 · 每案 64 次，前瞻最多两轮，按预计目标增量排序。详见行动参谋。"
      onClick={()=>{
        const choice=estimate(view,{samples:64,depth:2,picks}).rows[0]?.choice
        if(choice)onDelegate(choice)
      }}>代打这一步 · 64 次采样</button>}
    <details className="coach" open={active||undefined}>
    <summary>行动参谋　·　{active?mode==='delegate'?'单步代打':'仅推荐':'关闭'}</summary>
    <div className="coachTabs">{[['off','手动'],['suggest','仅推荐'],['delegate','推荐并代打']].map(([id,label])=>
      <label key={id}><input type="radio" name="advisor-mode" value={id} checked={mode===id}
        onChange={()=>onMode(id)}/>{label}</label>)}</div>
    {run&&<>
      <div className="coachTabs">
        <label><input type="checkbox" checked={samples===256} onChange={e=>count(e.target.checked?256:64)}/>加密采样</label>
        <label>前瞻 <input type="range" min="1" max="3" value={depth} onChange={e=>look(+e.target.value)}/> {run.horizon} 轮</label>
      </div>
      <small>当前视角 · 每案 {run.samples} 次 · {picks.length?'保留已选项，比较可行组合':'比较合法行动'}{run.total>run.rows.length?'，只评估前 '+run.rows.length+' 案':''}</small>
      <p>按「{stage.readings[run.target]||run.target}」预计增量排序。{best&&reason}</p>
      {run.rows.slice(0,3).map((r,i)=><div key={r.choice.join('/')} className="coachRow">
        <strong>{i===0?'建议 · ':''}{title(r)}</strong>
        <b>{signed(r.mean)} ± {r.se.toFixed(2)}</b>
        <small>扣费后余量（回补前）　{info.resource_names.map((k,j)=>(stage.resources[k]||k)+' '+Number(r.remaining[j].toFixed(3))).join(' / ')}</small>
        <small>本步至少一人察觉 {range(r.seen)} · 至少一人只知接触 {range(r.contact)}</small>
        {r.lock&&<small>沿用当前菜单可能只剩静默 {range(r.lock)}</small>}
        {r.delays.map(([d,risk])=><small key={d}>可能排入 {d} 轮后的延迟效果 {range(risk)}{info.turn+d>=view.rounds?' · 超出本局':''}</small>)}
      </div>)}
      {mode==='delegate'&&best&&<button className="stPrimary delegateOnce" disabled={busy}
        onClick={()=>onDelegate(best.choice)}>代打本步 · {title(best)}</button>}
      <small>{run.error} {run.assumption}</small>
    </>}
  </details></>
}

const categories={unobserved:'∅ 未察觉',content_missing:'⊥ 仅知接触',distorted:'失真',accurate:'准确',relayed:'转述'}

function Pivots({report,actor,view,catalog}){
  const [rows,show]=useState(null)
  const [busy,wait]=useState(false)
  const {bundle,audit}=report
  const target=audit.targets[actor],names=view.copy.actions
  async function compare(){
    wait(true)
    const choices=bundle.actions.filter(([,i])=>i===actor).map(([t,i,old])=>{
      const chosen=report.decisions.find(d=>d.turn===t&&d.actor===actor)
      const alternatives=chosen?.alternatives||(!catalog.gated&&catalog.spaces[i])||[]
      const active=old.some(x=>!audit.quiet.includes(x))
      const due=audit.delays.some(x=>x.turn===t&&x.actions.some(a=>old.includes(a)))
      const legal=alternatives.filter(x=>old.length!==1||old[0]!==x)
      const next=legal.filter(x=>!audit.quiet.includes(x))
      const quiet=legal.filter(x=>audit.quiet.includes(x))
      return {t,old,options:[...next.slice(0,1),...quiet,...next.slice(1)],priority:due?3:active?2:1}
    }).filter(x=>x.options.length).sort((a,b)=>b.priority-a.priority||b.old.length-a.old.length||b.t-a.t)
    const results=[],failed=[]
    // A legal substitution can invalidate a later fixed plan. Never silently
    // re-plan subsequent turns. Try a different node before giving up.
    let attempts=0
    outer:for(let n=0;n<3;n++)for(const x of choices){
      if(results.length===3||attempts>=12)break outer
      if(!x.options[n]||results.some(r=>r.t===x.t))continue
      const alt=x.options[n]
      attempts++
      try{
        const diff=await call('replay/counterfactual',{bundle,at_step:x.t,actions:[{actor,t:x.t,action:alt}]})
        const changes=Object.entries(view.copy.stage.readings).flatMap(([key,label])=>{
          const delta=diff.state_values[key]-report.state_values[key]
          return key!==target&&Number.isFinite(delta)&&delta?[label+' '+signed(delta)]:[]
        })
        results.push({...x,alt,delta:diff.state_values[target]-report.state_values[target],changes})
      }catch(error){
        failed.push({...x,alt,failed:error.message})
      }
    }
    show({results:results.sort((a,b)=>Math.abs(b.delta)-Math.abs(a.delta)),failed})
    wait(false)
  }
  if(!target)return null
  const description=x=>'第 '+(x.t+1)+' 轮　'+x.old.map(a=>names[a]||a).join(' + ')+' → '+(names[x.alt]||x.alt)
  return <section>
    <h3>哪一步最值得重看？</h3>
    <small>优先对照排程和组合行动，最多试算 12 次，展示最多 3 个可重放节点。固定种子、后续行动和跨局补丁。差值为替换后终值减原值，单局对照无抽样区间。</small>
    {!rows?<button className="pivots" disabled={busy} onClick={compare}>{busy?'正在对照…':'重算最多三个转折点'}</button>:
      rows.results.length?rows.results.map(x=><p className="pivotResult" key={x.t}>{description(x)}
        <br/>{[ (view.copy.stage.readings[target]||target)+' '+signed(x.delta),...x.changes.slice(0,4)].join('　')}</p>):
        <p>{rows.failed.length?'没有可完整重放的替换，未计分。':'没有可替换的行动。'}</p>}
    {!!rows?.failed.length&&<details><summary>未计分的替换 · {rows.failed.length}</summary>
      {rows.failed.map(x=><p key={x.t+'/'+x.alt}>{description(x)}　{x.failed}</p>)}</details>}
  </section>
}

export function ReviewAudit({report,actor,view,catalog}){
  const {copy:u,roles}=view,stage=u.stage
  const {bundle,audit}=report
  const [open,toggle]=useState(false)
  const [turn,jump]=useState(0)
  const label=a=>u.actions[a]||a
  const signal=v=>v==null?'—':u.values[v]??v
  const own=audit.spending.filter(e=>e.actor===actor)
  const footprint=c=>catalog.operations[c.actor]?.includes(c.action)
  const sends=new Map()
  for(const c of report.telemetry.chains){
    if(c.actor!==actor||footprint(c)||catalog.actions.find(a=>a.id===c.action)?.signal==null)continue
    const key=c.t+'/'+c.event_idx
    sends.set(key,Boolean(sends.get(key)||(!['∅','⊥'].includes(c.observed)&&c.truth!=null&&c.observed===c.truth)))
  }
  const lost=[...sends.values()].filter(hit=>!hit).length
  const incoming=report.telemetry.chains.filter(c=>c.receiver===actor&&c.t===turn&&!audit.quiet.includes(c.action))
  const next=bundle.actions.find(([t,i])=>i===actor&&t>turn)
  const responses=next&&bundle.analysis?.find(([t,i])=>i===actor&&t===next[0])?.[2]
  return <details className="stPaper reviewAudit" onToggle={e=>toggle(e.currentTarget.open)}>
    <summary>上帝复盘视角 · 信息差、资源、延迟与转折点</summary>
    {open&&<>
      <h3>{roles[actor]} 收到了什么？</h3>
      <select aria-label="核对消息轮次" value={turn} onChange={e=>jump(+e.target.value)}>
        {Array.from({length:report.telemetry.steps},(_,t)=><option key={t} value={t}>第 {t+1} 轮</option>)}
      </select>
      {incoming.map((c,j)=><p key={j}>{roles[c.actor]} · {label(c.action)}{!footprint(c)&&'（'+signal(c.truth??catalog.actions.find(a=>a.id===c.action)?.signal)+'）'} → {categories[c.classification]} {signal(c.observed)}</p>)}
      {!incoming.length&&<p>没有发往该席位的信号。</p>}
      {next&&<p>下一次行动 · 第 {next[0]+1} 轮　{next[2].map(label).join(' + ')}</p>}
      {responses&&Object.entries(responses).filter(([,v])=>v[1]!=null).map(([k,v])=>
        <p key={k}>{stage.questions[k]||k}　{String(v[1])}</p>)}
      <small>只对齐先后顺序，不把后续反应归因给某一条消息。</small>
      <h3>资源去了哪里？</h3>
      {own.some(e=>catalog.operations[actor].includes(e.action))&&<div className="traceLedger">
        <b>个人操作与足迹 · 不计作发信</b>
        {own.filter(e=>catalog.operations[actor].includes(e.action)).map((e,j)=>{
          const seen=new Set(report.telemetry.chains.filter(c=>c.actor===actor&&c.t===e.turn&&c.action===e.action&&c.observed==='⊥').map(c=>roles[c.receiver]))
          return <p key={j}>第 {e.turn+1} 轮　{label(e.action)}　{seen.size?[...seen].join('、')+' 只看见记录':'没有旁人察觉'}</p>
        })}
      </div>}
      {Object.keys(own[0]?.cost||{}).map(k=>{
        const totals=new Map()
        for(const e of own)if(e.cost[k])totals.set(e.action,(totals.get(e.action)||0)+e.cost[k])
        const total=[...totals.values()].reduce((s,x)=>s+x,0)
        return <p key={k}><b>{stage.resources[k]||k} · {Number(total.toFixed(3))}</b>　
          {[...totals].map(([a,x])=>label(a)+' '+pct(x/total)).join(' / ')}</p>
      })}
      <small>按事件原始消耗分摊，含本轮可再生额度。免费静默占行动数 {own.length?pct(own.filter(e=>e.idle).length/own.length):'—'}，不推断其动机。</small>
      {sends.size>0&&<p className="friction">有收件路径的 {sends.size} 次发信中，{lost} 次无人准确收到内容（{pct(lost/sends.size)}）。同一事件有多人接收只算一次。</p>}
      <h3>延迟效果何时兑现？</h3>
      {audit.delays.length?audit.delays.map((d,i)=><p key={i}>第 {d.turn+1} 轮 · {d.actions.map(label).join(' + ')||'排程'} → {d.due-d.turn} 轮后 · 第 {d.due+1} 轮{d.fired?'已触发':'未触发'}
        {Object.entries(d.patch).map(([k,v])=><small key={k}>{stage.readings[k]||k}　预定写入 {String(v)}{d.fired?' · 轮末 '+String(d.end[k]):''}</small>)}</p>):<p>本局没有排入延迟效果。</p>}
      <Pivots {...{report,actor,view,catalog}}/>
    </>}
  </details>
}
