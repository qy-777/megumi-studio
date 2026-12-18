// Browser-local projection model. No session handle, report, master seed or world.
function random(seed){
  let state=seed>>>0
  return ()=>{
    state=(Math.imul(1664525,state)+1013904223)>>>0
    return state/4294967296
  }
}

function permission(gate,state){
  for(const [key,x] of Object.entries(gate.at_least||{}))
    if(!(state[key]>=x))return false
  for(const [key,x] of Object.entries(gate.below||{}))
    if(!(state[key]<x))return false
  return true
}

function contains(plan,picks){
  const left=plan.slice()
  for(const a of picks){
    const i=left.indexOf(a)
    if(i<0)return false
    left.splice(i,1)
  }
  return true
}

// Wilson interval for binary estimates, including zero observed events.
function rate(count,n){
  const z=1.96,p=count/n,d=1+z*z/n
  const center=(p+z*z/(2*n))/d
  const half=z*Math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
  return {p,low:Math.max(0,center-half),high:Math.min(1,center+half)}
}
import {planMenu} from './action_menu.js'
export function estimate(view,{samples=64,depth=2,picks=[]}={}){
  if(![64,256].includes(samples)||![1,2,3].includes(depth))throw Error('无效采样档位')
  const {publicRules:book,actions,info,rounds,capabilities}=view
  let legal=view.legal
  if(view.capabilities.planSpace&&picks.length>1){
    const {exact}=planMenu(legal,picks,view.capabilities.planSpace)
    if(exact)legal=[exact,...legal]
  }
  if(!book||!info||!legal.length)return null
  const {quiet,target,gates,effects,rates,opponents}=book
  const horizon=Math.min(depth,rounds-info.turn)
  const axes=info.resource_names,renew=new Set(capabilities.renewable||[])
  const live=row=>row.some(a=>!quiet.includes(a))
  const candidates=legal.filter(a=>contains(a,picks)).sort((a,b)=>a.length-b.length)
  const menu=legal.map(row=>({row,playing:live(row),cost:axes.map(k=>
    row.reduce((sum,id)=>sum+(actions[id].cost[k]||0),0))}))
  const affordable=(entry,b)=>entry.cost.every((x,i)=>x<=b[i]+1e-9)
  const future=menu.filter(e=>e.playing)
  const draws=random(0x51b49c)
  // Common draws across alternatives, independent of the physical random stream.
  const paths=Array.from({length:samples},()=>Array.from({length:horizon},()=>({
    others:opponents.map(pool=>pool[Math.floor(draws()*pool.length)]),self:draws()
  })))
  const rows=[]
  for(const choice of candidates.slice(0,24)){
    const first=menu.find(e=>e.row===choice)
    if(!affordable(first,info.budget))continue
    const remaining=info.budget.map((v,i)=>v-first.cost[i])
    let sum=0,squares=0,seen=0,contact=0,locked=0
    const delays=new Map()
    const channel=random(0x3088)
    for(const path of paths){
      let hit=false,missing=false
      for(const action of choice)for(const [p,q] of rates[action]||[]){
        const found=channel()<p,masked=channel()<q
        hit ||= found
        missing ||= found&&masked
      }
      seen+=Number(hit)
      contact+=Number(missing)
      const budget=info.budget.slice(),state={...info.visible},due={}
      let delta=0
      const triggered=new Set()
      for(let k=0;k<horizon;k++){
        if(due[k]?.[target]!=null&&state[target]!=null)delta+=due[k][target]-state[target]
        Object.assign(state,due[k])
        const possible=(entry,offset=k)=>affordable(entry,budget)&&entry.row.every(id=>{
          const gate=gates[id]
          return !gate||((gate.remaining||0)<=rounds-info.turn-offset&&permission(gate,state))
        })
        const available=k?menu.filter(e=>possible(e)):[]
        const plan=k?available[Math.floor(path[k].self*available.length)]:first
        const ordered=[...path[k].others,...(plan?.row||[])]
        const ids=new Set(ordered)
        if(plan)plan.cost.forEach((x,i)=>{if(!renew.has(axes[i]))budget[i]-=x})
        const changes={}
        for(const rule of effects){
          if(!rule.actions.every(a=>ids.has(a))||!permission(rule,state))continue
          if(rule.delay){
            due[k+rule.delay]={...due[k+rule.delay],...rule.set_state}
            if(!k&&rule.actions.some(a=>choice.includes(a)))
              triggered.add(rule.delay)
            continue
          }
          Object.assign(changes,rule.set_state)
          for(const [key,x] of Object.entries(rule.add)){
            const v=rule.per_event?x*ordered.filter(a=>a===rule.actions[0]).length:x
            if((changes[key]??state[key])!=null)changes[key]=(changes[key]??state[key])+v
            else if(key===target)delta+=v
          }
        }
        if(state[target]!=null&&changes[target]!=null)delta+=changes[target]-state[target]
        Object.assign(state,changes)
        if(!k&&rounds>info.turn+1){
          if(!future.some(e=>possible(e,1)))locked++
        }
      }
      for(const d of triggered)delays.set(d,(delays.get(d)||0)+1)
      sum+=delta
      squares+=delta*delta
    }
    const mean=sum/samples,se=Math.sqrt(Math.max(0,squares-sum*mean)/(samples*(samples-1)))
    rows.push({choice,remaining,mean,se,seen:rate(seen,samples),contact:rate(contact,samples),
      lock:rounds>info.turn+1?rate(locked,samples):null,delays:[...delays].map(([d,n])=>[d,rate(n,samples)])})
  }
  rows.sort((a,b)=>b.mean-a.mean||(a.lock?.p||0)-(b.lock?.p||0)||a.contact.p-b.contact.p)
  return {samples,horizon,target,rows,total:candidates.length,
    assumption:(view.capabilities.planSpace?'紧凑模式仅评估单项或当前组合。':'')+'对手从各自公开目录均匀单选，后续自己在当前菜单按余量与可见条件均匀选。未计隐藏条件、既有排程、执行偏差或未来解锁。信道按独立边抽样，不模拟动态路由、争用与流程结算。',
    error:'目标为预计增量 ± 1 个采样标准误。概率附约 95% Wilson 区间。均不含模型偏差。'}
}

