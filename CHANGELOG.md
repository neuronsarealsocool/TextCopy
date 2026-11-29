# Changelog

## 0.00004

- Replace the F9 capture workflow with automatic submitted-prompt capture from
  Codex Desktop and Claude Desktop's Code tab.
- Write one Markdown note per submission, with an optional custom template.
- Remove keyboard and clipboard dependencies and all simulated editor shortcuts.
- Exclude drafts, assistant answers, tool output, injected context, and subagent messages.
- Resume from persistent transcript positions and deduplicate recorded message IDs.
- Keep a durable local queue when the note folder is unavailable; retry after recovery.
- Add tray settings, pause/resume, output-folder access, diagnostics, and single-instance protection.

## 0.00003

- Fix repeated hotkey captures and keyboard-hook blocking.
