import {parse,stringify} from 'yaml'

export const docsOf=t=>({name:t.name,manifest:t.manifest,single:t.single,scenario:t.scenario,ui:t.ui})
export const parseDocs=d=>({s:{edges:[],controls:{},noise:[1,1,1],...parse(d.scenario)},u:parse(d.ui)})
export const stringifyWorld=(s,u)=>({scenario:stringify(s),ui:stringify(u)})

export const labels=(u,k)=>u.role_actions?.[k]||u.actions

export function describe(u,v){
  if(v==='∅')return '∅ 没有收到消息'
  if(v==='⊥')return '⊥ 只看见接触，没看到内容'
  return u.values[v]??'没有发言'
}
