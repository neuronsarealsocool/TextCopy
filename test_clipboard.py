import unittest
from capture import Config
from unittest.mock import Mock
from textcopy import TrayApp


class ClipboardTests(unittest.TestCase):
    def test_opt_in(self):
        cfg = Config.from_dict({"notify": True})
        self.assertFalse(cfg.clipboard_notify or cfg.copy_selection)
        for field in ("clipboard_notify", "copy_selection"):
            with self.assertRaises(ValueError):
                Config.from_dict({field: "false"})
            cfg = Config.from_dict({field: True})
            self.assertTrue(getattr(Config.from_dict(cfg.to_dict()), field))

    def test_notifications(self):
        import queue
        app = Mock(events=queue.Queue(), config=Config(notify=False, clipboard_notify=True), paused=False)
        app.events.put(("clipboard", (app.clipboard, b"copied")))
        app.events.put(("clipboard", (object(), b"copied")))
        TrayApp.drain_events(app)
        app.icon.notify.assert_called_once_with("Copied to clipboard", "TextCopy")
        app.paused = True
        app.events.put(("clipboard", (app.clipboard, b"copied")))
        TrayApp.drain_events(app)
        app.icon.notify.assert_called_once()

    def test_pause_and_quit(self):
        app = Mock(config=Config(copy_selection=True), paused=True)
        proc = app.clipboard
        TrayApp.refresh_clipboard(app)
        proc.stdin.close.assert_called_once()
        self.assertIsNone(app.clipboard)
        app.paused = False
        app.stop.is_set.return_value = True
        TrayApp.refresh_clipboard(app)
        self.assertIsNone(app.clipboard)
