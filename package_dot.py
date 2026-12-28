from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys


def package(destination):
    root = Path(__file__).resolve().parent
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        for name in ("SKILL.md", "agents/openai.yaml", "scripts/submit.py"):
            archive.write(root / "skills/textcopy-dot" / name, "textcopy-dot/" + name)
        archive.write(root / "attachments.py", "textcopy-dot/scripts/attachments.py")
        archive.write(root / "capture.py", "textcopy-dot/scripts/capture.py")
        archive.write(root / "DOT-SETUP.md", "textcopy-dot/DOT-SETUP.md")


if __name__ == "__main__":
    package(sys.argv[1])
