"""Reproducible local desktop operations. Live mutations require Claude to be closed."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
from . import desktop_auth as auth
from .desktop_sessions import DesktopError, plan_sync, apply_sync, conflict_report


def main():
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest='command',required=True)
    for name in ('capture','restore','list'):
        p=commands.add_parser(name)
        p.add_argument('--profile',type=Path,default=auth.PROFILE)
        p.add_argument('--state',type=Path,default=auth.STATE)
        if name=='capture':
            p.add_argument('--org',required=True);p.add_argument('--label',required=True)
        if name=='restore':p.add_argument('--account',required=True)
    p=commands.add_parser('sync')
    p.add_argument('--left',type=Path,required=True);p.add_argument('--right',type=Path,required=True)
    p.add_argument('--state',type=Path,required=True);p.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    try:
        with auth.locked(args.state):
            if args.command=='capture':result=auth.capture(args.profile,args.state,args.org,args.label)
            elif args.command=='restore':result=auth.restore(args.profile,args.state,args.account)
            elif args.command=='list':result=auth.profiles(args.state)
            else:
                for root in (args.left,args.right):
                    if root.resolve().is_relative_to(auth.PROFILE.resolve()):auth.stopped()
                plan=plan_sync(args.left,args.right,args.state)
                result=conflict_report(plan)
                if plan.conflicts:
                    print(json.dumps(result,ensure_ascii=False));return 2
                if args.apply:result=apply_sync(plan)
        print(json.dumps(result,ensure_ascii=False));return 0
    except (DesktopError,OSError,ValueError,KeyError,sqlite3.Error) as error:
        print(f'Operation stopped: {error}',file=sys.stderr);return 1


if __name__=='__main__':
    raise SystemExit(main())
