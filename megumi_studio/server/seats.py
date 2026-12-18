import json
import secrets
from collections import OrderedDict
from typing import Literal
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, SecretStr
from megumi.policies.llm_bridge import PRESETS, decide
from megumi.policies.seats import ScriptSeat, SolverSeat, LLMSeat, HumanSeat
from megumi.runtime.session import Session, BatchRunner
from megumi.kernel.sandbox import SandboxLimitError

class Options(BaseModel):
    provider: Literal['ollama','deepseek','openai','openrouter','custom']='ollama'
    system_prompt: str=Field(default='',max_length=4000)
    model: str=''
    base_url: str=''
    api_key: SecretStr=SecretStr('')

    def config(self):
        return dict(self.model_dump(exclude={'api_key'}),api_key=self.api_key.get_secret_value())


class Setup(BaseModel):
    template: str
    settings: dict[str,float]={}
    overrides: dict[str,float]={}
    previous: str | None=None
    seats: dict[int,Literal['human','solver','cfr','llm','script','random']]
    seed: int=Field(default=20261215,ge=0,lt=2**32)
    iterations: int=Field(default=2,ge=1,le=2000)


class Inspect(BaseModel,extra='forbid'):
    session_id: str
    actor: int | None=Field(default=None,ge=0)
    step: int | None=Field(default=None,ge=0)


class Start(Setup):
    study: bool=False
    story: bool=False
    parent_id: str | None=None
    link_id: str | None=None


class Slot(BaseModel,extra='forbid'):
    slot: int=Field(default=1,ge=1,strict=True)

    def key(self,name):
        return name if self.slot==1 else f'{name}:{self.slot}'


class Save(Slot):
    session_id: str


class Load(Slot):
    seats: dict[int,Literal['human','solver','cfr','llm','script','random']] | None=None
    template: str=Field(pattern=r'^[A-Za-z][A-Za-z0-9_]{0,31}$')


class Invitation(BaseModel,extra='forbid'):
    session_id: str


class Rewind(Invitation):
    step: int = Field(ge=0,strict=True)


class Accept(BaseModel,extra='forbid'):
    token: str = Field(min_length=24,max_length=80)
    template: str


class Return(BaseModel):
    session_id: str
    cancel: bool=False


class Batch(Setup):
    seeds: list[int]=Field(min_length=1,max_length=256)
    credentials: dict[int,Options]={}


class Move(BaseModel):
    session_id: str
    command: Literal['step','auto','pause','abort']='step'
    actions: dict[int,list[str]]={}
    beliefs: dict[int,dict]={}
    delegated: dict[int,int] = {}  # actor -> expected physical step
    texts: dict[int,str]={}
    credentials: dict[int,Options]={}


def install(app,resolve,limits,public):
    from megumi.runtime.chain import Chain,link_for
    sessions=OrderedDict()
    chains={}
    specs={}

    @app.get('/api/llm/presets')
    def presets():
        return PRESETS

    @app.post('/api/llm/probe')
    def probe(req:Options):
        if public():
            raise HTTPException(403,'local only')
        _,m=decide({},[('ok',)],req.config())
        return dict(ok=not m['fallback'],message=m['rationale'] if m['fallback'] else '连接正常，JSON 可用')

    def setup(req,count=1):
        ctx=resolve(world_id=req.template, settings=req.settings, overrides=req.overrides)
        b=ctx['bindings']
        if set(req.seats)!=set(b.actors):
            raise HTTPException(400,'座位与参与人不匹配')
        if public() and ('llm' in req.seats.values() or
                         (ctx['s'].runtime and ctx['s'].runtime.parser=='model')):
            raise HTTPException(403,'local only')
        limits(turns=b.rounds,episodes=count,solver_iters=req.iterations)
        factories=dict(human=HumanSeat,solver=lambda:SolverSeat(iterations=req.iterations),
                       cfr=lambda:SolverSeat('cfr',req.iterations),llm=LLMSeat,
                       script=ScriptSeat,random=lambda:ScriptSeat(True))
        return ctx,{i:factories[req.seats[i]]() for i in b.actors}

    @app.post('/api/seats/start')
    async def start(req:Start):
        return open_session(req)

    def open_session(req,checkpoint=None):
        if req.study and (req.story or req.previous or req.parent_id or checkpoint
                          or set(req.seats.values())-{'script','random','cfr','solver'}):
            raise HTTPException(403,'沙盒观察只开放独立的本地策略实验')
        if req.parent_id and specs.get(req.parent_id,{}).get('study'):
            raise HTTPException(403,'实验会话不可用作玩家存档')
        ctx,seats=setup(req)
        b=ctx['bindings']
        if req.story and list(req.seats.values()).count('human')!=1:
            raise HTTPException(400,'连续视角需要一位玩家')
        if checkpoint is not None and checkpoint.bundle['config_hash']!=ctx['config_hash']:
            raise HTTPException(409,'世界已变化')
        if bool(req.parent_id)!=bool(req.link_id) or (req.previous and req.parent_id):
            raise HTTPException(400,'ambiguous continuation')
        if len(sessions)>=128:
            victim=next((k for k,(g,_,_) in sessions.items()
                         if k!=req.parent_id and g.state!='SUSPENDED' and not g.lock.locked()
                         and not (k in chains and chains[k].status=='OPEN')),None)
            if not victim:
                raise HTTPException(400,'session capacity reached')
        if req.previous:
            prior=sessions.get(req.previous)
            opts=b.meta.get('options')
            if not prior or prior[0].state!='FINISHED' or prior[1:]!=(req.template,ctx['config_hash']) or not opts or not opts.continuation:
                raise HTTPException(400,'invalid continuation')
            state=prior[0].line.world_state.state
            initial=dict(opts.initial_state)
            for source,target in opts.continuation.items():
                if source in state and type(state[source]) in (float,int):
                    initial[target]=state[source]
            b=b.replace_meta(initial_state=initial)
        sid=secrets.token_urlsafe(24)
        if checkpoint is not None:
            if not ctx['s'].runtime or not ctx['s'].runtime.allow_saves:
                raise HTTPException(403,'此世界未开放存档')
            game=Session.from_checkpoint(checkpoint,seats,bindings=b,config_hash=ctx['config_hash'],
                                         ops=ctx['ops'],tags=ctx['action_tags'])
            if game.state!='PAUSED' or not game.line.t:
                raise HTTPException(400,'不是可继续的断点')
        elif req.parent_id:
            prior=sessions.get(req.parent_id)
            if not prior or req.parent_id in chains:
                raise HTTPException(400,'invalid parent')
            origin=specs[req.parent_id]
            if origin.get('story') or req.story:
                if not (origin.get('story') and req.story):
                    raise HTTPException(400,'不能在场景中途更换叙事模式')
                def modes(bindings,choices):
                    return {identity:choices[i] for i,identity in enumerate(bindings.meta['stable_ids'])}
                original=modes(prior[0].line.bindings,Start.model_validate(origin).seats)
                incoming=modes(b,req.seats)
                if any(mode!=original.get(actor,'script') for actor,mode in incoming.items()):
                    raise HTTPException(400,'转场必须保留同一角色和座位')
            try:
                link=link_for(prior[0],req.link_id)
                if link.target!=req.template:
                    raise ValueError('child world mismatch')
                flow=Chain.start(*prior,link.id,seats,compiled=(b,ctx['ops'],ctx['config_hash']))
            except ValueError as exc:
                raise HTTPException(400,str(exc)) from None
            game=flow.child
            if link.back is not None:
                chains[sid]=flow
        else:
            game=Session(b,seats,req.seed,ctx['ops'],ctx['action_tags'])
        if len(sessions)>=128:
            sessions.pop(victim)
            chains.pop(victim,None)
            specs.pop(victim,None)
        specs[sid]=req.model_dump(mode='json',exclude={'parent_id','link_id','previous'})
        sessions[sid]=(game,req.template,ctx['config_hash'])
        return dict(session_id=sid,state=game.state,returned=any(t.direction=='return' for t in game.transfers))

    def observer(req):
        if not specs.get(req.session_id,{}).get('study'):
            raise HTTPException(403,'仅限显式开启的观察实验')
        game=sessions[req.session_id][0]
        if game.lock.locked() or game.state not in ('IDLE','FINISHED','PAUSED'):
            raise HTTPException(409,'请在结算边界操作')
        if req.step is not None and req.step>game.line.t:
            raise HTTPException(400,'尚未结算到该步')
        if req.actor is not None and req.actor not in game.seats:
            raise HTTPException(400,'未知席位')
        return game

    @app.post('/api/seats/inspect')
    def inspect(req:Inspect):
        from copy import copy
        from megumi.runtime.inspection import inspect_world,projection,diagnose
        game=copy(observer(req))
        if req.step is not None:
            game.line=game.line.prefix(req.step)
            game.rows=[row for row in game.rows if row['turn']<req.step]
        if req.actor is not None:
            return projection(game,req.actor)
        return dict(**inspect_world(game),menus=diagnose(game))

    @app.post('/api/seats/branch')
    async def branch(req:Inspect):
        game=observer(req)
        if req.step is None or req.actor is None or req.step>=game.line.t:
            raise HTTPException(400,'请选择已结算的决策点与席位')
        if req.actor not in game.line.history[req.step].active_actors:
            raise HTTPException(400,'该步座位未行动')
        spec=Start.model_validate(specs[req.session_id])
        # A one-step manual intervention. Subsequent policies decide again.
        schema=resolve(world_id=spec.template,settings=spec.settings,overrides=spec.overrides)
        if schema['config_hash']!=sessions[req.session_id][2]:
            raise HTTPException(409,'世界已变化')
        result=open_session(spec)
        child=sessions[result['session_id']][0]
        child.line=game.line.prefix(req.step)
        child.rows=[row for row in game.rows if row['turn']<req.step]
        child.seats[req.actor]=HumanSeat()
        child.state='PAUSED'
        return dict(session_id=result['session_id'],step=req.step,eligible_for_evaluation=False)

    # Short-lived, one-use capabilities. Never transport a checkpoint to a browser.
    from time import monotonic
    invitations=OrderedDict()

    @app.post('/api/seats/invite')
    async def invite(req:Invitation):
        from .worlds import find
        if req.session_id not in sessions:
            raise HTTPException(404,'unknown session')
        game,name,cfg=sessions[req.session_id]
        opts=game.line.bindings.meta.get('options')
        spec=Start.model_validate(specs[req.session_id])
        if (not opts or not opts.allow_saves or not opts.allow_takeover or opts.dialogue
                or req.session_id in chains or (find(name) or (None,None))[1]!='template'
                or list(spec.seats.values()).count('human')!=1 or 'llm' in spec.seats.values()):
            raise HTTPException(403,'仅开放内置、无自由文本、单人和本地策略的接管')
        if game.state!='PAUSED' or not game.line.t or game.lock.locked():
            raise HTTPException(409,'请在本轮结算后分享')
        token=secrets.token_urlsafe(24)
        cp=game.checkpoint(name,cfg)
        invitations[token]=(monotonic()+1800,spec,cp)
        while len(invitations)>64:
            invitations.popitem(last=False)
        return dict(token=token,step=cp.next_step)

    @app.post('/api/seats/accept')
    async def accept(req:Accept):
        entry=invitations.get(req.token)
        if not entry or entry[0]<=monotonic() or entry[1].template!=req.template:
            raise HTTPException(404,'挑战已过期或已有人接手')
        _,spec,cp=entry
        result=open_session(spec,cp)
        del invitations[req.token]
        return dict(**result,seats=spec.seats,step=cp.next_step,settings=spec.settings,seed=spec.seed)

    @app.post('/api/seats/rewind')
    async def rewind(req:Rewind):
        previous=sessions.get(req.session_id)
        if not previous or req.session_id in chains:
            raise HTTPException(404,'请从主局复盘进入')
        game,name,cfg=previous
        opts=game.line.bindings.meta.get('options')
        if (game.state!='FINISHED' or not opts or not opts.allow_takeover
                or opts.dialogue or req.step>=game.line.t):
            raise HTTPException(400,'此断点不能接管')
        spec=Start.model_validate(specs[req.session_id])
        bundle=game.report(name,cfg)['bundle']
        ctx,seats=setup(spec)
        if ctx['config_hash']!=cfg:
            raise HTTPException(409,'世界已变化')
        fork=Session.resume(bundle,req.step,seats,bindings=ctx['bindings'],ops=ctx['ops'],
                            config_hash=cfg,tags=ctx['action_tags'])
        # A fresh branch may spend only the remaining model allowance.
        fork.budget=game.budget
        result=open_session(spec)
        sessions[result['session_id']]=(fork,name,cfg)
        return dict(session_id=result['session_id'],step=fork.line.t,
                    returned=any(t.direction=='return' for t in fork.transfers))

    @app.post('/api/seats/save')
    async def save(req:Save):
        from .storage import seat_slot
        from megumi.schemas.continuation import digest
        if req.session_id not in sessions:
            raise HTTPException(404,'unknown session')
        game,name,cfg=sessions[req.session_id]
        if specs[req.session_id].get('study'):
            raise HTTPException(403,'沙盒干预不能作为玩家存档')
        opts=game.line.bindings.meta.get('options')
        if not opts or not opts.allow_saves:
            raise HTTPException(403,'此世界未开放存档')
        if req.slot>opts.save_slots:
            raise HTTPException(400,'未开放的存档槽')
        if req.session_id in chains or game.lock.locked() or game.state!='PAUSED' or game.pending or not game.line.t:
            raise HTTPException(409,'仅可在原局整步结算后存档')
        cp=game.checkpoint(name,cfg)
        data=dict(slot=req.slot,hook=game.line.bindings.meta.get('hook_sha256'),setup=specs[req.session_id],checkpoint=cp.model_dump(mode='json'))
        seat_slot(req.key(name),public=public(),data=json.dumps(dict(data=data,digest=digest(data)),allow_nan=False))
        return dict(next_step=cp.next_step,temporary=public())

    @app.post('/api/seats/load')
    async def load_saved(req:Load):
        from .storage import seat_slot
        from .worlds import read
        from megumi.replay.bundle import hash_config
        from megumi.schemas.continuation import digest
        from megumi.runtime.session import SessionCheckpoint
        raw=seat_slot(req.key(req.template),public=public())
        if not raw:
            raise HTTPException(404,'没有可读取的存档')
        payload=json.loads(raw)
        data=payload['data']
        if payload['digest']!=digest(data) or data.get('slot',1)!=req.slot:
            raise HTTPException(409,'存档校验失败')
        cp=SessionCheckpoint.model_validate(data['checkpoint'])
        spec=Start.model_validate(data['setup'])
        entry=read(req.template)
        if not entry or spec.template!=req.template or cp.bundle['world_id']!=req.template:
            raise HTTPException(409,'存档世界不匹配')
        ctx=resolve(world_id=req.template,settings=spec.settings,overrides=spec.overrides)
        if (ctx['config_hash']!=cp.bundle['config_hash']
                or ctx['bindings'].meta.get('hook_sha256')!=data.get('hook')):
            raise HTTPException(409,'世界或钩子已变化，无法读取旧存档')
        opts=ctx['s'].runtime
        if not opts or not opts.allow_saves or req.slot>opts.save_slots:
            raise HTTPException(403,'未开放的存档槽')
        if req.seats is not None:
            if not opts.allow_takeover:
                raise HTTPException(403,'此世界未开放接管')
            spec=spec.model_copy(update=dict(seats=req.seats))
        return dict(**open_session(spec,cp),next_step=cp.next_step,setup=spec.model_dump(mode='json'))

    @app.post('/api/seats/return')
    async def return_to_parent(req:Return):
        chain=chains.get(req.session_id)
        if not chain:
            raise HTTPException(404,'unknown transfer')
        try:
            if req.cancel:
                chain.cancel()
            else:
                chain.finish()
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from None
        return dict(status=chain.status,next_step=chain.parent.line.t)

    @app.post('/api/seats/preview')
    def preview(req:Setup):
        from statistics import mean
        ctx,seats=setup(req,16)
        if any(isinstance(x,(HumanSeat,LLMSeat)) for x in seats.values()):
            raise HTTPException(400,'offline preview only')
        samples=[]
        for j in range(16):
            g=Session(ctx['bindings'],seats,req.seed+j,ctx['ops'],ctx['action_tags'])
            list(g.events(auto=True))
            samples.append(g.report(req.template,ctx['config_hash'])['scores'])
        stats={}
        for name,col in zip(ctx['s'].actors,zip(*samples)):
            ordered=sorted(col)
            stats[name]=dict(mean=mean(col),cvar10=(ordered[0]+.6*ordered[1])/1.6)
        return dict(stats=stats)

    @app.post('/api/seats/batch')
    def batch(req:Batch):
        ctx,seats=setup(req,len(req.seeds))
        if public() and req.credentials:
            raise HTTPException(403,'sandbox disallows credentials')
        return BatchRunner(ctx['bindings'],seats,ctx['ops'],ctx['action_tags']).run(
            req.seeds,{i:o.config() for i,o in req.credentials.items()})

    @app.post('/api/seats/advance')
    async def advance(req:Move):
        if req.session_id not in sessions:
            raise HTTPException(404,'unknown session')
        game,name,digest=sessions[req.session_id]
        if game.state=='SUSPENDED':
            raise HTTPException(400,'原局挂起中，请先完成或取消子局')
        if public() and any(isinstance(s,LLMSeat) for s in game.seats.values()):
            raise HTTPException(403,'local only')
        if req.command in ('pause','abort'):
            game.control(req.command)
            return dict(state=game.state)
        if public() and req.credentials:
            raise HTTPException(403,'sandbox disallows credentials')
        study=specs[req.session_id].get('study')
        if study and req.command=='auto':
            raise HTTPException(400,'观察实验按结算边界单步推进')
        story=specs[req.session_id].get('story',False)
        from megumi.runtime.dialogue import player_view
        def frame():
            # Last settled beat only. Never advance the clock to preview a future turn.
            from types import SimpleNamespace
            from megumi.runtime.dialogue import project
            from megumi.runtime.world import private_filter
            line=game.line
            b=line.bindings
            i=next(i for i,seat in game.seats.items() if isinstance(seat,HumanSeat))
            if b.info is not private_filter:
                return dict(actor=i,turn=line.t,observations=[])
            ctx=SimpleNamespace(t=line.t,history=line.history,budgets=line.budgets,
                world_state=line.world_state,info_sets={i:private_filter(line.history,i,line.t)})
            info=project(b,ctx,i,game.rows)
            info=player_view(b,line.history,info,game.rows)
            return {k:info[k] for k in ('actor','turn','observations','routes','previous','visible','events','present','requests') if k in info}
        async def stream():
            from contextlib import aclosing
            events=game.stream(req.actions,{i:o.config() for i,o in req.credentials.items()},req.command=='auto',req.texts,req.beliefs,delegated=req.delegated)
            try:
                async with aclosing(events):
                    async for row in events:
                        if (any(isinstance(s,HumanSeat) for s in game.seats.values())
                                and row['event'] in ('seat_thinking','seat_decided')):
                            continue
                        if row['event']=='waiting':
                            line=game.line
                            info=player_view(line.bindings,line.history,row['info'],game.rows)
                            costs={a:line.bindings.cost(a,line.history,info['actor'],line.t).values
                                   for a in dict.fromkeys(a for bundle in row['legal'] for a in bundle)}
                            row=dict(row,info=info,costs=costs)
                            options=line.bindings.meta.get('stage_advisor')
                            if options and options.public_rules:
                                from .advisor import public_rules
                                row['public_rules']=public_rules(line.bindings.meta['compiler'],info['actor'],costs)
                        if study and row['event']=='step_settled' and any(
                                isinstance(seat,HumanSeat) for seat in game.seats.values()):
                            game.seats=setup(Start.model_validate(specs[req.session_id]))[1]
                        if story and row['event']=='step_settled' and row['state'] in ('PAUSED','FINISHED'):
                            row=dict(row,frame=frame())
                        yield 'data: '+json.dumps(row,default=str)+'\n\n'
                if game.state=='FINISHED' and not (story and req.session_id in chains):
                    report=game.report(name,digest)
                    options=game.line.bindings.meta.get('stage_advisor')
                    if options and options.reveal:
                        from .advisor import review_facts
                        report['audit']=review_facts(game.line)
                    yield 'data: '+json.dumps(dict(event='report',**report),default=str)+'\n\n'
            except SandboxLimitError:
                raise
            except (ValueError,TypeError,KeyError):
                yield 'data: {"event":"error","message":"动作不可用或本轮已结束，请核对当前轮次、可选动作和剩余资源。"}\n\n'
        return StreamingResponse(iter([r async for r in stream()]) if public() else stream(),media_type='text/event-stream')
