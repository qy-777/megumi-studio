"""Seeded fixed-policy sandbox using the shared folded channel operators.

Pure NumPy CPU: no torch/cuda import; the device label is retained only for
backwards compatibility with the CLI and the JSON bundle contract.
"""
from pathlib import Path
import numpy as np
from .world import World
import yaml
from megumi.schemas import ScenarioTemplate, UITemplate, SimulationBundle, METRICS, Controls

from megumi_studio.registry import parse, ROOT


def load(directory):
    from megumi.runtime.files import read_folder
    docs=read_folder(Path(directory),'local')
    return parse(docs['scenario'],docs['ui'])


def simulate(s,u,paths=1024,seed=20261215,overrides=None,device='cpu'):
    if not 10<=paths<=8192:
        raise ValueError('expected 10 to 8192 paths')
    u.match(s)
    c = Controls.model_validate({**s.controls.model_dump(), **(overrides or {})})
    s = s.model_copy(update={'controls':c})
    from megumi.runtime.capabilities import static_batch
    if not static_batch(s):
        raise ValueError("use compiled seat sessions for dynamic worlds")
    focus = [(e.source,e.target) for e in s.edges].index(s.focus) if s.focus else 0
    device='cpu'  # accelerator labels are ignored by the pure NumPy kernel

    def run(ctrl, detail=False):
        w=World(s,seed,paths,ctrl=ctrl,device=device)
        i=w.src[focus]
        layers=w.layers
        traces=[[] for _ in range(5)]
        totals=np.zeros((paths,4))
        counts=np.zeros((3,4))
        for _ in range(s.rounds):
            w.advance(w.decisions())
            totals[:,0]+=w.delivered(focus)
            totals[:,2]+=w.wrong[:,i]
            totals[:,3]+=w.alert[:,i]
            if detail:
                counts+=np.bincount((w.value[:,i]+1)*4+w.obs[:,focus]+1,minlength=12).reshape(3,4)
                for k,t in enumerate(traces):
                    t.append(w.record(k))
        totals/=s.rounds
        totals[:,1]=w.left[:,i]/max(1,w.budget[i])
        if s.actions or s.actors[w.names[i]].attention is not None:
            totals[:,1]=np.minimum(totals[:,1],w.energy[:,i]/max(1,w.initial[i]))
        tail = np.sort(totals,axis=0)
        n = paths//10
        low = (tail[:n].sum(0)+(paths%10)/10*tail[n])/(paths/10)
        stats = {key:dict(mean=m,cvar10=l) for key,m,l in zip(METRICS,totals.mean(0),low)}
        if not detail:
            return stats
        joint = counts/counts.sum()
        independent = joint.sum(0)*joint.sum(1,keepdims=True)
        mask = joint>0
        frequencies = {}
        for key, column in zip(METRICS, totals.T):
            values, masses = np.unique(column, return_counts=True)
            frequencies[key] = list(zip(values.tolist(), masses.tolist()))
        return dict(stats=stats,frequencies=frequencies,layers=layers,sample_traces=traces,
                    kl=(joint[mask]*np.log(joint[mask]/independent[mask])).sum(),
                    tvd=np.abs(joint-independent).sum()/2)

    return SimulationBundle(action_specs=s.action_pool(),topology=s,ui=u,seed=seed,paths=paths,device=device,
        presets={key:{str(x):run(c.model_copy(update={key:x})) for x in (0,1)}
                 for key in u.sliders}, **run(c,True))


if __name__=='__main__':
    from megumi_run_tools import new_run
    (new_run('studio')/'artifacts'/'SimulationBundle.json').write_text(
        simulate(*load(ROOT/'megumi_prototype')).model_dump_json(),encoding='utf8')
