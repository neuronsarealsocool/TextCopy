"""Submit a single Dot message to the installed TextCopy watcher."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import sys
import time

# Release archives bundle capture.py. Source checkouts use the project root.
here = Path(__file__).resolve().parent
if not (here / "capture.py").is_file():
    root = here.parents[2]
    if not (root / "capture.py").is_file():
        raise RuntimeError("Install the complete textcopy-dot.zip release")
    sys.path.insert(0, str(root))
import attachments
from capture import Monitor, Prompt, data_directory, load_config


def submit(data, directory, wait=4):
    text = data["text"]
    files = []
    for item in data.get("attachments", []):
        file = attachments.inline(item["base64"], item["name"])
        if file:
            files.append(file)
        else:
            print("Skipped invalid or unsupported attachment", file=sys.stderr)
    stamp = datetime.fromisoformat(data["submitted"])
    if not isinstance(text, str) or (not text.strip() and not files) or stamp.utcoffset() is None:
        raise ValueError("Expected text or attachments and timezone-aware submission time")
    if stamp > datetime.now(timezone.utc):
        raise ValueError("Future submission time")
    identity = data.get("id") or hashlib.sha256(
        (stamp.astimezone(timezone.utc).isoformat() + "\0" + text).encode()).hexdigest()
    if not isinstance(identity, str):
        raise ValueError("Expected a string message ID")
    if files and not data.get("id"):
        identity += "".join(hashlib.sha256(blob).hexdigest() for _, blob in files)
    prompt = Prompt("Dot", "desktop", identity, stamp, text, files=tuple(files))
    if not (directory / "state.sqlite3").is_file() or not (directory / "config.json").is_file():
        raise RuntimeError("Start and configure TextCopy first")
    cfg = load_config(directory)
    if not cfg.codex_enabled:
        return "disabled"
    with Monitor(directory, cfg) as watcher:
        with watcher.db:
            watcher.db.execute("BEGIN IMMEDIATE")
            watcher.queue_prompt(prompt)
        deadline = time.monotonic() + wait
        while True:
            saved, = watcher.db.execute("SELECT saved FROM daily_appends WHERE id=?", (prompt.key,)).fetchone()
            if saved or time.monotonic() >= deadline:
                return ("queued", "saved", "skipped")[saved]
            time.sleep(0.2)


if __name__ == "__main__":
    print(submit(json.load(sys.stdin.buffer), data_directory()))
