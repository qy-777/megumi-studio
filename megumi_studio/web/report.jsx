import React,{useState} from 'react'
import {ImageDown,Rewind,Scale,Trophy,HeartCrack,Search,ArrowLeft} from 'lucide-react'
import {call,download,fmt,signed} from './api'
import {describe,labels} from './util'

function poster(u,result,title,line){
  const canvas=document.createElement('canvas')
  canvas.width=1200;canvas.height=780
  const ctx=canvas.getContext('2d')
  const tone=u.theatre?.accent??'#176960'
  const rect=(color,x,y,w,h)=>{ctx.fillStyle=color;ctx.fillRect(x,y,w,h)}
  const text=(t,y,size,color='#202239')=>{
    ctx.fillStyle=color;ctx.font='bold '+size+'px "Microsoft YaHei",sans-serif'
    ctx.fillText(t,80,y,1030)
  }
  rect('#fffaf6',0,0,1200,780);rect(tone,0,0,22,780)
  text('MEGUMI   /   STORY REPORT',88,29,tone)
  text(u.title,171,42)
  text(title,286,70,tone)
  rect('#202239',72,334,1054,114)
  text(line,407,37,'white')
  text('MEGUMI   /   本局复盘   /   SEED '+result.seed,680,26,tone)
  canvas.toBlob(b=>download(b,'MEGUMI-story.png','image/png'),'image/png')
}

export default function Report({u,docs,result,actor,call:api,onRestart,onTune,overrides,onBranch}){
  const [idx,pick]=useState(0),[equilibrium,setEq]=useState(null),[busy,wait]=useState(false)
  const {rounds,reference:ref,player_score:score,regret_analysis:regret}=result
  const row=rounds[idx],t=u.theatre
  const title=t?.endings.find(e=>e.metric===t.highlight&&e.stat==='mean'&&score<e.below)?.title
    ??t?.fallback??(score>0?'收到回音':score<0?'误会比回音多':'静水无声')
  const line=u.roles[actor]+'　个人得分 '+fmt(score)+'　参考均值 '+fmt(ref.best.mean)
  const name=a=>labels(u,actor)[a]??a
  async function theory(){
    if(busy)return
    wait(true)
    try{setEq(await api('solve/equilibrium',{template:docs.name,scenario:docs.scenario,
      ui:docs.ui,overrides,paths:256}))}
    catch(e){window.alert?.(e.message)}
    finally{wait(false)}
  }
  async function rewind(round){
    if(busy)return
    wait(true)
    try{onBranch(await api('play/branch',{session_id:result.session_id,round}))}
    catch(e){window.alert?.(e.message)}
    finally{wait(false)}
  }
  return <div className="report">
    <div className="ending"><div><small>本局结局 · 图鉴 {result.endings?.unlocked??0} / {result.endings?.total??0}</small>
      <h2>{title}</h2><p>{line}</p></div>
      <button onClick={()=>poster(u,result,title,line)}><ImageDown/>导出 PNG</button></div>

    <section className="replay"><h2>罗生门真相对照</h2>
      <small>上帝视角的实际行动与各人的私有记录分叉；橙色标记内容听反。</small>
      <div className="rounds">{rounds.map((r,i)=><button key={i} onClick={()=>pick(i)}
        className={i===idx?'on':''}>第 {i+1} 轮 {r.forks.some(f=>f.kind==='flip')&&<em>●</em>}</button>)}</div>
      <div className="cards">
        <article className="god"><b>实际行动 · 上帝视角</b>{Object.entries(row.actions).map(([k,a])=>
          <p key={k}>{u.roles[k]} · {u.actions[a]}<br/>{describe(u,row.truth[k])}</p>)}</article>
        {Object.entries(row.inboxes).map(([key,box])=><article key={key}><b>{u.roles[key]}{key===actor?' · 你':''}</b>
          {Object.entries(box).map(([k,v])=>{
            const flip=row.forks.some(f=>f.source===k&&f.target===key&&f.kind==='flip')
            return <p key={k} className={flip?'fork':''}>{u.roles[k]} → {describe(u,v)}
              {flip&&<>（原话是{describe(u,row.truth[k])}）</>}</p>
          })}
          {row.thoughts[key]&&<p>💭 {row.thoughts[key]}</p>}
          {row.fallback.includes(key)&&<small>本轮由本地规则接管</small>}
        </article>)}
      </div>
    </section>

    <section className="regret"><h2><HeartCrack/> 本局最后悔的一步</h2>
      {regret?.most_regretted&&regret.most_regretted.gain>1e-9?
        <p>第 <strong>{regret.most_regretted.round}</strong> 轮，你选了「{name(regret.most_regretted.actual)}」；
          同一随机种子单步反事实重放下改选「{name(regret.most_regretted.alternative)}」，
          个人得分可差 <strong>{signed(regret.most_regretted.gain)}</strong>。</p>:
        <p>单步反事实没有找到能明显抬高得分的替换动作，本局更像是多轮共同作用的结果。</p>}
      <button className="on" disabled={busy||!result.session_id}
        onClick={()=>rewind(regret?.most_regretted?.round??Math.max(1,Math.ceil(rounds.length/2)))}>
        <Rewind/> 回到第 {regret?.most_regretted?.round??Math.max(1,Math.ceil(rounds.length/2))} 轮读档改命</button>
      <h2><Search/> 翻车元凶归因条</h2>
      <p>{regret?.explanation??'暂无归因结果'}</p>
      <div className="attribution">{(regret?.attribution??[]).filter(x=>x.share>0).slice(0,5).map(x=>
        <div key={x.layer}><small>{x.layer}</small>
          <div className="bar"><i style={{width:Math.max(2,x.share*100)+'%'}}/></div>
          <b>{(x.share*100).toFixed(1)}%</b></div>)}</div>
      <small>{regret?.note}</small>
    </section>

    <section className="theory"><h2><Scale/> 理论参考答案区</h2>
      <div className="row"><small>你的表现 vs 个人最优解（Best Response）vs 局部 CFR+ 参考（Equilibrium）</small>
        <button className="on" disabled={busy} onClick={theory}>{busy?'计算中…':'⚖️ 一键对比均衡解'}</button></div>
      <table><thead><tr><th>参考</th><th>均值</th><th>下尾 CVaR10</th><th>说明</th></tr></thead>
        <tbody>
          <tr><th>你的表现</th><td>{fmt(score)}</td><td>—</td><td>单局个人得分</td></tr>
          <tr><th>🎯 个人最优解</th><td>{fmt(ref.best.mean)}</td><td>{fmt(ref.best.cvar10)}</td>
            <td>固定他人策略，搜索 {ref.candidates} 张记忆表</td></tr>
          {equilibrium&&<tr><th>⚖️ 局部 CFR+ 参考</th><td>{fmt(equilibrium.roles[actor]?.mean)}</td>
            <td>{fmt(equilibrium.roles[actor]?.cvar10)}</td>
            <td>CFR+ 教学版 {equilibrium.iterations} 轮，遗憾降幅 {(equilibrium.regret.drop_ratio*100).toFixed(1)}%</td></tr>}
        </tbody></table>
      {equilibrium&&<small>{equilibrium.note}</small>}
      <div className="suggestions">{result.suggestions.length?result.suggestions.slice(0,3).map(x=>
        <p key={x.round}>第 {x.round} 轮 · 你选了「{name(x.actual)}」，参考策略会选「{name(x.suggested)}」。</p>):
        <p>参考表在这些轮次没有给出可执行的替换建议。</p>}</div>
    </section>

    <div className="choices"><button className="on" onClick={onRestart}>再玩一局</button>
      <button onClick={onTune}><ArrowLeft/> 返回调参</button></div>
  </div>
}
