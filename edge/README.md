# Happy Web in Microsoft Edge

The optional TextCopy extension runs only on https://queued-tablet-2f9v.here.now/.
It supports the English Happy Web prompt boxes. No Happy server or mobile changes
are required. The Windows tray app must be running with its normal data folder.

1. Run TextCopy v0.00016 or later. Set your daily notes folder. Enable
   **Copy selected text when I release the left mouse button** for selection copying.
2. Extract the matching HappyEdge.zip release and run its install.ps1 with
   PowerShell. This copies the extension and native host to
   `%LOCALAPPDATA%\TextCopy\HappyEdge` and registers the host for your Windows user.
3. Open `edge://extensions`, enable Developer mode, select **Load unpacked**
   and choose `%LOCALAPPDATA%\TextCopy\HappyEdge\extension`. Refresh Happy Web.
   See [Microsoft's instructions](https://learn.microsoft.com/en-us/microsoft-edge/extensions/getting-started/extension-sideloading).
4. Select some draft text and paste elsewhere to check the clipboard.
   Submit a unique prompt with Enter or Send and check today's existing daily note.
   Clearing a draft manually or making a selection does not submit a prompt.

Selection text stays in Edge and the Windows clipboard. The extension asks the
local host whether copying is enabled. For prompt logging, a send gesture is
paired with Happy's programmatic composer clear in the same session. For new
sessions the extension checks for navigation and a matching outgoing message.
The extension uses UI signals, not a server delivery receipt. Changed layouts,
editing during a send or Markdown rendered differently in a new chat can prevent
capture. This integration forwards prompt text only, up to 2 MB of encoded JSON.
It never infers file attachments from pasted paths. Messages briefly reside in
the local TextCopy edge-inbox until the watcher consumes them. Existing daily
note eligibility, deduplication and code block settings apply.

Pause capture to suspend both features. Disable or remove the extension in Edge
to stop the integration. To uninstall the host, remove only the per-user key
`HKCU\Software\Microsoft\Edge\NativeMessagingHosts\com.textcopy.happy` and its
HappyEdge folder after removing the extension.

## Development

Run `./edge/build.ps1` from the repository to prepare build/HappyEdge.
Run `node edge/test.cjs` with Playwright and Edge installed for an offline
composer fixture. The fixture intercepts requests and uses a test clipboard.
