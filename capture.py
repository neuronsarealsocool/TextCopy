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
import time
from contextlib import closing, contextmanager

import attachments

VERSION = "0.00020"
LOG = logging.getLogger(__name__)


def data_directory():
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "TextCopy"


@dataclass
class Config:
    output_dir: Path = field(default_factory=lambda: Path.home() / "Documents/TextCopy")
    daily_marker: str = "#thino/multi"
    codex_enabled: bool = True
    claude_enabled: bool = True
    notify: bool = True
    codex_root: Path = field(default_factory=lambda: Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "sessions")
    claude_root: Path = field(default_factory=lambda: Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects")

    clipboard_notify: bool = False
    copy_selection: bool = False
    prompt_code_block: bool = False

    @classmethod
    def from_dict(cls, values):
        defaults = cls()
        clean = {name: values.get(name, getattr(defaults, name)) for name in cls.__dataclass_fields__}
        for name in ("output_dir", "codex_root", "claude_root"):
            value = str(clean[name]).strip()
            if not value:
                raise ValueError(f"{name.replace('_', ' ')} cannot be empty.")
            clean[name] = Path(os.path.expandvars(value)).expanduser().absolute()
        clean["daily_marker"] = str(clean["daily_marker"]).strip()
        if not clean["daily_marker"]:
            raise ValueError("The daily note marker cannot be empty.")
        for name in ("codex_enabled", "claude_enabled", "notify", "clipboard_notify", "copy_selection", "prompt_code_block"):
            if not isinstance(clean[name], bool):
                raise ValueError(f"{name} must be true or false.")
        return cls(**clean)

    def to_dict(self):
        return {key: str(value) if isinstance(value, Path) else value
                for key, value in self.__dict__.items()}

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
    files: tuple = ()

    @property
    def key(self):
        identity = "\0".join((self.app, self.session_id, self.message_id))
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def conversation_label(config, prompt, transcript=None, title="", reference=""):
    session = prompt.session_id
    if prompt.app == "Dot":
        return "**Dot - Main conversation:**"
    if prompt.app == "Codex Desktop":
        # threads.title can contain the entire first prompt. Only read the display name.
        db = config.codex_root.parent / "state_5.sqlite"
        try:
            with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=.1)) as conn:
                row = conn.execute("SELECT name FROM threads WHERE id=?", (session,)).fetchone()
                title = row[0] if row else ""
        except (OSError, sqlite3.Error):
            pass
    elif prompt.app == "Claude Code" and transcript:
        # Bound reads even when a transcript contains large base64 attachments.
        auto = custom = ""
        try:
            with transcript.open("rb") as stream:
                end = stream.seek(0, 2)
                for offset in sorted({0, max(0, end - 524288)}):
                    stream.seek(offset)
                    for line in stream.read(524288).splitlines():
                        if b'"ai-title"' not in line and b'"custom-title"' not in line:
                            continue
                        try:
                            row = json.loads(line)
                        except (ValueError, UnicodeError):
                            continue
                        if not isinstance(row, dict) or row.get("sessionId") != session:
                            continue
                        if row.get("type") == "custom-title":
                            custom = row.get("customTitle")
                        elif row.get("type") == "ai-title":
                            auto = row.get("aiTitle")
            title = custom or auto
        except OSError:
            pass
    if prompt.app != "Happy Web":
        reference = session
    name = " ".join(title.split()) if isinstance(title, str) else ""
    if name:
        name = name[:120] + ("..." if len(name) > 120 else "")
        name = re.sub(r"([\\*_\[\]<>#!~&|$^%=\x60])", r"\\\1", name)
    elif isinstance(reference, str) and reference:
        name = "Chat " + hashlib.sha256(reference.encode("utf8")).hexdigest()[:10]
    label = prompt.app + (" - " + name if name else "")
    return "**" + label.rstrip(":") + ":**"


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
    embedded = []
    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            continue
        if origins and (index >= len(origins) or origins[index].get("provenance", {}).get("type") != "user"):
            continue
        kind = kinds[index] if index < len(kinds) else None
        if part.get("type") in ("input_image", "input_file"):
            if not kinds or kind in ("user.image", "user.file"):
                embedded.append(attachments.inline(part.get("image_url") or part.get("file_data"),
                                                   part.get("filename", "")))
            continue
        if part.get("type") not in ("input_text", "text") or (kinds and kind != "user.text"):
            continue
        text = part.get("text", "")
        if isinstance(text, str):
            texts.append(text)
    text = "\n\n".join(texts)
    if not kinds and not origins and text.lstrip().startswith((
        "# AGENTS.md instructions for ", "<environment_context>", "<turn_aborted>",
        "<subagent_notification>", "<collaboration_notification>")):
        return None
    timestamp = parse_time(passthrough.get("create_time")) or parse_time(row.get("timestamp"))
    message_id = payload.get("id") or passthrough.get("turn_id")
    if not timestamp or not message_id or not metadata.get("id"):
        return None
    text, files = attachments.combine(*attachments.codex_files(text, embedded))
    if not text.strip() and not files:
        return None
    return Prompt("Codex Desktop", str(metadata["id"]), str(message_id), timestamp,
                  text, str(metadata.get("cwd", "")), files)


def claude_prompt(row):
    if (row.get("type") != "user" or row.get("entrypoint") != "claude-desktop"
            or row.get("isSidechain") or row.get("isMeta") or row.get("isCompactSummary")
            or row.get("sourceToolAssistantUUID") or "toolUseResult" in row):
        return None
    message = row.get("message", {})
    if message.get("role") != "user":
        return None
    content = message.get("content")
    files = []
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        if any(isinstance(part, dict) and part.get("type") == "tool_result" for part in content):
            return None
        text = "\n\n".join(part["text"] for part in content if isinstance(part, dict)
                           and part.get("type") == "text" and isinstance(part.get("text"), str))
    else:
        return None
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") in ("image", "document", "audio", "video"):
                source = part.get("source") or {}
                if source.get("type") == "base64":
                    files.append(attachments.inline(source.get("data"), mime=source.get("media_type")))
    text, files = attachments.combine(text, files)
    if (not text.strip() and not files) or text.lstrip().startswith(("<local-command-caveat>", "<local-command-stdout>",
                                                   "<system-reminder>", "<task-notification>",
                                                   "[Request interrupted by user")):
        return None
    timestamp = parse_time(row.get("timestamp"))
    if not timestamp or not row.get("uuid") or not row.get("sessionId"):
        return None
    return Prompt("Claude Code", str(row["sessionId"]), str(row["uuid"]), timestamp,
                  text, str(row.get("cwd", "")), files)


def daily_note_created(header, timestamp, marker, fallback_created=None):
    """Match the date at the start of the body, never quoted dates in prompts."""
    text = header.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    frontmatter = []
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            return None
        frontmatter, lines = lines[1:end], lines[end + 1:]
    nonempty = [line.strip() for line in lines if line.strip()]
    local = timestamp.astimezone()
    expected = {local.strftime("%d-%m-%Y"), local.strftime("%Y-%m-%d")}
    if not nonempty or nonempty[0] not in expected or marker not in nonempty[:8]:
        return None
    # Frontmatter is optional: phone-created notes may only have a body date.
    # Keep the existence-at-submission check using filesystem creation metadata.
    created_text = next((line.split(":", 1)[1].strip().strip("\"'") for line in frontmatter
                         if re.match(r"^created\s*:", line)), "")
    created = fallback_created
    if created_text:
        try:
            created = datetime.fromisoformat(created_text.replace("Z", "+00:00")).astimezone()
        except ValueError:
            pass
    if created is None:
        return None
    return created if created <= timestamp else None


def file_created(stat):
    """Use birth time on Windows; modified time is a conservative fallback."""
    birth = getattr(stat, "st_birthtime", None)
    if birth is None:
        birth = stat.st_ctime if os.name == "nt" else stat.st_mtime
    return datetime.fromtimestamp(birth, timezone.utc)


def find_daily_note(directory, timestamp, marker):
    if not directory.is_dir():
        raise OSError("Daily notes folder is unavailable")
    matches = []
    for path in directory.glob("*.md"):
        try:
            with path.open("rb") as stream:
                header = stream.read(8192)
                created = daily_note_created(header, timestamp, marker, file_created(os.fstat(stream.fileno())))
        except FileNotFoundError:
            continue
        except UnicodeError:
            continue
        if created:
            # Stable across edits and appends; never choose by modification time.
            number = re.search(r"(\d+)$", path.stem)
            matches.append((created, int(number[1]) if number else -1, path.name, path))
    return max(matches)[3] if matches else None


@contextmanager
def locked_note(path):
    """Open an EXISTING note and deny concurrent writes/deletes during the append."""
    if os.name == "nt":
        import ctypes
        import msvcrt
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                      ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        kernel.CreateFileW.restype = ctypes.c_void_p
        handle = kernel.CreateFileW(str(path), 0xC0000000, 1, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
        except Exception:
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel.CloseHandle(handle)
            raise
        with os.fdopen(descriptor, "r+b") as stream:
            yield stream
    else:
        import fcntl
        with path.open("r+b") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield stream


def code_block(text):
    # Keep even Markdown examples inside one copyable block.
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text}\n{fence}"


def append_chunk(existing, text, key):
    newline = b"\r\n" if b"\r\n" in existing else b"\n"
    spacing = b"" if existing.endswith(newline * 2) else newline if existing.endswith(newline) else newline * 2
    # The phone template already ends in a divider; reuse it for the first prompt.
    divider = b"" if existing.rstrip().endswith(b"\n---") else b"---" + newline * 2
    prompt = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline.decode())
    return spacing + divider + prompt.encode("utf-8") + newline * 2 + f"<!-- textcopy:{key} -->".encode() + newline


class Monitor:
    """Tail new submissions; commit pending note and transcript cursor together."""

    def __init__(self, directory, config, emit=None, now=None):
        directory.mkdir(parents=True, exist_ok=True)
        self.config, self.emit = config, emit or (lambda event: None)
        self.edge_inbox = directory / "edge-inbox"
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
            CREATE TABLE IF NOT EXISTS pending_labels (id TEXT PRIMARY KEY, label TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS pending_files (
                id TEXT, ordinal INTEGER, name TEXT, data BLOB, PRIMARY KEY(id, ordinal));
            CREATE TABLE IF NOT EXISTS daily_appends (
                id TEXT PRIMARY KEY, submitted TEXT NOT NULL, target TEXT NOT NULL,
                body TEXT NOT NULL, saved INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
                before_size INTEGER, before_hash TEXT, chunk BLOB);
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

    def queue_prompt(self, prompt, transcript=None, *, title="", reference=""):
        if (self.db.execute("SELECT 1 FROM notes WHERE id=?", (prompt.key,)).fetchone()
                or self.db.execute("SELECT 1 FROM daily_appends WHERE id=?", (prompt.key,)).fetchone()):
            return
        target, saved, reason = "", 0, ""
        try:
            found = find_daily_note(self.config.output_dir, prompt.timestamp, self.config.daily_marker)
            if found:
                target = str(found)
            else:
                saved, reason = 2, "No existing daily note for " + prompt.timestamp.astimezone().date().isoformat()
        except OSError:
            pass  # Offline folder: retain the prompt until eligibility can be checked.
        if saved == 2:
            LOG.info("Skipped prompt: %s", reason)
        self.db.execute("INSERT INTO daily_appends (id, submitted, target, body, saved, reason) VALUES (?, ?, ?, ?, ?, ?)",
                        (prompt.key, prompt.timestamp.astimezone(timezone.utc).isoformat(), target,
                         "" if saved else prompt.text, saved, reason))

        if not saved:
            label = conversation_label(self.config, prompt, transcript, title, reference)
            self.db.execute("INSERT INTO pending_labels VALUES (?,?)", (prompt.key, label))
            self.db.executemany("INSERT INTO pending_files VALUES (?,?,?,?)",
                                ((prompt.key, i, name, data) for i, (name, data) in enumerate(prompt.files)))

    def skip(self, key, reason):
        with self.db:
            self.db.execute("DELETE FROM pending_labels WHERE id=?", (key,))
            self.db.execute("DELETE FROM pending_files WHERE id=?", (key,))
            self.db.execute("UPDATE daily_appends SET saved=2, body='', chunk=NULL, reason=? WHERE id=?", (reason, key))

    def append_existing(self, key, target, text, timestamp):
        with locked_note(target) as stream:
            existing = stream.read()
            if f"<!-- textcopy:{key} -->".encode() in existing:
                return True
            if not daily_note_created(existing[:8192], timestamp, self.config.daily_marker,
                                      file_created(os.fstat(stream.fileno()))):
                self.skip(key, "Daily note no longer matches the submission date")
                return False
            size, digest, chunk = self.db.execute(
                "SELECT before_size, before_hash, chunk FROM daily_appends WHERE id=?", (key,)).fetchone()
            links = [attachments.save_file(target, name, data) for name, data in self.db.execute(
                "SELECT name,data FROM pending_files WHERE id=? ORDER BY ordinal", (key,))]
            if self.config.prompt_code_block and text.strip():
                text = code_block(text)
            if links:
                text = "\n\n".join(links + ([text] if text.strip() else []))
            label = self.db.execute("SELECT label FROM pending_labels WHERE id=?", (key,)).fetchone()
            if label:
                text = label[0] + "\n\n" + text
            if size is None:
                size, digest = len(existing), hashlib.sha256(existing).hexdigest()
                chunk = append_chunk(existing, text, key)
                # Persist the append intent before touching the user's note.
                with self.db:
                    self.db.execute("UPDATE daily_appends SET before_size=?, before_hash=?, chunk=? WHERE id=?",
                                    (size, digest, chunk, key))
                written = 0
            else:
                tail = existing[size:]
                if (len(existing) < size or hashlib.sha256(existing[:size]).hexdigest() != digest
                        or len(tail) > len(chunk) or tail != chunk[:len(tail)]):
                    raise OSError("Note changed during an incomplete append; preserved for review")
                written = len(tail)
            stream.seek(0, os.SEEK_END)
            remainder = memoryview(chunk)[written:]
            while remainder:
                count = stream.write(remainder)
                if not count:
                    raise OSError("Could not finish appending the prompt")
                remainder = remainder[count:]
            stream.flush()
            os.fsync(stream.fileno())
            return True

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
                    self.queue_prompt(prompt, path)
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)",
                            (str(path), stream.tell(), identity))

    def deliver(self):
        errors = []
        for key, submitted, target_text, body in self.db.execute(
                "SELECT id, submitted, target, body FROM daily_appends WHERE saved=0 ORDER BY submitted, rowid LIMIT 100").fetchall():
            target = Path(target_text) if target_text else None
            try:
                timestamp = parse_time(submitted)
                if target is None:
                    target = find_daily_note(self.config.output_dir, timestamp, self.config.daily_marker)
                    if target is None:
                        self.skip(key, "No existing daily note for " + timestamp.astimezone().date().isoformat())
                        continue
                    with self.db:
                        self.db.execute("UPDATE daily_appends SET target=? WHERE id=?", (str(target), key))
                if not self.append_existing(key, target, body, timestamp):
                    continue
                with self.db:
                    self.db.execute("DELETE FROM pending_labels WHERE id=?", (key,))
                    self.db.execute("DELETE FROM pending_files WHERE id=?", (key,))
                    self.db.execute("UPDATE daily_appends SET saved=1, body='', chunk=NULL WHERE id=?", (key,))
                self.emit(("saved", target))
            except FileNotFoundError:
                if target and target.parent.is_dir():
                    self.skip(key, "Daily note was removed; no replacement created")
                else:
                    errors.append("Daily notes folder is unavailable; will retry")
            except (OSError, UnicodeError) as error:
                errors.append(str(error))
        return errors

    def consume_edge(self):
        """Take only complete, atomic messages from the opt-in Edge native host."""
        if not self.edge_inbox.is_dir():
            return
        # Clear interrupted transfers only when there is no committed message.
        if time.monotonic() >= getattr(self, "next_edge_cleanup", 0):
            self.next_edge_cleanup = time.monotonic() + 300
            for part in self.edge_inbox.glob("*.part"):
                if (re.fullmatch(r"[0-9a-f-]{36}\.\d{1,2}\.part", part.name)
                        and part.stat().st_mtime < time.time() - 3600
                        and not (self.edge_inbox / (part.name[:36] + ".json")).exists()):
                    part.unlink(missing_ok=True)
        for path in sorted(self.edge_inbox.glob("*.json")):
            if not re.fullmatch(r"[0-9a-f-]{36}", path.stem):
                continue
            try:
                if path.is_symlink() or path.stat().st_size > 12_000_000:
                    raise ValueError("Invalid Edge message file")
                record = json.loads(path.read_bytes())
                if not isinstance(record, dict) or record.get("kind") != "submitted":
                    raise ValueError("Unexpected Edge message")
                text = record.get("text")
                stamp = parse_time(record.get("submitted"))
                names = record.get("names")
                if names is None:
                    names = []
                if (not isinstance(names, list) or len(names) > 20 or
                        any(not isinstance(name, str) or not name or len(name) > 255 for name in names)):
                    raise ValueError("Invalid attachment names")
                parts = [path.with_suffix(f".{i}.part") for i in range(len(names))]
                if (record.get("id") != path.stem or not stamp or
                        not isinstance(text, str) or (not text.strip() and not parts)):
                    raise ValueError("Invalid submission")
                if stamp >= self.started and not self.paused:
                    # Browser names are display labels only. Read bytes by ID and index.
                    files = []
                    for name, part in zip(names, parts):
                        if (part.is_symlink() or not part.is_file()
                                or part.stat().st_size > 10 * 1024 * 1024):
                            raise ValueError("Invalid staged attachment")
                        files.append(attachments.attachment(name, part.read_bytes()))
                    text, files = attachments.combine(text, files)
                    with self.db:
                        self.queue_prompt(Prompt("Happy Web", "Edge", path.stem, stamp, text, files=files),
                                          title=record.get("conversationTitle"),
                                          reference=record.get("conversationId"))
                path.unlink()
                for part in parts:
                    part.unlink(missing_ok=True)
            except (ValueError, TypeError, AttributeError, OverflowError):
                LOG.warning("Invalid Edge message %s", path.stem)
                path.replace(path.with_suffix(".invalid"))

    def poll(self):
        errors = []
        for source, path in self.paths():
            try:
                self.consume(source, path)
            except (OSError, ValueError) as error:
                LOG.warning("Cannot read transcript %s: %s", path, error)
                errors.append("Cannot read a transcript or daily note; will retry.")
        try:
            self.consume_edge()
        except OSError:
            LOG.warning("Cannot access Happy Web inbox")
            errors.append("Happy Web inbox unavailable")
        errors.extend(self.deliver())
        pending = self.db.execute("SELECT COUNT(*) FROM daily_appends WHERE saved=0").fetchone()[0]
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
