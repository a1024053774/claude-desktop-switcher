"""Three-way metadata synchronization. Transcript IDs and JSONL files are immutable here."""
from dataclasses import dataclass, field
from pathlib import Path
import json
import os
import re
import tempfile
import uuid


class DesktopError(RuntimeError):
    pass


def private_dir(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)
    return path


def atomic_write(path, data):
    path = Path(path)
    private_dir(path.parent)
    fd, tmp = tempfile.mkstemp(prefix='.write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(path, value):
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


def read_sessions(folder):
    folder = Path(folder)
    if folder.is_symlink():
        raise DesktopError('Session directory is a symlink; select a real account directory.')
    result = {}
    for path in sorted(folder.glob('local_*.json')):
        if path.is_symlink():
            raise DesktopError('Session symlinks are not supported.')
        value = json.loads(path.read_bytes())
        if not isinstance(value, dict) or value.get('sessionId') != path.stem:
            raise DesktopError(f'Session ID does not match filename: {path.name}')
        if not re.fullmatch(r'local_[0-9a-fA-F-]{36}', path.stem):
            raise DesktopError(f'Invalid session filename: {path.name}')
        uuid.UUID(value.get('cliSessionId', ''))
        result[path.name] = value
    return result


@dataclass
class SyncPlan:
    left: Path
    right: Path
    state: Path
    before_left: dict
    before_right: dict
    baseline: dict
    selected: dict
    conflicts: list
    histories: dict = field(default_factory=dict)
    projects: Path | None = None


def plan_sync(left, right, state):
    left, right, state = Path(left).absolute(), Path(right).absolute(), Path(state)
    if left.resolve() == right.resolve():
        raise DesktopError('Choose two different account directories.')
    a, b = read_sessions(left), read_sessions(right)
    basefile = state / 'baseline.json'
    base = json.loads(basefile.read_bytes()) if basefile.exists() else {}
    pair = [str(left), str(right)]
    if base and base.get('pair') != pair:
        raise DesktopError('This sync state belongs to a different directory pair.')
    baseline = base.get('sessions', {})
    chosen, conflicts = {}, []
    for name in sorted(a.keys() | b.keys()):
        x, y, previous = a.get(name), b.get(name), baseline.get(name)
        if x is None:
            chosen[name] = y  # Deletions never propagate.
        elif y is None or x == y:
            chosen[name] = x
        elif x == previous:
            chosen[name] = y
        elif y == previous:
            chosen[name] = x
        else:
            conflicts.append(name)
    return SyncPlan(left, right, state, a, b, base, chosen, conflicts)


def apply_sync(plan, choices=None):
    choices = choices or {}
    if set(choices) - set(plan.conflicts):
        raise DesktopError('Decision does not belong to this conflict preview.')
    if any(choices.get(name) not in ('left', 'right') for name in plan.conflicts):
        raise DesktopError('Unresolved conflicts; no files have been changed.')
    if read_sessions(plan.left) != plan.before_left or read_sessions(plan.right) != plan.before_right:
        raise DesktopError('Sessions changed after preview. Refresh before applying.')
    basefile = plan.state/'baseline.json'
    now = json.loads(basefile.read_bytes()) if basefile.exists() else {}
    if now != plan.baseline:
        raise DesktopError('Sync baseline changed after preview. Refresh before applying.')
    for name, history in plan.histories.items():
        for side, record in [('left',plan.before_left[name]),('right',plan.before_right[name])]:
            if transcript_preview(record,plan.projects)!=history[side]:
                raise DesktopError('Conversation history changed after preview. Refresh before applying.')
    selected = dict(plan.selected)
    for name in plan.conflicts:
        selected[name] = (plan.before_left if choices[name]=='left' else plan.before_right)[name]
    changes = [(side, root/name, value) for side, root, old in
               [('left', plan.left, plan.before_left), ('right', plan.right, plan.before_right)]
               for name, value in selected.items() if old.get(name) != value]
    backup = private_dir(plan.state/'backups'/str(uuid.uuid4()))
    # Store every displaced byte before the first live write.
    for side, path, value in changes:
        if path.exists():
            atomic_write(backup/side/path.name, path.read_bytes())
    write_json(backup/'manifest.json', {'left':str(plan.left),'right':str(plan.right),
                                      'changes':[{'side':s,'name':p.name,'existed':p.exists()} for s,p,_ in changes]})
    try:
        for _, path, value in changes:
            write_json(path, value)
        write_json(basefile, {'pair':[str(plan.left),str(plan.right)],'sessions':selected})
    except OSError as error:
        # Restore displaced bytes, and remove only files created by this operation.
        failures=[]
        for side,path,_ in changes:
            original=backup/side/path.name
            try:
                if original.exists():
                    atomic_write(path,original.read_bytes())
                elif path.exists():
                    path.unlink()
            except OSError as rollback_error:
                failures.append(f'{path.name}: {rollback_error}')
        if failures:
            raise DesktopError(f'Sync failed; rollback incomplete. Recover from {backup}. '+ '; '.join(failures)) from error
        raise DesktopError(f'Sync failed; original session files restored. Backup: {backup}') from error
    return {'status':'PASS','written':len(changes),'backup':str(backup)}


def transcript_preview(record, projects=None):
    projects = Path(projects or Path.home()/'.claude/projects')
    cid = str(uuid.UUID(record['cliSessionId']))
    paths = list(projects.glob(f'*/{cid}.jsonl'))
    if len(paths) != 1:
        return {'status':'missing' if not paths else 'ambiguous','turns':[]}
    path = paths[0]
    turns = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if row.get('type') not in ('user','assistant'):
                continue
            message = row.get('message', {})
            content = message.get('content', '')
            if isinstance(content, list):
                content = '\n'.join(x.get('text','') for x in content if x.get('type')=='text')
            if content:
                turns.append({'role':row['type'],'timestamp':row.get('timestamp'),'text':str(content)[:6000]})
                turns = turns[-6:]
    return {'status':'found','path':str(path),'turns':turns,'mtimeNs':path.stat().st_mtime_ns,'size':path.stat().st_size}


def conflict_report(plan, projects=None):
    result = []
    for name in plan.conflicts:
        left, right = plan.before_left[name], plan.before_right[name]
        fields = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
        item = {'name':name,'sameTranscript':left['cliSessionId']==right['cliSessionId'],
                'changedFields':fields,'left':left,'right':right}
        if projects is not None:
            item['leftHistory']=transcript_preview(left, projects)
            item['rightHistory']=transcript_preview(right, projects)
            plan.projects=Path(projects)
            plan.histories[name]={'left':item['leftHistory'],'right':item['rightHistory']}
        result.append(item)
    return {'status':'CONFLICT' if result else 'READY','conflicts':result,
            'sessions':len(plan.selected)+len(plan.conflicts)}
