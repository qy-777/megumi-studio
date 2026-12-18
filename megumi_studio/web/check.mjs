// End-to-end check of the production build against a live local API.
// Verifies Play (reveal / attribution / rewind / equilibrium), Tune and Mods.
import {unzipSync,strFromU8,zipSync,strToU8} from 'fflate'
import {createCanvas,loadImage} from '@napi-rs/canvas'
import {JSDOM} from 'jsdom'
import {createServer} from 'node:http'
import {parse} from 'yaml'
import {needsSession,playerView} from './player-view.js'
import {portraitURL} from './scene.js'
import {estimate} from './estimator.js'
import {planMenu} from './action_menu.js'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
import {setTimeout as pause} from 'node:timers/promises'
const base=process.argv[2]||process.env.MEGUMI_URL||'http://127.0.0.1:8000'
const html=readFileSync('dist/index.html','utf8')
const {window}=new JSDOM(html,{url:base})
for(const k of ['window','document','HTMLElement','SVGElement','Event','MutationObserver','getComputedStyle'])
  globalThis[k]=window[k]
globalThis.ResizeObserver=class {observe(){} unobserve(){} disconnect(){}}
let download
window.HTMLCanvasElement.prototype.getContext=function(){
 this.image=createCanvas(this.width,this.height)
 return this.image.getContext('2d')
}
window.HTMLCanvasElement.prototype.toBlob=function(cb){
 cb(new Blob([this.image.toBuffer('image/png')],{type:'image/png'}))
}
window.HTMLAnchorElement.prototype.click=async function(){
 const res=await request(this.href)
 download=new Uint8Array(await res.arrayBuffer())
}
window.scrollTo=()=>{}
window.alert=()=>{}
window.confirm=()=>true
const request=globalThis.fetch
let reloadResponse
let advances=0
globalThis.fetch=(path,opt)=>{
  const url=new URL(path,base)
  if(url.pathname==='/api/seats/advance')advances++
  if(url.pathname==='/api/worlds/reload'){
    const response=request(url,{...opt,signal:AbortSignal.timeout(60000)})
    reloadResponse=response.then(r=>r.clone())
    return response
  }
  return request(url,opt)
}
const templates=await (await fetch('/api/templates')).json()
// Changing hidden facts must not change a single byte of the render input.
{
  const sample=templates.find(x=>parse(x.ui).stage?.feature)
  const s=parse(sample.scenario),u=parse(sample.ui),ids=Object.keys(s.actors)
  const event={id:'0/a/0',sender:1,symbol:'⊥',route:'direct',turn:0}
  const info={actor:0,turn:1,events:[event],budget:[1],resource_names:['slot'],visible:{}}
  const before=playerView({s,u,pending:{info,legal:[['idle']]}})
  assert.ok(Object.isFrozen(before.info))
  const actor=ids[0]
  const receiver=ids[1]
  const art={...u,stage:{...u.stage,poses:{[actor]:{flag:{1:'changed.webp'}}},
    reactions:{[receiver]:{'1':'heard.webp'}}}}
  const pose=visible=>playerView({s,u:art,pending:{info:{...info,visible},legal:[['idle']]}})
  const resolve=x=>x
  assert.equal(portraitURL(pose({}),0,undefined,resolve),art.stage.faces[actor])
  assert.equal(portraitURL(pose({flag:1}),0,undefined,resolve),'changed.webp')
  assert.equal(portraitURL(pose({flag:1}),1,'⊥',resolve),art.stage.faces[receiver])
  assert.equal(portraitURL(pose({flag:1}),1,1,resolve),'heard.webp')
  assert.equal(portraitURL(pose({flag:1}),1,1,x=>x==='heard.webp'?null:x),art.stage.faces[receiver])
  const hidden='UNAUTHORIZED'
  s.runtime.initial_state={hidden:923}
  s.actors[ids[1]].persona=hidden
  info.internal=hidden
  event.text=hidden
  event.action_id=hidden
  event.truth=1
  const after=playerView({s,u,pending:{info,legal:[['idle']]}})
  assert.deepEqual(after,before)
  assert.ok(!JSON.stringify(after).includes(hidden))
  assert.equal(before.lines.length,1)
  assert.equal(before.lines[0].missing,true)
  assert.equal(needsSession(s,{}),true)
  const legal=[['idle'],['a'],['b'],['a','a'],['a','b']]
  assert.deepEqual(planMenu(legal,['b','a']).exact,['a','b'])
  assert.deepEqual(planMenu(legal,['a','a']).exact,['a','a'])
  assert.equal(planMenu(legal,['idle','b']).exact,null)
  assert.equal(planMenu(legal,['a','a','a']).exact,null)
  assert.equal(planMenu(legal,['b']).next.has('b'),false)
  const space={budget:['0.3'],order:['u','v'],costs:{u:['0.1'],v:['0.2']},idle:['z'],mutex:[]}
  assert.deepEqual(planMenu([],['v','u'],space).exact,['u','v'])
  assert.equal(planMenu([],['v','u'],space).next.size,0)
  assert.equal(planMenu([],['z','u'],space).exact,null)
  assert.equal(planMenu([],['u','v'],{...space,mutex:[['u','v']]}).exact,null)
  console.log('PlayerView: hidden fields, missing text and legal multiset projection PASS')
}
// No session or truth reads, even for a contact-only message. Same visible
// state and public rules give identical rankings, intervals and delegation.
{
  const info={turn:0,budget:[1],resource_names:['slot'],visible:{}}
  const legal=[['quiet'],['send']]
  const publicRules={target:'gain',quiet:['quiet'],rates:{send:[[1,1]]},
    gates:{},opponents:[['reply','quiet']],effects:[
      {actions:['send'],delay:0,add:{gain:1},set_state:{}},
      {actions:['send','reply'],delay:0,add:{gain:2},set_state:{}},
      {actions:['quiet'],delay:0,add:{gain:100},set_state:{},at_least:{secret:1}}]}
  const view={info,legal,rounds:2,publicRules,actions:{quiet:{cost:{}},send:{cost:{slot:1}}},capabilities:{}}
  const a=estimate(view,{depth:1})
  const hidden=new Proxy(view,{get(obj,k){
    if(!Object.hasOwn(obj,k))throw Error('denied '+String(k))
    return obj[k]
  }})
  assert.deepEqual(a,estimate(hidden,{depth:1}))
  assert.deepEqual(a,estimate({...view,initial:{secret:1},report:{truth:1},lines:[{symbol:'⊥',text:'PRIVATE'}]},{depth:1}))
  assert.equal(a.samples,64)
  assert.ok(a.error.includes('标准误')&&a.assumption.includes('均匀'))
  assert.doesNotMatch(JSON.stringify(a),/PRIVATE|validated_cfr_plus/)
  assert.ok(a.rows[0].mean>1&&a.rows[0].mean<3&&a.rows[0].se>0)
  assert.ok(legal.includes(a.rows[0].choice))
  assert.equal(a.rows[0].contact.p,1)
  assert.equal(a.rows[0].lock.p,1)
  assert.equal(a.rows[1].mean,0)
  assert.deepEqual(estimate(view,{picks:['send','send']}).rows,[])
  console.log('Advisor: private-only inputs, masks, uncertainty and deterministic ranking PASS')
}
const ui=parse(templates[0].ui)
const scenario=parse(templates[0].scenario)
await import('./dist'+document.querySelector('script').getAttribute('src'))
async function until(fn){
 for(let n=0;n<140;n++){if(fn())return;await pause(50)}
 throw Error(document.body.textContent.slice(0,400)+' … '+document.body.textContent.slice(-350))
}
const click=text=>{
 const b=Array.from(document.querySelectorAll('button')).find(x=>x.textContent.includes(text))
 assert.ok(b,'button not found: '+text)
 b.click()
}
const $=s=>document.querySelector(s)
const $$=s=>[...document.querySelectorAll(s)]
const edit=(label,v)=>{
 const el=$$('[aria-label]').find(x=>x.getAttribute('aria-label')===label)
 assert.ok(el,'input not found: '+label)
 const proto=Object.getPrototypeOf(el)
 Object.getOwnPropertyDescriptor(proto,'value').set.call(el,String(v))
 el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))
}

await until(()=>$('.lobby'))
assert.equal($$('nav button').length,2)
assert.ok($('nav').textContent.includes('体验'))
assert.ok($('nav').textContent.includes('调参'))
assert.doesNotMatch($('header').textContent,/Pro|硬核|专业模式/);assert.ok($('.modbox button'))
assert.match($('.lobby').textContent,/已解锁结局图鉴/)
assert.equal($('[aria-label=台词]'),null)
$('.seatbox').open=true
assert.equal(document.querySelectorAll('.seatbox fieldset select').length,Object.keys(scenario.actors).length)
click('自动围观')
await until(()=>$('.seatbox').textContent.includes('下载战报'))
assert.ok($('.seatbox li'))
click('下载战报')
await until(()=>download)
const replay=JSON.parse(strFromU8(download))
download=undefined
const response=await fetch('/api/replay/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bundle:replay})})
assert.equal(response.status,200)
const fork=await fetch('/api/replay/counterfactual',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bundle:replay,at_step:0})})
assert.equal(fork.status,200)
assert.equal((await fork.json()).first_divergence_step,null)
console.log('Seat streaming, export, replay and zero-change fork PASS')
$('.seatbox').open=false
const b=await (await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({template:templates[0].name,paths:100})})).json()
assert.equal($$('.roster button').length,Object.keys(ui.roles).length)
click('开始这一局')
for(let i=1;i<=b.topology.rounds;i++){
 await until(()=>$('.turn strong')?.textContent.includes('第 '+i+' /')&&$('.moves button:not(:disabled)'))
 assert.equal($('.cards,.analysis,.heat-row,.replay'),null)
 $('.moves button:not(:disabled)').click()
}
await until(()=>$('.report'))
assert.equal($$('.rounds button').length,b.topology.rounds)
assert.equal($$('.cards article').length,Object.keys(ui.roles).length+1)
assert.ok($('.regret')&&$('.theory'))
assert.ok($('.regret').textContent.includes('最后悔的一步'))
assert.ok($('.regret').textContent.includes('翻车元凶归因条'))
click('导出 PNG')
await until(()=>download)
const img=await loadImage(Buffer.from(download))
assert.equal(img.width,1200);assert.equal(img.height,780)
download=null
click('一键对比均衡解')
await until(()=>$$('.theory tbody tr').length>=3)
assert.ok($('.theory').textContent.includes('局部 CFR+ 参考'))
const rewind=$$('button').find(x=>x.textContent.includes('轮读档改命'))
assert.ok(rewind)
const roundsRewound=Number(rewind.textContent.match(/回到第 (\d+) 轮/)[1])
rewind.click()
await until(()=>$('.match')&&$('.moves button'))
assert.ok($('.turn strong').textContent.includes('第 '+(roundsRewound+1)+' /'))
for(let i=roundsRewound+1;i<=b.topology.rounds;i++){
 await until(()=>$('.turn strong')?.textContent.includes('第 '+i+' /')&&$('.moves button:not(:disabled)'))
 $('.moves button:not(:disabled)').click()
}
await until(()=>$('.report'))
console.log('Play: reveal, attribution, PNG, equilibrium compare and branch rewind PASS')

click('调参')
await until(()=>$('.tune'))
click('打开模拟沙盒')
await until(()=>$('.study .roster'))
click('建立观察局')
await until(()=>$('.network svg[role=img]'))
click('单步推进')
await until(()=>$('.study .viewer').textContent.includes('事件追踪')&&!$('.study .controls button').disabled)
const lens=$('.study select[aria-label="观察权限"]')
lens.value='0'
lens.dispatchEvent(new window.Event('change',{bubbles:true}))
await until(()=>$('.study .lens'))
assert.equal($('.study .network'),null)
edit('观察权限','')
await until(()=>$('.study .network')&&!$('.study .controls button').disabled)
click('从这步改一手')
await until(()=>$('.study [data-action]:not(:disabled)'))
$('.study [data-action]:not(:disabled)').click()
await pause(60)
if($('.study .confirmPlan'))$('.study .confirmPlan').click()
await until(()=>$('.study .viewer')?.textContent.includes('原局与分支'))
click('导出计划')
await until(()=>download)
const trial=JSON.parse(strFromU8(download))
download=null
assert.equal(trial.reference,'scripted')
assert.deepEqual(trial.models,['scripted','random_legal'])
click('返回调参')
await until(()=>$('.tune'))
console.log('Sandbox: topology, projection, branch, experiment export PASS')
const keys=ui.tune?.sliders?.length?ui.tune.sliders:Object.keys(ui.sliders)
assert.ok(keys.length>=3&&keys.length<=4)
assert.equal($$('.tune input[type=range]').length,keys.length)
await until(()=>$('.comparison'))
assert.equal($('.tune textarea'),null)
click('锁定基线')
await until(()=>$('.base'))
const slider=$('.tune input[type=range]')
const v=Number(slider.value)>.5?.22:.82
edit(ui.sliders[keys[0]],v)
await until(()=>!$('.comparison'))
await until(()=>$('.comparison em')&&$$('.comparison em').some(n=>Number(n.textContent)!==0))
$('.tools summary').click()
click('世界体检')
await until(()=>$('.tools .lint'))
click('算个人最优解')
await until(()=>$('.solution'))
edit('CFR+ 迭代轮数',50)
await pause(60)
click('算局部 CFR+ 参考')
await until(()=>$('.equilibrium')?.textContent.includes('50 轮'))
click('带着这组参数去体验')
await until(()=>$('.lobby')?.textContent.includes('本局使用调参设置'))
console.log('Tune controls, A/B, lint, best response, equilibrium and Play handoff PASS')
click('Mod 库')
await until(()=>$('.mods code')?.textContent&&!$('.mods select').disabled)
click('导出当前配置为 .megumi')
await until(()=>download)
const archive=unzipSync(download)
assert.deepEqual(Object.keys(archive).sort(),['manifest.json','scenario.yaml','ui.yaml'])
const manifest=JSON.parse(strFromU8(archive['manifest.json']))
assert.equal(manifest.format,'megumi-mod')
assert.equal(parse(strFromU8(archive['scenario.yaml'])).controls[keys[0]],v)
manifest.name='studio_mod'+Date.now()
const pkg=zipSync({'manifest.json':strToU8(JSON.stringify(manifest)),
  'scenario.yaml':archive['scenario.yaml'],'ui.yaml':archive['ui.yaml']})
download=null
const input=$('[aria-label="导入 .megumi"]')
const file=new window.File([pkg],'studio_mod.megumi',{type:'application/octet-stream'})
Object.defineProperty(input,'files',{value:[file],configurable:true})
input.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.mods select').value===manifest.name)
assert.ok($('.mods').textContent.includes('已热加载'))
console.log('Mods: .megumi export, hot import and manifest validation PASS')
$('.mods summary').click()
const key='copy_'+Date.now()
edit('新 ID',key);edit('新标题','Local draft')
await until(()=>!$$('.mods details button')[0].disabled)
click('确认克隆')
await until(()=>$('.mods select').value===key)
await until(()=>$$('.mods button').some(b=>b.textContent.includes('热重载 Mod 列表')&&!b.disabled))
click('热重载 Mod 列表')
assert.ok(reloadResponse,'reload did not submit a request')
const refreshed=await reloadResponse
assert.ok(refreshed.ok,'reload HTTP '+refreshed.status)
const snapshot=await refreshed.json()
assert.ok(snapshot.worlds.some(w=>w.name===key))
assert.ok(snapshot.engine.worlds.some(w=>w.name===key))
await until(()=>$('.mods [role=status]')?.textContent.includes('已刷新'))
assert.equal($('.mods select').value,key)
console.log('Mod clone and reload PASS')

// --- Optional custom game UI ------------------------------------------------
const customName='ui_test'+Date.now()
const uiManifest={custom:true,entry:'index.js',theme:{accent:'#334455'},
  labels:{},hidden:[],hud:['score']}
const uiScript=`(function(){
  window.MegumiUI={mount:function(ctx){
    var root=ctx.root;
    var start=document.createElement('button');
    start.textContent='自定义开始对局';
    start.onclick=function(){ctx.start()};
    root.appendChild(start);
    var badge=document.createElement('p');
    badge.className='ui-round';
    function paint(){badge.textContent='自定义回合 '+ctx.round+'/'+ctx.rounds;}
    paint();
    ctx.onUpdate(paint);
    root.appendChild(badge);
    // Render a submit button per available action so action callbacks are testable.
    var moves=document.createElement('div');
    moves.className='ui-moves';
    function paintMoves(){
      moves.textContent='';
      (ctx.actions||[]).forEach(function(a){
        var b=document.createElement('button');
        b.textContent=a.label;
        b.setAttribute('data-ui-action',a.id);
        b.disabled=!a.legal;
        b.onclick=function(){ctx.submit(a.id)};
        moves.appendChild(b);
      });
    }
    paintMoves();
    ctx.onUpdate(paintMoves);
    root.appendChild(moves);
  },unmount:function(){}};
})()`
const uiPkg=zipSync({
  'manifest.json':strToU8(JSON.stringify({...manifest,name:customName})),
  'scenario.yaml':archive['scenario.yaml'],'ui.yaml':archive['ui.yaml'],
  'ui/manifest.json':strToU8(JSON.stringify(uiManifest)),
  'ui/index.js':strToU8(uiScript),
})
download=null
const uiInput=$('[aria-label="导入 .megumi"]')
const uiFile=new window.File([uiPkg],'ui_test.megumi',{type:'application/octet-stream'})
Object.defineProperty(uiInput,'files',{value:[uiFile],configurable:true})
uiInput.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.mods select').value===customName)
// UI config served with declarative theme + custom script.
const uiCfg=await (await fetch('/api/worlds/ui?template='+customName)).json()
assert.equal(uiCfg.custom,true)
assert.equal(uiCfg.theme.accent,'#334455')
assert.ok(uiCfg.script.includes('MegumiUI'))
// Enter the custom Play interface (auto-enabled when custom=true).
await until(()=>$('.customplay .customroot'))
await until(()=>$('.ui-round')?.textContent.includes('自定义回合'))
assert.ok($('.uiswitch').textContent.includes('切回默认体验界面'))
console.log('Custom UI: config, theme and script mount PASS')
// Submit through the standard context: start() opens the match, then submit()
// on a per-action button advances a round -- both stay inside the custom UI.
click('自定义开始对局')
await until(()=>$('.ui-round')?.textContent.includes('自定义回合 1/'))
await until(()=>$$('.ui-moves [data-ui-action]:not(:disabled)').length>0)
const customAction=$$('.ui-moves [data-ui-action]:not(:disabled)')[0]
customAction.click()
await until(()=>$('.ui-round')?.textContent.includes('自定义回合 2/'))
console.log('Custom UI: start, action submission and live context updates PASS')
// One-click switch back to the default interface works.
click('切回默认体验界面')
await until(()=>$('.moves button')&&!$('.customroot'))
console.log('Custom UI: one-click fallback to default PASS')

// Broken custom UI script: syntax error is isolated, default view restored.
const brokenName='ui_broken'+Date.now()
const brokenPkg=zipSync({
  'manifest.json':strToU8(JSON.stringify({...manifest,name:brokenName})),
  'scenario.yaml':archive['scenario.yaml'],'ui.yaml':archive['ui.yaml'],
  'ui/manifest.json':strToU8(JSON.stringify({custom:true,entry:'index.js'})),
  'ui/index.js':strToU8('this is not valid javascript (((('),
})
download=null
// Leave the active match so the Mod panel becomes available.
click('调参 (Tune)')
await until(()=>$('.tune'))
if(!$('.mods [aria-label="导入 .megumi"]'))click('Mod 库')
await until(()=>$('.mods [aria-label="导入 .megumi"]'))
// Import the broken-UI Mod through the normal file-input flow (auto-selects it).
const brokenFile=new window.File([brokenPkg],'broken.megumi',{type:'application/octet-stream'})
const brokenInput=$('.mods [aria-label="导入 .megumi"]')
Object.defineProperty(brokenInput,'files',{value:[brokenFile],configurable:true})
brokenInput.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.mods select')?.value===brokenName)
const brokenCfg=await (await fetch('/api/worlds/ui?template='+brokenName)).json()
assert.equal(brokenCfg.custom,true)
assert.ok(brokenCfg.script.includes('not valid'))
// Return to Play: the broken script must be isolated and default lobby usable.
click('体验 (Play)')
await until(()=>$('.lobby')&&$('.lobby h1'))
click('开始这一局')
await until(()=>$('.turn strong')?.textContent.includes('第 1 /'))
console.log('Custom UI: broken script isolated, default Play still works PASS')
click('调参 (Tune)')
await until(()=>$('.tune'))
if(!$('.mods [aria-label="导入 .megumi"]'))click('Mod 库')
await until(()=>$('.mods [aria-label="导入 .megumi"]'))
const richer='runtime'+Date.now()
const [first,second]=Object.keys(scenario.actors)
const runtime={dialogue:true,initial_state:{link:4},continuation:{link:'copy'}}
const richWorld=JSON.parse(JSON.stringify(scenario))
for(const edge of richWorld.edges)edge.detection=1
for(const actor of Object.values(richWorld.actors))actor.presence=1
richWorld.controls.reach=1
const extra={...ui,narrative:{contrast_card:true,background:'test background',rounds:{1:'test opening'}},
  relationships:{title:'test matrix',keys:{[first]:{[second]:'link'}}},
  tuning:{controls:{noise:{path:'edges.0.noise_scale.0',label:'test noise',default:1}},
    presets:{'test preset':{noise:0.4}}}}
const rich=zipSync({'manifest.json':strToU8(JSON.stringify({...manifest,name:richer})),
  'scenario.yaml':strToU8(JSON.stringify({...richWorld,runtime,rounds:1})),
  'ui.yaml':strToU8(JSON.stringify(extra))})
const richInput=$('.mods [aria-label="导入 .megumi"]')
Object.defineProperty(richInput,'files',{value:[new window.File([rich],'rich.megumi')],configurable:true})
richInput.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.mods select')?.value===richer)
click('test preset')
await until(()=>$('.dials output')?.textContent==='0.4'&&$('.comparison'))
click('体验 (Play)')
await until(()=>$('.lobby')?.textContent.includes('test background'))
click('开始 / 继续')
await until(()=> $('[aria-label=台词]'))
assert.match($('.seatbox').textContent,/test opening/)
edit('台词','test message')
await pause(50)
$('.seatbox section').nextElementSibling.nextElementSibling.click()
await until(()=>$('.seatbox table'))
assert.match($('.seatbox table').textContent,/test matrix.*4/)
click('继承状态')
await until(()=> $('[aria-label=台词]'))
console.log('Optional narrative, dialogue, tuning, pair matrix and continuation PASS')
click('中止')
await until(()=>!$('.seatbox fieldset').disabled)
const provider=createServer(async(req,res)=>{
  let raw=''
  for await (const chunk of req)raw+=chunk
  const messages=JSON.parse(raw).messages
  const prompt=JSON.parse(messages.at(-1).content)
  const decision={actions:prompt.legal_actions[0],rationale:'test public statement',utterance:'test utterance'}
  res.setHeader('Content-Type','application/json')
  res.end(JSON.stringify({choices:[{message:{content:JSON.stringify(decision)}}]}))
})
await new Promise(resolve=>provider.listen(0,'127.0.0.1',resolve))
try{
  const firstSeat=$('.seatbox fieldset select')
  firstSeat.value='llm'
  firstSeat.dispatchEvent(new Event('change',{bubbles:true}))
  await until(()=>$('[aria-label=base_url]'))
  edit('base_url','http://127.0.0.1:'+provider.address().port+'/v1')
  await pause(30)
  click('自动围观')
  await until(()=>$('.seatbox')?.textContent.includes('导出反差名场面'))
  download=null
  click('导出反差名场面')
  await until(()=>download)
  const card=await loadImage(download)
  assert.equal(card.width,1200)
  assert.equal(card.height,540)
  console.log('Loopback model decision and contrast PNG PASS')
}finally{provider.close()}
click('调参 (Tune)')
await until(()=>$('.tune'))
if(!$('.mods [aria-label="导入 .megumi"]'))click('Mod 库')
await until(()=>$('.mods [aria-label="导入 .megumi"]'))
const parentId='parent'+Date.now()
const optionalId=Object.keys(scenario.actors).at(-1)
const elasticUI=structuredClone(extra)
elasticUI.tuning.controls.extra={kind:'multi_select',label:'optional',path:'active_seats',options:[optionalId],default:1}
elasticUI.tuning.controls.mode={kind:'select',label:'filter',options:['full','narrow'],default:0,
  effects:{full:{},narrow:{'edges.0.detection':0.3}}}
const parentData=zipSync({'manifest.json':strToU8(JSON.stringify({...manifest,name:parentId})),
  'scenario.yaml':strToU8(JSON.stringify({...richWorld,rounds:2,runtime:{
    ...runtime,links:[{id:'meeting',target:richer,return:{}}]}})),
  'ui.yaml':strToU8(JSON.stringify(elasticUI))})
const parentUpload=$('.mods [aria-label="导入 .megumi"]')
Object.defineProperty(parentUpload,'files',{value:[new window.File([parentData],'parent.megumi')],configurable:true})
parentUpload.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.mods select')?.value===parentId)
await until(()=>$('.dials fieldset input')&&$('.comparison'))
click('锁定基线')
edit('filter','1')
$('.dials fieldset input').click()
await until(()=>$$('.comparison article').length===Object.keys(scenario.actors).length-1)
click('体验 (Play)')
await until(()=>$('.seatbox fieldset select'))
function switchToScript(){
  const seat=$('.seatbox fieldset select')
  seat.value='script'
  seat.dispatchEvent(new Event('change',{bubbles:true}))
}
assert.equal($$('.seatbox fieldset select').length,Object.keys(scenario.actors).length-1)
switchToScript()
await until(()=>$('.seatbox').textContent.includes('自动围观'))
click('生成开局码')
await until(()=>$('[aria-label=开局码]').value.startsWith('MG1.'))
const opening=$('[aria-label=开局码]').value
const versioned=JSON.parse(Buffer.from(opening.slice(4),'base64').toString())
assert.equal(versioned.identity.identities.length,versioned.actors.length)
assert.equal(versioned.identity.physics.length,32)
assert.ok(!Buffer.from(opening.slice(4),'base64').toString().includes('api_key'))
const seat=$('.seatbox fieldset select')
seat.value='human';seat.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.seatbox').textContent.includes('开始 / 继续'))
click('载入开局码')
await until(()=>$('.seatbox').textContent.includes('已载入')&&seat.value==='script')
console.log('Selection effects, roster pruning and opening code PASS')
click('推进一轮')
await until(()=>$$('.seatbox button').some(b=>!b.disabled&&b.textContent.includes('进入 '+richer)))
click('进入 '+richer)
await until(()=>$('.seatbox').textContent.includes('放弃接力'))
switchToScript()
await until(()=>$('.seatbox').textContent.includes('自动围观'))
click('自动围观')
await until(()=>$('.seatbox').textContent.includes('带回结果'))
async function importDownload(){
  download=null
  click('下载战报')
  await until(()=>download)
  const bundle=JSON.parse(strFromU8(download))
  assert.ok(Number.isSafeInteger(bundle.master_seed))
  const response=await fetch('/api/replay/import',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({bundle})})
  const body=await response.json()
  assert.equal(body.fingerprint,bundle.fingerprint,JSON.stringify(body).slice(0,250))
}
await importDownload()
click('带回结果')
await until(()=>$('.seatbox').textContent.includes('接力完成'))
click('自动围观')
await until(()=>$('.seatbox').textContent.includes('下载战报'))
download=null
click('下载战报')
await until(()=>download)
const resumed=JSON.parse(strFromU8(download))
await importDownload()
assert.equal(resumed.version,3)
assert.equal(resumed.transfers[0].next_step,1)
console.log('Pause, enter another world, return and export v3 PASS')
assert.ok(!$('.seatbox').textContent.includes('保存进度'))
click('调参 (Tune)')
await until(()=>$('.tune'))
if(!$('.mods [aria-label="导入 .megumi"]'))click('Mod 库')
await until(()=>$('.mods [aria-label="导入 .megumi"]'))
const simpleName='single_'+Date.now()
const yamlInput=$('.mods [aria-label="导入 .megumi"]')
assert.match(yamlInput.accept,/\.yaml/)
const oneFile=JSON.stringify({rounds:2,actors:{sender:{budget:1,send:1},reader:{budget:0}},
  edges:[{source:'sender',target:'reader',detection:1}],controls:{visibility:1,verification:0,audit:0},
  noise:[1,1,1],runtime:{allow_saves:true},ui:{title:'single test',layout_preset:'chat_feed'}})
Object.defineProperty(yamlInput,'files',{value:[new window.File([oneFile],simpleName.replace('_','-')+'.yaml')],configurable:true})
yamlInput.dispatchEvent(new Event('change',{bubbles:true}))
await until(()=>$('.mods select')?.value===simpleName)
edit('搜索世界',simpleName.replace('_','-')+'.yaml')
await until(()=>$('.mods ul button')?.textContent.includes(simpleName))
edit('搜索世界','')
download=null
click('导出 YAML')
await until(()=>download)
assert.equal(parse(strFromU8(download)).ui.title,'single test')
download=null
click('导出 ZIP')
await until(()=>download)
assert.ok(unzipSync(download)[simpleName+'.yaml'])
click('体验 (Play)')
await until(()=>$('.seatbox fieldset select'))
switchToScript()
await until(()=>$('.seatbox').textContent.includes('自动围观'))
click('推进一轮')
await until(()=>$('.seatbox').textContent.includes('保存进度'))
click('保存进度')
await until(()=>$('.seatbox').textContent.includes('已保存至第 1 步'))
click('中止')
await until(()=>$('.seatbox').textContent.includes('读取进度'))
click('读取进度')
await until(()=>$('.seatbox').textContent.includes('已恢复第 1 步'))
click('自动围观')
await until(()=>$('.seatbox').textContent.includes('下载战报'))
await importDownload()
console.log('Single YAML upload, YAML/ZIP download, opt-in save, load and replay PASS')
await until(()=>$('.featureEntry'))
$('.featureEntry').click()
await until(()=>$$('.stCast button').length===8)
await until(()=>$$('.stCast img.emblem').length===8)
assert.equal($('.stCast img:not(.emblem)'),null)
const reachChoices=async (round,actor)=>{
  await until(()=>$('.vnPanel')&&$('.stRow strong')?.textContent.includes(round+' ·'))
  assert.match($('.vnTools').textContent,new RegExp(actor+' 视角'))
  assert.equal($('.stReview'),null)
  assert.ok($('.vnPanel .sceneFacts'))
  assert.equal($('.stChoose'),null)
  assert.doesNotMatch($('.stInbox').textContent,/你的理解|一次接触/)
  const n=advances
  if(round==='01'){
    assert.equal($('.vnFace'),null)
    assert.equal($('.vnActor span').textContent,actor)
    $('.vnNext').click()
    await until(()=>!$('.vnNav button').disabled)
    $('.vnNav button').click()
    await until(()=>$('.vnNav button').disabled)
  }
  if(round!=='01'){
    $('.vnTools [aria-pressed]').click()
    await until(()=>$('.vnArchive'))
    if(round==='02'&&$('.stReceipt'))assert.ok($('.stReceipt strong').textContent)
    for(const row of $$('.stHidden')){
      missingCount++
      assert.match(row.textContent,/内容不可见/)
      assert.ok(!row.textContent.includes('一次接触'))
    }
  }
  $('.skipLines').click()
  await until(()=>$('.vnPanel .stChoose button[data-action]:not(:disabled)'))
  assert.equal(advances,n)
}
const mainRole=$('.stCast strong').textContent
assert.ok($$('.stPrologue p').length>=3)
click('视角开始')
let missingCount=0,beforeLabel
for(let turn=1;turn<=8;turn++){
  await reachChoices('0'+turn,mainRole)
  assert.ok($('.stChoose select')===null,'Legacy stage should not expose a new probe input')
  assert.ok($('.stGuide').textContent.includes('同时'))
  assert.ok(!$('.stInbox').textContent.includes('还没有新消息'))
  if(turn>1){
    assert.ok($('.stInbox .stRead').textContent.includes('已列入片尾'))
    assert.ok(!$('.stChoose').textContent.includes('补署名'))
    assert.ok(!$('.stChoose').textContent.includes('写进片尾'))
    if(turn===2){
      $('.vnTools [aria-pressed]').click()
      await until(()=>$('.vnArchive'))
      assert.equal($('.stReceipt strong').textContent,beforeLabel)
      assert.ok($('.stInbox').textContent.includes('路过时看见'))
      assert.ok($('.stInbox').textContent.includes('没能加载出正文'))
      assert.doesNotMatch($('.stInbox').textContent,/你的理解|一次接触/)
      $('.skipLines').click()
      await until(()=>$('.vnPanel .stChoose'))
    }
  }
  if(turn===1){
    const before=advances
    assert.ok($('.coach')&&!$('.coach').open)
    $('.coach summary').click()
    $('.coach input[value=suggest]').click()
    await until(()=>$('.coachRow'))
    assert.match($('.coach').textContent,/64 次.*标准误/)
    $('.coach input[type=checkbox]').click()
    await until(()=>$('.coach').textContent.includes('256 次'))
    assert.match($('.coach').textContent,/95% Wilson/)
    assert.doesNotMatch($('.coach').textContent,/validated_cfr_plus/)
    assert.equal($('.delegateOnce'),null)
    $('.coach input[value=off]').click()
    await until(()=>!$('.coachRow'))
    assert.equal(advances,before)
    const rename=$$('.stChoose button[data-action]').find(b=>b.querySelector('strong').textContent.includes('写进片尾'))
    beforeLabel=rename.querySelector('strong').textContent
    rename.click()
  }else{
    const walking=[3,4].includes(turn)
    assert.ok($('.stRow strong').textContent.includes(walking?'楼梯口':'放映室'))
    if(walking)assert.equal($('.stChoose [data-action=build]'),null)
    if(turn===4){
      $('.stPause input').click()
      await until(()=>$('.stPause input').checked)
    }
    const id=[null,null,'out_zhou','take_zhou','back_zhou','build','build','cut_zhou'][turn]
    const choice=id?$('.stChoose [data-action="'+id+'"]'):$('.quickAssist')
    assert.ok(choice&&!choice.disabled,id)
    choice.click()
  }
  if(turn===4){
    await until(()=>$('.vnPanel')&&!$('.stChoose')&&$('.stRow strong')?.textContent.includes('04 ·'))
    $('.skipLines').click()
    await until(()=>$$('.stBreak .stPrimary:not(:disabled)').length===2)
    $('.stBreak .stPrimary').click()
    for(let i=1;i<=3;i++){
      await reachChoices('0'+i,mainRole)
      assert.equal($('.stCast'),null)
      $('.stChoose button[data-action]').click()
    }
    await until(()=>$('.vnPanel')&&!$('.stChoose')&&$('.stRow strong')?.textContent.includes('03 ·'))
    $('.skipLines').click()
    await until(()=>$('.sceneExit:not(:disabled)'))
    assert.equal($('.stReview'),null)
    $('.sceneExit').click()
  }
}
await until(()=>$('.vnPanel')&&!$('.stChoose')&&$('.stRow strong')?.textContent.includes('08 ·'))
$('.skipLines').click()
await until(()=>$('.sceneExit:not(:disabled)'))
assert.equal($('.stReview'),null)
$('.sceneExit').click()
await until(()=>$('.stReview'))
assert.match($('.delegateLog').textContent,/第 8 轮/)
assert.match($('.stReview').textContent,/全员终局记录/)
$('.reviewAudit summary').click()
await until(()=>$('.traceLedger'))
assert.match($('.traceLedger').textContent,/走到楼梯口/)
assert.match($('.traceLedger').textContent,/走回放映室/)
download=null
click('保存复盘卡')
await until(()=>download)
assert.deepEqual([...download.slice(0,4)],[137,80,78,71])
download=null
click('导出反差卡 PNG')
await until(()=>download)
assert.deepEqual([...download.slice(0,4)],[137,80,78,71])
click('换个视角')
await until(()=>$$('.stCast button').length===8)
assert.ok(missingCount>0)
console.log('Stage: one-time action, receipt and missing-content descriptions PASS')
console.log('Stage: 8 seats, nested 3-turn session, return and PNG PASS')
// Same production page, four presentation preferences, identical physical choices.
{
const deskCase=JSON.parse(readFileSync(new URL('../../tests/fixtures/desk_case.json',import.meta.url),'utf8'))
const {first,second,conflict,used,capacity}=deskCase
const panel=templates.find(d=>d.name===deskCase.world&&parse(d.ui).stage?.feature&&d.manifest?.ui_protocol?.layout_preset==='desk_panel')
assert.ok(panel)
const rules=parse(panel.scenario)
assert.equal(Object.keys(rules.actors).length,deskCase.size)
assert.equal(rules.rounds,deskCase.rounds)
// Exercise the real waiting view for every seat, including the environment.
{
  const seats=Object.fromEntries(Object.keys(rules.actors).map((_,i)=>[i,'human']))
  const post=async(route,payload)=>{
    const response=await fetch('/api/seats/'+route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    assert.equal(response.status,200)
    return response
  }
  const {session_id}=await (await post('start',{template:panel.name,seats})).json()
  const advance=async payload=>(await (await post('advance',{session_id,...payload})).text()).trim()
    .split('\n\n').map(line=>JSON.parse(line.slice(6))).at(-1)
  const times=[]
  let pending=await advance({})
  for(let i=0;i<deskCase.size;i++){
    assert.equal(pending.event,'waiting')
    const view=playerView({s:rules,u:parse(panel.ui),pending})
    assert.equal(view.actor,i)
    assert.equal(view.info.turn,0)
    const start=performance.now()
    const result=estimate(view,{samples:64,depth:2})
    times.push(+(performance.now()-start).toFixed(2))
    assert.ok(result.error&&result.assumption)
    assert.ok(result.rows.every(r=>Number.isFinite(r.mean)&&Number.isFinite(r.se)))
    const plan=result.rows[0].choice
    assert.ok(view.legal.some(row=>JSON.stringify(row)===JSON.stringify(plan)))
    pending=await advance({actions:{[i]:plan},delegated:{[i]:0}})
  }
  assert.equal(pending.event,'step_settled')
  assert.equal(pending.state,'PAUSED')
  assert.equal((await (await post('advance',{session_id,command:'abort'})).json()).state,'ABORTED')
  console.log('Desk Advisor: all human seats delegated PASS, 64 samples x 2 turns, ms by seat',JSON.stringify(times))
}
const entry=$$('.featureEntry').find(b=>b.textContent.includes(panel.title))
assert.ok(entry)
entry.click()
await until(()=>$('.st[data-surface=novel]')&&$$('.stCast button').length===deskCase.size)
const marks=[]
const item=id=>$('.stChoose [data-action="'+id+'"]')
const switchStage=async id=>{
  const n=advances
  $('[data-view='+id+']').click()
  await until(()=>$('.st[data-surface='+id+']'))
  assert.equal(advances,n)
}
for(const surface of ['mod','desk','novel','classic']){
  await switchStage(surface)
  const firstAction=advances
  click('视角开始')
  for(let turn=1;turn<=rules.rounds;turn++){
    const ready=()=>$('.stRow strong')?.textContent.includes(String(turn).padStart(2,'0')+' ·')
    await until(()=>ready()&&(surface==='novel'?$('.skipLines'):item('idle')))
    if(surface==='novel'){
      assert.ok($('.cinema .vnPanel .sceneFacts')&&!$('.stChoose'))
      const before=advances
      $('.skipLines').click()
      await until(()=>$('.vnPanel .stChoose'))
      assert.equal(advances,before)
    }
    await until(()=>item('idle')&&!item('idle').disabled)
    if(surface==='mod'){
      assert.ok($('.folioScene'))
      if(turn===1){
        const n=advances
        $('.folioTabs button:nth-child(2)').click()
        await until(()=>$('.folioTabs button:nth-child(2)').getAttribute('aria-pressed')==='true')
        assert.ok(item(first)&&!item(conflict))
        $('.folioTabs button').click()
        await until(()=>item(conflict))
        assert.equal(advances,n)
      }
      if(turn===2){
        const n=advances
        await until(()=>$('.folioMail button'))
        $('.folioMail button').click()
        assert.equal(advances,n)
      }
    }
    if(surface==='desk'){
      assert.equal($$('.deskBoard [data-lane]').length,3)
      if(turn===1){
        assert.equal($$('.dispatches article').length,0)
        item(first).click()
        await until(()=>item(conflict).disabled)
        assert.ok(item('idle').disabled)
        assert.ok(!item(second).disabled)
        item(second).click()
        await until(()=>$('.draft small').textContent.includes(used+' / '+capacity))
        await switchStage('classic')
        assert.ok($('.draft small').textContent.includes(used+' / '+capacity))
        await switchStage('desk')
        $('.draft div button').click()
        await until(()=>!item(first).disabled)
        $('.draft div button').click()
        await until(()=>$('.confirmPlan').disabled)
        assert.equal(advances,firstAction+1)
      }else if(turn===2)assert.ok($$('.dispatches article').length>0)
    }
    if(turn===1){
      item(second).click()
      await until(()=>item(second).disabled)
      item(first).click()
      await until(()=>$('.draft small').textContent.includes(used+' / '+capacity))
    }else{
      const draft=$('.confirmPlan'), previous=advances
      item('idle').click()
      if(!draft){
        await until(()=>advances===previous+1)
        continue
      }
    }
    await until(()=>$('.confirmPlan:not(:disabled)'))
    if(surface==='desk'&&turn===1){
      const n=advances
      $('.coach summary').click()
      $('.coach input[value=delegate]').click()
      await until(()=>$('.delegateOnce'))
      assert.equal($$('.coachRow').length,1)
      assert.equal(advances,n)
      $('.delegateOnce').click()
    }else $('.confirmPlan').click()
  }
  if(surface==='novel'){
    await until(()=>$('.vnPanel .skipLines')&&!$('.stChoose'))
    $('.skipLines').click()
  }
  await until(()=>$('.sceneExit:not(:disabled)'))
  $('.sceneExit').click()
  await until(()=>$('.stReview'))
  download=null
  click('下载重放')
  await until(()=>download)
  const bundle=JSON.parse(strFromU8(download))
  marks.push(bundle.fingerprint)
  if(surface==='mod'){
    assert.ok($('.traceSheet'))
    const next=$$('.traceSheet button').find(b=>b.textContent.includes('追读收件人'))
    assert.ok(next)
    next.click()
    await until(()=>$('.traceSheet button')?.textContent.includes('↰'))
    download=null
    click('导出追读卡')
    await until(()=>download)
    assert.deepEqual([...download.slice(0,4)],[137,80,78,71])
  }
  if(surface==='desk'){
    assert.deepEqual(bundle.delegated,[[0,0]])
    assert.match($('.delegateLog').textContent,/代打执行 · 第 1 轮/)
    $('.reviewAudit summary').click()
    await until(()=>$('.pivots'))
    assert.match($('.friction').textContent,/2 次发信/)
    $('.pivots').click()
    await until(()=>$('.pivotResult'))
    assert.ok($$('.pivotResult').some(p=>!p.textContent.includes('未计分')))
    console.log('Advisor: one-step delegation and terminal same-seed comparison PASS')
  }else assert.equal(bundle.delegated,undefined)
  assert.ok(bundle.actions.some(([t,i,a])=>t===0&&i===0&&a.length===2&&a.includes(second)&&a.includes(first)))
  click('换个视角')
  await until(()=>$('.stCast'))
}
assert.ok(marks[0]&&new Set(marks).size===1)
console.log('Folio, Desk, Novel and Classic: draft add/remove, submit, private lanes and equal fingerprints PASS',marks[0])
// A linked world may specify only a renderer and title. Carry the current
// reading mode into the interlude, and return to the same seat and draft UI.
const link=rules.runtime.links.find(link=>link.return)
const interlude=parse(templates.find(d=>d.name===link.target).scenario)
for(const mode of ['mod','novel']){
await switchStage(mode)
click('视角开始')
const region=mode==='mod'?'.folioScene':'.vnPanel'
async function idleUntil(turn,total,stop=false){
  const clock=String(turn).padStart(2,'0')+' · '+String(total).padStart(2,'0')
  if(mode==='novel'){
    await until(()=>$('.stRow strong')?.textContent.includes(clock)&&$('.skipLines'))
    $('.skipLines').click()
  }
  await until(()=>$('.stRow strong')?.textContent.includes(clock)&&item('idle')&&!item('idle').disabled)
  assert.ok($(region))
  if(stop){
    $('.stPause input').click()
    await until(()=>$('.stPause input').checked)
  }
  const confirm=$('.confirmPlan')
  item('idle').click()
  if(confirm){
    await until(()=>!confirm.disabled)
    confirm.click()
  }
}
for(let i=1;i<=link.at_step;i++)await idleUntil(i,rules.rounds,i===link.at_step)
if(mode==='novel'){await until(()=>$('.skipLines'));$('.skipLines').click()}
await until(()=>$$('.stBreak .stPrimary:not(:disabled)').length===2)
assert.ok($(mode==='mod'?'.folio .stBreak':'.vnPanel .stBreak'))
$('.stBreak .stPrimary').click()
for(let i=1;i<=interlude.rounds;i++)await idleUntil(i,interlude.rounds)
if(mode==='novel'){await until(()=>$('.skipLines'));$('.skipLines').click()}
await until(()=>$('.sceneExit:not(:disabled)'))
$('.sceneExit').click()
if(mode==='novel'){await until(()=>$('.skipLines'));$('.skipLines').click()}
await until(()=>$('.stRow strong')?.textContent.includes(String(link.at_step+1).padStart(2,'0')+' · ')&&item('idle'))
assert.ok($(region))
console.log(mode,'interlude and return at next macro step PASS')
click('退出本局')
await until(()=>$('.stCast'))
}
window.close()

}
