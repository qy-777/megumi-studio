"""Counterfactual regret, single-factor ablation and a teaching CFR+ reference.

Everything here is a *diagnostic* on the local discrete observation space. The
replay uses the same seed (common random numbers) and the local NPC rules; the
CFR+ reference solves a surrogate local-payoff game, not the full extensive form.
"""
import numpy as np

from .world import World, raw_matrices
from .rules import SYMBOLS

IDENTITY = ((1.,0.),(0.,1.))


def replay(s,role,seed,actions,override=None):
    """Re-run one finished session with local rules; override is (round, action)."""
    w=World(s,seed)
    i=w.names.index(role)
    total=0.
    per_round=[]
    for t in range(s.rounds):
        choice=w.decisions()
        wanted=override[1] if override and override[0]==t+1 else actions[t]
        candidate=w.ids.index(wanted)
        choice[0,i]=candidate if w.legal(i)[0,candidate] else w.aidle[i]
        w.advance(choice)
        pay=float(w.personal(i)[0])
        per_round.append(pay)
        total+=pay
    return dict(score=total/s.rounds,per_round=per_round)


def legal_at(s,role,log,round_no):
    """Action ids that were affordable at the start of a round."""
    actor=s.actors[role]
    if round_no==1:
        left,energy=actor.budget,(actor.attention or s.rounds*3)
    else:
        row=log[round_no-2]
        left,energy=row['remaining'][role],row['attention'][role]
    own=set(s.actor_actions(role))
    return [a.id for a in s.action_pool()
            if a.id in own and a.cost[0]<=left and a.cost[1]<=energy]


def _patch_noise(s,layer):
    """Replace one interference layer by an identity channel on every edge."""
    edges=[]
    for e in s.edges:
        triple=list(raw_matrices(s,e,s.controls))
        triple[layer]=IDENTITY
        edges.append(e.model_copy(update={'matrices':tuple(triple),'noise':None}))
    return s.model_copy(update={'edges':edges})


def _ablations(s):
    t=s.theory
    yield '表达层 M_out',_patch_noise(s,0)
    yield '传播层 M_base',_patch_noise(s,1)
    yield '解码层 M_in',_patch_noise(s,2)
    yield '发现率 detection',s.model_copy(update={
        'edges':[e.model_copy(update={'detection':1.}) for e in s.edges]})
    yield '披露率 disclosure',s.model_copy(update={
        'edges':[e.model_copy(update={'disclosure':1.}) for e in s.edges],
        'controls':s.controls.model_copy(update={'visibility':1.})})
    yield '虚警 meta_fp',s.model_copy(update={'theory':t.model_copy(update={'meta_fp':0})})
    yield '来源错归 M_src_attr',s.model_copy(update={
        'theory':t.model_copy(update={'source_attrition':0})})
    yield '联合发现 joint_det_corr',s.model_copy(update={
        'theory':t.model_copy(update={'joint_det_corr':0})})
    yield '沉默解释 silence_as_neg',s.model_copy(update={
        'theory':t.model_copy(update={'silence_as_neg':False})})
    yield '记忆窗口 memory_window',s.model_copy(update={
        'theory':t.model_copy(update={'memory_window':0})})
    yield '退出规则 open_exit',s.model_copy(update={
        'theory':t.model_copy(update={'open_exit':False})})


def regret_analysis(s,role,seed,log,score=None):
    """Most regretted single step plus a single-factor 'what went wrong' bar."""
    actions=[row['actions'][role] for row in log]
    base=replay(s,role,seed,actions)['score']
    best=None
    for t in range(1,s.rounds+1):
        for action in legal_at(s,role,log,t):
            if action==actions[t-1]:
                continue
            value=replay(s,role,seed,actions,(t,action))['score']
            gain=value-base
            if best is None or gain>best['gain']:
                best=dict(round=t,actual=actions[t-1],alternative=action,gain=gain)
    rows=[]
    for name,patched in _ablations(s):
        try:
            value=replay(patched,role,seed,actions)['score']
        except (ValueError,IndexError,KeyError) as exc:
            raise ValueError(f"ablation {name}: {exc}") from exc
        rows.append(dict(layer=name,score=value,delta=value-base))
    total=sum(max(r['delta'],0.) for r in rows)
    for r in rows:
        r['share']=max(r['delta'],0.)/total if total>1e-12 else 0.
    rows.sort(key=lambda r:-r['share'])
    top=rows[0] if rows else None
    if top and top['share']>0:
        explanation=(f'主要损失来自{top["layer"]}：单独关闭它后个人得分回升 '
                     f'{top["delta"]:+.4f}，占可归因损失的 {top["share"]*100:.1f}%。')
    else:
        explanation='各干扰层单独关闭都没有明显抬升得分，本局更像是策略选择而非噪声造成的。'
    # Aliases for the standard counterfactual-regret contract; the original
    # keys are kept for the existing UI and regression tests.
    worst=dict(worst_round=best['round'] if best else None,
               actual_action=best['actual'] if best else None,
               suggested_action=best['alternative'] if best else None,
               score_gain=best['gain'] if best else 0.)
    return dict(method='crn_single_step_replay',baseline=score if score is not None else base,
        replay_baseline=base,most_regretted=best,attribution=rows,factors=rows,
        **worst,explanation=explanation,
        note='消融为逐层替换后的启发式贡献占比，随机流随机制变化，不等同于因果识别；'
             'AI 驱动的 NPC 在重放中按本地规则接管。')


def _payoff_tensor(s,reach):
    """Local expected personal score per (actor, observation symbol, action)."""
    w=World(s,0,1)
    n=len(w.names)
    m=len(w.actions)
    tensor=np.zeros((n,4,m))
    for i,name in enumerate(w.names):
        from megumi.runtime.world import local_value
        for j,a in enumerate(w.actions):
            tensor[i,:,j]=local_value(w.line.bindings,i,(a.id,))*w.allowed[i,j]
        tensor[i]*=reach[i][:,None]
    return tensor


def _reach(s,seed,paths):
    w=World(s,seed,paths)
    hits=np.zeros((len(w.names),4))
    for _ in range(s.rounds):
        w.advance(w.decisions())
        for i in range(len(w.names)):
            hits[i]+=np.bincount(w.state[:,i],minlength=4)
    total=hits.sum(1,keepdims=True)
    return np.divide(hits,total,out=np.full_like(hits,.25),where=total>0)


def equilibrium(s,seed=20261215,iterations=200,paths=256):
    """Lightweight CFR+ (regret matching+) on the 4-symbol observation space."""
    iterations=max(2,min(2000,int(iterations)))
    paths=max(16,min(1024,int(paths)))
    reach=_reach(s,seed,min(paths,128))
    tensor=_payoff_tensor(s,reach)
    n,_,m=tensor.shape
    allowed=World(s,seed,1).allowed
    regret=np.zeros_like(tensor)
    accum=np.zeros_like(tensor)
    exploits=[]
    for _ in range(iterations):
        positive=np.maximum(regret,0.)
        mass=positive.sum(-1,keepdims=True)
        sigma=np.divide(positive,mass,out=np.zeros_like(positive),where=mass>1e-12)
        uniform=allowed/allowed.sum(-1,keepdims=True)
        sigma=np.where(mass[...,0:1]>1e-12,sigma,uniform[:,None,:].repeat(4,axis=1))
        sigma*=allowed[:,None,:]
        total=sigma.sum(-1,keepdims=True)
        sigma=np.divide(sigma,total,out=np.zeros_like(sigma),where=total>1e-12)
        value=(sigma*tensor).sum(-1,keepdims=True)
        regret=np.maximum(0.,regret+(tensor-value))*allowed[:,None,:]
        accum+=sigma
        exploits.append(float(np.max((tensor-value)*reach[:,:,None])))
    mass=accum.sum(-1,keepdims=True)
    average=np.divide(accum,mass,out=np.zeros_like(accum),where=mass>1e-12)
    average=np.where(mass>1e-12,average,uniform[:,None,:].repeat(4,axis=1))
    # Evaluate the average strategy with the actual simulator.
    data=s.model_dump()
    for i,name in enumerate(s.actors):
        data['actors'][name]['policy']={sym:{a.id:float(average[i,k,j])
            for j,a in enumerate(s.action_pool()) if average[i,k,j]>1e-9}
            for k,sym in enumerate(SYMBOLS)}
    from megumi.schemas import ScenarioTemplate
    eq=ScenarioTemplate.model_validate(data)
    w=World(eq,seed,paths)
    scores=np.zeros((paths,len(w.names)))
    for _ in range(s.rounds):
        w.advance(w.decisions())
        scores+=np.stack([w.personal(i) for i in range(len(w.names))],axis=1)
    scores/=s.rounds
    tail=np.sort(scores,axis=0)
    k=max(1,paths//10)
    roles={name:dict(mean=float(scores[:,i].mean()),
                     cvar10=float(tail[:k,i].mean()))
           for i,name in enumerate(w.names)}
    policy={name:{sym:{a.id:float(average[i,k,j])
                       for j,a in enumerate(s.action_pool()) if average[i,k,j]>1e-9}
                  for k,sym in enumerate(SYMBOLS)}
            for i,name in enumerate(w.names)}
    initial,final=exploits[0],exploits[-1]
    return dict(method='cfr_plus_teaching',iterations=iterations,paths=paths,seed=seed,
        roles=roles,regret=dict(initial=initial,final=final,drop=initial-final,
        drop_ratio=(initial-final)/initial if initial>1e-12 else 0.),
        policy=policy,note='教学版：在四类私有观测上做遗憾匹配+，收益取局部计分结构的解析近似；'
        '它不是完整扩展式博弈的均衡解，也不是遗憾收敛证书。')
