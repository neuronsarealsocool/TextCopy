# Changelog

## 0.00020

- End new conversation labels with a colon for all sources.

## 0.00019

- Label new prompts with their source and conversation above attachments and code blocks.
- Include Happy Web conversation metadata with Edge extension 1.2.0 and update the Dot bundle.

## 0.00018

- Update the optional Dot skill to forward ordinary messages and short replies after explicit opt-in, without requiring a keyword. Honor requests to skip or stop.
- Include a standing instruction and a keyword-free verification step. No desktop behavior changes.

## 0.00017

- Forward attachments from the Happy Web session composer to existing notes. Preserve preview order and skip removed files.
- Remove selection copying and clipboard permissions from the Edge extension. Desktop auto-copy remains available.
- Run the updated HappyEdge installer, reload the unpacked extension and refresh Happy Web.

## 0.00016

- Add optional Edge integration for the Happy Web fork. Forward submitted prompt text to the daily note and copy selected prompt text to the clipboard.

## 0.00015

- Add optional copyable code blocks for prompt text, including prompts with nested Markdown examples.

## 0.00014

- Place all attachments above the prompt in submission order for new entries.

## 0.00013

- Place images above the prompt in new entries. Keep other attachments below the text.

## 0.00012

- Copy supported attachments into a TextCopy subfolder and add relative Markdown embeds or links to existing daily notes.
- Retain queued files across retries and accept attachment-only submissions.
- Update the Dot skill ZIP and instructions. Replace the previous skill to forward available files.

## 0.00011

- Bundle the optional textcopy-dot skill as a separate ZIP with setup instructions and the daily-note queue module.

## 0.00010

- Try native selection copying earlier for ChatGPT and Dot windows, with a Ctrl+C fallback for focused documents.
- Prompt capture still requires a supported local transcript.

## 0.00009

- Add an optional Start with Windows setting for the current user.
- Allow settings changes while the saved notes folder is offline.

## 0.00008

- Look for selected text under the mouse and in parent documents as well as the focused control.
- Try Ctrl+Insert for text gestures when Windows cannot read the selection.
- Skip delayed results after changes to focus, clipboard or the active window.

## 0.00007

- Add optional Windows notifications for clipboard changes without previews.
- Add optional plain-text copying on left mouse release in apps that expose selected text.
- Both options default to off and respect Pause capture.

## 0.00006

- Recognize daily notes using either DD-MM-YYYY or YYYY-MM-DD at the start of the body.
- Support phone-created notes without YAML frontmatter or a `created` property.
- Fall back to filesystem creation metadata while retaining the submission-time eligibility check.
- Log missing-note skips to make capture diagnostics clearer.

## 0.00005

- Append submitted prompts to an existing daily note instead of creating individual notes.
- Match the date at the start of the note body, its daily marker, and its creation timestamp.
- Skip prompts when no eligible daily note exists; never create or recreate a note.
- Separate prompts with `---` and preserve all existing content and frontmatter.
- Lock notes while appending and recover interrupted appends without duplicates.
- Retain previous capture positions and leave existing individual notes untouched.
- Remove custom-template controls because daily notes are created by the user's own workflow.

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
