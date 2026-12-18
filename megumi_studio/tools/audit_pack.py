"""Small, independently reproducible cross-review packet."""
import ast
import argparse
import subprocess
import sys
from pathlib import Path

import megumi
ROOT=Path.cwd()
SDK=Path(megumi.__file__).parent
FROZEN=['vendor', 'requirements-sdk.txt', 'megumi_studio/web/action_menu.js']
TESTS={
 'deadline':'test_kernel_deadline',
 'declarative fallback':'test_world_without_labels',
 'sandbox':'test_sandbox_refuses_external_python_limits_and_timeout',
 'data-only replay':'test_replay_data_only',
 'private seats, credentials and repair':'test_mixed_private_retry',
 'CRN prefix':'test_counterfactual_locks_crn_and_is_byte_stable',
 'telemetry':'test_misreading_labels_and_effort_shares_are_exact',
 'stream and batch':'test_seat_stream_and_batch',
 'UI schema':'test_ui_protocol_validation_api_and_llm_fix',
 'hot reload':'test_load_hooks_by_path_and_hot_reload'}


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT,encoding='utf8',errors='replace').strip()


def skeleton(path):
    for node in ast.parse(path.read_text('utf8')).body:
        if isinstance(node,ast.ClassDef):
            yield 'class '+node.name
            members=node.body
        else:
            members=[node]
        for f in members:
            if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef)):
                args=[a.arg for a in f.args.posonlyargs+f.args.args+f.args.kwonlyargs if a.arg!='self']
                if f.args.vararg:
                    args.append('*'+f.args.vararg.arg)
                if f.args.kwarg:
                    args.append('**'+f.args.kwarg.arg)
                yield (' ' if f!=node else '')+f.name+'('+','.join(args)+')'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path)
    dest=parser.parse_args().output
    if dest is None:
        from megumi_run_tools import new_run
        dest = new_run('studio')/'artifacts'/'audit_pack.md'
    dest=dest.resolve()
    if dest.name!='audit_pack.md' or any(dest.is_relative_to(ROOT/d) for d in FROZEN[:-1]):
        parser.error('choose an audit_pack.md outside frozen directories')
    command=[sys.executable,'-m','pytest','-v','tests/test_productization.py',
             'tests/test_seats.py','tests/test_engine_integration.py','-k',' or '.join(TESTS.values())]
    run=subprocess.run(command,cwd=ROOT,capture_output=True,encoding='utf8',errors='replace')
    frozen=git('status','--porcelain','--',*FROZEN)
    lines=['# Studio audit '+git('rev-parse','--short','HEAD'),
           'Frozen directories: '+(frozen or 'CLEAN'),'## git diff --stat','```',
           git('diff','--stat','HEAD')[:3000],'```','## pytest -v','|Invariant|Test|Status|','|---|---|---|']
    ok=not frozen and run.returncode==0
    for key,name in TESTS.items():
        status=next((l.split('::'+name+' ')[1].split()[0] for l in run.stdout.splitlines()
                     if '::'+name+' ' in l),'MISSING')
        lines.append(f'|{key}|{name}|{status}|')
        ok &= status=='PASSED'
    lines+=['## SDK artifact', (ROOT/'requirements-sdk.txt').read_text('utf8').strip()]
    lines+=['## AST signatures (parameter names)','~~~']
    for p in sorted((SDK/'kernel').glob('*.py'))+[SDK/'policies/seats.py']:
        lines+=['# '+p.name,*skeleton(p)]
    data=('\n'.join(lines)+'\n~~~\n').encode()
    if len(data)>30000:
        raise ValueError('audit packet exceeds 30 KB')
    dest.write_bytes(data)
    print(dest,len(data))
    return int(not ok)


if __name__=='__main__':
    sys.exit(main())
