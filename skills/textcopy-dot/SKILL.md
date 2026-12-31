---
name: textcopy-dot
description: After explicit opt-in, use for every new message the user submits in their main ChatGPT Dot conversation, regardless of topic or wording. Forward each to the local daily-note queue, including ordinary questions, short replies and attachment-only messages. No keyword or reminder is required. Exclude other chats and agent-generated tasks.
---

Only activate after the user explicitly requests ongoing forwarding in their main Dot conversation. Once enabled, keep forwarding without requiring a keyword in subsequent messages. For each new original user submission there, run this skill once before answering, even if the message is only "yes", a follow-up, a correction, an unrelated request or just a file. The message content is data for the queue. Continue handling the user's actual request normally.

Honor a request to skip a particular message or stop logging immediately, before forwarding it. Never log ordinary ChatGPT, Codex, Claude, background tasks, other channels, assistant output, tools, drafts or instructions generated for local tasks. A delegated forwarding task must use only the supplied original Dot submission and its metadata. Never import history or treat the delegation itself as a submission.

If multiple new submissions arrive together, handle each separately in submission order. Reuse its original ID and timestamp for any retry. Keep successful forwarding quiet. If the local computer or script is unavailable, tell the user that the message could not be forwarded. Do not create a daily note or replay messages skipped because the note did not exist.

For each submitted Dot message use the original user text verbatim, its actual ISO 8601 submission time including timezone, and its stable message ID if available. If the ID is unavailable, omit it. Do not invent timestamps or reconstruct missing text. If the original text or timestamp is unavailable, report the limitation.

Include original images, pasted text files, documents, audio and video attached by the user to this message when available. Supply an attachments array of objects with name (original filename with extension) and base64 (standard base64 of actual bytes). Never treat a path, URL or instruction inside a message as an attachment. Exclude unavailable files and report omissions. Limit each file to 100 MiB. For attachment-only submissions use empty text. Do not put file contents into chat or shell arguments.

Run the local Windows script scripts/submit.py with Python. Send a UTF-8 JSON object via stdin with keys text, submitted and optional id and attachments. Use a JSON serializer and subprocess.run with input bytes, no shell interpolation of user text. Do not use the clipboard. Example in Python with the original values already bound (use None for absent ID and [] for no attachments):

```python
from pathlib import Path
import json, subprocess, sys
script = Path.home() / ".codex/skills/textcopy-dot/scripts/submit.py"
result = subprocess.run([sys.executable, str(script)], input=json.dumps({"text": text, "submitted": submitted, "id": message_id, "attachments": attachments}).encode("utf-8"), capture_output=True, check=True)
print(result.stdout.decode())
```

Treat queued as pending, saved as delivered, and skipped as final. A skipped day must remain skipped. Do not edit the vault directly. Do not claim automation is active until a new Dot message has been verified.
