import React from 'react'

function Dispatches({rows,heading,kind}){
  return <section className="dispatches" data-lane={kind}>
    <h3>{heading}<span>{rows.length}</span></h3>
    {!rows.length&&<p className="emptyLane">暂无{heading}</p>}
    {[...rows].reverse().map(e=><article key={e.id} className={e.missing?'concealed':''}>
      <header><strong>{e.name}</strong><small>{e.channel} · 第 {e.turn+1} 步</small></header>
      <p>{e.text}</p>
    </article>)}
  </section>
}

export function Desk({view,round,prompt,badges}){
  const {info,copy,lines,roles,ids,labels}=view
  const {stage}=copy
  const tasks=stage.tasks?.[round]||[]
  const opening=!info.turn&&stage.opening?.[ids[info.actor]]
  return <div className="deskBoard">
    <div className="deskBrief">
      <small>{stage.locations?.[round]||copy.title}　/　{roles[info.actor]}</small>
      {opening&&<p>{opening}</p>}{prompt&&<p>{prompt}</p>}
    </div>
    <section className="deskAgenda" data-lane="tasks">
      <h3>待处理事项</h3>
      {tasks.length?<ol>{tasks.map((t,i)=><li key={i}>{t}</li>)}</ol>:
        <p>{view.waiting?'选择本轮行动':'本轮已结算'}</p>}
      {!!info.previous?.length&&<p>上一步　{info.previous.map(x=>labels[x]).join('、')}</p>}
      {!!badges.length&&<div className="stRead">{badges.map(x=><span key={x}>{x}</span>)}</div>}
    </section>
    <div className="dispatchGrid">
      <Dispatches rows={lines.filter(e=>e.kind!=='private')} kind="report" heading="报告"/>
      <Dispatches rows={lines.filter(e=>e.kind==='private')} kind="private" heading="私信"/>
    </div>
  </div>
}
