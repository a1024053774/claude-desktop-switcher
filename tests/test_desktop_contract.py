"""Public CLI contract: no personal profiles or network calls."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


SID = 'local_00000000-0000-4000-8000-000000000001'
CID = '00000000-0000-4000-8000-000000000002'


def run(*args, env=None):
    return subprocess.run([sys.executable, '-m', 'claude_switcher.desktop_cli', *map(str, args)], capture_output=True, text=True, env=env)


def put(folder, title, sid=SID):
    folder.mkdir(parents=True, exist_ok=True)
    value = dict(sessionId=sid, cliSessionId=CID, title=title, cwd='/tmp/example', lastActivityAt=123)
    (folder / (sid + '.json')).write_text(json.dumps(value))
    return value


def test_sync_public_cli(tmp_path):
    left, right, state = [tmp_path / name for name in ('left', 'right', 'state')]
    right.mkdir()
    original = put(left, 'original')
    (left / 'scheduled-tasks.json').write_text('{"must":"stay local"}')
    args = ('sync', '--left', left, '--right', right, '--state', state)
    first = run(*args, '--apply')
    assert first.returncode == 0, first.stderr
    assert json.loads((right / (SID+'.json')).read_text()) == original
    assert not (right/'scheduled-tasks.json').exists()
    put(right, 'continued on right')
    assert run(*args, '--apply').returncode == 0
    assert json.loads((left/(SID+'.json')).read_text())['title'] == 'continued on right'
    put(left, 'left edit'); put(right, 'right edit')
    conflict = run(*args, '--apply')
    assert conflict.returncode == 2
    report = json.loads(conflict.stdout)
    assert report['conflicts'][0]['sameTranscript'] is True
    assert report['conflicts'][0]['left']['title'] == 'left edit'
    assert report['conflicts'][0]['right']['title'] == 'right edit'
    assert json.loads((left/(SID+'.json')).read_text())['title'] == 'left edit'
    assert json.loads((right/(SID+'.json')).read_text())['title'] == 'right edit'
    # CLI deliberately cannot silently resolve a preview: native UI owns that decision.
    assert list((state/'backups').rglob(SID+'.json'))


def test_invalid_session_fails_before_any_copy(tmp_path):
    left, right, state = [tmp_path / n for n in ('left','right','state')]
    right.mkdir(); put(left, 'valid')
    (left/'local_invalid.json').write_text('{bad')
    result = run('sync','--left',left,'--right',right,'--state',state,'--apply')
    assert result.returncode != 0
    assert not list(right.iterdir())


def test_auth_snapshot_restores_only_auth_and_preserves_settings(tmp_path):
    profile=tmp_path/'Claude'; profile.mkdir(); vault=tmp_path/'vault'
    config=profile/'config.json'
    config.write_text(json.dumps({'lastKnownAccountUuid':'00000000-0000-4000-8000-000000000003', 'oauth:tokenCacheV2':'opaque-encrypted-a','locale':'zh'}))
    with sqlite3.connect(profile/'Cookies') as db:
        db.execute('create table cookies(host_key text, name text, value text, encrypted_value blob, path text, unique(host_key,name,path))')
        db.execute('insert into cookies values(?,?,?,?,?)',('.claude.ai','sessionKey','',b'encrypted-a','/'))
        db.execute('insert into cookies values(?,?,?,?,?)',('.claude.ai','theme','',b'dark','/'))
    cli_claude=tmp_path/'.claude.json';cli_claude.write_text('{"sentinel":"keep-claude-cli"}')
    cli_codex=tmp_path/'.codex/auth.json';cli_codex.parent.mkdir();cli_codex.write_text('{"sentinel":"keep-codex-cli"}')
    before_cli=(cli_claude.read_bytes(),cli_codex.read_bytes())
    isolated_home=dict(os.environ,HOME=str(tmp_path))
    org='00000000-0000-4000-8000-000000000004'
    result=run('capture','--profile',profile,'--state',vault,'--label','Account A','--org',org,env=isolated_home)
    assert result.returncode==0,result.stderr
    account=json.loads(result.stdout)['id']
    config.write_text(json.dumps({'lastKnownAccountUuid':'other','oauth:tokenCacheV2':'opaque-b','locale':'en'}))
    with sqlite3.connect(profile/'Cookies') as db:
        db.execute("update cookies set encrypted_value=? where name='sessionKey'",(b'encrypted-b',))
    result=run('restore','--profile',profile,'--state',vault,'--account',account,env=isolated_home)
    assert result.returncode==0,result.stderr
    assert (cli_claude.read_bytes(),cli_codex.read_bytes())==before_cli
    restored=json.loads(config.read_text())
    assert restored['locale']=='en'
    assert restored['oauth:tokenCacheV2']=='opaque-encrypted-a'
    with sqlite3.connect(profile/'Cookies') as db:
        assert db.execute("select encrypted_value from cookies where name='sessionKey'").fetchone()[0]==b'encrypted-a'
        assert db.execute("select encrypted_value from cookies where name='theme'").fetchone()[0]==b'dark'
    assert oct((vault/'profiles'/f'{account}.json').stat().st_mode & 0o777)=='0o600'


def test_preview_decision_stale_and_preserves_losing_version(tmp_path):
    # Isolated failure modes: stale preview, unresolved decision, lost loser, changed IDs.
    from claude_switcher.desktop_sessions import plan_sync, apply_sync, DesktopError
    import pytest
    left,right,state=[tmp_path/n for n in ('left','right','state')]
    a=put(left,'left title');b=put(right,'right title')
    plan=plan_sync(left,right,state)
    with pytest.raises(DesktopError,match='Unresolved'):
        apply_sync(plan)
    put(right,'changed while preview open')
    with pytest.raises(DesktopError,match='changed after preview'):
        apply_sync(plan,{SID+'.json':'left'})
    plan=plan_sync(left,right,state)
    result=apply_sync(plan,{SID+'.json':'left'})
    assert json.loads((right/(SID+'.json')).read_text())==a
    losing=Path(result['backup'])/'right'/(SID+'.json')
    assert json.loads(losing.read_text())['title']=='changed while preview open'
    assert json.loads((right/(SID+'.json')).read_text())['cliSessionId']==CID


def test_transcript_preview_uses_input_not_fixed_output(tmp_path):
    from claude_switcher.desktop_sessions import transcript_preview
    import uuid
    first,second=str(uuid.uuid4()),str(uuid.uuid4())
    project=tmp_path/'project';project.mkdir()
    for cid,word in ((first,'sentinel alpha'),(second,'unseen beta')):
        (project/(cid+'.jsonl')).write_text(json.dumps({'type':'user','message':{'content':word}})+'\n')
    assert transcript_preview({'cliSessionId':first},tmp_path)['turns'][0]['text']=='sentinel alpha'
    assert transcript_preview({'cliSessionId':second},tmp_path)['turns'][0]['text']=='unseen beta'
    assert transcript_preview({'cliSessionId':str(uuid.uuid4())},tmp_path)['status']=='missing'


def test_transcript_chinese_with_ascii_process_locale(tmp_path):
    project=tmp_path/'project';project.mkdir()
    (project/(CID+'.jsonl')).write_bytes((json.dumps({'type':'assistant','message':{'content':'跨账号续聊成功'}},ensure_ascii=False)+'\n').encode('utf-8'))
    code='from claude_switcher.desktop_sessions import transcript_preview; import json,sys; print(json.dumps(transcript_preview({"cliSessionId":sys.argv[1]},sys.argv[2])))'
    env=dict(os.environ,LC_ALL='C',LC_CTYPE='C',PYTHONUTF8='0',PYTHONCOERCECLOCALE='0')
    result=subprocess.run([sys.executable,'-c',code,CID,str(tmp_path)],env=env,capture_output=True)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)["turns"][0]["text"]=="跨账号续聊成功"


def test_changed_displayed_history_rejects_choice(tmp_path):
    from claude_switcher.desktop_sessions import plan_sync, conflict_report, apply_sync, DesktopError
    import pytest
    left,right,state=[tmp_path/n for n in ('left','right','state')]
    put(left,'left');put(right,'right')
    projects=tmp_path/'projects';project=projects/'example';project.mkdir(parents=True)
    transcript=project/(CID+'.jsonl')
    transcript.write_text(json.dumps({'type':'user','message':{'content':'before preview'}})+'\n',encoding='utf-8')
    plan=plan_sync(left,right,state)
    conflict_report(plan,projects)
    transcript.write_text(json.dumps({'type':'user','message':{'content':'after preview'}})+'\n',encoding='utf-8')
    with pytest.raises(DesktopError,match='history changed'):
        apply_sync(plan,{SID+'.json':'left'})
    assert json.loads((right/(SID+'.json')).read_bytes())['title']=='right'


def test_mid_write_failure_rolls_back_pair(tmp_path,monkeypatch):
    from claude_switcher import desktop_sessions as sessions
    import pytest
    left,right,state=[tmp_path/n for n in ('left','right','state')]
    right.mkdir();put(left,'one');put(left,'two','local_00000000-0000-4000-8000-000000000003')
    plan=sessions.plan_sync(left,right,state)
    original=sessions.write_json;calls=0
    def fail_second_live(path,value):
        nonlocal calls
        if Path(path).parent==right:
            calls+=1
            if calls==2:raise OSError('injected full disk')
        return original(path,value)
    monkeypatch.setattr(sessions,'write_json',fail_second_live)
    with pytest.raises((OSError,sessions.DesktopError)):
        sessions.apply_sync(plan)
    assert not list(right.glob('local_*.json'))
    assert len(list(left.glob('local_*.json')))==2
    assert not (state/'baseline.json').exists()


def test_process_probe_has_a_bounded_wait(monkeypatch):
    from claude_switcher import desktop_auth
    from types import SimpleNamespace
    def check_run(*args, **kwargs):
        assert 0 < kwargs.get('timeout',0) <= 5
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(desktop_auth.subprocess,'run',check_run)
    assert desktop_auth.is_running() is False


def test_desktop_launch_uses_nonblocking_workspace_api(monkeypatch):
    from claude_switcher import desktop_app
    callbacks=[]
    class Workspace:
        def openApplicationAtURL_configuration_completionHandler_(self,url,config,callback):
            callbacks.append(callback)
    class WorkspaceClass:
        @staticmethod
        def sharedWorkspace():return Workspace()
    monkeypatch.setattr(desktop_app,'NSWorkspace',WorkspaceClass)
    monkeypatch.setattr(desktop_app,'_on_main_thread',lambda action:action())
    finished=[]
    desktop_app.launch_claude(lambda error: finished.append(error))
    assert finished==[]
    callbacks[0](object(),None)
    assert finished==[None]


def test_launch_timeout_completes_once_and_ignores_late_os_callback(monkeypatch):
    from claude_switcher import desktop_app
    timers=[];callbacks=[];finished=[]
    class Timer:
        def __init__(self,callback,interval):
            self.callback=callback;self.interval=interval;self.stopped=False;timers.append(self)
        def invalidate(self):self.stopped=True
    class Workspace:
        def openApplicationAtURL_configuration_completionHandler_(self,url,config,callback):callbacks.append(callback)
    class WorkspaceClass:
        @staticmethod
        def sharedWorkspace():return Workspace()
    class TimerClass:
        @staticmethod
        def scheduledTimerWithTimeInterval_repeats_block_(interval,repeats,callback):
            assert repeats is False
            return Timer(callback,interval)
    monkeypatch.setattr(desktop_app,'NSTimer',TimerClass)
    monkeypatch.setattr(desktop_app,'NSWorkspace',WorkspaceClass)
    monkeypatch.setattr(desktop_app,'_on_main_thread',lambda action:action())
    desktop_app.launch_claude(finished.append)
    assert len(timers)==1
    assert timers[0].interval==20
    timers[0].callback(timers[0])
    assert len(finished)==1 and '超时' in finished[0]
    callbacks[0](object(),None)
    assert len(finished)==1 and timers[0].stopped


def test_real_native_timer_does_not_fire_immediately(monkeypatch):
    from claude_switcher import desktop_app
    from Foundation import NSRunLoop,NSDate
    callbacks=[];finished=[]
    class Workspace:
        def openApplicationAtURL_configuration_completionHandler_(self,url,config,callback):callbacks.append(callback)
    class WorkspaceClass:
        @staticmethod
        def sharedWorkspace():return Workspace()
    monkeypatch.setattr(desktop_app,'NSWorkspace',WorkspaceClass)
    monkeypatch.setattr(desktop_app,'_on_main_thread',lambda action:action())
    desktop_app.launch_claude(finished.append)
    try:
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.1))
        assert finished==[]
    finally:
        callbacks[0](object(),None)
    assert finished==[None]
