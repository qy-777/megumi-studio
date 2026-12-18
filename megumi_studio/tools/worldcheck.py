"""python -m megumi_studio.tools.worldcheck WORLD [--case CHECKS.yaml] [--json]"""
import argparse
import json
from pathlib import Path

from pydantic import BaseModel, Field
from megumi_studio.registry import load
from megumi.kernel.guards import RuntimeGuard
from megumi.replay.bundle import history_fingerprint, replay_bundle, import_bundle
from megumi.policies.seats import ScriptSeat, HumanSeat
from megumi.runtime.session import Session
from megumi.runtime.capabilities import wiring
from megumi.runtime.files import decode
from megumi.runtime.inspection import inspect_world, diagnose, projection


class Step(BaseModel,extra='forbid'):
    actions: dict[str,list[str]]=Field(default_factory=dict)
    legal: dict[str,list[str]]=Field(default_factory=dict)
    blocked: dict[str,list[str]]=Field(default_factory=dict)
    state: dict[str,float]=Field(default_factory=dict)
    received: dict[str,list[list]]=Field(default_factory=dict)


class Case(BaseModel,extra='forbid'):
    seed: int=20261215
    steps: list[Step]=Field(default_factory=list)


def check(world,case=None):
    probe=Case.model_validate({} if case is None else case)
    scenario,b,ops,digest=load(world)
    names=list(scenario.actors)
    game=Session(b,{i:ScriptSeat() for i in b.actors},probe.seed,ops)
    game.guard=RuntimeGuard()
    reached={k:set() for k in names}
    rows=[]
    if len(probe.steps)>b.rounds:
        raise ValueError('more test steps than physical steps')
    while game.state!='FINISHED':
        t=game.line.t
        spec=probe.steps[t] if t<len(probe.steps) else Step()
        menus=diagnose(game)
        for actor,menu in menus.items():
            reached[actor].update(k for k,v in menu.items() if not v['blocked'])
        for actor in spec.actions.keys()|spec.legal.keys()|spec.blocked.keys()|spec.received.keys():
            if actor not in names:
                raise ValueError(f'steps.{t}: unknown actor {actor}')
        for field,blocked in [('legal',False),('blocked',True)]:
            for who,actions in getattr(spec,field).items():
                for a in actions:
                    if a not in menus[who] or bool(menus[who][a]['blocked'])!=blocked:
                        raise ValueError(f'steps.{t}.{field}.{who}: {a} {menus[who].get(a)}')
        choices={names.index(k):v for k,v in spec.actions.items()}
        if any(not projection(game,i)['active'] for i in choices):
            raise ValueError(f'steps.{t}: action for inactive seat')
        game.seats={i:HumanSeat() if i in choices else ScriptSeat() for i in b.actors}
        list(game.events(actions=choices))
        if game.line.t!=t+1:
            raise ValueError('incomplete command')
        row=inspect_world(game)
        for k,v in spec.state.items():
            if row['state'].get(k)!=v:
                raise ValueError(f'steps.{t}.state.{k}: expected {v}, got {row["state"].get(k)}')
        for k,expected in spec.received.items():
            actual=[[names[x['actor']],x['observed']] for x in row['last']['observed']
                    if x['receiver']==names.index(k) and x['observed']!='∅']
            if sorted(actual,key=str)!=sorted(expected,key=str):
                raise ValueError(f'steps.{t}.received.{k}: expected {expected}, got {actual}')
        rows.append(dict(menus=menus,**row['last']))
    if len(rows)<len(probe.steps):
        raise ValueError('world terminated before test steps completed')
    raw=game.report('probe',digest)['bundle']
    played=replay_bundle(import_bundle(raw),b,config_hash=digest,interventions=ops)
    if history_fingerprint(played)!=row['fingerprint']:
        raise ValueError('replay diverged')
    unseen={actor:sorted(set(menus[actor])-seen) for actor,seen in reached.items()}
    return dict(config_hash=digest,verified=True,fingerprint=row['fingerprint'],
                wiring=wiring(scenario,dict(engine=dict.fromkeys(b.meta['declared_slots']))),
                networks=row['networks'],not_seen_on_path=unseen,steps=rows)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('world')
    cli.add_argument('--case')
    cli.add_argument('--trusted-local',action='store_true')
    cli.add_argument('--json',action='store_true')
    args=cli.parse_args()
    if not args.trusted_local:
        import os
        os.environ['MEGUMI_SANDBOX_MODE']='1'
    try:
        case=decode(Path(args.case).read_text('utf-8-sig'),'case') if args.case else None
        result=check(args.world,case)
    except (ValueError,TypeError,OSError,RuntimeError) as exc:
        cli.error(str(exc))
    if args.json:
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    else:
        print('replay OK',len(result['steps']),'steps',result['fingerprint'])
        for seat,actions in result['not_seen_on_path'].items():
            if actions:
                print(seat,'not available on this path:',', '.join(actions))


if __name__=='__main__':
    main()
