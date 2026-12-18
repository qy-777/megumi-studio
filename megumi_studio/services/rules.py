import random
import numpy as np
from typing import Protocol
SYMBOLS=('∅','⊥','0','1')


class Policy(Protocol):
    def select_action(self, obs, legal_actions, state) -> tuple[str,str|None]: ...


def condition(obs):
    # The most informative incoming symbol wins; positive beats zero on ties.
    values=obs.values() if isinstance(obs,dict) else [obs]
    return max((str(v) for v in values),key=SYMBOLS.index,default='∅')


class RulePolicy:
    def __init__(self, rules,seed=0):
        self.rules=rules
        self.rng=random.Random(seed)

    def select_action(self,obs,legal_actions,state):
        row=self.rules.get(condition(obs),{})
        weights=[row.get(k,0) for k in legal_actions]
        if sum(weights):
            return self.rng.choices(legal_actions,weights)[0],None
        preferred=state.get('idle') if row else state.get('default')
        return (preferred if preferred in legal_actions else legal_actions[0]),None

    @staticmethod
    def batch(table,states,allowed,draw,default):
        weight=table[states]*allowed
        total=weight.sum(axis=1)
        limit=np.minimum(draw*total,np.nextafter(total,0.))
        choice=(weight.cumsum(axis=1)<=limit[:,None]).sum(axis=1)
        return np.where(total>0,np.minimum(choice,weight.shape[1]-1),default)


