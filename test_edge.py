import json
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

from capture import Config, Monitor


class HappyEdgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.notes = root / 'notes'
        self.notes.mkdir()
        self.note = self.notes / 'today.md'
        self.note.write_text(datetime.now().strftime('%Y-%m-%d') + '\n#thino/multi\n')
        self.monitor = Monitor(root, Config(output_dir=self.notes, codex_root=root/'c',
                                            claude_root=root/'a', prompt_code_block=True))
        self.addCleanup(self.monitor.close)
        self.monitor.edge_inbox.mkdir()
        self.path = self.monitor.edge_inbox / (str(uuid.uuid4()) + '.json')

    def send(self, kind='submitted'):
        self.path.write_text(json.dumps(dict(id=self.path.stem, kind=kind, conversationId="private", conversationTitle="Planning:",
            submitted=datetime.now(timezone.utc).isoformat(), text='Hello 🦘\nEdge')))
        self.monitor.poll()

    def test_delivery_retry_and_code_block(self):
        self.send()
        self.send()
        self.assertIn("**Happy Web - Planning:**\n\n" + chr(96)*3, self.note.read_text(encoding="utf8"))
        self.assertFalse(self.path.exists())
        self.assertEqual(self.note.read_text(encoding='utf8').count('```\nHello 🦘\nEdge\n```'), 1)

    def test_no_note_no_creation(self):
        self.note.unlink()
        self.send()
        self.assertFalse(list(self.notes.iterdir()))

    def test_no_selection_or_paused_drafts(self):
        self.send('selection')
        self.monitor.paused = True
        self.send()
        self.assertNotIn('Hello', self.note.read_text())

    def test_ordered_attachment_batch(self):
        parts = [self.path.with_suffix(f".{i}.part") for i in range(2)]
        for i, part in enumerate(parts):
            part.write_bytes(bytes([i]))
        self.monitor.poll()
        self.assertFalse((self.notes / "TextCopy").exists())
        self.path.write_text(json.dumps(dict(id=self.path.stem, kind="submitted",
            submitted=datetime.now(timezone.utc).isoformat(), text="Caption",
            names=["report.pdf", "pic.png"])))
        self.monitor.poll()
        text = self.note.read_text()
        self.assertLess(text.index("[report.pdf]"), text.index("[pic.png]"))
        self.assertLess(text.index("[pic.png]"), text.index("Caption"))
        self.assertFalse(any(self.monitor.edge_inbox.iterdir()))

    def test_attachment_only(self):
        self.path.with_suffix(".0.part").write_bytes(b"hello")
        self.path.write_text(json.dumps(dict(id=self.path.stem, kind="submitted",
            submitted=datetime.now(timezone.utc).isoformat(), text="", names=["example.txt"])))
        self.monitor.poll()
        self.assertIn("[example.txt]", self.note.read_text())
        self.assertNotIn(chr(96)*3, self.note.read_text())

    def test_missing_part_does_not_publish(self):
        self.path.write_text(json.dumps(dict(id=self.path.stem, kind="submitted",
            submitted=datetime.now(timezone.utc).isoformat(), text="Caption", names=["test.jpg"])))
        self.monitor.poll()
        self.assertNotIn("Caption", self.note.read_text())
