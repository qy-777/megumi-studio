"""Vector lowering for static single-action batches; live steps always settle via Timeline."""
from itertools import product
import numpy as np

from megumi.schemas.channels import raw_matrices, channel, audit_outcome
from megumi_studio.services.rules import RulePolicy,SYMBOLS

DISPLAY=('∅',0,1,'⊥')


class World:
    def __init__(self,s,seed,paths=1,*,ctrl=None,device='cpu',copies=1):
        self.s=s
        self.c=ctrl or s.controls
        self.names=list(s.actors)
        self.paths=paths
        self.copies=copies
        self.n=paths*copies
        self.seed=seed
        self.turn=0
        def attr(k):
            return np.array([getattr(a,k) for a in s.actors.values()])
        self.src,self.dst=np.array([(self.names.index(e.source),self.names.index(e.target)) for e in s.edges]).T
        from megumi.runtime.world import WorldCompiler
        compiled=WorldCompiler.compile(s,self.c)
        self.detect=np.array(list(compiled.detection.values()))
        self.layers=list(compiled.matrices.values())
        # Compose for analytical diagnostics only. Sample each layer separately.
        matrices=np.asarray(self.layers,dtype=np.float64)
        if (not np.isfinite(matrices).all() or (matrices<0).any()
                or not np.allclose(matrices.sum(-1),np.ones_like(matrices[...,0]))):
            raise ValueError('expected stochastic rows')
        from megumi.kernel.rng import CoordinateRNG,stable_id
        self.rng=CoordinateRNG(seed,0,tuple(stable_id(a.stable_actor_id or k) for k,a in s.actors.items()))
        self.thresholds=matrices.cumsum(-1)
        self.thresholds/=self.thresholds[..., -1:]
        self.line=None
        if self.n==1:
            from megumi.runtime.adapter import build_bindings
            from megumi.replay.timeline import Timeline
            self.line=Timeline.start(build_bindings(s),rng=self.rng)
        comp=np.einsum('cij,cjk,ckl->cil',
                       matrices[:,0],matrices[:,1],matrices[:,2])
        comp/=np.maximum(comp.sum(-1,keepdims=True),1e-12)
        self.cdf=comp.cumsum(-1)
        self.actions=s.action_pool()
        self.ids=[a.id for a in self.actions]
        self.cost,self.effort=np.array([a.cost for a in self.actions]).T
        self.signals=np.array([-1 if a.signal is None else a.signal for a in self.actions])
        self.verify=np.array([a.verify for a in self.actions])
        self.idle=next(i for i,a in enumerate(self.actions) if a.cost==(0,0) and a.signal is None)
        self.direct=next((i for i,a in enumerate(self.actions) if a.signal is not None and not a.verify),self.idle)
        self.check=next((i for i,a in enumerate(self.actions) if a.verify),self.direct)
        # A_i: a boolean mask over the shared pool, plus per-actor default actions.
        self.allowed=np.ones((len(self.names),len(self.actions)),bool)
        for i,name in enumerate(self.names):
            if s.actors[name].actions is not None:
                own=set(compiled.spaces[i])
                self.allowed[i]=[a.id in own for a in self.actions]
        def first(i,pred,fallback):
            return next((j for j,a in enumerate(self.actions) if self.allowed[i,j] and pred(a)),fallback)
        free=lambda a:a.cost==(0,0) and a.signal is None
        direct=lambda a:a.signal is not None and not a.verify
        verified=lambda a:a.verify
        self.aidle=np.array([first(i,free,self.idle) for i in range(len(self.names))])
        self.adirect=np.array([first(i,direct,self.aidle[i]) for i in range(len(self.names))])
        self.acheck=np.array([first(i,verified,self.adirect[i]) for i in range(len(self.names))])
        self.rules={i:np.array([[a.policy.get(sym,{}).get(k,0.) for k in self.ids] for sym in SYMBOLS])
                    for i,a in enumerate(s.actors.values()) if a.policy}
        self.budget,self.initial=np.array(list(compiled.budgets.values())).T
        self.left=np.tile(self.budget,(self.n,1))
        self.energy=np.tile(self.initial,(self.n,1))
        self.contact,self.seen,self.miss,self.retract=np.zeros((4,*self.left.shape),bool)
        self.state=np.zeros_like(self.left)
        self.obs=np.full((self.n,len(s.edges)),-1)
        self.send=attr('send')
        self.react=attr('react_contact')
        self.anticipate=attr('anticipate')
        self.check_rate=attr('verify_scale')*self.c.verification
        self.worry=attr('worry')*self.c.suspicion
        self.recheck=attr('recheck')
        self.dist=attr('distortion')
        self.theory=s.theory
        self.memory=(np.zeros((s.theory.memory_window,self.n,len(self.names)),int)
                     if s.theory.memory_window else None)
    def draws(self,stage,edges=False):
        from megumi.kernel.sandbox import check_deadline
        check_deadline()
        pairs=zip(self.src,self.dst) if edges else ((i,-1) for i in range(len(self.names)))
        x=np.column_stack([self.rng.uniform_batch(self.paths,self.turn,stage,int(i),int(j)) for i,j in pairs])
        return x if self.copies==1 else np.tile(x,(self.copies,1))

    def legal(self,i):
        return ((self.left[:,i,None]>=self.cost)&(self.energy[:,i,None]>=self.effort))&self.allowed[i]

    def inbox(self,i):
        columns=np.flatnonzero(self.dst==i)
        return {self.names[self.src[j]]:DISPLAY[self.obs[0,j]+1] for j in columns}

    def decisions(self):
        from megumi.kernel.rng import STAGE_ACTION,STAGE_VERIFY
        from megumi.runtime.world import require_supported
        require_supported(self.s)
        attempt,verify=self.draws(STAGE_ACTION),self.draws(STAGE_VERIFY)
        checking=verify<(self.check_rate+self.miss*self.worry+self.retract*self.recheck)
        send=attempt<(self.send+self.contact*self.react+self.seen*self.anticipate)
        choice=np.where(send,np.where(checking,self.acheck,self.adirect),self.aidle)
        choice=np.where((self.left>=self.cost[choice])&(self.energy>=self.effort[choice]),choice,self.aidle)
        for i,table in self.rules.items():
            state=self.state[:,i]
            default=np.where(table.sum(1)[state]>0,self.aidle[i],choice[:,i])
            choice[:,i]=RulePolicy.batch(table,state,self.legal(i),attempt[:,i],default)
        return choice

    def advance(self,choice,*,settled=None):
        from megumi.kernel.rng import (STAGE_DISTORTION, STAGE_AUDIT, STAGE_DISCOVERY,
                                STAGE_OUT, STAGE_BASE, STAGE_IN)
        if not (self.allowed[np.arange(len(self.names)),choice]).all():
            raise ValueError('action outside actor space')
        if (self.left<self.cost[choice]).any() or (self.energy<self.effort[choice]).any():
            raise ValueError('action over budget')
        self.choice=choice
        self.energy-=self.effort[choice]
        self.left-=self.cost[choice]
        self.value=self.signals[choice]
        active=self.value>=0
        self.wrong,self.alert=audit_outcome(active,self.verify[choice],self.dist,self.c.audit,
                                              self.draws(STAGE_DISTORTION),self.draws(STAGE_AUDIT))
        t=self.theory
        if self.line is not None:
            from megumi.replay.bundle import scripted_bindings
            from dataclasses import replace
            b=self.line.bindings
            selected={(self.turn,i):(self.ids[k],) for i,k in enumerate(choice[0])}
            self.line=settled or replace(replace(self.line,bindings=scripted_bindings(b,selected)).advance(),bindings=b)
            rec=self.line.history[-1]
            self.obs[0]=[DISPLAY.index(rec.event_observations.get((i,j,-1),'∅'))-1 for i,j in b.pairs]
            self.left[0],self.energy[0]=np.array([rec.budgets[i].values for i in b.actors]).T
        else:
            found=active[:,self.src] & (self.draws(STAGE_DISCOVERY,True)<self.c.reach*self.detect)
            y=np.where(self.wrong,0,self.value)[:,self.src]
            for k,stage in enumerate((STAGE_OUT,STAGE_BASE,STAGE_IN)):
                cut=self.thresholds[np.arange(len(self.src)),k,y,:-1]
                y=(self.draws(stage,True)[...,None]>=cut).sum(-1)
            self.obs=np.where(found,y,-1)
        for mask in (self.contact,self.seen,self.miss,self.retract):
            mask.fill(False)
        self.state.fill(0)
        negative=bool(t.silence_as_neg)
        for j,target in enumerate(self.dst):
            y=self.obs[:,j]
            self.contact[:,target]|=y==2
            self.seen[:,target]|=y>=0
            self.retract[:,target]|=y==0
            if negative:
                self.retract[:,target]|=y<0
                self.state[:,target]=np.maximum(self.state[:,target],
                    np.where(y==2,1,np.where(y<0,2,y+2)))
            else:
                self.miss[:,target]|=y<0
                self.state[:,target]=np.maximum(self.state[:,target],
                    np.where(y==2,1,np.where(y<0,0,y+2)))
        if self.memory is not None:
            self.memory[self.turn%self.memory.shape[0]]=self.state
            self.state=self.memory.max(0)
        self.turn+=1

    def delivered(self,edges):
        """Focus-edge fidelity relative to the emitted value, including any distortion."""
        from megumi.runtime.world import points
        emitted=np.where(self.wrong,0,self.value)[:,self.src[edges]]
        return points(self.obs[:,edges],emitted,self.s.false_cost)

    def points(self,edges):
        """Personal preference relative to the intended action, as in StudioPreference."""
        y=self.obs[:,edges]
        truth=self.value[:,self.src[edges]]
        from megumi.runtime.world import points
        return points(y,truth,self.s.false_cost)

    def personal(self,i):
        edges=np.flatnonzero(self.src==i)
        return self.points(edges).mean(1) if len(edges) else np.zeros(self.n)

    def record(self,k=0):
        return dict(actions={a:self.ids[self.choice[k,b]] for b,a in enumerate(self.names)},
            remaining=dict(zip(self.names,self.left[k].tolist())),
            attention={a:int(self.energy[k,b]) for b,a in enumerate(self.names)
                       if self.s.actions or self.s.actors[a].attention is not None},
            blocked={a:[x.id for j,x in enumerate(self.actions)
                        if not self.allowed[b,j] or self.left[k,b]<self.cost[j]
                        or self.energy[k,b]<self.effort[j]]
                     for b,a in enumerate(self.names)},
            truth={a:None if v<0 else int(v) for a,v in zip(self.names,self.value[k])},
            observations=[DISPLAY[v+1] for v in self.obs[k]])

    def snapshot(self):
        from megumi.replay.bundle import history_fingerprint,hash_config
        return dict(turn=self.turn,config=hash_config(self.s.model_dump(mode='json'),self.names,self.seed),
                    fingerprint=history_fingerprint(self.line.history),
                    actions=[[r.actions[i] for i in self.line.bindings.actors] for r in self.line.history])

    def restore(self,snap):
        for row in snap['actions']:
            self.advance(np.array([[self.ids.index(a) for a in row]]))
        if self.snapshot()!=snap:
            raise ValueError('snapshot config or history mismatch')
        return self


def evaluate(s,role,seed,n,candidates):
    # Copy 0 is the current profile. Other copies share its chance draws.
    w=World(s,seed,n,copies=len(candidates)+1)
    i=w.names.index(role)
    ids=np.arange(w.n)
    grid=np.repeat(np.array([[w.aidle[i]]*4]+candidates),n,axis=0)
    scores=np.zeros(w.n)
    counts=np.zeros((w.copies,len(w.ids)),int)
    for _ in range(s.rounds):
        choices=w.decisions()
        want=grid[ids,w.state[:,i]]
        allowed=(w.cost[want]<=w.left[:,i])&(w.effort[want]<=w.energy[:,i])
        choices[n:,i]=np.where(allowed,want,w.aidle[i])[n:]
        counts+=np.bincount(ids//n*len(w.ids)+choices[:,i],minlength=counts.size).reshape(counts.shape)
        w.advance(choices)
        scores+=w.personal(i)
    return scores.reshape(w.copies,n)/s.rounds,counts/(s.rounds*n)


def best_response(s,role,seed,paths):
    own=set(s.actor_actions(role))
    pool=s.action_pool()
    ids=[a.id for a in pool]
    choices=[j for j,a in enumerate(pool) if a.id in own]
    m=len(choices)
    # Exhaust the small deterministic memory-one class; bound larger searches.
    if m**4<=256:
        grid=[list(x) for x in product(choices,repeat=4)]
    else:
        grid=[[j]*4 for j in choices]
        grid+=np.array(choices)[np.random.default_rng(seed).integers(m,size=(256-m,4))].tolist()
    train=max(8,min(64,4096//len(grid)))
    values,_=evaluate(s,role,seed^0x9E3779B9,train,grid)
    winner=int(values.mean(1).argmax())
    candidate=grid[winner-1] if winner else None
    scores,freq=evaluate(s,role,seed,paths,[candidate] if candidate else [])
    def describe(x):
        n=len(x)//10
        x=np.sort(x)
        return dict(mean=float(x.mean()),cvar10=float((x[:n].sum()+x[n]*(len(x)%10)/10)/(len(x)/10)))
    current,best=describe(scores[0]),describe(scores[-1])
    return dict(role=role,paths=paths,candidates=len(grid),train_paths=train,
        keep_current=not winner,method='paired_mc_memory_one',current=current,best=best,
        policy={k:{ids[v]:1.} for k,v in zip(SYMBOLS,candidate)} if winner else s.actors[role].policy,
        improvement={k:best[k]-current[k] for k in best},
        changes={a:dict(current=float(freq[0,j]),best=float(freq[-1,j]),
                        delta=float(freq[-1,j]-freq[0,j])) for j,a in enumerate(ids)})
