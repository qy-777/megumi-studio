// Optional custom Play UI loader. No private bridges: only standard fetch/DOM.
// Loads a Mod's declarative appearance and, if enabled, its ui/index.js script.
// All custom code runs inside try/catch with a hard fallback to the default UI.

const PANELS = ['turn', 'inbox', 'resources', 'moves', 'feedback']
const TERM_WORDS = {turn:'轮',resource:'资源',action:'动作',observation:'观测',review:'复盘'}

export function applyAppearance(root, u, cfg){
  // Declarative theme: CSS variables scoped to the studio root only.
  if(!root)return
  const theme=cfg?.theme||{}
  if(theme.accent)root.style.setProperty('--accent',String(theme.accent))
  if(theme.font)root.style.setProperty('--ui-font',String(theme.font))
  if(theme.background)root.style.setProperty('--ui-bg',String(theme.background))
  // Standardised declarative UI protocol (validated server-side).
  const proto=cfg?.protocol||{}
  if(proto.layout_preset)root.setAttribute('data-ui-layout',String(proto.layout_preset))
  if(proto.theme){
    if(proto.theme.primary)root.style.setProperty('--ui-primary',String(proto.theme.primary))
    if(proto.theme.accent)root.style.setProperty('--ui-accent',String(proto.theme.accent))
    root.setAttribute('data-ui-mode',proto.theme.mode==='dark'?'dark':'light')
  }
  applyTerminology(root,proto.terminology)
  const hidden=new Set(Array.isArray(cfg?.hidden)?cfg.hidden:[])
  root.querySelectorAll('[data-panel]').forEach(el=>{
    if(hidden.has(el.getAttribute('data-panel')))el.style.display='none'
  })
}

// Rename the default Chinese wording on explicitly marked DOM nodes only.
// Missing fields / empty terminology leave the classic interface untouched.
export function applyTerminology(root, terms){
  if(!root||!terms||!Object.keys(terms).length)return
  root.querySelectorAll('[data-term]').forEach(el=>{
    const key=el.getAttribute('data-term')
    const word=TERM_WORDS[key]
    if(!word||!terms[key])return
    if(el.dataset.termOriginal===undefined)el.dataset.termOriginal=el.textContent
    el.textContent=String(el.dataset.termOriginal).split(word).join(terms[key])
  })
}

export function protocolOf(cfg){
  return cfg?.protocol||{}
}

export function termOf(cfg,key,fallback){
  return protocolOf(cfg).terminology?.[key]||fallback
}

export function metricsOf(cfg){
  const p=protocolOf(cfg)
  return {hud:p.hud_metrics||[],cards:p.review_cards||[]}
}

export function relabel(u, cfg){
  // Return a label resolver: custom labels override ui.yaml text.
  const map=cfg?.labels||{}
  return (key,fallback)=>map[key]||fallback
}

export function hudOrder(cfg){
  return Array.isArray(cfg?.hud)?cfg.hud:[]
}

export async function loadCustomUI(name, ctx){
  // Fetch config+script; evaluate in an isolated function scope; mount.
  // Returns {mode:'default'|'custom', reason, error}. Calls ctx.useDefault on
  // failure so the caller can render the default Play view.
  let cfg
  try{
    const res=await fetch('/api/worlds/ui?template='+encodeURIComponent(name))
    if(!res.ok)throw Error('UI 配置请求失败 ('+res.status+')')
    cfg=await res.json()
  }catch(e){return {mode:'default',reason:'无法加载 UI 配置',error:String(e.message||e)}}
  ctx.config=cfg
  applyAppearance(ctx.studioRoot,ctx.u,cfg)
  if(!cfg.custom||!cfg.script){
    if(cfg.diagnostics?.length)ctx.warn?.(cfg.diagnostics.join(' · '))
    return {mode:'default',reason:cfg.custom?'custom script missing':'default',error:null}
  }
  try{
    // Evaluate the script with a fresh function scope; it self-registers on
    // window.MegumiUI. A syntax error throws here and is caught.
    delete window.MegumiUI
    const fn=new Function('window','document',cfg.script)
    fn(window,document)
    const ui=window.MegumiUI
    if(!ui||typeof ui.mount!=='function')throw Error('ui/index.js 未注册 MegumiUI.mount')
    if(typeof ui.unmount==='function')ctx.onCleanup?.(()=>{try{ui.unmount()}catch{}})
    ui.mount(ctx)
    return {mode:'custom',reason:'ok',error:null}
  }catch(err){
    // Runtime error during mount: isolate, report, and fall back.
    try{if(window.MegumiUI?.unmount)window.MegumiUI.unmount()}catch{}
    delete window.MegumiUI
    return {mode:'default',reason:'custom UI 运行失败，已切回默认界面',
            error:String(err?.message||err)}
  }
}

export const UI_PANELS=PANELS
