"""Local YAML template commands. No files written to historical directories."""
import argparse
from pathlib import Path
import shutil
import sys

from megumi_studio.desktop.paths import worlds_dir
from megumi_studio.services.simulate import ROOT,load,simulate
from megumi.schemas import Key
from pydantic import TypeAdapter
import yaml


def main(argv=None):
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('new-template').add_argument('name')
    commands.add_parser('validate').add_argument('directory',type=Path)
    run=commands.add_parser('simulate')
    run.add_argument('directory',type=Path)
    run.add_argument('--paths',type=int,default=1024)
    run.add_argument('--seed',type=int,default=20261215)
    run.add_argument('--device',choices=['auto','cpu','cuda'],default='auto')
    run.add_argument('--out',type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command=='new-template':
            dest=worlds_dir()/TypeAdapter(Key).validate_python(args.name)
            dest.mkdir()
            for f in ('scenario.yaml','ui.yaml'):
                shutil.copyfile(ROOT/'megumi_prototype'/f,dest/f)
            print(dest)
            return
        s,u=load(args.directory)
        if args.command=='validate':
            print('OK',args.directory)
            return
        from megumi_run_tools import new_run
        out=args.out.resolve() if args.out else new_run('studio')/'artifacts'/'SimulationBundle.json'
        if any(out.is_relative_to(ROOT.parent/d) for d in ('results','reruns')) or out.suffix!='.json':
            parser.error('Choose a .json file outside results/ and reruns/')
        b=simulate(s,u,args.paths,args.seed,device=args.device)
        out.write_text(b.model_dump_json(indent=2),encoding='utf8')
        print(out,b.device,b.paths)
    except (ValueError, OSError, yaml.YAMLError,RecursionError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
