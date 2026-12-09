> [!IMPORTANT]
> **This repository is archived and no longer maintained.**
> Replaced by [**CCSwift**](https://github.com/a1024053774/CCSwift) ([product page](https://a1024053774.github.io/CCSwift/)), which switches Claude Desktop and Claude Code (CLI) accounts separately on macOS with 5-hour and 7-day usage in one table.

# Claude Desktop Switcher

A native macOS menu-bar app for switching Claude desktop accounts while keeping local Code conversations available. Based on [Symbioose/claude-account-switcher](https://github.com/Symbioose/claude-account-switcher), with its Claude Code CLI and Codex CLI controls retained separately.

[Download v0.5.1 (preview)](https://github.com/a1024053774/claude-desktop-switcher/releases/tag/v0.5.1) · [中文使用说明](README.desktop.md) · [Upstream attribution](NOTICE)

## Desktop switching

- Save desktop logins on the same Mac and restore a saved account without repeating browser login each time.
- Quit Claude, save the current login, merge Code session metadata, restore the target login, and reopen Claude.
- Keep session IDs and local JSONL transcripts unchanged.
- Merge one-sided metadata updates automatically. Preview both versions when both changed, including activity times, permissions, and recent conversation messages.
- Back up displaced metadata, reject stale previews, and roll back ordinary sync write failures.
- Keep desktop login state separate from CLI login state. CLI account import and CLI auto-switch are opt-in; desktop switching does not call CLI login or write CLI auth files.

Desktop switching is user-triggered. Automatic desktop switching at a usage limit is not implemented. The upstream CLI auto-switch feature remains available in its own menu.

## Preview release status

The first release is a prerelease. The final standalone build completed a real desktop account switch and displayed the migrated conversation history. Earlier cross-account continuation also passed. A transient host Claude startup file-open stall occurred during development and later recovered; its cause is unknown. A delayed one-shot launch deadline prevents the switcher from waiting indefinitely if it recurs. See the acceptance report for the precise evidence and limits.

## Install

Download the Apple Silicon ZIP from Releases, unzip it, and move **Claude Desktop Switcher.app** to `~/Applications` or `/Applications`. The standalone app includes Python; no Python installation is required to run it.

The current build is ad-hoc signed, not Developer ID signed or notarized. If macOS blocks the downloaded app, use the normal **System Settings → Privacy & Security → Open Anyway** flow after checking the source. The app does not change macOS security settings.

Requires Claude Desktop at `/Applications/Claude.app`. The release is tested on one Apple Silicon Mac with Claude **2.42304.0**. Intel binaries and broad macOS-version compatibility have not been validated.

## First run

1. Sign in to Claude Desktop and create at least one Code conversation.
2. Open this app and choose **保存当前账号** (Save current account).
3. Choose **添加账号** (Add account). The app saves the current login and opens a local sign-in state without sending a server logout request.
4. Sign in to the next account, create a Code conversation, and save that account too.
5. Select an account to switch. Finish active **desktop** tasks before switching. CLI switching remains a separate action.

Expired or revoked logins must be saved again after manual sign-in. Never upload your saved account files to a repository or issue.

## Storage and boundaries

Private desktop state is stored in `~/Library/Application Support/Claude Desktop Switcher/` with 0700 directories and 0600 files. Cookies and OAuth cache payloads stay encrypted in their existing macOS/Claude format. This is a same-Mac feature; snapshots are not portable credentials for another machine.

Only `local_*.json` in the selected account/organization directories is synchronized. JSONL transcripts are read for preview but not written. Scheduled tasks are excluded. Deletions do not propagate. Hard crashes or power loss during a multi-file operation are not covered by the ordinary write-error rollback.

Multi-organization enrollment requires explicit CLI selection with `--org`. Enterprise SSO and future Claude storage formats are unverified. Saved profiles are rejected when the Claude version or cookie schema changes. No external service or telemetry is added by the desktop switching feature.

## Development

```sh
uv sync --extra dev
uv run python -m claude_switcher.desktop_app
uv run pytest tests -q
```

Build using a framework Python compatible with py2app. The build script creates a fresh output directory and retains build logs.

```sh
uv venv --python /opt/homebrew/bin/python3.11 .venv-build
uv pip install --python .venv-build/bin/python -e '.[dev]'
.venv-build/bin/python scripts/build_desktop.py
```

Desktop CLI operations: `python -m claude_switcher.desktop_cli --help`. `restore` changes desktop login only; the native account selector runs login restoration and session synchronization together.

To exercise the native conflict chooser with independent temporary histories:

```sh
python scripts/verify_native_preview.py --expected left
python scripts/verify_native_preview.py --expected right
```

Each run saves a result under ignored `work/native-preview/`. Choose the requested side in the visible window. The probe never touches your real Claude accounts.

See [acceptance evidence](evidence/acceptance.md) for tested behavior and explicit limits. See [the original README](docs/UPSTREAM_README.md) for inherited CLI features.

## License

MIT; see [LICENSE](LICENSE) and [NOTICE](NOTICE). This is an independent community project.
