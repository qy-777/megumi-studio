import {planMenu} from './action_menu.js'
import React,{useState,useRef,useEffect} from 'react'
import {playerView,reviewCatalog} from './player-view'
import Stage from './stage'
import {ActionPlan,PrivateTurn} from './decision'
import {Opening} from './opening'
import {parseDocs} from './util'
import {call,download} from './api'

import {Inbox,Review,configFor,projectRoster} from './narrative'

const modes={script:'规则',random:'随机',human:'人类',solver:'最佳回应',cfr:'局部 CFR+',llm:'语言模型'}
export default function SeatBox({layout,library,name,roles,labels,u,s,values,primary=false,parent=null,source,adjust,onActive}){
  const [seats,setSeats]=useState(()=>parent?.cast||roles.map((_,i)=>primary&&i===0?'human':'script'))
  const [frame,setFrame]=useState(null),[readThrough,readTo]=useState(-1)
  const [surface,switchView]=useState(()=>{
    if(parent?.surface&&(parent.surface!=='mod'||u.stage?.presentation))return parent.surface
    if(u.stage?.presentation?.immersive)return 'novel'
    return u.stage?.presentation?'mod':layout==='desk_panel'?'desk':'novel'
  })
  const story=seats.filter(x=>x==='human').length===1
  const identities=s=>Object.entries(s.actors).map(([id,a])=>a.stable_actor_id||id)
  const [text,say]=useState(''),[prompts,prompt]=useState({})
  const [returned,mark]=useState(false),[child,openChild]=useState(null),[settled,setSettled]=useState(false)
  const [slot,setSlot]=useState(1),[takeover,setTakeover]=useState(false)
  const saves=!!s.runtime?.allow_saves&&!parent
  async function checkpoint(){
    wait(true)
    try{
      if(sid){
        const r=await call('seats/save',{session_id:sid,slot})
        note('已保存至第 '+r.next_step+' 步'+(r.temporary?'（仅限当前临时会话）':''))
      }else{
        const r=await call('seats/load',{template:name,slot,seats:takeover?Object.fromEntries(seats.entries()):undefined})
        const spec=r.setup
        adjust(u.tuning?{...spec.settings,master_seed:spec.seed}:spec.overrides)
        setSeats(Object.values(spec.seats))
        configure({provider:'ollama'});prompt({});say('');ask(null)
        if(key.current)key.current.value=''
        finish(null);pick(0);show([]);start(r.session_id);setSettled(true);setTurn(r.next_step);mark(!!r.returned)
        note('已恢复第 '+r.next_step+' 步'+(Object.values(spec.seats).includes('llm')||modelParser?'，请重新填写模型配置。':''))
      }
    }catch(e){note(e.message)}finally{wait(false)}
  }
  const links=(parent||returned?[]:s.runtime?.links||[]).filter(link=>{
    if(!story||(link.return??link.back)==null)return true
    const doc=library?.find(d=>d.name===link.target)
    if(!doc)return false
    const target=parseDocs(doc)
    return identities(projectRoster(target.s,target.u,{}).s).includes(identities(s)[seats.indexOf('human')])
  }).map(({id,target,at_step,back,return:ret})=>
    ({id,target,at_step,back:(ret??back)!=null?true:null}))
  async function enter(link){
    try{
      const doc=(await call('templates')).find(d=>d.name===link.target)
      if(!doc)throw Error('请先安装目标世界 '+link.target)
      const data=parseDocs(doc)
      const roster=projectRoster(data.s,data.u,{})
      let flow=null
      if(story&&(link.return??link.back)!=null){
        const origin=identities(s)
        const indices=identities(roster.s).map(id=>origin.indexOf(id))
        const cast=indices.map(i=>seats[i]||'script')
        if(!cast.includes('human'))throw Error('当前角色不在这个场景里。')
        flow={cast,artSource:name,credentials:Object.fromEntries(indices.map((i,j)=>[j,i]).filter(([,i])=>seats[i]==='llm')
          .map(([j,i])=>[j,{...config(),system_prompt:prompts[i]||''}]))}
      }
      openChild({...roster,link,flow})
    }catch(e){note(e.message)}
  }
  async function leave(cancel){
    try{
      if(parent.back&&(sid||report))
        await call('seats/return',{session_id:sid||previous.current,cancel})
      parent.close(cancel)
    }catch(e){note(e.message)}
  }
  const previous=useRef(null),controller=useRef(null)
  const modelParser=s.runtime?.dialogue&&s.runtime?.parser==='model'
  useEffect(()=>()=>controller.current?.abort(),[])
  const [providers,list]=useState({}),[options,configure]=useState({provider:'ollama'})
  const [sid,start]=useState(''),[pending,ask]=useState(null),[busy,wait]=useState(false)
  const [log,show]=useState([]),[report,finish]=useState(null),[message,note]=useState('')
  const [choice,pick]=useState(0)
  const key=useRef(null)
  const [turn,setTurn]=useState(0),[linkCode,setLink]=useState('')
  const [branch,setBranch]=useState(null)
  useEffect(()=>{if(primary&&onActive)onActive(!!sid||Boolean(report&&u.stage))},[sid,report,u.stage])
  async function invite(){
    try{
      const r=await call('seats/invite',{session_id:sid})
      setLink(window.location.href.split('#')[0]+'#'+name+'/'+r.token)
    }catch(e){note(e.message)}
  }
  async function accept(token){
    wait(true)
    try{
      const r=await call('seats/accept',{template:name,token})
      setSeats(Object.values(r.seats));start(r.session_id);setTurn(r.step);setSettled(true);mark(!!r.returned);adjust({...r.settings,master_seed:r.seed})
      window.history.replaceState(null,'','#'+name)
      note('从第 '+(r.step+1)+' 轮接手')
    }catch(e){note(e.message)}finally{wait(false)}
  }
  async function rewind(step){
    wait(true)
    try{
      const r=await call('seats/rewind',{session_id:previous.current,step})
      setFrame(null);readTo(-1);setBranch(null);finish(null);show([]);setTurn(r.step);mark(r.returned)
      setSettled(true);start(r.session_id);note('已回到第 '+(step+1)+' 轮，后续各席重新决定。')
      window.scrollTo({top:0})
    }catch(e){note(e.message)}finally{wait(false)}
  }
  const view=playerView({s,u,pending,frame})
  const row=report?.bundle.actions[choice]
  async function compare(action,index=choice){
    try{
      const [t,actor]=report.bundle.actions[index]
      const diff=await call('replay/counterfactual',{bundle:report.bundle,at_step:t,actions:[{actor,t,action}]})
      setBranch({diff,t,actor,action})
      note('固定其他动作 · 得分变化 '+Object.values(diff.delta_s).map(x=>x.toFixed(3)).join(' / ')+
        ' · 观测分叉 '+diff.observation_differences.length+' 处')
    }catch{setBranch(null);note('改选后，原来某一步的前提或资源可能不再满足。可以回到这轮亲自重选。')}
  }
  useEffect(()=>{call('llm/presets').then(list).catch(e=>note(e.message))},[])
  const config=()=>({...options,api_key:key.current?.value||''})
  async function run(command,actions={},beliefs={},delegated={}){
    const interrupt=['pause','abort'].includes(command)
    if(!interrupt)wait(true)
    note('')
    try{
      if(command==='probe')return note((await call('llm/probe',config())).message)
      if(interrupt){
        const r=await call('seats/advance',{session_id:sid,command})
        if(r.state==='ABORTED'){mark(false);setLink('');start('');ask(null);say('');if(key.current)key.current.value=''}
        setFrame(null);readTo(-1);return note(r.state)
      }
      const setup={template:name,story,seats:{...seats},...(parent?{parent_id:parent.id,link_id:parent.link.id}:{}),...configFor(u,values),
        ...(command==='continue'?{previous:previous.current}:{})}
      if(command==='continue')command='auto'
      const credentials=parent?.credentials||Object.fromEntries(Object.entries(seats).filter(([,s])=>s==='llm'||modelParser).map(([i])=>[i,{...config(),system_prompt:prompts[i]||''}]))
      if(!sid){readTo(-1);setFrame(null);finish(null);pick(0);show([]);setTurn(0);setBranch(null);mark(false);previous.current=null}
      if(command==='batch'){
        const r=await call('seats/batch',{...setup,credentials,seeds:[20261215,20261216,20261217]})
        return note(r.episodes+' 局 · 内耗 '+(100*r.internal_fraction).toFixed(1)+'% · 重试 '+(100*r.retry_rate).toFixed(1)+'% · 相对求解基线 '+r.solver_delta.map(x=>x.toFixed(3)).join(' / '))
      }
      const session_id=sid||(await call('seats/start',setup)).session_id
      start(session_id)
      controller.current=new AbortController()
      const texts=pending&&text?{[pending.info.actor]:text}:{}
      const res=await fetch('/api/seats/advance',{signal:controller.current.signal,method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({session_id,credentials,command,actions,texts,beliefs,delegated})})
      if(!res.ok)throw Error('推进失败 · HTTP '+res.status)
      const reader=res.body.getReader(),decoder=new TextDecoder()
      let buf=''
      for(;;){
        const {value,done}=await reader.read()
        if(done)break
        buf+=decoder.decode(value,{stream:true})
        const rows=buf.split('\n\n')
        buf=rows.pop()
        for(const line of rows){
          const r=JSON.parse(line.slice(6))
          if(r.event==='error')throw Error(r.message)
          if(story&&r.event==='step_settled'&&r.state==='RUNNING')continue
          setSettled(r.state==='PAUSED'&&r.event==='step_settled')
          say('');setLink('');if(r.event==='step_settled')setTurn(r.turn)
          ask(r.event==='waiting'?r:null)
          if(r.event==='seat_thinking')note(roles[r.actor]+' 正在选择…')
          if(r.event==='seat_decided')show(old=>[...old,roles[r.actor]+' · '+r.actions.map(a=>labels[a]||a).join(' + ')+' '+r.rationale+(r.fallback?'（已降级）':'')])
          if(r.event==='step_settled'){
            setFrame(r.frame||null)
            if(!story)note('第 '+r.turn+' 轮已结算')
          }
          if(r.event==='waiting')setFrame(null)
          if(r.event==='report'){previous.current=session_id;finish(r);start('');if(key.current)key.current.value=''}
        }
      }
    }catch(e){note(e.message)}finally{if(!interrupt)wait(false)}
  }
  const launched=useRef(false)
  useEffect(()=>{
    if(parent?.cast&&!launched.current){
      launched.current=true
      run('step')
    }
  },[])
  function proceed(){
    if(frame)readTo(frame.turn)
    setFrame(null)
    run('step')
  }
  if(child)return <div>
    <SeatBox primary layout={child.u.protocol?.layout_preset} name={child.link.target} u={child.u} s={child.s} labels={child.u.actions}
      roles={Object.keys(child.s.actors).map(k=>child.u.roles[k])} values={{}}
      parent={{...child.flow,surface,link:child.link,id:sid||previous.current,back:(child.link.return??child.link.back)!=null,
        close:cancel=>{
          if(!cancel)mark(true)
          openChild(null)
          if(child.flow&&!cancel)proceed()
          else note(cancel?'已返回原局':'接力完成')
        }}}/>
    </div>
  const optionsUI=<>
    {source&&!sid&&!busy&&!report&&<Opening {...{name,source,values,seats,prompts,modes}} secret={key}
      apply={data=>{adjust(data.values);setSeats(data.modes);prompt(data.prompts);configure({provider:'ollama'})}}/>}
    <fieldset disabled={busy||!!sid} className="row">{roles.map((role,i)=><label key={i}>{role}
      <select value={seats[i]} onChange={e=>setSeats(seats.map((s,j)=>i===j?e.target.value:s))}>
        {Object.entries(modes).map(([id,l])=><option key={id} value={id}>{l}</option>)}</select></label>)}</fieldset>
    {seats.map((mode,i)=>mode==='llm'&&<label key={i}>{roles[i]} · 系统提示词（可选）
      <input value={prompts[i]||''} maxLength={4000} onChange={e=>prompt({...prompts,[i]:e.target.value})}/></label>)}
    {(seats.includes('llm')||modelParser)&&<div className="row">
      <select aria-label="服务商" value={options.provider} onChange={e=>{
        const provider=e.target.value,[base_url,model]=providers[provider]
        key.current.value='';configure({provider,base_url,model})
      }}>{Object.keys(providers).map(p=><option key={p}>{p}</option>)}</select>
      {['base_url','model'].map((f,i)=><input key={f} aria-label={f} placeholder={f}
        value={options[f]??providers[options.provider]?.[i]??''} onChange={e=>configure({...options,[f]:e.target.value})}/>)}
      <input ref={key} aria-label="服务密钥" type="password" autoComplete="off" placeholder="密钥（本地可留空）"/>
      <button disabled={busy} onClick={()=>run('probe')}>检测连接</button></div>}
  </>
  function commitDecision(a,stop=false,assist=false,answers={}){
    if(!pending||busy)return
    const i=view.actor
    const pause=stop||(!primary&&!parent)
    const {exact}=planMenu(view.legal,a,view.capabilities.planSpace)
    if(!exact)return
    a=exact
    run(pause?'step':'auto',{[i]:a},{[i]:answers},assist?{[i]:view.info.turn}:{})
  }
  if(view.copy.stage)return <Stage view={view} surface={surface} switchView={switchView}
    parent={parent&&{cast:!!parent.cast,back:parent.back,artSource:parent.artSource}}
    sid={!!sid} frame={!!frame} catalog={report?reviewCatalog(s):null}
    {...{proceed,readThrough,returned,text,say,name,seats,setSeats,busy,run,report,optionsUI,turn,linkCode,invite,accept,checkpoint,slot,setSlot,takeover,setTakeover,saves,settled,links,enter,leave,branch,compare,rewind,message,commitDecision}}
    restart={()=>{readTo(-1);setFrame(null);mark(false);finish(null);setTurn(0);note('');setBranch(null);setLink('');show([])}}/>
  return <div className={primary?'lobby':undefined}>
    {primary&&<><h1>{view.copy.title}</h1><p>{view.copy.narrative?.background||view.copy.intro}</p></>}
    <details className="seatbox"  open={primary||undefined}><summary>{primary?'参与方式':'混编测试盒 · 逐轮观察与批量对照'}</summary>
    {optionsUI}
    {!(parent&&report)&&<div className="row">
      {pending?<PrivateTurn key={view.info.turn+"-"+view.actor} seats={seats} role={view.roles[view.actor]}><div><Inbox view={view}/>
        {view.capabilities.dialogue&&<input aria-label="台词" maxLength={500} placeholder="可选台词" value={text} onChange={e=>say(e.target.value)}/>}
        <ActionPlan view={view} busy={busy} submit={commitDecision}/></div></PrivateTurn>:
        <><button disabled={busy} onClick={()=>run('step')}>推进一轮</button><button disabled={busy} onClick={()=>run('auto')}>{seats.includes('human')?'开始 / 继续':'自动围观'}</button></>}
      {sid?<><button onClick={()=>run('pause')}>暂停</button>{!parent&&<button onClick={()=>run('abort')}>中止</button>}</>:
        !parent&&<button disabled={busy||seats.includes('human')} onClick={()=>run('batch')}>批量对照 · 3 局</button>}
    </div>}
    {saves&&(!sid||settled)&&s.runtime.save_slots>1&&<label>存档位
      <input value={slot} type="number" min="1" max={s.runtime.save_slots}
        onChange={e=>setSlot(+e.target.value)}/> / {s.runtime.save_slots}</label>}
    {saves&&!sid&&s.runtime.allow_takeover&&<label><input type="checkbox" checked={takeover}
      onChange={e=>setTakeover(e.target.checked)}/>读取时改用当前座位</label>}
    {saves&&(!sid||settled)&&<button disabled={busy} onClick={checkpoint}>
      {sid?'保存进度':'读取进度'}</button>}
    {!busy&&links.filter(l=>l.at_step==null||l.at_step===turn).map(link=>((link.return??link.back)!=null?(sid&&settled):!!report)&&
      <button key={link.id} disabled={busy} onClick={()=>enter(link)}>进入 {link.target}</button>)}
    {parent&&<>
      {parent.cast&&frame&&turn>=view.rounds*view.width&&<button disabled={busy} onClick={()=>leave(false)}>返回原局</button>}
      {report&&parent.back&&<button disabled={busy} onClick={()=>leave(false)}>带回结果，继续原局</button>}
      <button disabled={busy} onClick={()=>leave(true)}>{parent.back?'放弃接力，返回原局':'返回原局'}</button>
    </>}
    <p role="status">{message}</p>
    {report&&<div>得分 {report.scores.map(x=>x.toFixed(3)).join(' / ')} <button onClick={()=>download(JSON.stringify(report.bundle),'replay.json','application/json')}>下载战报</button></div>}
    {report&&<Review report={report} u={view.copy} roles={view.roles}/>}
    {!parent&&report&&Object.keys(s.runtime?.continuation||{}).length>0&&<button disabled={busy} onClick={()=>run('continue')}>继承状态开启下一局</button>}
    {report&&seats.includes('human')&&<details><summary>决策回顾</summary>
      {report.decisions.map((d,i)=><p key={i}>第 {d.turn+1} 轮 · {roles[d.actor]} · {d.actions.map(a=>labels[a]||a).join(' + ')} {d.rationale}</p>)}
    </details>}
    {row&&<details><summary>反事实 · 只改一手</summary>
      <select aria-label="原始出招" value={choice} onChange={e=>pick(+e.target.value)}>
        {report.bundle.actions.map(([t,i,a],j)=><option key={j} value={j}>第 {t+1} 轮 · {roles[i]} · {a.map(x=>labels[x]||x).join(' + ')}</option>)}
      </select>
      {Object.entries(labels).map(([a,l])=><button key={a} onClick={()=>compare(a)}>改为 {l}</button>)}
    </details>}
    <ol style={{maxHeight:220,overflow:'auto'}}>{log.map((l,i)=><li key={i}>{l}</li>)}</ol>
  </details></div>
}
