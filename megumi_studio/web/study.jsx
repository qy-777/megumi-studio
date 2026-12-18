import React,{useEffect,useRef,useState} from 'react'
import {ArrowLeft,StepForward,Play,Pause,GitBranch,Download,Network} from 'lucide-react'
import {call,download} from './api'
import {ActionPlan} from './decision'
import {playerView} from './player-view'
import {configFor} from './narrative'


const modes={script:'规则',random:'合法计划均匀随机',solver:'局部最佳回应',cfr:'局部 CFR+'}
const format=n=>typeof n==='number'?String(Number(n.toPrecision(6))):String(n??'—')
function Facts({data}){
  return <dl className="facts">{Object.entries(data||{}).map(([k,v])=>
    <div key={k}><dt>{k}</dt><dd>{Array.isArray(v)?v.map(format).join(' → '):format(v)}</dd></div>)}</dl>
}

// Topological drawing only. Coordinates never enter the simulated world.
function Graph({data,roles}){
  const [net,layer]=useState('information'),[target,focus]=useState('')
  const edges=data.networks[net]||[]
  const nodes=[...new Set([...data.actors,...edges.flatMap(e=>[e.source,e.target])])]
  const positions=Object.fromEntries(nodes.map((name,i)=>{
    const a=i*2*Math.PI/nodes.length-Math.PI/2
    return [name,[255+180*Math.cos(a),174+130*Math.sin(a)]]
  }))
  const lines=edges.filter(e=>!target||e.target===target||e.source===target)
  return <section className="network">
    <div className="row"><h2><Network size={17}/> 有向网络</h2>
      <select aria-label="关系层" value={net} onChange={e=>{layer(e.target.value);focus('')}}>
        {Object.keys(data.networks).map(k=><option value={k} key={k}>{k==='information'?'信息信道':k}</option>)}
      </select></div>
    <svg viewBox="0 0 510 350" role="img" aria-label="节点间潜在有向关系">
      <defs><marker id="arrow-tip" markerWidth="7" markerHeight="7" viewBox="0 0 10 10" refX="9" refY="5" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#247a72"/></marker></defs>
      {lines.map(({source:a,target:b,value,active},i)=>{
        const [x,y]=positions[a],[u,v]=positions[b]
        const l=Math.hypot(u-x,v-y)||1,dx=(u-x)/l,dy=(v-y)/l
        return <path key={i} d={a===b?'M '+x+' '+y+' c 55 -52 55 52 8 10':
          'M '+x+' '+y+' Q '+((x+u)*.5-15*dy)+' '+((y+v)*.5+15*dx)+' '+(u-30*dx-5*dy)+' '+(v-30*dy+5*dx)}
          fill="none" stroke="#247a72" opacity={active?target?.9:.53:.22} strokeDasharray={active?'':'5 4'} strokeWidth="1.6" markerEnd="url(#arrow-tip)">
          <title>{(roles[a]||a)+' → '+(roles[b]||b)+' · '+format(value)}</title></path>
      })}
      {nodes.map(k=><g key={k} transform={'translate('+positions[k]+')'} onClick={()=>focus(k===target?'':k)} style={{cursor:'pointer'}}>
        <rect x="-41" y="-14" width="82" height="28" rx="14" fill={target===k?'#194e49':'#fff'} stroke="#a9c8bf"/>
        <text textAnchor="middle" y="4" fontSize="12" fill={target===k?'white':'#174540'}>{(roles[k]||k).slice(0,6)}</text>
        <title>{roles[k]||k}</title>
      </g>)}
    </svg>
    <small>{net==='information'?'基础发现概率 · 实际送达还取决于路由和信道':'边权 · 虚线代表未激活'} · 选择节点查看相邻边</small>
    <select aria-label="聚焦节点" value={target} onChange={e=>focus(e.target.value)}>
      <option value="">全部节点</option>{nodes.map(k=><option key={k} value={k}>{roles[k]||k}</option>)}</select>
    <div className="edgeList">{lines.map((e,i)=><div key={i}>{roles[e.source]||e.source} → {roles[e.target]||e.target} <b>{format(e.value)}</b></div>)}</div>
  </section>
}

function TrialPlan({name,setup,seed}){
  const [summary,set]=useState(null),[error,warn]=useState(''),[role,target]=useState('')
  const [n,count]=useState(3)
  async function read(file){
    if(!file)return
    try{
      if(file.size>5000000)throw Error()
      const {statistics}=JSON.parse(await file.text())
      if(!Array.isArray(statistics)||!statistics.every(x=>x&&typeof x.metric==='string'&&typeof x.model==='string'))throw Error()
      set(statistics);warn('')
    }catch{warn('请选用 5 MB 以内的 summary.json');set(null)}
  }
  function plan(){
    const condition={...setup.overrides,...Object.fromEntries(Object.entries(setup.settings||{}).map(([k,v])=>['tuning.'+k,v]))}
    const body={worlds:[name],seeds:Array.from({length:n},(_,j)=>seed+j),
      models:['scripted','random_legal'],reference:'scripted',noise:[condition]}
    download(JSON.stringify(body,null,2),'plan.json','application/json')
  }
  const rows=summary?.filter(x=>!role||x.metric===role)
  return <section className="trials"><h2>独立评测</h2>
    <p>导出当前世界与参数的配对计划。每个种子从初始状态开始，比较规则与随机策略。沙盒操作不进入评测。</p>
    <div className="row"><label>种子数 <select value={n} onChange={e=>count(+e.target.value)}>{[1,3,5,10,30].map(x=><option key={x}>{x}</option>)}</select></label>
      <button onClick={plan}><Download/>导出计划</button></div>
    <code>python -m studio.benchmark validate plan.json</code>
    <code>python -m studio.benchmark run plan.json --output trial</code>
    <p>本地 Mod 需将 worlds 改为文件路径。可在计划中调整模型与席位。此处只读取本地汇总文件。</p>
    <label>读取 summary.json <input type="file" accept=".json" onChange={e=>read(e.target.files[0])}/></label>
    {error&&<p role="alert">{error}</p>}
    {rows&&<><select value={role} aria-label="按指标筛选" onChange={e=>target(e.target.value)}><option value="">所有指标</option>
      {[...new Set(summary.map(x=>x.metric))].map(k=><option key={k}>{k}</option>)}</select>
      <div className="edgeList"><table><thead><tr>{['世界 / 条件','策略与席位','指标','样本','均值','下尾','配对差','标准误'].map(k=><th key={k}>{k}</th>)}</tr></thead>
        <tbody>{rows.map((x,i)=><tr key={i}>{[String(x.world)+' · '+String(x.noise),x.model+' '+(x.role||''),x.metric,x.n,x.mean,x.cvar10,x.delta_reference??x.delta_local_cfr_plus,x.paired_se].map((v,j)=><td key={j}>{format(v)}</td>)}</tr>)}</tbody></table></div></>}
  </section>
}

export default function Study({name,s,u,values,close}){
  const setup=configFor(u,values)
  const names=Object.keys(s.actors)
  const roles=names.map(id=>u.roles[id])
  const [seed,setSeed]=useState(setup.seed??20261215),[seats,setSeats]=useState(names.map(()=>'script'))
  const [sid,start]=useState(''),[data,render]=useState(null),[turn,mark]=useState(0)
  const [perspective,lens]=useState(''),[error,warn]=useState(''),[busy,lock]=useState(false)
  const [run,auto]=useState(false),[done,finish]=useState(false),[report,store]=useState(null)
  const [take,pick]=useState(0),[pending,ask]=useState(null),[origin,pin]=useState(null)
  const cycle=useRef(0)
  const stage=async(id,actor=perspective,step=null)=>{
    const serial=++cycle.current
    const snapshot=await call('seats/inspect',{session_id:id,actor:actor===''?null:+actor,step})
    if(serial===cycle.current)render(snapshot)
    return snapshot
  }
  async function work(fn){
    if(busy)return
    lock(true);warn('')
    try{await fn()}catch(e){warn(e.message);auto(false)}finally{lock(false)}
  }
  async function advance(id,actions={}){
    const response=await fetch('/api/seats/advance',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({session_id:id,command:'step',actions})})
    if(!response.ok)throw Error((await response.json()).detail?.message||'无法推进，请核对配置')
    for(const line of (await response.text()).split('\n').filter(x=>x.startsWith('data: '))){
      const event=JSON.parse(line.slice(6))
      if(event.event==='error')throw Error(event.message)
      if(event.event==='waiting'){ask(event);return}
      if(event.event==='report'){finish(true);auto(false);store(event.bundle)}
      if(event.event==='step_settled'){ask(null);mark(event.turn)}
    }
    await stage(id)
  }
  useEffect(()=>{
    if(!busy&&run&&!done&&!pending){
      const id=setTimeout(()=>work(()=>advance(sid)),450)
      return ()=>clearTimeout(id)
    }
  },[run,busy,done,pending,turn,sid])
  function begin(){
    work(async()=>{
      const {session_id}=await call('seats/start',{...setup,template:name,study:true,seed,seats:{...seats}})
      start(session_id);lens('');mark(0);pin(null);ask(null);finish(false);store(null)
      await stage(session_id,'')
    })
  }
  function branch(){
    work(async()=>{
      const result=await call('seats/branch',{session_id:sid,actor:take,step:data.step-1})
      const base=await call('seats/inspect',{session_id:sid,step:turn})
      pin(base);start(result.session_id);mark(result.step);store(null);finish(false)
      render(null)
      await advance(result.session_id)
    })
  }
  const last=data?.last
  const locked=busy||run||!!pending
  const view=pending?playerView({s,u,pending}):null
  const title=x=>u.actions[x]||x
  return <div className="study">
    <div className="row"><button className="back" onClick={close}><ArrowLeft/>返回调参</button>
      <small>创作者沙盒 · 观察与干预记录不进入盲测</small></div>
    <h1>{u.title}</h1>
    <div className="controls">
      <label>随机种子 <input aria-label="沙盒种子" type="number" min="0" max="4294967295" value={seed} disabled={!!sid} onChange={e=>setSeed(+e.target.value)}/></label>
      {!sid?<button className="on" disabled={busy} onClick={begin}>建立观察局</button>:<>
        <button disabled={locked||done} onClick={()=>work(()=>advance(sid))}><StepForward/>单步推进</button>
        <button className="on" disabled={done||!!pending} onClick={()=>auto(!run)}>{run?<><Pause/>暂停</>:<><Play/>连续推进</>}</button>
        <strong>{done?'已结束':'已结算'} {turn} / {s.rounds*(s.runtime?.phases?.length||1)}</strong>
        <button disabled={busy} onClick={()=>{auto(false);start('');render(null);pin(null);store(null);ask(null);mark(0);warn('')}}>重设实验</button>
        {report&&<button onClick={()=>download(JSON.stringify(report),'study-replay.json','application/json')}><Download/>保存重放</button>}</>}
    </div>
    {error&&<p role="alert">{error}</p>}
    {!sid&&<section className="roster"><h2>席位与决策方式</h2>
      <p>先按默认规则跑一局，也可以单独替换某个席位。局部求解只评估当前收益，模型横评使用下方的独立计划。</p>
      <div>{roles.map((r,i)=><label key={i}>{r}<select value={seats[i]} onChange={e=>setSeats(seats.map((v,j)=>j===i?e.target.value:v))}>
        {Object.entries(modes).map(([k,t])=><option value={k} key={k}>{t}</option>)}</select></label>)}</div></section>}
    {pending&&<section><h2>接管一步 · {roles[view.actor]}</h2><p>提交后恢复原策略，分支沿用相同种子。</p>
      <ActionPlan view={view} busy={busy} submit={a=>work(()=>advance(sid,{[view.actor]:a}))}/></section>}
    {data&&!pending&&<>
      <div className="controls"><label>观察权限 <select value={perspective} aria-label="观察权限" disabled={locked}
        onChange={e=>{const x=e.target.value;lens(x);work(()=>stage(sid,x,data.step))}}>
        <option value="">全局审计</option>{roles.map((r,i)=><option key={i} value={i}>{r} · 私有视角</option>)}</select></label>
        <label>历史边界 <select aria-label="历史边界" value={data.step} disabled={locked} onChange={e=>work(()=>stage(sid,perspective,+e.target.value))}>
          {Array.from({length:turn+1},(_,i)=><option key={i} value={i}>{i?'第 '+i+' 步后':'初始状态'}</option>)}</select></label>
        {data.step!==turn&&<small>查看历史中 · 推进将从最新边界继续</small>}
      </div>
      {data.view==='seat'?<section className="lens">
        <h2>{roles[data.info.actor]} · 私有视角</h2>
        <Facts data={{...data.info.visible,...data.info.labels,...data.info.estimates,...Object.fromEntries(data.info.resource_names.map((k,i)=>[k,data.info.budget[i]]))}}/>
        <p>可选动作　{data.legal.map(title).join('、')||'当前无需决策'}</p>
        {(data.info.events||[]).map(e=><p key={e.id}>第 {e.turn+1} 步 · {roles[e.sender]}　{e.symbol==='⊥'?'仅见接触':u.values[e.symbol]??e.symbol}</p>)}
        {!data.info.events?.length&&<small>当前记忆窗口没有收到信号</small>}</section>:
      <div className="viewer">
        <Graph data={data} roles={u.roles}/>
        <div>
        {last&&<section><h2>第 {data.step} 步 · 事件追踪</h2>
        <div className="edgeList">{Object.entries(last.actions).map(([i,a])=><p key={i}>{roles[i]}　{a.map(title).join(' + ')||'未行动'}</p>)}</div>
        <details open><summary>传递记录 · 原值 → 表达 → 传播 → 收到</summary>
          <div className="edgeList">{last.observed.map((e,j)=><p key={j}>{roles[e.actor]} → {roles[e.receiver]} · {title(e.action)}<br/>
            <strong>{[e.truth,e.out,e.base,e.observed].map(format).join(' → ')}</strong>　{e.observed==='∅'?'未察觉':e.observed==='⊥'?'仅见接触':e.classification==='distorted'?'失真':'送达'}</p>)}</div>
        </details>
        <Facts data={last.changed}/>
        {last.ledger.map(([kind,k,a,b,c],j)=><p key={j}>{kind==='process'?k+' · '+a+' · '+b+' / '+c:
          k[1]+' · '+k[4]+' → '+k[5]+'　实际 '+format(b)+' / 申请 '+format(a)}</p>)}
        <div className="row"><select value={take} aria-label="接管席位" onChange={e=>pick(+e.target.value)}>
          {roles.map((r,i)=><option value={i} key={i}>{r}</option>)}</select>
          <button disabled={locked||!last.actions[take]?.length} onClick={branch}><GitBranch/>从这步改一手</button></div>
        </section>}
        {origin&&<section><h2>原局与分支</h2>
          {origin.step===data.step?<><Facts data={Object.fromEntries(Object.entries(data.state).map(([k,v])=>[k,[origin.state[k],v]]))}/>
            <p>{origin.fingerprint===data.fingerprint?'物理指纹相同':'物理指纹已分叉'}</p></>:<p>推进到第 {origin.step} 步查看同一时点差异。</p>}</section>}
        <section><h2>状态与资源</h2><Facts data={data.state}/>
          {Object.entries(data.remaining).map(([i,v])=><p key={i}>{roles[i]}　{v.map((x,j)=>data.resources[j]+' '+format(x)).join('　')}</p>)}
          <details><summary>下一步动作可用性</summary>{Object.entries(data.menus).map(([n,menu])=><div key={n}><h3>{u.roles[n]}</h3>
            {Object.entries(menu).map(([a,x])=><p key={a}>{title(a)}　{x.blocked.join(' · ')||'可用'}</p>)}</div>)}</details>
          <small>物理指纹　{data.fingerprint}</small></section></div>
      </div>}
    </>}
    <TrialPlan name={name} setup={setup} seed={seed}/>
  </div>
}
