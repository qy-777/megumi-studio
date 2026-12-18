"""Opt-in projections. No session, RNG, model or history enters the live rulebook."""


def public_rules(compiler, actor, menu):
    """Only templates declaring public_rules publish their static mechanics.

    Opponent pools here are the public catalogue, never their current menus.
    No seed, initial values, receiver identities, policies or private goals.
    """
    s = compiler.scenario
    rt = s.runtime
    if not rt or rt.phases or not rt.payoffs.get(compiler.names[actor]):
        return None
    quiet = [a.id for a in s.action_pool() if a.silent]
    rates = {}
    for action in menu:
        groups = rt.channels.get(action, ())
        traces = rt.contact_traces.get(action, ())
        edges = []
        for (i, j), p in compiler.detection.items():
            if i != actor or j == i or action in quiet:
                continue
            recipient = compiler.names[j]
            trace = recipient in traces
            if groups and not trace and not any(recipient in rt.groups[k] for k in groups):
                continue
            # Folded kernel's last column is constant on content rows.
            contact = 1. if trace else compiler.matrices[i,j].decode[0][-1]
            edges.append([p*s.controls.reach, contact])
        rates[action] = sorted(edges)
    return dict(target=rt.payoffs[compiler.names[actor]], quiet=quiet, rates=rates,
                opponents=[list(space) for i,space in compiler.spaces.items() if i != actor],
                effects=[rule.model_dump(mode='json') for rule in rt.effects],
                gates={k:v.model_dump(mode='json') for k,v in rt.availability.items() if k in menu})


def review_facts(line):
    """Post-reveal only. Preserve the distinction between scheduling, firing and end state."""
    from megumi.kernel import ScheduleEffect, StatePatch
    meta = line.bindings.meta
    compiler = meta['compiler']
    rt = compiler.scenario.runtime
    keys = meta['resource_names']
    spending, delays = [], []
    quiet = {a.id for a in compiler.scenario.action_pool() if a.silent}
    for rec in line.history:
        ids = set()
        for i, events in rec.events.items():
            for ev in events:
                ids.add(ev.action_id)
                spending.append(dict(turn=rec.t, actor=i, action=ev.action_id,
                                     cost=dict(zip(keys, ev.cost.values)), idle=ev.action_id in quiet))
        for item in rec.effects:
            if not isinstance(item, ScheduleEffect) or not isinstance(item.effect, StatePatch):
                continue
            due = item.trigger_t
            dest = line.history[due] if due < len(line.history) else None
            fired = dest is not None and item in dest.fired
            patch = dict(item.effect.updates)
            # For ambiguous/custom schedules never invent an originating action.
            candidates = [rule.actions for rule in rt.effects if rule.delay == due-rec.t
                          and rule.set_state == patch and ids.issuperset(rule.actions)]
            delays.append(dict(turn=rec.t, due=due, fired=fired, patch=patch,
                               actions=candidates[0] if len(candidates)==1 else [],
                               end={k:dest.world_state.state.get(k) for k in patch} if fired else {}))
    # Settled differences for authorized terminal review only. All simultaneous
    # actions contribute, so no single event is credited with the entire change.
    deltas=[]
    previous=rt.initial_state
    for rec in line.history:
        state=rec.world_state.state
        deltas.append({k:[previous[k],state[k]] for k in rt.initial_state
                       if k in previous and k in state and previous[k]!=state[k]})
        previous=state
    return dict(spending=spending, delays=delays, deltas=deltas, quiet=sorted(quiet),
                targets=[rt.payoffs.get(n) for n in compiler.names] if rt else [])
