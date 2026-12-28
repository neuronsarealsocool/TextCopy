"""Normalize submitted attachments and write vault-local Markdown links."""
import base64
import hashlib
import logging
import mimetypes
import os
from pathlib import Path
import re
import tempfile

IMAGES = set("jpg jpeg png webp gif bmp avif heic tif tiff".split())
MEDIA = set("mp3 wav m4a flac ogg opus aac mp4 mov webm mkv m4v avi".split())
ALLOWED = IMAGES | MEDIA | set("pdf txt md rtf csv tsv json doc docx xls xlsx ppt pptx odt ods odp epub pages numbers".split())
LIMIT = 100 * 1024 * 1024


def attachment(name, data):
    clean = re.sub(r"[^\w.-]", "_", Path(name).name).lstrip(".")[-100:]
    if not data or len(data) > LIMIT or Path(clean).suffix[1:].lower() not in ALLOWED:
        return None
    return clean, data


def inline(value, name="", mime=""):
    if not isinstance(value, str) or len(value) > LIMIT * 4 // 3 + 200:
        return None
    if value.startswith("data:"):
        header, _, value = value.partition(",")
        if not header.endswith(";base64"):
            return None
        mime = header[5:-7]
    if not name and mime == "image/jpeg":
        name = "attachment.jpg"
    if not name and mime:
        name = "attachment" + (mimetypes.guess_extension(mime) or "")
    try:
        return attachment(name, base64.b64decode(value, validate=True))
    except (ValueError, TypeError):
        return None


def local(path):
    try:
        if (".." in path.parts or any(part.startswith(".") for part in path.parts if part != ".codex")
                or not path.is_absolute() or str(path).startswith(("//", "\\\\"))
                or ":" in str(path)[2:] or path.is_symlink() or not path.is_file()
                or path.suffix[1:].lower() not in ALLOWED or path.stat().st_size > LIMIT):
            return None
        with path.open("rb") as stream:
            return attachment(path.name, stream.read(LIMIT + 1))
    except (OSError, ValueError):
        return None


def codex_files(text, embedded):
    parts = re.split(r"(?m)^## My request(?: for Codex)?:[ \t]*\r?\n?", text, maxsplit=1)
    head = parts[0]
    files = []
    if len(parts) == 2 and head.strip().startswith(("# Files mentioned by the user:", "# Files pasted by the user:")):
        for line in head.splitlines():
            if not line.startswith("## ") or ": " not in line:
                continue
            label, _, raw = line[3:].rpartition(": ")
            path = Path(raw.strip())
            pasted = (label.startswith('"') and path.name == "Pasted text.txt"
                      and path.parent.parent == Path.home() / ".codex/attachments")
            if (".codex" in path.parts and not pasted) or (label != path.name and not pasted):
                continue
            file = local(path)
            if path.suffix[1:].lower() in IMAGES and embedded:
                file = file or embedded[0]
                embedded.pop(0)
            files.append(file)
        if files:
            text = parts[1].lstrip("\r\n")
    return text, files + embedded


def combine(text, files):
    if any(item is None for item in files):
        logging.warning("A submitted attachment was unavailable or unsupported")
        text = (text + "\n\n" if text else "") + "[Attachment unavailable or unsupported]"
    return text, tuple(item for item in files if item)


def save_file(note, name, data):
    folder = note.parent / "TextCopy"
    folder.mkdir(exist_ok=True)
    if folder.resolve().parent != note.parent.resolve() or folder.is_symlink():
        raise OSError("Unsafe attachment directory")
    digest = hashlib.sha256(data).hexdigest()
    dest = folder / (digest[:20] + "-" + name)
    if dest.is_symlink():
        raise OSError("Unsafe attachment destination")
    if dest.exists():
        if hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
            raise OSError("Attachment was changed outside TextCopy")
    else:
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
            tmp = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                tmp.rename(dest)
            finally:
                tmp.unlink(missing_ok=True)
    embed = "!" if dest.suffix[1:].lower() in IMAGES | MEDIA | {"pdf"} else ""
    return f"{embed}[{name}](TextCopy/{dest.name})"
