// Trusted author-side Ink compiler. Never run on uploaded content or in the server.
import {Compiler,Story} from 'inkjs/full'
import {stringify} from 'yaml'
import {readFileSync,writeFileSync} from 'node:fs'

const [, ,input,target,...args]=process.argv
if(!input||!target)throw Error('node ink-scenes.mjs source.ink parts/prose.yaml [--check]')
const source=readFileSync(input,'utf8')
const compiled=new Compiler(source).Compile().ToJson()
const out={stage:{opening:{}},narrative:{rounds:{}}}
for(const [,key,kind,id] of source.matchAll(/^===\s*((opening|round)_(\w+))\s*===\s*$/gm)){
  const story=new Story(compiled)
  story.ChoosePathString(key)
  const text=[]
  while(story.canContinue){
    if(text.length>=128)throw Error('Passage too long: '+key)
    text.push(story.Continue().trim())
  }
  if(story.currentChoices.length||!text.join(''))throw Error('Expected a nonempty linear passage: '+key)
  if(kind==='round'&&!/^[1-9]\d*$/.test(id))throw Error('Invalid round: '+id)
  const group=kind==='opening'?out.stage.opening:out.narrative.rounds
  group[id]=text.filter(Boolean).join('\n')
}
if(!Object.keys(out.stage.opening).length&&!Object.keys(out.narrative.rounds).length)
  throw Error('No opening_<seat> or round_<n> knots')
const result=stringify(out,{lineWidth:0})
if(args.includes('--check')){
  if(readFileSync(target,'utf8').replaceAll('\r\n','\n')!==result)throw Error('Recompile '+target)
}else writeFileSync(target,result)
console.log('Ink scenes verified',target)
