# ChatGPT Dot setup for Windows

Dot can forward submitted messages to the TextCopy queue using a local skill.
The EXE alone cannot read your cloud conversation. This relies on Dot invoking
the skill for each message. Delivery is best effort.

1. Download `textcopy.exe` and `textcopy-dot.zip` from the same [release](https://github.com/neuronsarealsocool/TextCopy/releases).
   Install Python 3.11 or newer on Windows. No extra Python packages are needed for the skill.
2. Run TextCopy, select your existing daily notes folder, enable Codex Desktop and save.
   Keep TextCopy running under the same Windows account with its default data directory.
3. Extract the ZIP into `%USERPROFILE%\.codex\skills`. Check that
   `textcopy-dot\SKILL.md` and `textcopy-dot\scripts\capture.py` are directly under that location.
   Back up any customized skill before replacing it. Restart ChatGPT if needed.
4. In the [Dot profile](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot),
   open Computers, select your computer and review Allow access. This grants Dot local computer access.
5. Send Dot this standing instruction.

> Save this as a standing custom instruction for my main Dot conversation. Use the textcopy-dot local skill once for every new message I submit, including short replies, questions and attachments, even when I never mention TextCopy. Honor requests to skip a message or stop forwarding before logging that message. Forward my original attachments when available, exact submitted text, original submission timestamp with timezone and stable message ID if available. Exclude replies, drafts and tools. Do not import past messages. Stop when I ask.

After creating today's daily note, send an ordinary message without the skill name, such as “What should I cook tonight?” Check that it appears
once at the bottom. If missing, ask Dot for the skill result. Queued means waiting
for the watcher. Skipped means no eligible note existed. Disabled means Codex
Desktop capture is off. Missing submission times must not be guessed.

Messages may become public if you publish your notes. Tell Dot to stop forwarding
before sending sensitive text. The tray pause command does not stop the separate
skill from queuing messages. To disconnect, cancel the standing instruction and
remove the skill folder. Revoke computer access separately if no longer needed.
