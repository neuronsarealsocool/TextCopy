# TextCopy

TextCopy is a Windows tray app that appends **submitted prompts** from **Codex Desktop**
and the **Code tab of Claude Desktop** to an **existing daily Markdown note**.

New entries show the app and conversation above the attachments and prompt.
For example, **Codex Desktop - Weeknight recipes:**. The label stays outside the
copyable code block. Conversation names are visible if you publish the note.
Codex, Claude Code and Happy Web use a short stable chat reference when the
name is unavailable. The optional Dot skill labels the main Dot conversation.
Existing entries stay unchanged.

Create your daily note using your usual phone button or Obsidian workflow. TextCopy
adds each submitted prompt to the bottom of that note, separated by a blank line,
`---`, and another blank line. It never creates notes, fills out a template, or
creates an entry for a day without a matching daily note.

## Happy Web in Edge

Use the optional [Happy Web extension and Windows host](edge/README.md) to
capture submitted prompts and attachments. The desktop app handles highlighted text.

## Copyable prompts

In Settings, enable **Put prompt text in a copyable Obsidian code block** and save.
Each new prompt gets its own fenced Markdown block. Use Obsidian's copy button
in Reading view to copy the text. Attachments stay above the block. This option
defaults to off and leaves previous entries untouched.

## Attachments

New submissions can include images, pasted text files, documents, audio and video.
TextCopy stores supported files up to 100 MiB each in the daily folder's
`TextCopy` subfolder. It adds relative Markdown embeds for images, PDFs and media,
and links for other files. All attachments appear above the prompt in submission order.
Preview support depends on the viewer and format.
If your blog publishes that folder, the files may be public. Review before publishing.

Codex supports inline images and local files identified by its generated
Files mentioned or Files pasted header. Avoid submitting imitation headers
pointing at private files. Claude Code supports embedded base64 blocks.
Dot requires the updated skill and access to the original attachment bytes.
No remote URL downloads or history imports. Unavailable files cannot be copied.
No eligible note means no attachment folder is created.

## ChatGPT Dot

Follow the [local skill setup](DOT-SETUP.md) to forward submitted Dot messages.
Build the separate skill archive with `python package_dot.py textcopy-dot.zip`.

## Use

1. Download `textcopy.exe` from [Releases](https://github.com/neuronsarealsocool/TextCopy/releases).
2. Run it and choose the folder containing your daily notes in Settings.
3. Create today's note using your normal workflow, then submit prompts in either app.

Right-click the tray icon for **Settings**, **Open notes folder**, **Pause capture**,
and **Quit**. Green means watching, gray means paused, and amber indicates a problem.
There are no global hotkeys or keyboard hooks.

## Windows clipboard

Two independent tray settings are off by default. Save settings to apply them.

- **Notify me when anything is copied** requests a generic Windows notification for
  clipboard changes including files, images and text. Windows may group or suppress alerts.
- **Copy selected text when I release the left mouse button** replaces the clipboard
  after dragging, multi-clicking or Shift-clicking. TextCopy checks the element under
  the mouse, its ancestors and the focused control for selected plain text. If no
  text is available but the cursor or control suggests a text selection, it tries
  Ctrl+Insert. This uses the application's own Copy command, which may include
  formatting, copy a whole line or have another binding. Held modifiers suppress
  the shortcut. Recognized password controls are skipped. Protected or elevated
  windows, custom controls and apps without either interface may not work.
  Sensitive text in ordinary fields can
  still enter Windows clipboard history or sync.

For ChatGPT.exe and Dot.exe, text-cursor gestures try Ctrl+Insert before
accessibility lookup. If no text is found and a document has focus, TextCopy
can also try Ctrl+C. Clipboard support does not imply transcript access.
Dot conversations require the separate local skill.

Pause capture suspends both options. Clipboard contents are never sent to Obsidian
by these features. The tray uses a bundled .NET Framework helper when enabled.
The config keys are `clipboard_notify` and `copy_selection`.

## Finding the right daily note

TextCopy matches the **local submission date** against the first nonblank line after
optional YAML frontmatter. Both `DD-MM-YYYY` and `YYYY-MM-DD` are accepted. It also
checks the `#thino/multi` marker near the top of the body. For example:

```markdown
---
created: 2026-11-29T16:14
updated: 2026-11-29T16:21
edited_seconds: 30
---
29-11-2026

#thino/multi

Your existing template text...

---
```

File names can be arbitrary. Modification time is not used to choose the day.
Frontmatter is optional: a note beginning with `2026-11-30` followed by
`#thino/multi` is supported too. A valid frontmatter `created` timestamp is used
when available; otherwise TextCopy uses the filesystem creation time. On filesystems
without creation timestamps, last-modified time is used conservatively.
If several notes match, TextCopy uses the most recently **created** eligible note.
Equal creation times use the highest trailing filename number, then filename.
A note created after a prompt was submitted is not eligible for that prompt.

If no matching note exists, that prompt is skipped permanently. Creating a note
later does not import earlier skipped prompts. Subsequent prompts can be appended
once the note exists. The submission's local day is used even when processing
resumes after midnight.

## Appending and recovery

Only the original prompt text is appended, without an app heading or new frontmatter.
Line breaks, code blocks, and Unicode are preserved. The final divider in the phone
template is reused for the first prompt when present. Existing frontmatter, links,
checklists, word-count text, and other content are not rewritten by TextCopy.

A small invisible HTML comment identifies each appended prompt to prevent duplicate
appends after a crash. The note is locked against concurrent writes during the append.
Saved append intents allow an interrupted partial write to finish after a restart.
If conflicting manual changes prevent safe recovery, TextCopy preserves the note and
keeps that prompt pending for review instead of overwriting the conflict.

The first launch skips old conversation history. Subsequent launches resume from saved
transcript positions, including prompts submitted while TextCopy was stopped, provided
an eligible note was already created by their submission time. Repeated submissions of
identical text each count as separate prompts; replaying the same recorded ID does not.

If the folder is offline, prompts are queued locally and eligibility is checked when
it returns. A deleted target is never recreated. Paused and disabled sources are
advanced without collecting prompts and are not replayed on resume.

## Supported sources and settings

TextCopy reads the local JSONL conversation records the apps already write. Drafts,
assistant replies, tool output, injected context, and subagent messages are excluded.
Only **local Code sessions** in Claude Desktop are supported. Regular Claude chats,
remote/cloud sessions, command-line clients, and IDE extensions are excluded.
The adapters may need an update if an app changes its local transcript format.

Settings, transcript positions, append intents, and diagnostic logs live in
`%LOCALAPPDATA%\TextCopy`. `config.json` stores `output_dir`, `daily_marker`
(default `#thino/multi`), `codex_enabled`, `claude_enabled`, and `notify`.

- Codex records default to `%USERPROFILE%\.codex\sessions` or `CODEX_HOME\sessions`.
- Claude records default to `%USERPROFILE%\.claude\projects` or `CLAUDE_CONFIG_DIR\projects`.
- `codex_root` and `claude_root` in config can override those locations.

To launch TextCopy in the tray when you sign in, enable **Start with Windows**
in Settings and click **Save settings**. It is off by default and applies only to
your Windows account. Clear the checkbox and save to remove the startup entry.
If you move the executable, enable it again from the new location. It does not itself publish notes.

## Upgrade from 0.00004

Quit the previous version and replace its executable. Settings and transcript positions
are retained. Previously exported individual notes are left alone and are not appended
again. Legacy individual-note queue entries remain in the old `notes` SQLite table for
manual recovery; this version never creates those old standalone-note destinations.
The former custom-template setting is ignored because notes are now created externally.

## Develop and build

Python 3.14 on Windows was used for the current release.

```powershell
python -m pip install -r requirements.txt
python -m unittest -v
./build-helper.ps1
python textcopy.py --settings
python -m PyInstaller --noconfirm --onefile --windowed --name textcopy --add-binary "build/ClipboardWatcher.exe:." textcopy.py
```

Build output: `dist/textcopy.exe`. Optional arguments: `--settings`, `--diagnose`,
`--data-dir PATH`, `--output-dir PATH`, `--watch` (no tray), and `--version`.
`--diagnose` writes `diagnostics.json` to the state directory without collecting prompts.
