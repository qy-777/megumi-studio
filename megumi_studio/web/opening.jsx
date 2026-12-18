import React,{useState} from 'react'
import {call} from './api'
import {configFor,projectRoster} from './narrative'

function requireValid(ok){
  if(!ok)throw Error('开局码与当前世界不匹配，或含有不支持的字段')
}
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const encode=data=>'MG1.'+btoa(Array.from(new TextEncoder().encode(JSON.stringify(data)),x=>String.fromCharCode(x)).join(''))
function decode(text){
  requireValid(text.startsWith('MG1.')&&text.length<=250000)
  return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(text.slice(4)),c=>c.charCodeAt(0))))
}

export function Opening({name,source,values,seats,prompts,modes,secret,apply}){
  const [code,write]=useState(''),[share,include]=useState(false),[message,note]=useState('')
  const {s,u}=source
  function validate(data){
    requireValid(data.world===name&&same(Object.keys(data).sort(),['actors','identity','modes','prompts','values','world']))
    const allowed=u.tuning?[...Object.keys(u.tuning.controls),'master_seed']:Object.keys(u.sliders)
    requireValid(data.values&&data.values.constructor===Object&&Object.entries(data.values)
      .every(([k,v])=>allowed.includes(k)&&Number.isFinite(v)))
    if('master_seed' in data.values)requireValid(Number.isInteger(data.values.master_seed)&&data.values.master_seed>=0&&data.values.master_seed<2**32)
    const ids=Object.keys(projectRoster(s,u,data.values).s.actors)
    requireValid(same(data.actors,ids)&&Array.isArray(data.modes)&&data.modes.length===ids.length&&
      data.modes.every(m=>typeof m==='string'&&Object.hasOwn(modes,m)))
    requireValid(data.prompts?.constructor===Object&&Object.entries(data.prompts).every(([i,p])=>
      data.modes[i]==='llm'&&typeof p==='string'&&p.length<=4000))
    const text=JSON.stringify(data),key=secret.current?.value
    if((key&&text.includes(key))||/sk-[A-Za-z0-9_-]{6,}|bearer\s+\S+|api[_-]?key/i.test(text))
      throw Error('提示词疑似包含凭据，已停止分享或载入')
  }
  const identity=v=>call('worlds/identity',{template:name,...configFor(u,v)})
  async function exportCode(){
    try{
      const actors=Object.keys(projectRoster(s,u,values).s.actors)
      const data={world:name,identity:await identity(values),actors,modes:seats,values,prompts:share?
        Object.fromEntries(Object.entries(prompts).filter(([i])=>seats[i]==='llm')):{}}
      validate(data)
      write(encode(data))
      note('开局码已生成。请与使用同一版本世界的朋友分享。')
    }catch(e){write('');note(e.message)}
  }
  async function load(){
    try{
      const data=decode(code.trim())
      validate(data)
      requireValid(same(data.identity,await identity(data.values)))
      if(secret.current)secret.current.value=''
      apply(data)
      note('已载入。请检查座位和提示词后手动开始。')
    }catch(e){note(e.message)}
  }
  return <details><summary>开局码</summary>
    <p>分享当前参数与座位。不会携带服务地址、密钥或对局历史。</p>
    {seats.includes('llm')&&<label><input type="checkbox" checked={share}
      onChange={e=>include(e.target.checked)}/>附上系统提示词（公开可读，请先去除敏感信息）</label>}
    <input aria-label="开局码" placeholder="粘贴 MG1. 开局码" value={code}
      onFocus={e=>e.target.select()} onChange={e=>write(e.target.value)}/>
    <button onClick={exportCode}>生成开局码</button>
    <button disabled={!code} onClick={load}>载入开局码</button>
    {message&&<p role="status">{message}</p>}
  </details>
}
