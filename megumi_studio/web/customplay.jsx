import React,{useEffect,useRef,useState} from 'react'
import {loadCustomUI} from './customui'

// Host for an optional Mod-supplied Play interface. The context object is
// created once and mutated on each render so the custom component always sees
// fresh round / view / actions while keeping the same handlers it captured at
// mount time. Mods may register ctx.onUpdate(fn) to re-render their widgets.
// Any load/runtime failure calls onFallback -> default Play view.
export default function CustomPlay({name,context,onFallback}){
  const root=useRef(null),ctx=useRef(null),cleanups=useRef([]),updates=useRef([])
  const latest=useRef(context); latest.current=context
  const [error,setError]=useState('')
  useEffect(()=>{
    let alive=true
    const shared={
      ...context,
      root:root.current,
      // Handlers delegate to the freshest render so submit/start never act on
      // a stale (view=null) closure captured at mount time.
      submit:(action)=>latest.current.submit(action),
      start:()=>latest.current.start(),
      warn:(m)=>alive&&setError(String(m)),
      onCleanup:(fn)=>cleanups.current.push(fn),
      onUpdate:(fn)=>{updates.current.push(fn);return()=>{updates.current=updates.current.filter(f=>f!==fn)}},
      useDefault:(reason)=>{if(alive)onFallback(reason||'作者选择使用默认界面')},
    }
    ctx.current=shared
    loadCustomUI(name,shared).then(r=>{
      if(!alive)return
      if(r.mode==='default')onFallback(r.reason||'自定义界面不可用')
    })
    return ()=>{
      alive=false
      cleanups.current.forEach(fn=>{try{fn()}catch{}})
      cleanups.current=[];updates.current=[]
      try{if(window.MegumiUI?.unmount)window.MegumiUI.unmount()}catch{}
      delete window.MegumiUI
    }
  },[name])
  // Refresh the shared context on each render and notify subscribers without
  // reloading the script. Handlers (submit/start) stay stable (same object).
  Object.assign(ctx.current||{},{
    phase:context.phase,round:context.round,rounds:context.rounds,
    view:context.view,result:context.result,actions:context.actions,
    inbox:context.inbox,feedback:context.feedback,resources:context.resources,
    done:context.view?.done||context.phase==='report',
  })
  updates.current.forEach(fn=>{try{fn(ctx.current)}catch(e){setError(String(e.message||e))}})
  return <div className="customplay">
    {error&&<pre role="alert">{error}</pre>}
    <div className="customroot" ref={root}/>
  </div>
}
