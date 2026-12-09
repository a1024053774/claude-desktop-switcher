> [!IMPORTANT]
> **本仓库已归档，不再维护。**
> 后续请改用 [**CCSwift**](https://github.com/a1024053774/CCSwift)（[产品页](https://a1024053774.github.io/CCSwift/)）：在 macOS 上分离切换 Claude Desktop 与 Claude Code (CLI) 账号，并在一张表里查看各账号的 5 小时与 7 天用量。

# Claude Desktop Switcher

基于 [Symbioose/claude-account-switcher](https://github.com/Symbioose/claude-account-switcher) 开发的 macOS 本地版本，新增 Claude 桌面登录切换与 Code 会话同步。原项目说明保留在 `docs/UPSTREAM_README.md`。

## 使用

打开 `Claude Desktop Switcher.app` 后，在账号窗口选择目标账号。应用退出 Claude，保存当前登录，同步会话元数据，恢复目标登录，然后重新打开 Claude。切换前请结束正在执行的任务。账号标签来自本地保存记录；登录是否仍然有效，以 Claude 打开后的实际账号为准。

添加账号时，先保存当前账号，再选择“添加账号”。应用保留原登录快照，仅清除本地登录状态；你在 Claude 中登录新账号并创建一个 Code 对话，再点击“保存当前账号”。不要依赖退出登录后的旧快照，服务端可能撤销它。密码和验证码由用户在 Claude 登录页面输入。

每个账号首次登录需要手动完成。后续切换会自动完成本地登录恢复。桌面账号尚未实现“额度耗尽时无人值守切号”；原来的 Claude Code CLI 和 Codex CLI 用量及自动切换功能仍在菜单栏中独立管理。

## 会话同步与冲突

- 只同步明确选定账号、组织目录下的 `local_*.json`，保留文件名、`sessionId` 和 `cliSessionId`。
- 本机 `~/.claude/projects` 下的 JSONL 正文继续共用，不改写、不复制正文。
- 首次补齐两边缺少的会话；后续与上次同步版本比较，单边变化自动传播，两边都变化时由用户选择。
- 冲突窗口并排显示标题、目录、活动时间、权限模式及最近六条用户/助手消息。相同正文 ID 会明确标注；活动时间不是自动胜出的依据。
- 选择任一版本前保存另一版本；取消时不执行会话同步或切号。预览后元数据或所展示的正文变化会阻止覆盖；普通写入错误会回滚已写入的会话文件。
- 不传播删除，不同步 `scheduled-tasks.json`。只从一边删除的会话可能被下一次合并重新补回；需要两边删除或在两边统一归档。

## 数据位置

桌面快照、同步基线和备份保存在 `~/Library/Application Support/Claude Desktop Switcher/`，目录权限 0700，生成文件权限 0600。Cookie 密文和 Claude 的 OAuth 密文原样保存，不读取 Keychain 解密密钥，不输出明文凭据。快照仅适用于当前 Mac 和当前 macOS 用户。

CLI 配置单独保存在 `~/.config/claude-desktop-switcher/cli-accounts.json`。上游的 Keychain 服务实现保持不变；不要同时让两个切号程序管理同一组 CLI 账号。

“查看备份”可打开备份目录。同步备份包含被覆盖的 JSON 和操作清单；恢复前必须退出 Claude。当前界面没有一键撤销功能。不要将快照、备份或真实会话提交到 Git。

## 开发与测试

Python 3.10+。本机已使用 Python 3.12 运行测试，使用 Homebrew Python 3.11 打包。

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[dev]'
.venv/bin/python -m claude_switcher.desktop_app
.venv/bin/python -m pytest tests -q
```

用普通 framework Python 打包；uv 下载的独立 Python 可能因内置 `zlib` 与 py2app 不兼容。构建脚本保留每次输出及失败日志，不使用上游会删除旧输出的构建脚本。

```sh
uv venv --python /opt/homebrew/bin/python3.11 .venv-build
uv pip install --python .venv-build/bin/python -e '.[dev]'
.venv-build/bin/python scripts/build_desktop.py
```

CLI 可用 `python -m claude_switcher.desktop_cli --help` 查看。对真实 Claude 数据执行 `capture`、`restore`、`sync --apply` 前必须完全退出 Claude。`restore` 只恢复登录，不同步会话；日常使用账号窗口执行完整流程。

## 已知边界

目前仅验证 Claude 2.42304.0、当前 Mac 的两个个人账号。Claude 版本变化或 Cookie schema 变化时拒绝恢复旧快照，需重新登录并保存。登录过期、服务端撤销、企业 SSO 和多组织账号的完整流程尚未验证。多组织不自动猜测，需通过 CLI 明确指定组织。同步是切号时执行，不是实时同步或云端跨账号迁移。

源自上游 commit `58175785d48c74d43d264cd75a1c094a6f2769ed`。上游 README 和项目元数据声明 MIT，但该提交未包含完整 LICENSE 文件；本项目保留上游说明与历史，并在 `NOTICE` 中记录来源，在 `LICENSE` 中保留贡献者署名及 MIT 正文。

当前发布为预览版。开发中曾出现 Claude 启动读文件卡顿，之后恢复正常，原因未确定。最终独立包已经完成真实桌面切号、正常重启和历史正文显示验证。切号器在 20 秒后结束未完成的启动等待，不自动重试。CLI 切号未执行；桌面切回另一账号时，CLI 的账号及组织标识保持不变。
