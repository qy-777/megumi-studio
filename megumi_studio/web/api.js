// The only channel between the UI and the engine: standard local HTTP.
export async function call(path,body){
  const res=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)}:{})
  const data=await res.json()
  if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:
    data.detail?.message||data.detail?.map?.(e=>e.loc.join('.')+' '+e.msg).join('\n')||'请求失败')
  return data
}

export async function get(path){return call(path)}

export async function blob(path,body){
  const res=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)})
  if(!res.ok)throw Error((await res.text()).slice(0,200))
  return res.blob()
}

export function download(data,name,type='application/octet-stream'){
  const b=data instanceof Blob?data:new Blob([data],{type})
  const a=document.createElement('a')
  a.href=URL.createObjectURL(b)
  a.download=name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}

export const fmt=x=>Number(x).toFixed(3)
export const signed=x=>(x>0?'+':'')+Number(x).toFixed(4)
