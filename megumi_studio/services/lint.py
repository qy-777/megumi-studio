"""Lightweight world checkup: 256 trajectories, pure CPU, well under a second."""
from time import perf_counter
import numpy as np

from megumi.schemas import METRICS, Controls
from .world import World


def _seat_checks(s,seed,paths,manifest,folder):
    from collections import Counter
    from megumi.runtime.adapter import build_runtime
    from megumi.runtime.session import Session
    from megumi.policies.seats import ScriptSeat

    b,ops=build_runtime(s,manifest,folder)
    opportunities, feasible, seen = Counter(), Counter(), {}
    class Probe(ScriptSeat):
        async def decide(self,info,legal,**kwargs):
            actor=info['actor']
            opportunities[actor]+=1
            feasible.update((actor,a) for a in {a for combo in legal for a in combo})
            return await super().decide(info,legal,**kwargs)

    for episode in range(paths):
        game=Session(b,{i:Probe() for i in b.actors},seed,ops.ops,episode=episode)
        for event in game.events(auto=True):
            if event['event']=='step_settled':
                for (i,j,_),symbol in game.line.history[-1].event_observations.items():
                    seen.setdefault((i,j),Counter())[symbol]+=1
    names=list(s.actors)
    dead=[]
    for i,space in b.meta['actor_spaces'].items():
        for a in space:
            if a in b.meta['idle_ids'] or not opportunities[i]:
                continue
            locked=1-feasible[i,a]/opportunities[i]
            if locked>.85:
                dead.append(dict(actor=names[i],action=a,locked=round(locked,4)))
    degenerate=[]
    for (i,j),counts in seen.items():
        value,count=counts.most_common(1)[0]
        share=count/sum(counts.values())
        if share>=.99:
            degenerate.append(dict(source=names[i],target=names[j],dominant=str(value),share=round(share,4)))
    return dead,degenerate


def lint(s,u,seed=20261215,paths=256,*,manifest=None,folder=None):
    started=perf_counter()
    paths=max(1,min(1024,int(paths)))
    checks=[]

    def add(level,name,detail,**extra):
        checks.append(dict(level=level,name=name,detail=detail,**extra))

    try:
        u.match(s)
        add('ok','配置键完整性','角色、动作、指标、滑块与理论参数键齐全')
    except ValueError as exc:
        add('error','配置键完整性',str(exc))
    declared=set(s.theory.model_dump())
    add('ok','理论参数',f'{len(declared)} 项可配置：'+'、'.join(sorted(declared)),
        keys=sorted(declared))

    from megumi.runtime.capabilities import wiring,static_batch
    report=wiring(s,manifest)
    if not static_batch(s,manifest):
        dead,degenerate=_seat_checks(s,seed,paths,manifest,folder)
    else:
        w=World(s,seed,paths)
        n,m=len(w.names),len(w.actions)
        affordable=np.zeros((n,m))
        seen=np.zeros((len(w.src),4))
        for _ in range(s.rounds):
            for i in range(n):
                affordable[i]+=(((w.left[:,i,None]>=w.cost)&(w.energy[:,i,None]>=w.effort))
                                .sum(0))
            w.advance(w.decisions())
            for j in range(len(w.src)):
                seen[j]+=np.bincount(w.obs[:,j]+1,minlength=4)
        afford=affordable/(paths*s.rounds)
        dead=[]
        for i,name in enumerate(w.names):
            own=set(s.actor_actions(name))
            for j,a in enumerate(w.actions):
                if a.id not in own or a.cost==(0,0) and a.signal is None:
                    continue
                rate=1-afford[i,j]
                if rate>.85:
                    dead.append(dict(actor=name,action=a.id,locked=round(float(rate),4)))
        degenerate=[]
        for j,e in enumerate(s.edges):
            share=seen[j]/seen[j].sum()
            if share.max()>=.99:
                degenerate.append(dict(source=e.source,target=e.target,
                    dominant=['∅','0','1','⊥'][int(share.argmax())],share=round(float(share.max()),4)))
    add('warn' if dead else 'ok','死动作',
        '、'.join(f"{x['actor']}.{x['action']} 锁死 {x['locked']*100:.1f}%" for x in dead)
        if dead else '没有全程因资源不足被锁死超过 85% 的动作',dead_actions=dead)

    add('warn' if degenerate else 'ok','退化边',
        '、'.join(f"{x['source']}→{x['target']} 几乎只见 {x['dominant']}" for x in degenerate)
        if degenerate else '所有边的观测分布都有分叉',degenerate_edges=degenerate)

    inert=[]
    for key,label in u.sliders.items():
        value=getattr(s.controls,key,None)
        if value in (0,1):
            inert.append(dict(key=key,label=label,value=value))
    for e in s.edges:
        if s.actors[e.target].contact_only and e.disclosure>0:
            inert.append(dict(key='disclosure',label=f'{e.source}→{e.target} 披露率',
                              value=e.disclosure))
    add('warn' if inert else 'ok','无影响参数',
        '、'.join(f"{x['label']}={x['value']}" for x in inert[:6]) if inert
        else '没有恒端点或与接收方设定冲突的参数',inert_params=inert)

    levels={c['level'] for c in checks}
    status='error' if 'error' in levels else 'warn' if 'warn' in levels else 'ok'
    return dict(status=status,checks=checks,wiring=report,dead_actions=dead,
        degenerate_edges=degenerate,inert_params=inert,
        paths=paths,rounds=s.rounds,seconds=round(perf_counter()-started,4),
        note=f'{paths} 条轨迹的诊断；通过不代表结论可推广。')
