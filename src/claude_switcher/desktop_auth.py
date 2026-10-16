"""Same-Mac desktop login snapshots; encrypted payloads remain opaque."""
from contextlib import contextmanager
import base64
import fcntl
import json
import os
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import uuid

from .desktop_sessions import DesktopError, private_dir, write_json

PROFILE = Path.home()/'Library/Application Support/Claude'
STATE = Path.home()/'Library/Application Support/Claude Desktop Switcher'
AUTH_KEYS = ('lastKnownAccountUuid','oauth:tokenCache','oauth:tokenCacheV2')
AUTH_WHERE = "host_key in ('claude.ai','.claude.ai') and (name like 'sessionKey%' or name in ('lastActiveOrg','routingHint','activitySessionId'))"


def is_running():
    try:
        r=subprocess.run(['pgrep','-f','^/Applications/Claude.app/Contents/MacOS/Claude'],capture_output=True,timeout=3)
    except subprocess.TimeoutExpired as error:
        raise DesktopError('Desktop process check timed out; no account files were changed.') from error
    if r.returncode not in (0,1):
        raise DesktopError('Cannot determine whether Claude is running.')
    return r.returncode==0


def stopped(profile=PROFILE):
    if Path(profile).resolve()==PROFILE.resolve() and is_running():
        raise DesktopError('Quit Claude before changing or capturing its login state.')


@contextmanager
def locked(state=STATE):
    private_dir(state)
    fd = os.open(Path(state)/'operation.lock', os.O_CREAT|os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise DesktopError('Another desktop operation is in progress.') from None
        yield
    finally:
        os.close(fd)


def app_version(profile):
    with open('/Applications/Claude.app/Contents/Info.plist','rb') as f:
        return plistlib.load(f)['CFBundleShortVersionString']


def config(profile):
    value=json.loads((Path(profile)/'config.json').read_bytes())
    if not isinstance(value,dict):
        raise DesktopError('Invalid Claude configuration.')
    return value


def profiles(state=STATE):
    result=[]
    for path in sorted((Path(state)/'profiles').glob('*.json')):
        data=json.loads(path.read_bytes())
        result.append({k:data[k] for k in ('id','account','org','label','version')})
    return result


def snapshot(profile, org, label):
    profile=Path(profile); stopped(profile)
    cfg=config(profile)
    account=str(uuid.UUID(cfg.get('lastKnownAccountUuid','')))
    org=str(uuid.UUID(org))
    db=sqlite3.connect(f'file:{profile / "Cookies"}?mode=ro', uri=True)
    try:
        columns=[row[1] for row in db.execute('pragma table_info(cookies)')]
        records=[dict(zip(columns,row)) for row in db.execute('select * from cookies where '+AUTH_WHERE)]
    finally:
        db.close()
    if not any(row['name'] in ('sessionKey','sessionKeyV2','sessionKeyV3') and row['encrypted_value'] for row in records):
        raise DesktopError('No desktop login cookie found. Sign in before saving this account.')
    for row in records:
        if row['value']:
            raise DesktopError('Unencrypted login cookies are unsupported; nothing was saved.')
        row['encrypted_value'] = base64.b64encode(row['encrypted_value']).decode()
    return {'id':account+'_'+org,'account':account,'org':org,'label':label,
            'version':app_version(profile),'columns':columns,'cookies':records,
            'config':{k:cfg[k] for k in AUTH_KEYS if k in cfg}}


def capture(profile=PROFILE, state=STATE, org=None, label=None):
    data=snapshot(profile,org,label)
    dest=Path(state)/'profiles'/(data['id']+'.json')
    if dest.exists():
        write_json(Path(state)/'backups'/str(uuid.uuid4())/'profile.json',json.loads(dest.read_bytes()))
    write_json(dest,data)
    return {k:data[k] for k in ('id','account','org','label','version')}


def load_profile(state, identity):
    # IDs are two UUIDs; no user-controlled path components are accepted.
    parts=identity.split('_')
    if len(parts)!=2 or any(str(uuid.UUID(p))!=p for p in parts):
        raise DesktopError('Invalid saved profile ID.')
    data=json.loads((Path(state)/'profiles'/(identity+'.json')).read_bytes())
    if data['id']!=identity or data['account']!=parts[0] or data['org']!=parts[1]:
        raise DesktopError('Saved profile identity mismatch.')
    return data


def restore(profile=PROFILE,state=STATE,identity=None):
    profile=Path(profile); stopped(profile)
    data=load_profile(state,identity)
    if data['version']!=app_version(profile):
        raise DesktopError('Claude version changed. Sign in and save this profile again before restoring it.')
    cfg=config(profile)
    db=sqlite3.connect(profile/'Cookies')
    try:
        cols=[r[1] for r in db.execute('pragma table_info(cookies)')]
        if cols!=data['columns']:
            raise DesktopError('Cookie schema changed; re-save this account.')
        # Back up both resources before writing either one.
        backup=private_dir(Path(state)/'backups'/str(uuid.uuid4()))
        oldcookies=[dict(zip(cols,row)) for row in db.execute('select * from cookies where '+AUTH_WHERE)]
        oldconfig={k:cfg[k] for k in AUTH_KEYS if k in cfg}
        encoded=[]
        for row in oldcookies:
            copy=dict(row);copy['encrypted_value']=base64.b64encode(copy['encrypted_value']).decode();encoded.append(copy)
        write_json(backup/'auth-before.json',{'config':oldconfig,'columns':cols,'cookies':encoded})
        newcfg=dict(cfg)
        for key in AUTH_KEYS:
            newcfg.pop(key,None)
            if key in data['config']:newcfg[key]=data['config'][key]
        rows=[]
        for saved in data['cookies']:
            row=dict(saved)
            if row['host_key'] not in ('claude.ai','.claude.ai') or row['value']:
                raise DesktopError('Invalid saved cookie record.')
            row['encrypted_value']=base64.b64decode(row['encrypted_value'],validate=True)
            rows.append([row[k] for k in cols])
        insert='insert into cookies ('+','.join('"'+k+'"' for k in cols)+') values ('+','.join('?' for _ in cols)+')'
        # SQLite rolls back on write failure; restore config if the DB commit fails.
        try:
            with db:
                db.execute('delete from cookies where '+AUTH_WHERE)
                db.executemany(insert,rows)
                write_json(profile/'config.json',newcfg)
        except (OSError,sqlite3.Error):
            write_json(profile/'config.json',cfg)
            raise
    finally:
        db.close()
    return {'status':'RESTORED','id':identity,'backup':str(backup),
            'verification':'Open Claude and check the signed-in account.'}


def prepare_login(profile=PROFILE):
    """Caller must capture the current profile before invoking this operation."""
    profile=Path(profile);stopped(profile)
    cfg=config(profile)
    for key in AUTH_KEYS:cfg.pop(key,None)
    with sqlite3.connect(profile/'Cookies') as db:
        db.execute('delete from cookies where '+AUTH_WHERE)
        write_json(profile/'config.json',cfg)
