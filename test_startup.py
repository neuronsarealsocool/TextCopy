from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import uuid

import textcopy


@unittest.skipUnless(sys.platform == "win32", "Windows startup")
class StartupTests(unittest.TestCase):
    def test_registration(self):
        import winreg
        key = "Software\\TextCopyTest-" + uuid.uuid4().hex
        directory = textcopy.data_directory()
        with patch.object(textcopy, "RUN_KEY", key), patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", r"C:\My Apps\TextCopy.exe"):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
                winreg.SetValueEx(handle, "Other", 0, winreg.REG_SZ, "untouched")
            try:
                self.assertIsNone(textcopy.startup_value())
                for _ in range(2):
                    textcopy.set_startup(directory, True)
                    self.assertEqual(textcopy.startup_value(), r'"C:\My Apps\TextCopy.exe"')
                textcopy.set_startup(Path("different profile"), False)
                self.assertIsNotNone(textcopy.startup_value())
                for _ in range(2):
                    textcopy.set_startup(directory, False)
                    self.assertIsNone(textcopy.startup_value())
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                    self.assertEqual(winreg.QueryValueEx(handle, "Other")[0], "untouched")
            finally:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)

    def test_custom_profile(self):
        with patch.object(sys, "frozen", True, create=True):
            path = Path("custom profile").resolve()
            self.assertTrue(textcopy.startup_command(path).endswith(f'--data-dir "{path}"'))
