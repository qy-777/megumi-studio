import React,{useEffect,useRef,useState} from 'react'
import {planMenu} from './action_menu.js'
import {call} from './api'
import './mounted.css'

// No session handles, world object, credentials, report or submit capability.
export function choicesFor(view,line){
  const {actor,ids,actions,copy}=view
  if(!line)return null
  const cue=copy.stage.presentation.cues?.find(c=>c.actor===ids[actor]&&
    (!c.sender||c.sender===ids[line.sender])&&c.symbols.includes(String(line.symbol)))
  return cue&&{prompt:cue.prompt,actions:cue.actions.filter(id=>Object.hasOwn(actions,id))}
}

// Opt-in local Mod script. Opaque origin, no same-origin access or host code evaluation.
// Even a valid draft is never submitted until confirmed in the host.
function Extension({name,view,draft}){
  const frame=useRef(null)
  const [source,set]=useState(''),[error,fail]=useState(false)
  const [port,mark]=useState(null)
  useEffect(()=>{
    let active=true,link
    const timer=setTimeout(()=>{if(active)fail(true)},5000)
    call('worlds/ui?template='+encodeURIComponent(name)).then(cfg=>{
      if(!active)return
      if(!cfg.custom||!cfg.available||!cfg.script)return fail(true)
      const payload=JSON.stringify(cfg.script).replaceAll('<','\\u003c')
      set(`<!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'"><div id="root"></div><script>
        window.onerror=()=>parent.postMessage({kind:'error'},'*')
        const entry=document.createElement('script')
        entry.textContent=${payload}
        document.body.append(entry)
        const pipe=new MessageChannel()
        const ctx={root:document.querySelector('#root'),propose:picks=>pipe.port1.postMessage(picks)}
        let mounted=false
        pipe.port1.onmessage=({data})=>{
          Object.assign(ctx,data)
          if(!mounted){window.MegumiUI.mount(ctx);mounted=true}
          else window.MegumiUI.update?.(ctx)
        }
        parent.postMessage({kind:'ready'},'*',[pipe.port2])
      </script>`)
    }).catch(()=>{if(active)fail(true)})
    function handle(e){
      if(!frame.current||e.source!==frame.current.contentWindow)return
      if(e.data?.kind==='error')return fail(true)
      if(e.data?.kind!=='ready'||link||!e.ports?.length)return
      clearTimeout(timer)
      link=e.ports[0]
      link.onmessage=({data:picks})=>{
        if(!Array.isArray(picks)||!view.capabilities.planSpace&&!view.legal.some(row=>row.length>=picks.length))return
        const {exact,next}=planMenu(view.legal,picks,view.capabilities.planSpace)
        if(exact||next.size)draft[1](old=>old.length===picks.length&&old.every((x,i)=>x===picks[i])?old:picks)
      }
      mark(link)
    }
    window.addEventListener('message',handle)
    return ()=>{active=false;link?.close();clearTimeout(timer);window.removeEventListener('message',handle)}
  },[name,view.info.turn,view.actor])
  useEffect(()=>{
    port?.postMessage({view,picks:draft[0]})
  },[port,view,draft[0]])
  if(error)return <p role="status">扩展未启用或加载失败，可继续使用本页的阅读和行动栏。</p>
  return source?<iframe title="剧本扩展" sandbox="allow-scripts" ref={frame} srcDoc={source}/>:null
}

export function MountedTurn({name,view,round,prompt,place,face,imageFailed,badges,draft,focus,select,children}){
  const {copy:{stage},labels,ids,actor,info,roles,lines,actions}=view
  const panel=stage.presentation
  const entries=[...lines].reverse()
  const recent=entries.filter(line=>line.turn===info.turn-1)
  const line=focus?.id?entries.find(e=>e.id===focus.id):recent[0]
  const cue=choicesFor(view,line)
  const author=ids[actor],from=line?.sender??actor
  const picture=face(from,line?.symbol)
  const tabs=Object.entries(panel.sections||{}).filter(([,items])=>items.some(k=>Object.hasOwn(actions,k)))
  const annotation=line&&panel.annotations?.[line.symbol]
  const context=prompt||stage.tasks?.[round]?.join(' ')
  const previous=(info.previous||[]).map(k=>stage.reminders?.[k]||labels[k])
  return <section className="stInbox folio">
    {panel.renderer==='extension'&&view.waiting&&<Extension {...{name,view,draft}}/>}
    <div className="folioPaper">
      <article className="folioScene">
        <div className="folioHead">{place?.name}　{stage.locations?.[round]}</div>
        <div className="folioQuote">
          {picture?<img src={picture} alt="" onError={imageFailed}/>:<span className="folioSeal">{roles[from].slice(0,2)}</span>}
          <div><b>{roles[from]}　{line?line.channel+' · 第 '+(line.turn+1)+' 轮':'此刻'}</b>
          <p>{line?.text||(!info.turn&&stage.opening?.[author])||context||'尚无新消息。'}</p></div>
        </div>
        {annotation&&<small>{annotation}</small>}
      </article>
      <div className="folioNote" aria-live="polite">
        <strong>{cue?.prompt||stage.objectives?.[author]||stage.bios[author]}</strong>
        {line&&!!cue?.actions.length&&view.waiting&&<button onClick={()=>select({id:line.id,actions:cue.actions,tab:'reply'})}>查看应对办法 →</button>}
        {!cue&&context&&(line||(!info.turn&&stage.opening?.[author]))&&<p>{context}</p>}
        {!!previous.length&&<small>上次安排　{previous.join(' · ')}</small>}
        <div className="stRead">{badges.map(b=><span key={b}>{b}</span>)}</div>
      </div>
      <section className="folioMail"><b>往来簿　{recent.length} 条新记录</b>
        {!entries.length&&<p>尚未收到来信。</p>}
        {entries.map(e=><button key={e.id} aria-pressed={line?.id===e.id} onClick={()=>select({id:e.id})}>
          <small>第 {e.turn+1} 轮　{e.channel}{e.missing?' · 仅知往来':''}</small>
          <strong>{e.name}</strong>　{e.text}</button>)}
      </section>
    </div>
    <div className="folioWork">
      {!!tabs.length&&view.waiting&&<nav className="folioTabs">
        <button aria-pressed={!focus?.tab} onClick={()=>select({id:line?.id})}>全部</button>
        {tabs.map(([tab,items])=><button key={tab} aria-pressed={focus?.tab===tab} onClick={()=>select({id:line?.id,tab,actions:items})}>{tab}</button>)}
        {focus?.tab==='reply'&&<button aria-pressed="true" onClick={()=>select({id:line?.id})}>回应来信 ×</button>}
      </nav>}
      {children}
    </div>
  </section>
}
