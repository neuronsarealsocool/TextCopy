---
name: textcopy-dot
description: Forward a submitted ChatGPT Dot message to the user's local TextCopy daily-note queue when the user requests Dot prompt logging. Only for messages sent by the user in the main Dot conversation.
---

Use this only when the user requests logging or has set a standing instruction in Dot. Stop on opt-out. Never forward ordinary ChatGPT, Codex, Claude or other channels, assistant output, tools, drafts or instructions generated for local tasks. Never bulk import history.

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
