import React,{useState} from 'react'
import {MountedTurn,choicesFor} from './mounted'
import {Desk} from './desk'
import {Inbox} from './narrative'

// A page turn changes only the local reading cursor. No simulation API here.
export function Reader({name,delegated,place,badge,surface,view,face,imageFailed,prompt,seen,round,children}){
  const {info,roles,labels,copy:u,ids,lines:history}=view
  const [index,go]=useState(0)
  const draft=useState([])
  const {actor,turn}=info, stage=u.stage
  const pages=[]
  function add(name,text,channel,sender=actor){
    for(const line of (text||'').split(/\n+/))if(line.trim())pages.push({name,text:line,channel,sender})
  }
  const prev=seen?[]:info.previous||[]
  const current=history.filter(e=>e.turn===turn-1)
  for(const id of prev)add(roles[actor],stage.reminders?.[id]||labels[id],(delegated?'代打执行 · ':'')+labels[id])
  if(!seen&&turn>0){
    pages.push(...current)
    if(!current.length)add(roles[actor],'这一轮，我没听见其他人的消息。','身边的动静')
  }
  if(!turn)add(roles[actor],stage.opening?.[ids[actor]],'开场')
  add(roles[actor],prompt,stage.locations?.[(info.logical_round??turn)+1])
  const badges=Object.entries(info.visible||{}).map(([k,value])=>{
    const texts=stage.indicators?.[k]
    return (texts?.[value]??texts?.['*'])?.replace('{value}',value)
  }).filter(Boolean)
  const [focus,select]=useState(null)
  if(info.present)badges.unshift(info.present.length?'在场 · '+info.present.map(k=>u.roles[k]).join('、'):'身边暂无他人')
  for(const q of info.requests||[]){
    const result={waiting:'等候回复',partial:'只收到部分答复',answered:'已见对应回信',expired:q.received!=null?'逾期 · 只见部分答复':'逾期 · 未见答复'}
    badges.push('第 '+(q.sent+1)+' 步 · '+labels[q.action]+' · '+(q.late?'逾期后':'')+result[q.status]+
      (q.received!=null?'（第 '+(q.received+1)+' 步）':''))
  }
  if(surface==='mod'&&stage.presentation)return <MountedTurn {...{name,view,round,prompt,place,face,imageFailed,badges,draft,focus,select}}>
    {children(draft,focus?.actions)}
  </MountedTurn>
  if(surface==='novel')return <NovelScene {...{view,round,place,pages,badges,face,badge,imageFailed,index,go,draft}}>
    {children}
  </NovelScene>
  return <section className={'stInbox surface-'+surface}>
    {surface==='desk'&&<Desk {...{view,round,prompt,badges}}/>}
    {surface==='classic'&&<div className="stPaper classicRead">
      {view.waiting?<Inbox view={view}/>:<><p>{prompt}</p>{current.map(e=><p key={e.id}>{e.name} · {e.text}</p>)}</>}
    </div>}
    {surface!=='desk'&&!!badges.length&&<div className="stRead">{badges.map(x=><span key={x}>{x}</span>)}</div>}
    {children(draft)}
  </section>
}

// The reading cursor and the provisional plan belong to the current private turn.
// Neither changing the page nor revisiting a message advances the world.
function NovelScene({view,round,place,pages,badges,face,badge,imageFailed,index,go,draft,children}){
  const {actor,roles,ids,info,labels,copy:{stage},lines,waiting}=view
  const [panel,open]=useState(pages.length?'read':'act')
  const [filter,narrow]=useState(null)
  const page=pages[index]
  const cue=stage.presentation&&choicesFor(view,page)
  const here=info.present?.map(id=>ids.indexOf(id)).filter(i=>i>=0)
  const cast=here??[...new Set(pages.slice(0,index+1).map(e=>e.sender).filter(i=>i!==actor))].slice(-2)
  const earlier=page?.id?lines.filter(e=>e.turn<page.turn&&e.sender===page.sender&&e.channel===page.channel&&e.text===page.text):[]
  const deciding=panel==='act'
  const startPlan=actions=>{narrow(actions||null);open('act')}
  const label=waiting?'安排本轮':'继续'
  const prev=info.previous||[]
  const subject=stage.tasks?.[round]||[]
  const budget=(info.resource_names||[]).flatMap((key,i)=>info.budget[i]||Object.values(view.actions).some(a=>a.cost?.[key])?
    [(stage.resources[key]||key)+' '+info.budget[i]]:[])
  const portrait=i=>face(i,page?.sender===i?page.symbol:undefined)
  return <section className="stInbox surface-novel">
    <div className={'vnPanel scene-'+panel}>
      <div className="vnTools">
        <span>{roles[actor]} 视角　{page&&panel==='read'&&(index+1)+' / '+pages.length}</span>
        {pages.length>0&&panel!=='read'&&<button className="backLines" onClick={()=>open('read')}>‹ 返回现场</button>}
        <button aria-pressed={panel==='log'} onClick={()=>open(panel==='log'?(page?'read':'act'):'log')}>见闻簿 · {lines.length}</button>
        {!deciding&&<button className="skipLines" onClick={()=>startPlan()}>{label} ›</button>}
      </div>
      <div className="vnCast" aria-hidden="true">
        {[actor,...cast].map(i=>{
          const src=portrait(i)
          return <div className={'vnActor'+(page?.sender===i?' speaking':'')} key={ids[i]}>
            {src?<img className="vnFace" src={src} alt="" onError={imageFailed}/>:
              <span>{badge(i)&&<img className="emblem" src={badge(i)} alt="" onError={imageFailed}/>}{roles[i]}</span>}
          </div>
        })}
      </div>
      <div className="sceneFacts">
        {place&&<b>{place.name}</b>}
        {badges.length>0&&<div className="stRead">{badges.map(x=><span key={x}>{x}</span>)}</div>}
      </div>
      {page&&panel==='read'&&<div className="vnBox" aria-live="polite">
        <strong>{page.name}</strong>　<span>{page.channel}{page.turn!=null?' · 第 '+(page.turn+1)+' 步':''}{page.missing?' · 内容不可见':''}</span>
        <p>{page.text}</p>
        {earlier.length>0&&<small>第 {earlier.at(-1).turn+1} 步也收到过相同内容，本次未见新说法。</small>}
        {cue&&<div className="vnHint">{cue.prompt}</div>}
        <div className="vnNav">
          <button disabled={!index} onClick={()=>go(index-1)}>‹ 上一句</button>
          {!!cue?.actions.length&&waiting&&<button onClick={()=>startPlan(cue.actions)}>回应这条消息</button>}
          <button className="vnNext" onClick={()=>index+1<pages.length?go(index+1):startPlan()}>{index+1<pages.length?'下一句':label}　›</button>
        </div>
      </div>}
      {panel==='log'&&<div className="vnBox vnArchive">
        <h3>我的见闻 · {roles[actor]}</h3>
        {stage.objectives?.[ids[actor]]&&<p>{stage.objectives[ids[actor]]}</p>}
        {prev.length>0&&<div className="stReceipt">上一次我选了<strong>{prev.map(x=>labels[x]).join(' + ')}</strong></div>}
        {[...lines].reverse().map(e=>{
          const hint=stage.presentation&&choicesFor(view,e)
          return <article key={e.id} className={e.missing?'stHidden':''}>
            <small>第 {e.turn+1} 步　{e.name} · {e.channel}{e.missing?' · 内容不可见':''}</small>
            <p>{e.text}</p>
            {waiting&&!!hint?.actions.length&&<button onClick={()=>startPlan(hint.actions)}>查看现在能做的事</button>}
          </article>
        })}
        {!lines.length&&<p>尚未收到消息。</p>}
      </div>}
      {deciding&&<div className="vnSheet">
        {waiting&&<div className="vnIntent">
          <strong>{subject[0]||stage.locations?.[round]||roles[actor]}</strong>
          <span>{budget.join('　')}</span>
          {subject.slice(1).map(x=><div key={x}>{x}</div>)}
          {info.blocked_meetings?.map(m=><small key={m.action} className="meetingHint">{labels[m.action]} · {m.missing.length?
            m.missing.map(k=>view.copy.roles[k]).join('、')+'不在此处':'另有人在场，无法私谈'}</small>)}
          {filter&&<button onClick={()=>narrow(null)}>正在回应来信 · 展开全部行动</button>}
        </div>}
        {children(draft,filter)}
      </div>}
    </div>
  </section>
}
