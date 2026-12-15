# Development

## Environment

Windows 10/11, Python 3.10+. Release validation currently uses Python 3.14. Install `requirements.txt`; use `requirements-build.txt` when packaging. Primary runtime dependencies are pinned to the locally validated versions. Transitive dependencies are resolved by pip, so the dependency file is not a fully locked environment.

## Layout

- `bridge.py`: protocol codecs, radio/phone handlers and console entry point.
- `secure_config.py`: current-user DPAPI, private config ACLs and atomic persistence.
- `connection_health.py`: scoped Windows awake assertion and local TCP keepalive.
- `sync_policy.py`: validated direction, mode and interval shared by both interfaces.
- `gui/core`: search workers, engine lifecycle and GUI events.
- `gui/pages`: views and engine actions; `gui/widgets`: reusable controls.
- `safe_text.py`: normalization of externally supplied text.
- `i18n*.py`: translation registry and language catalogues.
- `tests`: hardware-free behavior regressions.
- `gui_selftest.py`: broader offscreen GUI checks and optional frozen-build smoke checks.
- `tools/build_release.py`: isolated release build environment.
- `diag`: manual radio diagnostics. These contact devices; they are not part of the offline suite.

## Validate a change

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -X utf8 gui_selftest.py
git diff --check
```

The automated tests must not scan Bluetooth, open serial ports or contact physical radios. The GUI suite substitutes transport entry points. Behavior regressions use signed synthetic packets and assert the buffer/routing result, not only widget labels. Do not modify application state inside a test to make an assertion pass.

Keep externally supplied names and text out of executable code and rich text. Bound/custom/reply traffic must retain signature verification, including fragmented packets. Routing commands are reserved for the bound phone. Phone binding uses one plain-text identity confirmation at checkbox selection and caches the peer/key in the protected configuration. Source-policy changes use explicit choices with inline warnings; selected sources include exactly those ticked. Do not commit configuration, device identities, tokens, logs or local project notes.

## Build and release

1. Update the version in `bridge.py` and build number in `gui.spec`; update release notes and download examples.
2. Run the offline checks above.
3. Build with `.\.venv\Scripts\python.exe -X utf8 tools/build_release.py`.
4. From a separate writable directory, run `var/dist/*-selfcheck.exe --self-check`. Verify the exit code is zero.
5. Run `gui_selftest.py` again with the new artifacts present. This also checks window launch and process cleanup.
6. Record hardware checks separately: tested transport, both directions, reconnect behavior and observed failures. Do not describe an untested path as validated.
7. Publish only when the owner authorizes publication. A public prerelease should include both EXEs, SHA-256 checksums and validation notes. Remove obsolete local binaries only after the new pair passes verification.

Use concise commits that describe the resulting behavior. Keep protocol, UI/test and release/documentation changes reviewable. Avoid generated executables in Git; attach them to Releases.

## Hardware acceptance still required

Use a dedicated bridge instance. Test a short public message in each direction with synthetic content; confirm the intended author/channel; disconnect and reconnect the phone and radio; check duplicate suppression; run an extended session. Hardware checks can cause traffic on LoRa, so keep them separate from offline tests.

The release builder removes unrelated tool directories from the child process DLL search path. Direct PyInstaller invocation can pick up incompatible ICU/UCRT libraries from other applications.

The windowed EXE also accepts `--smoke-test`: it runs the Qt event loop without device access and closes its own window after 12 seconds. The GUI test suite uses this normal shutdown path and checks its own process tree. External termination is only a timeout cleanup fallback.

## Desktop client boundaries

`gui/core/desktop.py` owns one asyncio client and optional radio relay. `bitchat_noise.py` handles private sessions; `bitchat_wire.py` bounds public compression; `private_route.py` rejects missing/incompatible PKI; `conversation_history.py` keys bounded sealed chat events by full peer ID. UI labels never identify a conversation.

Public and private histories must never share a delivery route. Freeze old route queues before changing peer/node/endpoint; reject callbacks belonging to another route. Wipe invalidates event generations and creates a fresh identity. A nickname change invokes Wipe. CLI is deliberately public-chat-only.

Tests for a new private path must use an independent counterpart or encoded fixture, exercise equal names/different identities, wrong keys, replay, late callbacks and destination fallback. A successful write is not a recipient acknowledgment. Never assert that physical interoperability was verified by mocks.
