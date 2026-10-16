# Acceptance evidence — 2026-10-16

Scope: same-Mac desktop login restoration, shared local Code history, native conflict selection. This is a local development build, not a general compatibility or release claim.

## Real boundary observations

Environment: macOS 27.0 arm64; Claude 2.42304.0. Accounts are identified here as A (original, 77 local sessions) and B (new, 1 local session). No credentials or transcript bodies are included in this report.

1. Before change, account B showed only its new conversation.
2. With Claude closed, copied one original `local_*.json` from A to B without changing IDs. Restarted Claude and opened the copied conversation. Sidebar and original messages displayed correctly under account B.
3. Saved B's encrypted cookie rows and encrypted OAuth config values; removed only local auth state, without making a server logout request. User manually signed in as A.
4. Saved A, restored B's auth records, relaunched Claude. Actual UI displayed B with its 59% usage, rather than A with its 99% usage.
5. Captured B using the new public CLI, restored A using the new public CLI, and opened B's copied short conversation under A. UI showed the original `hi` and assistant response.
6. Sent a test instruction requesting one fixed reply and no tools/files. Actual UI showed the assistant response `跨账号续聊成功。` under A. This proves cross-account continuation for this local conversation, not all possible conversation types.

Reproduction: close Claude; save both valid profiles; use the app account selector; choose any metadata conflicts explicitly; open a conversation created under the other account; send a no-tool test message; confirm both history and a new assistant response. Then switch back and reopen that conversation. Login validity must be checked in Claude, not inferred from restored config.

## Preserved failures

- Initial new-command contract failed while operations were explicitly unimplemented. An earlier module-missing run was retained but is not counted as behavioral red evidence.
- Initial py2app full build with uv standalone Python failed because built-in zlib has no `__file__`; switched to already-installed framework Python 3.11.
- Native click initially misreported Claude still running: NSRunningApplication state did not update while the main thread waited. Real process had exited. Replaced cached object polling with process presence polling.
- Native conflict preview initially failed to decode Chinese JSONL under the app's ASCII locale. Added explicit UTF-8 reading. No auth restore or session writes occurred on either UI failure.
- REA initially reported an ASAR unpacked native member integrity mismatch. Retained that result; continued static analysis with record-and-continue, treating the package as untrusted. Static findings do not prove runtime behavior. Full retained evidence ID: ev_036b5ad270fa9bec689885496fa291ae5f28a050b53f95dbd78c8b8964e385a3.

## Automated checks

` .venv/bin/python -m pytest tests/test_desktop_contract.py -q ` exercises the public CLI with temporary profiles: missing-session propagation, one-sided update, conflict rejection without writes, preservation of scheduled tasks, selective encrypted auth restore preserving unrelated settings, backup permissions, stale-preview rejection, losing-version backup, and input-dependent transcript preview.

Four isolated mutants were rejected: sync no-op, skipped stale-preview check, empty preview, auth restore no-op. Mutants and their failed outputs remain under ignored `work/mutants/`; source implementation was not altered for this check. Final post-review suite: 112 tests passed. A fifth UTF-8 mutant was also rejected under an ASCII process locale.

## Remaining verification at this checkpoint

The standalone bundle launched through the actual application UI; its real-account conflict preview and cancel path were verified. Distinct sentinel histories were displayed through the native chooser; choosing right and then left in separate runs selected the expected transcript reference and preserved the displaced metadata. Initial real-account merge selection remains pending user choice, so a completed native real-account switch after conflict resolution is INCOMPLETE. General account expiry, enterprise SSO, multiple organizations, crash/power loss during the multi-file sync, and compatibility with future Claude versions are not verified. Backups are written before live sync writes. Ordinary I/O errors now roll back completed writes; hard crash/power-loss atomicity remains unverified.

## Independent review and fixes

The independent auditor reviewed candidate 3a2642a8631f3defb93c727f28b765f8962522ee and returned INCOMPLETE, identifying stale JSONL previews and partial writes on I/O failure. Both counterexamples failed before the fixes (`work/review-counterexamples-red.txt`), then passed afterward (`work/review-fixes-green.txt`). The final suite is in `work/post-review-suite.txt`. No second independent audit was requested; these fixes were verified by focused regression tests.

Native separate-history results: `work/native-preview-probe-v2/result.json` records right selection; `work/native-preview-probe-v3/result.json` records left selection. Both used generated session IDs and distinct sentinel text, without real account mutations. Reproduce using the native preview probe script and the matching choice.

## v0.5.1 preview release checkpoint

The user authorized desktop switching and public publication, while explicitly forbidding CLI switching during active CLI work. No CLI login/switch action was invoked; the switcher's isolated CLI account configuration was absent. The desktop auth fixture now also verifies that independent Claude CLI and Codex CLI sentinel files remain byte-for-byte unchanged.

Using the actual native account selector, the initial real-account conflicts were resolved: the existing `acceptEdits` metadata was selected for the permission-mode conflict, and the newer metadata was selected for the short continuation conversation. The app merged both directories to 78 local sessions and restored the target desktop identity. Displaced versions remain in the private backup store.

On this machine, Claude itself remained blocked during startup in a synchronous file-open call before a window appeared (sample recorded locally). This was observed before and after desktop auth restoration. The cause of that file-open stall is unresolved. The preview release does not claim a successful final Claude-window/reply check for this run. Earlier real cross-account continuation evidence remains valid for its recorded run.

The switcher now uses the asynchronous LaunchServices API and ends its UI wait after 20 seconds if no completion arrives. A late OS callback cannot complete the operation a second time. It neither retries launch nor kills the target automatically. New regression signals failed before these changes and passed afterward. The release is marked as a prerelease, not as a fully validated stable release.

Real CLI auth file metadata was observed, not credential contents: Codex auth metadata stayed unchanged; Claude CLI configuration changed during concurrent user CLI work. That metadata check alone cannot attribute the change or prove credential identity. It is not reported as proof that the CLI configuration was unchanged.

## Final standalone verification

After the user confirmed Claude was running normally, the final standalone binary completed the native account-selector flow: Claude quit, the target desktop login was restored, Claude restarted normally, and its actual UI displayed the target account plus migrated historical messages. The earlier continuation-test reply was visible after this final switch. No new model message was sent in this run, and no CLI account-switch action was invoked.

The CLI account and organization identity remained unchanged across an earlier desktop return switch, while the desktop identity differed from the CLI identity. Both real desktop session directories contained 78 local sessions after the initial merge. The public auth fixture also preserved independent CLI sentinel files.

Independent release review rejected candidate 802633d because rumps fires its first timer callback immediately. A real Foundation run-loop probe reproduced the premature timeout within 100 ms. The corrected candidate uses a native delayed one-shot NSTimer; that same probe and the full 116-test suite passed. No second audit was requested after the correction.

The final app also launched successfully against an empty temporary home directory, without saved profiles or a Claude configuration. Ad-hoc bundle signature verification passed. The transient host file-open stall's cause is not known, so the release remains a prerelease with narrow same-Mac, two-account compatibility evidence.
