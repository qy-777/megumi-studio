"""Data-first author checks without a server or desktop installation."""
import argparse
import json
import sys
from pathlib import Path


from megumi.kernel import sandbox
from megumi.kernel.guards import audit_bindings, llm_fix_pack
from megumi.replay.bundle import history_fingerprint, replay_bundle, import_bundle
from megumi.policies.seats import ScriptSeat
from megumi.runtime.session import Session
from megumi_studio.registry import load, folder_for, world_name
from megumi.runtime.capabilities import wiring


def verify(args):
    # Refuse arbitrary imports before any bindings are constructed.
    if not args.trusted_local:
        import os
        os.environ[sandbox.SANDBOX_ENV]='1'
    s,b,ops,cfg=load(args.world)
    contract=audit_bindings(b)
    report=dict(ok=not contract['violations'],world=world_name(folder_for(args.world)),
                config_hash=cfg,physics_hash=b.meta['physics_hash'],
                steps=b.rounds,resource_axes=b.meta['resource_names'],
                wiring=wiring(s,{'engine':dict.fromkeys(b.meta['declared_slots'])}),
                fixes=[llm_fix_pack(v) for v in contract['violations']])
    if not report['ok'] or args.command=='validate':
        return report
    game=Session(b,{i:ScriptSeat() for i in b.actors},args.seed,ops)
    list(game.events(auto=True))
    if game.state!='FINISHED':
        raise ValueError('incomplete trial')
    raw=game.report(report['world'],cfg)['bundle']
    restored=replay_bundle(import_bundle(raw),b,config_hash=cfg,interventions=ops)
    fp=history_fingerprint(restored)
    if fp!=history_fingerprint(game.line.history):
        raise ValueError('replay mismatch')
    return dict(**report,replay_verified=True,fingerprint=fp,settled=len(restored))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['validate','smoke'])
    parser.add_argument('world')
    parser.add_argument('--seed',type=int,default=20261215)
    parser.add_argument('--trusted-local',action='store_true')
    args=parser.parse_args()
    try:
        report=verify(args)
    except Exception as exc:
        from pydantic import ValidationError
        if isinstance(exc,ValidationError):
            fixes=[{'field_path':'.'.join(map(str,v['loc'])),'error_code':v['type'],
                    'violated_invariant':v['msg']} for v in exc.errors(include_input=False)]
        else:
            fixes=[{'error_code':type(exc).__name__,'violated_invariant':str(exc)[:500]}]
        report=dict(ok=False,fixes=fixes)
    print(json.dumps(report,ensure_ascii=True,allow_nan=False,indent=2))
    return 0 if report['ok'] else 1


if __name__=='__main__':
    sys.exit(main())
