// The server has already enforced budgets, masks, cooldowns and incompatibility.
// Project the exact language of permitted bundles onto the next click, in any order.
// Scale decimal strings to integers per resource, including scientific notation.
function units(x){
  const [coef,power='0']=String(x).toLowerCase().split('e')
  return [BigInt(coef.replace('.','')),Number(power)-(coef.split('.')[1]?.length||0)]
}
function compact(space,picks){
  const {order,costs,budget,mutex,idle}=space
  const next=new Set()
  if(!picks.length)idle.forEach(x=>next.add(x))
  if(picks.length===1&&idle.includes(picks[0]))return {next,exact:picks}
  const invalid={next,exact:null}
  if(picks.some(x=>!order.includes(x)))return invalid
  const forbidden=new Set()
  for(const g of mutex){
    const hits=g.filter(x=>picks.includes(x))
    if(hits.length>1)return invalid
    if(hits.length)g.filter(x=>!hits.includes(x)).forEach(x=>forbidden.add(x))
  }
  const affordable=budget.map((v,k)=>{
    const raw=[v,...order.map(x=>costs[x][k])].map(units)
    const e=Math.min(...raw.map(x=>x[1]))
    const [total,...values]=raw.map(([n,p])=>n*10n**BigInt(p-e))
    return {values,left:picks.reduce((n,x)=>n-values[order.indexOf(x)],total)}
  })
  if(affordable.some(x=>x.left<0n))return invalid
  order.forEach((x,j)=>{
    if(!forbidden.has(x)&&affordable.every(a=>a.left>=a.values[j]))next.add(x)
  })
  return {next,exact:picks.length?[...picks].sort((a,b)=>order.indexOf(a)-order.indexOf(b)):null}
}
export function planMenu(legal,picks,space){
  if(space)return compact(space,picks)
  const next=new Set()
  let exact=null
  for(const row of legal){
    const rest=row.slice()
    if(!picks.every(x=>{
      const i=rest.indexOf(x)
      if(i<0)return false
      rest.splice(i,1)
      return true
    }))continue
    if(!rest.length)exact=row
    for(const x of rest)next.add(x)
  }
  return {next,exact}
}
