import Study from './study'
import React,{useEffect,useMemo,useState} from 'react'
import {call,fmt,signed} from './api'
import {parseDocs} from './util'

import {Dials,configFor,projectRoster} from './narrative'
function Comparison({stats,baseline,u}){
  return <div className="comparison">{Object.entries(u.metrics).map(([id,title])=>{
    const scale=Math.max(.001,...[stats,baseline].flatMap(s=>['mean','cvar10'].map(k=>Math.abs(s?.[id]?.[k]||0))))
    return <article key={id}><strong>{title}</strong>
      {['mean','cvar10'].map(k=>{
        const now=stats[id][k],before=baseline?.[id]?.[k],diff=now-before
        return <div key={k} className="barline">
          <small>{k==='mean'?'均值':'CVaR10'}</small>
          <div>{[before,now].map((v,n)=>v!=null&&<div className="bartrack" key={n}>
            <i className={n?'current':'base'} style={{width:50*Math.abs(v)/scale+'%',[v<0?'right':'left']:'50%'}}/>
          </div>)}</div>
          <span>{before!=null&&<small>{fmt(before)} → </small>}{fmt(now)}</span>
          {before!=null&&<em className={diff<0?'minus':'plus'}>{signed(diff)}</em>}
        </div>
      })}
    </article>
  })}</div>
}

export default function Tune({docs,values,adjust,baseline,pin,onPlay}){
  const [studying,study]=useState(false)
  const {s,u}=useMemo(()=>parseDocs(docs),[docs])
  const roster=projectRoster(s,u,values)
  const enhanced=!!(s.blueprint||docs.manifest?.engine||docs.manifest?.events||s.signal_count>2||roster.s!==s||s.runtime||!s.focus||Object.values(s.actors).some(a=>!a.budget||typeof a.budget==='object'||a.hidden_objectives?.length)||u.narrative||u.relationships||u.endings?.length)
  const keys=u.tune?.sliders?.length?u.tune.sliders:Object.keys(u.sliders)
  const [role,target]=useState(Object.keys(u.roles)[0]),[iterations,setIterations]=useState(200)
  const [stats,setStats]=useState(null),[error,warn]=useState('')
  const [running,wait]=useState(false),[result,show]=useState(null)
  const body=useMemo(()=>({template:docs.name,paths:256,...configFor(u,values)}),[docs,values])
  useEffect(()=>{
    let alive=true
    setStats(null);show(null);warn('')
    const id=setTimeout(()=>(enhanced?call('seats/preview',{template:docs.name,...configFor(u,values),
      seats:{...Object.keys(roster.s.actors).map(()=>'script')}}):call('simulate',body)).then(r=>{if(alive)setStats(r.stats)})
      .catch(e=>{if(alive)warn(e.message)}),150)
    return ()=>{alive=false;clearTimeout(id)}
  },[body])
  async function solve(kind,extra={}){
    wait(true);show(null);warn('')
    try{show({kind,data:await call(kind,{...body,...extra})})}
    catch(e){warn(e.message)}
    finally{wait(false)}
  }
  const r=result?.data
  if(studying)return <Study name={docs.name} {...roster} values={values} close={()=>study(false)}/>
  return <div className="tune"><div className="row"><h1>{u.title}</h1>
    <button className="on" onClick={()=>study(true)}>打开模拟沙盒 →</button></div>
    <div className="panels">
      <section className="dials"><div className="row"><h2>世界参数</h2>
        <button disabled={running} onClick={()=>adjust({})}>恢复默认</button></div>
        {u.tuning?<Dials spec={u.tuning} roles={u.roles} {...{values,adjust}}/>:keys.map(k=>{
          const v=values[k]??s.controls[k]??({reach:1}[k]??0)
          return <label key={k}>{u.sliders[k]}<output>{Math.round(100*v)}%</output>
            <input aria-label={u.sliders[k]} type="range" min="0" max="1" step=".01" value={v}
              disabled={running} onChange={e=>adjust({...values,[k]:Number(e.target.value)})}/>
          </label>
        })}
      </section>
      <div><section className="preview"><div className="row"><h2>模拟预览</h2>
        <button disabled={!stats} onClick={()=>pin(baseline?null:stats)}>{baseline?'清除基线':'📌 锁定基线'}</button></div>
        <small>{enhanced?'16 条脚本轨迹':'256 条轨迹'} · {baseline?'灰色为基线，青色为当前 · 差值为当前减基线':'CVaR10 为最低一成的平均值'}</small>
        {stats&&(!enhanced||Object.keys(roster.u.roles).every(id=>stats[id]))?<Comparison stats={stats} baseline={baseline} u={enhanced?{metrics:roster.u.roles}:u}/>:!error&&<p role="status">正在重算…</p>}
      </section>
      <details className="tools"><summary>求解与世界体检</summary>
        <fieldset disabled={running||!stats}>
          {!enhanced&&<label>角色<select value={role} onChange={e=>{target(e.target.value);show(null)}}>
            {Object.entries(roster.u.roles).map(([id,name])=><option key={id} value={id}>{name}</option>)}
          </select></label>}
          {!enhanced&&<><button onClick={()=>solve('solve/best_response',{target_role:role})}>🎯 算个人最优解</button>
          <label>CFR+ 迭代轮数<input aria-label="CFR+ 迭代轮数" type="number" min="50" max="2000" value={iterations}
            onChange={e=>{setIterations(e.target.value);show(null)}}/></label>
          <button disabled={!Number.isInteger(+iterations)||iterations<50||iterations>2000}
            onClick={()=>solve('solve/equilibrium',{iterations:+iterations})}>⚖️ 算局部 CFR+ 参考</button></>}
          {enhanced&&<p>在体验页选择最佳回应或局部 CFR+ 座位进行对照。</p>}
          <button onClick={()=>solve('lint')}>🩺 世界体检</button>
        </fieldset>
        {running&&<p role="status">计算中…</p>}
        {r?.checks&&<div className="lint"><strong>体检 · {r.status}</strong>
          {r.checks.map(c=><p key={c.name}>{c.name} · {c.detail}</p>)}</div>}
        {r?.improvement&&<p className="solution">{u.roles[role]} · 个人最优参考 · 均值变化 {signed(r.improvement.mean)} · 下尾变化 {signed(r.improvement.cvar10)} · 搜索 {r.candidates} 张策略表</p>}
        {r?.regret&&<div className="equilibrium">CFR+ {r.iterations} 轮 · 遗憾降幅 {(100*r.regret.drop_ratio).toFixed(1)}%
          {Object.entries(r.roles).map(([id,v])=><p key={id}>{u.roles[id]} · 均值 {fmt(v.mean)} · 下尾 {fmt(v.cvar10)}</p>)}
          <small>{r.note}</small></div>}
      </details>
      {error&&<p role="alert">{error}</p>}
      <button className="on launch" disabled={!stats||running} onClick={onPlay}>带着这组参数去体验 →</button>
      </div>
    </div>
  </div>
}
