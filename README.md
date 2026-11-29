# TextCopy

TextCopy is a Windows tray app that automatically saves **submitted prompts** from
**Codex Desktop** and the **Code tab of Claude Desktop** as Markdown notes.

There are no capture hotkeys, keyboard hooks, invisible markers, clipboard changes,
or simulated editor shortcuts. TextCopy tails the local conversation records that
the apps already write. It does not need either app to be focused or visible.

## Use

1. Download `textcopy.exe` from [Releases](https://github.com/neuronsarealsocool/TextCopy/releases).
2. Run it. In Settings, choose your Obsidian note folder (or any existing folder).
3. Submit a prompt in Codex Desktop or Claude Desktop's Code tab.
4. TextCopy creates one `.md` note containing the prompt, app, timestamp, and session ID.

Right-click the tray icon for **Settings**, **Open notes folder**, **Pause capture**,
and **Quit**. Green means watching, gray means paused, and amber indicates a problem.
Settings and status remain available without any hotkey.

Only newly submitted prompts are collected on the first launch. Existing chat history
is left alone. On subsequent launches TextCopy resumes from saved positions, including
submissions made while it was stopped. Repeated submissions of identical text each
get their own note, while the same recorded message is never exported twice.

Drafts, assistant answers, tool output, injected environment instructions, and subagent
messages are excluded. This version supports **local Code sessions** in Claude Desktop;
regular Claude chats, remote/cloud Code sessions, browsers, CLI sessions, and IDE
extensions are not captured. TextCopy relies on the apps' current local JSONL schemas.
If an app changes its schema or stops writing a local transcript, capture may need an update.

## Notes and templates

The built-in template creates Obsidian frontmatter followed by the full prompt, with
line breaks, code blocks, and Unicode preserved. It adds no publishing directive and
does not publish to a blog. Each note uses a Windows-safe timestamp/app/ID filename.

To use your own Markdown template, select a UTF-8 `.md` file in Settings. It must
contain `{{prompt}}`. Available placeholders:

| Placeholder | Value |
| --- | --- |
| `{{prompt}}` | Full submitted prompt |
| `{{app}}` | Codex Desktop or Claude Code |
| `{{timestamp}}` | Local submission time with UTC offset |
| `{{date}}`, `{{time}}` | Local date and time |
| `{{title}}`, `{{title_yaml}}` | First prompt line, plain or YAML-quoted |
| `{{session_id}}`, `{{session_id_yaml}}` | Session ID, plain or YAML-quoted |
| `{{prompt_id}}` | Message ID |
| `{{cwd}}` | Source project's folder |

See `prompt-template.md` for an example. Placeholders inside a prompt are not expanded.
Obsidian Templater scripts are not executed. A small HTML comment identifies each note
for crash recovery; leave it in place until the pending write has been acknowledged.

## Local settings and recovery

Settings, file positions, a durable pending-note queue, and rotating diagnostic logs
live in `%LOCALAPPDATA%\TextCopy`. Default transcript locations are:

- Codex: `%USERPROFILE%\.codex\sessions` (or `CODEX_HOME\sessions`).
- Claude Code: `%USERPROFILE%\.claude\projects` (or `CLAUDE_CONFIG_DIR\projects`).

`config.json` allows `codex_root` and `claude_root` overrides. It also stores `output_dir`,
`template_path`, `codex_enabled`, `claude_enabled`, and `notify`.

If the output drive is disconnected, pending prompts remain in the local queue and
are retried. Pending notes retain their original destination when settings change.
Existing user notes are never overwritten. A missing/invalid template leaves the
transcript position unchanged so it can be retried after the template is fixed.
Paused or disabled sources are advanced without collecting their prompts; they are
not imported when capture resumes. Pause takes effect when the watcher processes
the tray command (normally within one second).

Keep TextCopy running to collect submissions continuously. It does not add itself
to Windows startup. App updates do not erase its saved state.

## Develop and build

Python 3.14 on Windows was used for the current release.

```powershell
python -m pip install -r requirements.txt
python -m unittest -v
python textcopy.py --settings
python -m PyInstaller --noconfirm --onefile --windowed --name textcopy textcopy.py
```

The executable is written to `dist/textcopy.exe`. Optional command-line arguments:

- `--settings`: open Settings immediately.
- `--diagnose`: write `%LOCALAPPDATA%\TextCopy\diagnostics.json` without capturing.
- `--data-dir PATH`: use a separate settings/state directory.
- `--output-dir PATH`: override the destination for this run.
- `--watch`: run the watcher without a tray (development use).
- `--version`: print the version when a console is available.

Do not run the old hotkey-based executable alongside this version. Quit it before
replacing it. The release contains no personal folder configuration or transcripts.
