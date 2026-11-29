"""Local transcript adapters and durable Markdown delivery. No keyboard hooks."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3

VERSION = "0.00004"
LOG = logging.getLogger(__name__)
DEFAULT_TEMPLATE = """---
title: {{title_yaml}}
date: {{timestamp}}
app: {{app}}
session: {{session_id_yaml}}
tags:
  - ai-prompts
---

# {{title}}

{{prompt}}
"""


def data_directory():
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "TextCopy"


@dataclass
class Config:
    output_dir: Path = field(default_factory=lambda: Path.home() / "Documents/TextCopy")
    template_path: str = ""
    codex_enabled: bool = True
    claude_enabled: bool = True
    notify: bool = True
    codex_root: Path = field(default_factory=lambda: Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "sessions")
    claude_root: Path = field(default_factory=lambda: Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects")

    @classmethod
    def from_dict(cls, values):
        defaults = cls()
        clean = {name: values.get(name, getattr(defaults, name)) for name in cls.__dataclass_fields__}
        for name in ("output_dir", "codex_root", "claude_root"):
            value = str(clean[name]).strip()
            if not value:
                raise ValueError(f"{name.replace('_', ' ')} cannot be empty.")
            clean[name] = Path(os.path.expandvars(value)).expanduser().absolute()
        clean["template_path"] = str(clean["template_path"]).strip()
        for name in ("codex_enabled", "claude_enabled", "notify"):
            if not isinstance(clean[name], bool):
                raise ValueError(f"{name} must be true or false.")
        return cls(**clean)

    def to_dict(self):
        return {key: str(value) if isinstance(value, Path) else value
                for key, value in self.__dict__.items()}

    def read_template(self):
        template = (Path(self.template_path).expanduser().read_text(encoding="utf-8-sig")
                    if self.template_path else DEFAULT_TEMPLATE)
        if not re.search(r"\{\{\s*prompt\s*\}\}", template):
            raise ValueError("The Markdown template must contain {{prompt}}.")
        return template


def load_config(directory):
    path = directory / "config.json"
    if path.exists():
        return Config.from_dict(json.loads(path.read_text(encoding="utf-8-sig")))
    return Config()


def save_config(directory, config):
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / "config.json.tmp"
    temporary.write_text(json.dumps(config.to_dict(), indent=2) + "\n", encoding="utf-8")
    temporary.replace(directory / "config.json")


def parse_time(value):
    try:
        if isinstance(value, (float, int)):
            return datetime.fromtimestamp(value, timezone.utc)
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo else result.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        return None


@dataclass(frozen=True)
class Prompt:
    app: str
    session_id: str
    message_id: str
    timestamp: datetime
    text: str
    cwd: str = ""

    @property
    def key(self):
        identity = "\0".join((self.app, self.session_id, self.message_id))
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def codex_metadata(path):
    with path.open("rb") as stream:
        try:
            first = json.loads(stream.readline())
        except (ValueError, UnicodeError):
            return {}
    if not isinstance(first, dict) or first.get("type") != "session_meta":
        return {}
    payload = first.get("payload", {})
    if not isinstance(payload, dict):
        return {}
    return {key: payload.get(key, "") for key in ("id", "originator", "cwd", "thread_source", "source")}


def codex_prompt(row, metadata):
    if (str(metadata.get("originator", "")).casefold() != "codex desktop"
            or metadata.get("thread_source") not in (None, "", "user")
            or isinstance(metadata.get("source"), dict)):
        return None
    payload = row.get("payload", {})
    if row.get("type") != "response_item" or payload.get("type") != "message" or payload.get("role") != "user":
        return None
    parts = payload.get("content", [])
    if not isinstance(parts, list):
        return None
    passthrough = payload.get("internal_chat_message_metadata_passthrough") or {}
    kinds = passthrough.get("content_item_kinds", [])
    origins = passthrough.get("content_item_metadata", [])
    texts = []
    for index, part in enumerate(parts):
        if not isinstance(part, dict) or part.get("type") not in ("input_text", "text"):
            continue
        if kinds and (index >= len(kinds) or kinds[index] != "user.text"):
            continue
        if origins and (index >= len(origins) or origins[index].get("provenance", {}).get("type") != "user"):
            continue
        text = part.get("text", "")
        if isinstance(text, str):
            texts.append(text)
    text = "\n\n".join(texts)
    if not text.strip():
        return None
    if not kinds and not origins and text.lstrip().startswith((
        "# AGENTS.md instructions for ", "<environment_context>", "<turn_aborted>",
        "<subagent_notification>", "<collaboration_notification>")):
        return None
    timestamp = parse_time(passthrough.get("create_time")) or parse_time(row.get("timestamp"))
    message_id = payload.get("id") or passthrough.get("turn_id")
    if not timestamp or not message_id or not metadata.get("id"):
        return None
    return Prompt("Codex Desktop", str(metadata["id"]), str(message_id), timestamp,
                  text, str(metadata.get("cwd", "")))


def claude_prompt(row):
    if (row.get("type") != "user" or row.get("entrypoint") != "claude-desktop"
            or row.get("isSidechain") or row.get("isMeta") or row.get("isCompactSummary")
            or row.get("sourceToolAssistantUUID") or "toolUseResult" in row):
        return None
    message = row.get("message", {})
    if message.get("role") != "user":
        return None
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        if any(isinstance(part, dict) and part.get("type") == "tool_result" for part in content):
            return None
        text = "\n\n".join(part["text"] for part in content if isinstance(part, dict)
                           and part.get("type") == "text" and isinstance(part.get("text"), str))
    else:
        return None
    if not text.strip() or text.lstrip().startswith(("<local-command-caveat>", "<local-command-stdout>",
                                                   "<system-reminder>", "<task-notification>",
                                                   "[Request interrupted by user")):
        return None
    timestamp = parse_time(row.get("timestamp"))
    if not timestamp or not row.get("uuid") or not row.get("sessionId"):
        return None
    return Prompt("Claude Code", str(row["sessionId"]), str(row["uuid"]), timestamp,
                  text, str(row.get("cwd", "")))


def render_note(prompt, template):
    local = prompt.timestamp.astimezone()
    title = next((line.strip().lstrip("# ") for line in prompt.text.splitlines() if line.strip()), "Prompt")[:100]
    title = re.sub(r"[\x00-\x1f]", " ", title)
    values = {"prompt": prompt.text, "app": prompt.app, "timestamp": local.isoformat(timespec="seconds"),
              "date": local.strftime("%Y-%m-%d"), "time": local.strftime("%H:%M:%S"),
              "session_id": prompt.session_id, "prompt_id": prompt.message_id, "cwd": prompt.cwd,
              "title": title, "title_yaml": json.dumps(title, ensure_ascii=False),
              "session_id_yaml": json.dumps(prompt.session_id, ensure_ascii=False)}
    rendered = re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: values.get(m[1], m[0]), template)
    return rendered.rstrip("\r\n") + f"\n\n<!-- textcopy:{prompt.key} -->\n"


class Monitor:
    """Tail new submissions; commit pending note and transcript cursor together."""

    def __init__(self, directory, config, emit=None, now=None):
        directory.mkdir(parents=True, exist_ok=True)
        self.config, self.emit = config, emit or (lambda event: None)
        self.paused = False
        self.db = sqlite3.connect(directory / "state.sqlite3", timeout=10)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS files (
                path TEXT PRIMARY KEY, offset INTEGER NOT NULL, identity TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY, target TEXT NOT NULL, body TEXT NOT NULL, saved INTEGER NOT NULL DEFAULT 0);
        """)
        started = self.db.execute("SELECT value FROM settings WHERE key='started'").fetchone()
        if started:
            self.started = parse_time(started[0])
        else:
            self.started = now or datetime.now(timezone.utc)
            with self.db:
                for _, path in self.paths():
                    try:
                        stat = path.stat()
                        self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)",
                                        (str(path), stat.st_size, self.identity(stat)))
                    except OSError:
                        LOG.warning("Could not baseline transcript: %s", path)
                self.db.execute("INSERT INTO settings VALUES ('started', ?)", (self.started.isoformat(),))
        self.metadata = {}
        self.last_status = None

    @staticmethod
    def identity(stat):
        return f"{stat.st_dev}:{stat.st_ino}"

    def paths(self):
        if self.config.codex_root.is_dir():
            for path in self.config.codex_root.rglob("*.jsonl"):
                yield "codex", path
        if self.config.claude_root.is_dir():
            for path in self.config.claude_root.glob("*/*.jsonl"):
                yield "claude", path

    def queue_prompt(self, prompt):
        if self.db.execute("SELECT 1 FROM notes WHERE id=?", (prompt.key,)).fetchone():
            return
        template = self.config.read_template()
        app = "Codex" if prompt.app == "Codex Desktop" else "Claude"
        stamp = prompt.timestamp.astimezone().strftime("%Y-%m-%d %H%M%S")
        target = self.config.output_dir / f"{stamp} {app} {prompt.key[:16]}.md"
        self.db.execute("INSERT INTO notes (id, target, body) VALUES (?, ?, ?)",
                        (prompt.key, str(target), render_note(prompt, template)))

    def consume(self, source, path):
        stat = path.stat()
        identity = self.identity(stat)
        stored = self.db.execute("SELECT offset, identity FROM files WHERE path=?", (str(path),)).fetchone()
        offset = stored[0] if stored and stored[1] == identity and stored[0] <= stat.st_size else 0
        if stored and offset == stat.st_size and stored[1] == identity:
            return
        enabled = self.config.codex_enabled if source == "codex" else self.config.claude_enabled
        cache_key = (str(path), identity)
        if source == "codex" and not self.metadata.get(cache_key):
            self.metadata[cache_key] = codex_metadata(path)
        with self.db, path.open("rb") as stream:
            stream.seek(offset)
            for _ in range(2000):
                position = stream.tell()
                line = stream.readline()
                if not line:
                    break
                if not line.endswith(b"\n"):
                    stream.seek(position)
                    break
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        continue
                    prompt = (codex_prompt(row, self.metadata[cache_key]) if source == "codex"
                              else claude_prompt(row))
                except (ValueError, UnicodeError, AttributeError, TypeError, KeyError):
                    LOG.warning("Skipping malformed transcript record in %s at %s", path, position)
                    continue
                if enabled and not self.paused and prompt and prompt.timestamp >= self.started:
                    self.queue_prompt(prompt)
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)",
                            (str(path), stream.tell(), identity))

    def deliver(self):
        errors = []
        for key, target_text, body in self.db.execute(
                "SELECT id, target, body FROM notes WHERE saved=0 ORDER BY rowid LIMIT 100").fetchall():
            target = Path(target_text)
            temporary = target.with_suffix(".md.textcopy-pending")
            try:
                if not target.parent.is_dir():
                    raise OSError("Notes folder is unavailable")
                if target.exists():
                    if f"<!-- textcopy:{key} -->" not in target.read_text(encoding="utf-8"):
                        raise OSError("A different note already uses this filename")
                else:
                    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
                        stream.write(body)
                        stream.flush()
                        os.fsync(stream.fileno())
                    if os.name == "nt":
                        temporary.rename(target)  # Atomic; never overwrites on Windows.
                    else:
                        os.link(temporary, target)
                        temporary.unlink()
                with self.db:
                    self.db.execute("UPDATE notes SET saved=1, body='' WHERE id=?", (key,))
                self.emit(("saved", target))
            except (OSError, UnicodeError) as error:
                errors.append(f"{target.parent}: {error}")
        return errors

    def poll(self):
        errors = []
        for source, path in self.paths():
            try:
                self.consume(source, path)
            except (OSError, ValueError) as error:
                LOG.warning("Cannot read transcript %s: %s", path, error)
                errors.append("Cannot read a transcript or template; will retry.")
        errors.extend(self.deliver())
        pending = self.db.execute("SELECT COUNT(*) FROM notes WHERE saved=0").fetchone()[0]
        if errors:
            status = ("error", f"{pending} pending; will retry. {errors[0]}")
        else:
            status = ("status", "Paused" if self.paused else "Watching submitted prompts")
        if status != self.last_status:
            self.emit(status)
            self.last_status = status

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
