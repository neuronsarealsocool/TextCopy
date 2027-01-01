# Happy Web in Microsoft Edge

The optional TextCopy extension runs only on https://queued-tablet-2f9v.here.now/.
It supports the English Happy Web prompt boxes. No Happy server or mobile changes
are required. The Windows tray app must be running with its normal data folder.

Version 1.2.0 includes the conversation name from the folder / title header when
available. Otherwise TextCopy shows a short reference derived from the session ID.
After upgrading, reload the extension in edge://extensions and refresh Happy Web.

1. Run TextCopy v0.00019 or later. Set your daily notes folder. Enable
   **Copy selected text when I release the left mouse button** for selection copying.
2. Extract the matching HappyEdge.zip release and run its install.ps1 with
   PowerShell. This copies the extension and native host to
   `%LOCALAPPDATA%\TextCopy\HappyEdge` and registers the host for your Windows user.
3. Open `edge://extensions`, enable Developer mode, select **Load unpacked**
   and choose `%LOCALAPPDATA%\TextCopy\HappyEdge\extension`. Refresh Happy Web.
   See [Microsoft's instructions](https://learn.microsoft.com/en-us/microsoft-edge/extensions/getting-started/extension-sideloading).
4. When upgrading, reload the existing extension and refresh Happy Web.
   Submit a unique prompt with Enter or Send and check today's existing daily note.
   Clearing a draft manually or making a selection does not submit a prompt.

TextCopy for Happy Web 1.2.0 does not request clipboard access or copy selections.
The desktop selection watcher operates independently.

In an existing English-language session, use the file picker or paste or drop
an image. TextCopy matches user-provided files to the visible preview tiles.
It forwards the attachments still present when you press Send, in preview order,
after Happy clears the composer. Attachment-only messages work too. Each file
can be up to 10 MiB, with up to 20 files per prompt. TextCopy's supported file
types and existing daily note rules apply. Review any notes intended for publication.

The extension uses UI signals, not an upload receipt. Changed layouts, a tab
closed during transfer, editing during a send, or failed Happy uploads can
cause differences. Use an existing session for attachments. The new-session
screen requires a matching outgoing text bubble and may not expose previews.
Files selected before a refresh cannot be recovered. Never paste local file
paths to attach files. The extension sends only file bytes it can match to
picker, drop or paste events. Incomplete transfers expire from the local
edge-inbox after an hour while TextCopy is running.

Pause capture to suspend both features. Disable or remove the extension in Edge
to stop the integration. To uninstall the host, remove only the per-user key
`HKCU\Software\Microsoft\Edge\NativeMessagingHosts\com.textcopy.happy` and its
HappyEdge folder after removing the extension.

## Development

Run `./edge/build.ps1` from the repository to prepare build/HappyEdge.
Run `node edge/test.cjs` with Playwright and Edge installed for an offline
composer fixture. The fixture intercepts requests and checks file selection and removal.
