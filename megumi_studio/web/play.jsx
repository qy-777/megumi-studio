import React,{useEffect,useMemo,useState} from 'react'
import {UserRound} from 'lucide-react'
import {call} from './api'
import {parseDocs,describe,labels} from './util'
import {applyAppearance,metricsOf,termOf} from './customui'
import {configFor,projectRoster} from './narrative'
import {playerView,needsSession} from './player-view'
import SeatBox from './seats'
import CustomPlay from './customplay'
import Report from './report'

export default function Play({library,docs,params,adjust,onTune,onActive,studioRoot}){
  const {s,u}=useMemo(()=>parseDocs(docs),[docs])
  const [role,target]=useState(''),[endings,setEndings]=useState(null),[presets,setPresets]=useState([])
  const [enabled,toggle]=useState(false),[preset,pick]=useState('')
  const [wire,set]=useState(null),[sid,session]=useState(null),[result,reveal]=useState(null)
  const [busy,wait]=useState(false),[err,warn]=useState('')
  const [uiCfg,setCfg]=useState(null),[customMode,setCustom]=useState(false),[uiNote,setNote]=useState('')
  const actor=Object.hasOwn(u.roles,role)?role:Object.keys(u.roles)[0]
  useEffect(()=>{
    set(null);session(null);reveal(null);target('');setCfg(null);setCustom(false);setNote('')
    call('endings?template='+encodeURIComponent(docs.name)).then(setEndings).catch(()=>{})
    call('ai-presets').then(setPresets).catch(()=>{})
    let alive=true
    call('worlds/ui?template='+encodeURIComponent(docs.name)).then(cfg=>{
      if(!alive)return
      setCfg(cfg)
      if(cfg.diagnostics?.length&&cfg.custom)setNote(cfg.diagnostics.join(' · '))
      if(cfg.custom&&cfg.script&&cfg.available)setCustom(true)
    }).catch(()=>{})
    return ()=>{alive=false}
  },[docs.name,docs.scenario,docs.ui])
  const player=playerView({s,u,quick:wire,role:actor}),view=player.quick
  const phase=result?'report':(view?(view.done?'report':'match'):'lobby')
  useEffect(()=>{
    if(uiCfg)applyAppearance(studioRoot||document.querySelector('.studio'),u,uiCfg)
  },[uiCfg,u])
  function payload(){
    const chosen=presets.find(p=>p.id===preset)
    const ai=enabled&&chosen?{base_url:chosen.base_url,model:chosen.model,
      ...(String(chosen.base_url).includes('localhost')||String(chosen.base_url).includes('127.0.0.1')
        ?{api_key:'local'}:{})}:{}
    return {template:docs.name,human_role:actor,
      ...configFor(u,params.overrides),
      ...(enabled?{...ai,ai_roles:Object.keys(u.roles).filter(k=>k!==actor)}:{})}
  }
  async function submit(action){
    if(busy)return
    wait(true);warn('')
    try{
      if(!view){
        const data=await call('play/start',payload())
        session(data.session_id);set(data);onActive(true)
      }else{
        const data=view.done?wire:await call('play/step',{session_id:sid,action_id:action,round:view.round})
        set(data)
        if(data.done){
          reveal(await call('play/reveal',{session_id:sid}))
          onActive(false)
          call('endings?template='+encodeURIComponent(docs.name)).then(setEndings).catch(()=>{})
        }
      }
      window.scrollTo({top:0})
    }catch(e){warn(e.message)}
    finally{wait(false)}
  }
  function resume(branchView){
    session(branchView.session_id);set(branchView);reveal(null);onActive(true)
    window.scrollTo({top:0})
  }
  const term=(key,fallback)=>termOf(uiCfg,key,fallback)
  const {hud:hudMetrics,cards:reviewCards}=metricsOf(uiCfg)
  const context={
    docs:{name:docs.name},u:player.copy,config:uiCfg,phase,round:view?.round||0,rounds:view?.rounds||0,
    view,result,actor,roles:u.roles,actions:view?.actions||[],done:!!view?.done||phase==='report',
    feedback:view?.feedback||null,inbox:view?.inbox||null,resources:view?.resources||null,
    humanRole:actor,submit:(action)=>submit(action),start:()=>submit(),
    describe:(v)=>describe(u,v),labels:(k)=>labels(u,k||actor),navigate:{onTune,onActive},
  }
  const notice=err&&<pre role="alert">{err}</pre>
  const showSwitch=customMode||(uiCfg?.custom&&uiCfg?.script)
  const uiSwitch=showSwitch&&<div className="uiswitch" role="status">
    <small>{uiNote||(customMode?'自定义界面已启用':'使用默认界面')}</small>
    <button onClick={()=>setCustom(!customMode)}>{customMode?'切回默认体验界面':'启用自定义界面'}</button>
  </div>
  const roster=projectRoster(s,u,params.overrides)
  const seatProps={library,layout:docs.manifest?.ui_protocol?.layout_preset,name:docs.name,roles:Object.keys(roster.s.actors).map(k=>u.roles[k]),labels:u.actions,u:roster.u,s:roster.s,
    source:{s,u},adjust,values:params.overrides}
  // The legacy single-action endpoint supports a strict subset of world rules.
  // Layout, prose and art never decide which simulation contract is used.
  if(needsSession(roster.s,docs.manifest))return <SeatBox primary {...seatProps} onActive={onActive}/>
  if(customMode)return <div className="match">
    {uiSwitch}
    <CustomPlay name={docs.name} context={context}
      onFallback={(reason)=>{setCustom(false);setNote(reason)}}/>
    {notice}
  </div>
  if(result)return <div className="playwrap" data-panel="report">
    {uiSwitch}
    {reviewCards.length>0&&<div className="reviewcards" role="status">
      {reviewCards.map(k=><small key={k}>{k}</small>)}</div>}
    <Report {...{u,docs,result,actor,call}} onRestart={()=>{set(null);session(null);reveal(null)}}
      overrides={params?.overrides} onTune={onTune} onBranch={resume}/>
  </div>
  if(view)return <QuickTurn player={player} {...{hudMetrics,term,notice,submit,busy,uiSwitch}}/>
  return <div className="lobby">
    <h1>{u.title}</h1><p>{u.intro}</p>
    <div className="row"><small>已解锁结局图鉴　{endings?.unlocked??0} / {endings?.total??0}</small>
      {params?.overrides&&Object.keys(params.overrides).length>0&&<small>本局使用调参设置</small>}</div>
    <div className="roster" data-panel="roster">{Object.entries(u.roles).map(([k,v])=>
      <button key={k} aria-pressed={actor===k} disabled={busy} onClick={()=>target(k)}>
        <UserRound/><strong>{v}</strong><small>{labels(u,k)?Object.keys(labels(u,k)).length+' 个专属动作':'—'}</small>
      </button>)}</div>
    <button className="on launch" disabled={busy} onClick={()=>submit()}>开始这一局 →</button>
    <details className="opt"><summary>AI 演员设置</summary>
      <label><input type="checkbox" checked={enabled} onChange={e=>toggle(e.target.checked)}/> 接入 AI 驱动 NPC</label>
      {enabled&&<><small>只向所选服务发送各 NPC 自己的人设、私有历史与可选动作；调用失败自动回退本地规则。</small>
        <label>本地 AI 预设<select aria-label="AI 预设" value={preset} onChange={e=>pick(e.target.value)}>
          <option value="">选择预设</option>{presets.map(p=><option key={p.id} value={p.id}>{p.label} · {p.base_url}</option>)}
        </select></label></>}
    </details>
    <SeatBox key={docs.name} {...seatProps}/>
    {notice}
    {uiSwitch}
  </div>
}

function QuickTurn({player,hudMetrics,term,notice,submit,busy,uiSwitch}){
  const {quick:view,copy:u}=player,actor=player.ids[player.actor]
  return <div className="match">
    {hudMetrics.length>0&&<div className="hudmetrics" role="status">
      {hudMetrics.map(k=><small key={k} data-hud={k}>{k}</small>)}</div>}
    <div className="turn" data-panel="turn"><strong data-term="turn">第 {view.round} / {view.rounds} 轮</strong>
      <progress value={view.round} max={view.rounds}/>
      <div className="meters" data-panel="resources">{[['时间','time'],['精力','attention']].map(([label,k])=>
        <label key={k}>{label}　{view.resources[k]} / {view.resources['max_'+k]}
          <progress value={view.resources[k]} max={view.resources['max_'+k]}/></label>)}</div>
    </div>
    <section className="inbox" data-panel="inbox"><h2>你的私有{term('observation','收件箱')}</h2>
      {view.feedback?<small>第 {view.feedback.round} 轮，你选择了「{labels(u,actor)[view.feedback.action_id]}」。</small>
        :<p>还没有来信。想先做什么？</p>}
      {Object.entries(view.inbox).map(([k,v])=><p key={k}><strong>{u.roles[k]}</strong>　{describe(u,v)}</p>)}
    </section>
    {notice}
    {view.done?<button data-panel="feedback" disabled={busy} onClick={()=>submit()}>查看全能复盘</button>:<div className="moves" data-panel="moves">
      {view.actions.map(a=><button key={a.id} data-action={a.id} disabled={!a.legal||busy} onClick={()=>submit(a.id)}>
        <strong>{a.label}</strong><span>时间 {a.cost[0]} · 精力 {a.cost[1]}</span>
        <small>{a.reason||(a.signal==null?'保持沉默':(a.verify?'核实 · ':'')+u.values[a.signal])}</small></button>)}
    </div>}
    {busy&&<p role="status">等待其他人决定…</p>}
    {uiSwitch}
  </div>
}
