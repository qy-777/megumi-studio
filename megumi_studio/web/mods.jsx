import React,{useState} from 'react'
import {Package,Upload,Download,Stethoscope,X} from 'lucide-react'
import {configFor} from './narrative'
import {parseDocs,stringifyWorld} from './util'
import {blob,call,download} from './api'

function base64(file){
  return new Promise((resolve,reject)=>{
    const Reader=globalThis.FileReader||window.FileReader
    const reader=new Reader()
    reader.onload=()=>resolve(String(reader.result).split(',')[1]||'')
    reader.onerror=()=>reject(Error('读取文件失败'))
    reader.readAsDataURL(file)
  })
}

export default function Mods({onPlay,items,name,docs,onSelect,values,active}){
  const [open,show]=useState(false),[note,setNote]=useState('')
  const [health,setHealth]=useState(null),[busy,wait]=useState(false)
  const [path,setPath]=useState(''),[id,setId]=useState(''),[title,setTitle]=useState('')
  const [query,search]=useState(''),[failed,fail]=useState(false)
  const [include,tick]=useState(true)
  const [errors,issues]=useState([])
  async function manage(task){
    wait(true);setNote('');setHealth(null);fail(false)
    try{
      const body=task==='clone'?{source_id:name,new_id:id,new_title:title}:task==='info'?undefined:{}
      const r=await call('worlds/'+task,body)
      if(r.path&&task!=='clone')setPath(r.path)
      if(r.worlds){
        issues(r.errors)
        onSelect(r.name||name,r.worlds)
        setNote(task==='clone'?'已克隆至 '+r.path:'已刷新 '+r.worlds.length+' 个世界')
      }
      if(task==='open_dir')setNote(r.opened?'目录已打开':'请复制路径，在文件管理器中打开')
    }catch(e){setNote(e.message)}
    finally{wait(false)}
  }
  const matches=items.filter(t=>[t.name,t.title].join(' ').toLowerCase().includes(query.trim().toLowerCase().replaceAll('-','_'))||t.title?.includes(query.trim()))
  function choose(id){
    onSelect(id);search('');fail(false);setNote('');setHealth(null);show(false)
  }
  const current=items.find(x=>x.name===name)
  async function load(file){
    if(!file||busy)return
    wait(true);setNote('正在导入 '+file.name);fail(false);search('');setHealth(null)
    try{
      const result=await call('worlds/import',{filename:file.name,content:await base64(file)})
      setNote('已热加载 · 已切换至 '+(result.title||result.name)+' · '+result.name+'（'+result.actors.length+' 名角色）')
      onSelect(result.name,result.worlds)
    }catch(e){fail(true);setNote(file.name+' 导入失败 · '+e.message)}
    finally{wait(false)}
  }
  async function save(format){
    wait(true);fail(false)
    try{
      const {s,u}=parseDocs(docs)
      if(include&&u.tuning){
        for(const [k,d] of Object.entries(u.tuning.controls))d.default=values[k]??d.default
        u.tuning.master_seed=values.master_seed??u.tuning.master_seed??20261215
      }else if(include)Object.assign(s.controls,values)
      const data=await blob('worlds/export',{name,template:name,format,
        ...(include&&Object.keys(values).length?stringifyWorld(s,u):{})})
      download(data,name+'.'+format,'application/octet-stream')
      setNote('已导出 '+name+'.'+format)
    }catch(e){setNote(e.message)}
    finally{wait(false)}
  }
  async function check(){
    wait(true);fail(false)
    try{
      const r=await call('lint',{template:name,...configFor(parseDocs(docs).u,values)})
      setHealth(r.status)
      setNote('世界体检：'+r.status+' · '+r.checks.length+' 项 · '+r.seconds+' 秒')
    }catch(e){setNote(e.message)}
    finally{wait(false)}
  }
  return <div className="modbox">
    <button disabled={active} className={open?'on':''} onClick={()=>{show(!open);if(!open)manage('info')}}><Package/> Mod 库</button>
    {open&&!active&&<aside className="mods">
      <div className="row"><h2>📦 Mod 库</h2><button aria-label="关闭 Mod 库" onClick={()=>show(false)}><X/></button></div>
      <div className="drop" onDragOver={e=>e.preventDefault()}
        onDrop={e=>{e.preventDefault();load(e.dataTransfer?.files?.[0])}}>
        <Upload/><span>拖入 YAML、ZIP 或 .megumi 文件</span>
        <input type="file" accept=".yaml,.yml,.megumi,.zip" aria-label="导入 .megumi"
          disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value='';load(file)}}/>
      </div>
      {note&&<p className="modNotice" role={failed?'alert':'status'}>{note}</p>}
      <label>当前世界<select aria-label="Mod 库" value={name} disabled={busy} onChange={e=>choose(e.target.value)}>
        {['mod','template'].map(group=><optgroup key={group} label={group==='mod'?'我的 Mod':'内置世界'}>
          {items.filter(t=>t.origin===group).map(t=><option key={t.name} value={t.name}>{t.title||t.name} · {t.name}</option>)}
        </optgroup>)}
      </select></label>
      <button className="modEnter" onClick={()=>{show(false);onPlay()}}>进入「{current?.title||name}」→</button>
      <input type="search" aria-label="搜索世界" placeholder="搜索标题或文件名" value={query} onChange={e=>search(e.target.value.replace(/\.ya?ml$/i,''))}/>
      {query.trim()&&<ul>{matches.map(t=><li key={t.name}><button disabled={busy} onClick={()=>choose(t.name)}>{t.title} · {t.name}</button></li>)}
        {!matches.length&&<li>没有匹配的世界</li>}</ul>}
      <p>{current?.summary}</p>
      <h3>管理与分享</h3>
      <code>{path}</code>
      <div className="row"><button onClick={async()=>{try{await navigator.clipboard.writeText(path);setNote('路径已复制')}catch{setNote('请手动复制上方路径')}}}>复制路径</button>
        <button disabled={busy} onClick={()=>manage('open_dir')}>📂 打开 Mod 目录</button></div>
      <details><summary>🧬 克隆当前模板到本地 Mod</summary>
        <input aria-label="新 ID" placeholder="英文 ID，例 my_world" value={id} onChange={e=>setId(e.target.value)}/>
        <input aria-label="新标题" placeholder="新世界标题" value={title} onChange={e=>setTitle(e.target.value)}/>
        <button disabled={busy||!title.trim()||!id} onClick={()=>manage('clone')}>确认克隆</button>
      </details>
      <button disabled={busy} onClick={()=>manage('reload')}>🔄 热重载 Mod 列表</button>
      <small>重新读取磁盘配置并重置临时调参。</small>
      {errors.map(e=><p role="alert" key={e.name}>{e.name} · {e.error}</p>)}
      <label><input type="checkbox" checked={include} onChange={e=>tick(e.target.checked)}/> 包含当前调参</label>
      <div className="row"><button disabled={busy} onClick={()=>save('yaml')}><Download/> 导出 YAML</button>
        <button disabled={busy} onClick={()=>save('zip')}>导出 ZIP</button>
        <button disabled={busy} onClick={()=>save('megumi')}>导出当前配置为 .megumi</button>
        <button onClick={check}><Stethoscope/> 世界体检</button></div>
      {health&&<p className={'lint '+health}>体检状态：{health}</p>}
    </aside>}
  </div>
}
