"""Native desktop account controls layered into the upstream menu-bar application."""
import json
import sqlite3
from types import SimpleNamespace
import objc
from pathlib import Path
import time
from datetime import datetime

import rumps
from AppKit import (NSAlert, NSApplication, NSRunningApplication, NSScrollView, NSTextView,
                    NSView, NSTextField, NSFont, NSWorkspace, NSWindow, NSButton,
                    NSWorkspaceOpenConfiguration, NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable, NSBackingStoreBuffered)
from Foundation import NSURL, NSObject, NSTimer

from claude_switcher.app import ClaudeSwitcherApp, _on_main_thread
from claude_switcher import desktop_auth as auth
from claude_switcher.desktop_sessions import (DesktopError, plan_sync, apply_sync,
                                              conflict_report, transcript_preview)


BUNDLE = 'com.anthropic.claudefordesktop'


def launch_claude(on_complete):
    # LaunchServices can leave its completion pending while Claude blocks on disk I/O.
    # End the UI wait without retrying, killing Claude, or changing the restored login.
    completed=False
    def finish(message):
        nonlocal completed
        if completed:return
        completed=True
        timer.invalidate()
        on_complete(message)
    timer=NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
        20,False,lambda _:finish('启动等待超时。登录状态已保留，请手动打开 Claude；不会自动重试。'))
    configuration=NSWorkspaceOpenConfiguration.configuration()
    configuration.setActivates_(True)
    def launched(application,error):
        message=str(error.localizedDescription()) if error is not None else None
        _on_main_thread(lambda:finish(message))
    NSWorkspace.sharedWorkspace().openApplicationAtURL_configuration_completionHandler_(
        NSURL.fileURLWithPath_('/Applications/Claude.app'),configuration,launched)


def quit_claude():
    apps=NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)
    for app in apps:
        if not app.terminate():
            raise DesktopError('Claude refused to quit. Finish its current work and try again.')
    deadline=time.monotonic()+20
    while auth.is_running():
        if time.monotonic()>deadline:
            raise DesktopError('Claude is still running. Close it manually; no account files were changed.')
        time.sleep(.1)
    auth.stopped()


def info(title, message):
    rumps.alert(title=title,message=message)


def preview_text(record, other, history):
    labels={'title':'标题','cwd':'工作目录','lastActivityAt':'最后活动','lastFocusedAt':'最后打开','isArchived':'已归档','permissionMode':'权限模式'}
    lines=[]
    for key,label in labels.items():
        value=record.get(key)
        if key in ('lastActivityAt','lastFocusedAt') and isinstance(value,(int,float)):
            value=datetime.fromtimestamp(value/1000).astimezone().isoformat(timespec='seconds')
        lines.append(f'{label}：{value}')
    lines.append('\n最近对话（最新在前，最多 6 条） · '+{'found':'已找到','missing':'未找到正文','ambiguous':'存在多个正文文件'}[history['status']])
    for turn in reversed(history['turns']):
        lines.append(f"\n{turn['role']} · {turn.get('timestamp') or ''}\n{turn['text']}")
    lines.append('\n其他差异字段')
    for key in sorted(record.keys()|other.keys()):
        if record.get(key)==other.get(key) or key in labels:continue
        value=record.get(key)
        if isinstance(value,(dict,list)):
            value=f'{type(value).__name__} · {len(value)} 项（结构或内容不同）'
        else:value=str(value)[:200]
        lines.append(f'{key}: {value}')
    lines.extend(['\n会话 ID：'+record['sessionId'],'正文 ID：'+record['cliSessionId']])
    return '\n'.join(lines)


def choose_conflict(name,left,right,left_label,right_label,left_history,right_history):
    alert=NSAlert.alloc().init()
    alert.setMessageText_('选择会话版本 · '+str(left.get('title') or name))
    shared=left['cliSessionId']==right['cliSessionId']
    alert.setInformativeText_('引用相同的会话正文 ID；请比较标题、归档和其他状态。' if shared else '正文 ID 不同；请比较两边最近的对话。')
    alert.addButtonWithTitle_('使用左侧')
    alert.addButtonWithTitle_('使用右侧')
    alert.addButtonWithTitle_('取消切号')
    view=NSView.alloc().initWithFrame_(((0,0),(960,520)))
    for x,record,other,label,history in [(0,left,right,left_label,left_history),(490,right,left,right_label,right_history)]:
        heading=NSTextField.labelWithString_(label)
        heading.setFrame_(((x,492),(470,25)))
        view.addSubview_(heading)
        scroll=NSScrollView.alloc().initWithFrame_(((x,0),(470,485)))
        scroll.setHasVerticalScroller_(True)
        text=NSTextView.alloc().initWithFrame_(((0,0),(450,485)))
        text.setEditable_(False)
        text.setFont_(NSFont.systemFontOfSize_(12))
        text.setString_(preview_text(record,other,history))
        text.setVerticallyResizable_(True)
        text.setHorizontallyResizable_(False)
        text.textContainer().setWidthTracksTextView_(True)
        scroll.setDocumentView_(text)
        view.addSubview_(scroll)
    alert.setAccessoryView_(view)
    NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    answer=alert.runModal()
    return {1000:'left',1001:'right'}.get(answer)


class AccountWindowController(NSObject):
    @objc.IBAction
    def switchAccount_(self,sender):
        self.owner._desktop_switch(SimpleNamespace(profile_id=self.accounts[sender.tag()]['id']))
        self.owner._show_accounts(None)

    @objc.IBAction
    def saveAccount_(self,sender):
        self.owner._desktop_save(sender)
        self.owner._show_accounts(None)

    @objc.IBAction
    def addAccount_(self,sender):
        self.owner._desktop_add(sender)

    @objc.IBAction
    def openBackups_(self,sender):
        self.owner._desktop_backups(sender)


class DesktopSwitcherApp(ClaudeSwitcherApp):
    def __init__(self):
        super().__init__()
        self._show_accounts(None)

    def _show_accounts(self,_):
        if hasattr(self,'account_window'):
            self.account_window.orderOut_(None)
        controller=AccountWindowController.alloc().init()
        controller.owner=self
        controller.accounts=auth.profiles()
        self.account_controller=controller
        height=300+len(controller.accounts)*65
        window=NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((0,0),(620,height)),NSWindowStyleMaskTitled|NSWindowStyleMaskClosable|NSWindowStyleMaskMiniaturizable,NSBackingStoreBuffered,False)
        window.setTitle_('Claude Desktop Switcher')
        window.setReleasedWhenClosed_(False)
        self.account_window=window
        view=window.contentView()
        def label(text,x,y,width=550,size=13):
            field=NSTextField.wrappingLabelWithString_(text)
            field.setFrame_(((x,y),(width,45)))
            field.setFont_(NSFont.systemFontOfSize_(size))
            view.addSubview_(field)
        def button(text,x,y,action,tag=0,width=130):
            b=NSButton.alloc().initWithFrame_(((x,y),(width,32)))
            b.setTitle_(text);b.setEnabled_(not self.desktop_busy);b.setBezelStyle_(1);b.setTarget_(controller);b.setAction_(action);b.setTag_(tag);view.addSubview_(b)
        label('桌面账号与对话',30,height-75,size=24)
        label('正在处理桌面账号，请稍候…' if self.desktop_busy else '切换时同步本机 Code 对话。请先结束桌面端正在运行的任务。CLI 登录独立管理。',30,height-120)
        current=auth.config(auth.PROFILE).get('lastKnownAccountUuid') if (auth.PROFILE/'config.json').exists() else None
        for index,account in enumerate(controller.accounts):
            y=height-180-index*65
            label(account['label']+(' · 当前账号' if account['account']==current else ''),30,y+5,width=380,size=16)
            button('切换到此账号',445,y+10,'switchAccount:',index,width=145)
        label('冲突会并排预览，覆盖前保留备份。登录过期时需重新登录并保存。',30,108)
        button('保存当前账号',25,75,'saveAccount:')
        button('添加账号',175,75,'addAccount:')
        button('查看备份',325,75,'openBackups:')
        label('CLI 账号与额度自动切换在菜单栏 ⇄ 中单独管理。',30,20)
        window.center();window.makeKeyAndOrderFront_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def _first_launch(self):
        # CLI import remains explicit; desktop use does not require a CLI installation.
        self.config_path=Path.home()/'.config/claude-desktop-switcher/cli-accounts.json'
        self.desktop_busy=False

    def _rebuild_menu(self):
        super()._rebuild_menu()
        section=rumps.MenuItem('Claude 桌面账号')
        section.add(rumps.MenuItem('打开账号管理…',callback=self._show_accounts))
        section.add(rumps.separator)
        try:
            saved=auth.profiles()
            current=auth.config(auth.PROFILE).get('lastKnownAccountUuid') if (auth.PROFILE/'config.json').exists() else None
            for account in saved:
                item=rumps.MenuItem(('● ' if account['account']==current else '○ ')+account['label'],callback=self._desktop_switch)
                item.profile_id=account['id']
                section.add(item)
        except (OSError,ValueError,KeyError) as error:
            section.add(rumps.MenuItem('无法读取桌面账号；请检查配置',callback=None))
        section.add(rumps.separator)
        section.add(rumps.MenuItem('保存当前桌面账号…',callback=self._desktop_save))
        section.add(rumps.MenuItem('添加另一个桌面账号…',callback=self._desktop_add))
        section.add(rumps.MenuItem('打开备份目录',callback=self._desktop_backups))
        self.menu.insert_before(next(iter(self.menu)),section)
        self.title='⇄'

    def _current(self):
        account=auth.config(auth.PROFILE).get('lastKnownAccountUuid')
        found=[p for p in auth.profiles() if p['account']==account]
        if len(found)!=1:
            raise DesktopError('请先保存当前桌面账号；多组织账号需要明确选择组织，当前版本不自动猜测。')
        return found[0]

    def _desktop_backups(self,_):
        auth.private_dir(auth.STATE/'backups')
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(auth.STATE/'backups')))

    def _desktop_save(self,_):
        response=rumps.Window('请输入账号显示名称。保存时会退出并重新打开 Claude。',title='保存桌面账号',default_text='',ok='保存',cancel='取消').run()
        if not response.clicked or not response.text.strip():return
        def action():
            account=auth.config(auth.PROFILE).get('lastKnownAccountUuid')
            root=auth.PROFILE/'claude-code-sessions'/str(account)
            dirs=[p for p in root.iterdir() if p.is_dir() and list(p.glob('local_*.json'))]
            if len(dirs)!=1:
                raise DesktopError('无法唯一确定当前组织。请先创建一个 Code 对话；多组织暂需使用 CLI 指定 --org。')
            quit_claude()
            auth.capture(org=dirs[0].name,label=response.text.strip())
        self._desktop_operation(action)

    def _desktop_add(self,_):
        if rumps.alert(title='添加桌面账号',message='会先保存当前登录，再清除本地登录状态并打开登录页。登录另一个账号、创建一个 Code 对话后，点击“保存当前桌面账号”。不要使用 Claude 的退出登录按钮。',ok='继续',cancel='取消')!=1:return
        def action():
            current=self._current()
            quit_claude()
            auth.capture(org=current['org'],label=current['label'])
            auth.prepare_login()
        self._desktop_operation(action)

    def _desktop_switch(self,sender):
        def action():
            current=self._current()
            target=auth.load_profile(auth.STATE,sender.profile_id)
            if target['id']==current['id']:return
            if target['version']!=auth.app_version(auth.PROFILE):
                raise DesktopError('Claude 版本已变化，请重新登录并保存目标账号。')
            # Stop writers before snapshot, preview, and conflict decisions.
            quit_claude()
            auth.capture(org=current['org'],label=current['label'])
            pair=sorted([current['id'],target['id']])
            entries={p['id']:p for p in (current,target)}
            left,right=[entries[key] for key in pair]
            root=auth.PROFILE/'claude-code-sessions'
            state=auth.STATE/'sync'/('__'.join(pair))
            plan=plan_sync(root/left['account']/left['org'],root/right['account']/right['org'],state)
            choices={}
            previews=conflict_report(plan,Path.home()/'.claude/projects')
            for item in previews['conflicts']:
                name=item['name']
                choice=choose_conflict(name,item['left'],item['right'],left['label'],right['label'],item['leftHistory'],item['rightHistory'])
                if choice is None:return
                choices[name]=choice
            apply_sync(plan,choices)
            auth.restore(identity=target['id'])
            rumps.notification('Claude 桌面切换','登录状态已恢复',f"已恢复 {target['label']}，请在 Claude 中确认登录成功。")
        self._desktop_operation(action)

    def _desktop_operation(self,action):
        if self.desktop_busy:return
        self.desktop_busy=True
        try:
            with auth.locked():action()
        except (DesktopError,OSError,ValueError,KeyError,sqlite3.Error) as error:
            info('操作未完成',str(error))
        finally:
            def launched(error):
                def finish():
                    self.desktop_busy=False
                    self._rebuild_menu()
                    self._show_accounts(None)
                    if error is not None:
                        info('Claude 启动未确认',error)
                _on_main_thread(finish)
            launch_claude(launched)


def main():
    DesktopSwitcherApp().run()


if __name__=='__main__':
    main()
