"""Run the real native conflict chooser against private, disposable sentinel fixtures."""
import argparse
import json
from pathlib import Path
import uuid
import rumps
from AppKit import NSApplication
from claude_switcher.desktop_sessions import write_json, plan_sync, conflict_report, apply_sync
from claude_switcher.desktop_app import choose_conflict

parser=argparse.ArgumentParser()
parser.add_argument('--expected',choices=['left','right'],required=True)
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]/'work/native-preview'/str(uuid.uuid4())
left,right,projects=[root/name for name in ('left','right','projects')]
sid='local_'+str(uuid.uuid4())
fixtures={}
for side,directory,label in [('left',left,'LEFT-SENTINEL'),('right',right,'RIGHT-SENTINEL')]:
    cid=str(uuid.uuid4())
    fixture={'sessionId':sid,'cliSessionId':cid,'title':label,'cwd':'/tmp/preview-probe','lastActivityAt':1792140000000}
    fixtures[side]=fixture
    write_json(directory/(sid+'.json'),fixture)
    project=projects/label;project.mkdir(parents=True)
    (project/(cid+'.jsonl')).write_text(json.dumps({'type':'user','message':{'content':label+' 独立正文'}})+'\n',encoding='utf-8')
app=rumps.App('Conflict Preview Probe')
NSApplication.sharedApplication().setActivationPolicy_(0)
NSApplication.sharedApplication().finishLaunching()
plan=plan_sync(left,right,root/'state')
item=conflict_report(plan,projects)['conflicts'][0]
choice=choose_conflict(item['name'],item['left'],item['right'],'Account Left','Account Right',item['leftHistory'],item['rightHistory'])
if choice!=args.expected:
    write_json(root/'result.json',{'status':'INCOMPLETE','expected':args.expected,'choice':choice})
    raise SystemExit('Select the requested side to complete this probe. No sync was applied.')
result=apply_sync(plan,{item['name']:choice})
observed=[json.loads((directory/(sid+'.json')).read_bytes()) for directory in (left,right)]
assert observed==[fixtures[args.expected],fixtures[args.expected]]
assert list(Path(result['backup']).rglob('local_*.json'))
write_json(root/'result.json',{'status':'PASS','expected':args.expected,'result':result,'observed':observed})
print(root/'result.json')
