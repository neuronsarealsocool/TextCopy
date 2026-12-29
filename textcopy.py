"""Append submitted Codex Desktop and Claude Code prompts to existing daily notes."""

import argparse
import ctypes
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import threading
import subprocess
import sys

from capture import Config, Monitor, VERSION, data_directory, load_config, save_config


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command(directory):
    args = [sys.executable]
    if not getattr(sys, "frozen", False):
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.exists():
            args[0] = str(pythonw)
        args.append(str(Path(__file__).resolve()))
    if directory.resolve() != data_directory().resolve():
        args.extend(["--data-dir", str(directory.resolve())])
    return subprocess.list2cmdline(args)


def startup_value():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, "TextCopy")[0]
    except FileNotFoundError:
        return None


def set_startup(directory, enabled):
    import winreg
    current = startup_value()
    command = startup_command(directory)
    if current == command and not enabled:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "TextCopy")
    elif enabled and current != command:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "TextCopy", 0, winreg.REG_SZ, command)


class SingleInstance:
    def __init__(self, directory):
        self.handle = None
        if os.name == "nt":
            import hashlib
            name = hashlib.sha256(str(directory.resolve()).casefold().encode()).hexdigest()[:24]
            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            self.kernel.CreateMutexW.restype = ctypes.c_void_p
            self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            self.handle = self.kernel.CreateMutexW(None, False, "Local\\TextCopy-" + name)
            error = ctypes.get_last_error()
            if not self.handle:
                raise OSError(error, "Cannot create TextCopy instance lock")
            if error == 183:
                self.close()
                raise RuntimeError("TextCopy is already running. Use its tray icon for Settings.")

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class EdgeSignals:
    """Signal tray state to the optional Edge host without polling or a server."""
    def __init__(self, directory):
        self.handles = []
        if os.name != "nt" or directory.resolve() != data_directory().resolve():
            return
        k = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        k.CreateEventW.restype = ctypes.c_void_p
        for func in (k.SetEvent, k.ResetEvent, k.CloseHandle):
            func.argtypes = [ctypes.c_void_p]
        for name in ("HappyWeb", "HappyCopy"):
            handle = k.CreateEventW(None, True, False, "Local\\TextCopy-" + name)
            if not handle:
                self.close()
                logging.warning("Could not initialize Happy Web integration")
                return
            self.handles.append(handle)

    def update(self, active, copy):
        for handle, enabled in zip(self.handles, (active, active and copy)):
            (self.kernel.SetEvent if enabled else self.kernel.ResetEvent)(handle)

    def close(self):
        for handle in self.handles:
            self.kernel.ResetEvent(handle)
            self.kernel.CloseHandle(handle)
        self.handles.clear()


class TrayApp:
    def __init__(self, directory, config):
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        import pystray
        from PIL import Image, ImageDraw

        self.filedialog, self.messagebox = filedialog, messagebox
        self.directory, self.config = directory, config
        self.commands, self.events = queue.Queue(), queue.Queue()
        self.stop = threading.Event()
        self.paused = False
        self.root = tk.Tk()
        self.root.title(f"TextCopy {VERSION}")
        self.root.withdraw()
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)
        self.root.resizable(False, False)
        self.status = tk.StringVar(value="Starting prompt watcher…")
        frame = ttk.Frame(self.root, padding=18)
        frame.grid(sticky="nsew")
        ttk.Label(frame, text="Append submitted prompts to daily notes", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 14))
        ttk.Label(frame, text="Existing daily notes folder").grid(row=1, column=0, columnspan=3, sticky="w")
        self.output = tk.StringVar(value=str(config.output_dir))
        ttk.Entry(frame, textvariable=self.output, width=65).grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Button(frame, text="Browse…", command=self.browse_output).grid(row=2, column=2, padx=(8, 0))
        ttk.Label(frame, text="Uses the date at the top of an existing note and its " + config.daily_marker + " marker.\n"
                  "Prompts are skipped on days without a note. Entries are separated by ---.",
                  wraplength=530).grid(row=3, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.codex = tk.BooleanVar(value=config.codex_enabled)
        self.claude = tk.BooleanVar(value=config.claude_enabled)
        self.prompt_code_block = tk.BooleanVar(value=config.prompt_code_block)
        ttk.Checkbutton(frame, text="Put prompt text in a copyable Obsidian code block",
                        variable=self.prompt_code_block).grid(row=4, columnspan=3, sticky="w", pady=(12, 0))
        self.notify = tk.BooleanVar(value=config.notify)
        ttk.Checkbutton(frame, text="Codex Desktop", variable=self.codex).grid(row=5, column=0, sticky="w", pady=(14, 0))
        ttk.Checkbutton(frame, text="Claude Desktop — Code tab", variable=self.claude).grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(frame, text="Notify when a note is saved", variable=self.notify).grid(row=7, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Only submitted prompts. Drafts and assistant replies are excluded.").grid(
            row=8, column=0, columnspan=3, sticky="w", pady=(12, 4))
        ttk.Label(frame, textvariable=self.status, wraplength=530).grid(row=9, column=0, columnspan=3, sticky="w")
        ttk.Button(frame, text="Save settings", command=self.save_settings).grid(row=17, column=2, pady=(14, 0))
        ttk.Button(frame, text="Open notes folder", command=self.open_folder).grid(row=17, column=0, sticky="w", pady=(14, 0))
        self.edge = EdgeSignals(directory)
        self.clipboard = None
        self.clipboard_notify = tk.BooleanVar(value=config.clipboard_notify)
        self.copy_selection = tk.BooleanVar(value=config.copy_selection)
        ttk.Separator(frame).grid(row=10, columnspan=3, sticky="ew", pady=12)
        ttk.Label(frame, text="Windows clipboard", font=("Segoe UI", 11, "bold")).grid(
            row=11, columnspan=3, sticky="w")
        ttk.Checkbutton(frame, text="Notify me when anything is copied", variable=self.clipboard_notify).grid(
            row=12, columnspan=3, sticky="w")
        ttk.Checkbutton(frame, text="Copy selected text when I release the left mouse button",
                        variable=self.copy_selection).grid(row=13, columnspan=3, sticky="w")
        ttk.Label(frame, text="Applies across supported apps. Selected text replaces the clipboard.").grid(
            row=14, columnspan=3, sticky="w")
        self.startup = tk.BooleanVar()
        ttk.Separator(frame).grid(row=15, columnspan=3, sticky="ew", pady=12)
        self.startup_box = ttk.Checkbutton(frame, text="Start with Windows", variable=self.startup)
        self.startup_box.grid(row=16, columnspan=3, sticky="w")
        self.refresh_startup()
        self.images = {}
        for name, color in [("watching", "#22aa66"), ("paused", "#888888"), ("error", "#dd9922")]:
            image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(image).ellipse((6, 6, 58, 58), fill=color)
            self.images[name] = image
        self.icon = pystray.Icon("textcopy", self.images["watching"], "TextCopy — Watching submitted prompts",
            pystray.Menu(
                pystray.MenuItem("Settings", lambda *_: self.events.put(("settings", None)), default=True),
                pystray.MenuItem("Open notes folder", lambda *_: self.events.put(("folder", None))),
                pystray.MenuItem("Pause capture", self.toggle_pause, checked=lambda _: self.paused),
                pystray.MenuItem("Quit", lambda *_: self.events.put(("quit", None))),
            ))
        self.worker = threading.Thread(target=self.watch, name="TextCopy watcher", daemon=True)

    def browse_output(self):
        folder = self.filedialog.askdirectory(initialdir=self.output.get(), parent=self.root)
        if folder:
            self.output.set(folder)

    def open_folder(self):
        try:
            os.startfile(str(self.config.output_dir))
        except OSError as error:
            self.messagebox.showerror("TextCopy", str(error), parent=self.root)

    def refresh_startup(self):
        try:
            self.startup.set(startup_value() == startup_command(self.directory))
            self.startup_box.state(["!disabled"])
        except OSError:
            logging.exception("Unable to read Windows startup settings")
            self.startup_box.state(["disabled"])

    def save_settings(self):
        try:
            cfg = Config.from_dict({**self.config.to_dict(), "output_dir": self.output.get(),
                "prompt_code_block": self.prompt_code_block.get(),
                "codex_enabled": self.codex.get(),
                "claude_enabled": self.claude.get(), "notify": self.notify.get(),
                "clipboard_notify": self.clipboard_notify.get(), "copy_selection": self.copy_selection.get()})
            if cfg.output_dir != self.config.output_dir and not cfg.output_dir.is_dir():
                raise ValueError("Choose an existing daily notes folder.")
            save_config(self.directory, cfg)
            if not self.startup_box.instate(["disabled"]):
                set_startup(self.directory, self.startup.get())
        except (ValueError, OSError) as error:
            self.messagebox.showerror("Cannot save settings", str(error), parent=self.root)
            return
        self.config = cfg
        self.edge.update(not self.paused, cfg.copy_selection)
        self.refresh_clipboard()
        self.commands.put(("config", cfg))
        self.root.withdraw()

    def toggle_pause(self, *_):
        self.paused = not self.paused
        self.edge.update(not self.paused, self.config.copy_selection)
        self.events.put(("refresh", None))
        self.commands.put(("pause", self.paused))

    def refresh_clipboard(self):
        old, self.clipboard = self.clipboard, None
        if old is not None:
            old.stdin.close()
            try:
                old.wait(timeout=1)
            except subprocess.TimeoutExpired:
                old.kill()
                old.wait()
        flags = self.config.clipboard_notify, self.config.copy_selection
        if self.stop.is_set() or self.paused or not any(flags):
            return
        folder = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).parent / "build"
        try:
            proc = subprocess.Popen([folder / "ClipboardWatcher.exe", *map(lambda b: str(int(b)), flags)],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            logging.exception("Cannot launch clipboard helper")
            self.events.put(("error", "Clipboard helper unavailable."))
            return
        self.clipboard = proc

        def listen():
            with proc.stdout:
                for line in proc.stdout:
                    self.events.put(("clipboard", (proc, line.strip())))
            self.events.put(("clipboard", (proc, b"stopped")))
        threading.Thread(target=listen, daemon=True).start()

    def watch(self):
        try:
            with Monitor(self.directory, self.config, self.events.put) as monitor:
                while not self.stop.is_set():
                    while True:
                        try:
                            action, value = self.commands.get_nowait()
                        except queue.Empty:
                            break
                        # Consume to the boundary before toggling pause or sources.
                        monitor.poll()
                        if action == "config":
                            monitor.config = value
                        elif action == "pause":
                            monitor.paused = value
                    monitor.poll()
                    self.stop.wait(1)
        except Exception:
            logging.exception("Prompt watcher stopped")
            self.events.put(("error", "Watcher stopped. See textcopy.log; restart TextCopy."))

    def drain_events(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "settings":
                self.refresh_startup()
                self.root.deiconify()
                self.root.lift()
            elif kind == "folder":
                self.open_folder()
            elif kind == "refresh":
                self.refresh_clipboard()
            elif kind == "clipboard":
                proc, event = value
                if proc is self.clipboard and not self.paused:
                    if event == b"copied" and self.config.clipboard_notify:
                        self.icon.notify("Copied to clipboard", "TextCopy")
                    elif event == b"busy":
                        self.status.set("Clipboard busy. Selection could not be copied.")
                    elif event == b"stopped":
                        self.events.put(("error", "Clipboard helper stopped. Save settings to retry."))
            elif kind == "quit":
                self.edge.close()
                self.stop.set()
                self.refresh_clipboard()
                self.worker.join(timeout=5)
                self.icon.stop()
                self.root.destroy()
                return
            elif kind == "saved":
                self.status.set("Saved: " + value.name)
                if self.config.notify:
                    self.icon.notify("Appended a submitted prompt to " + value.name, "TextCopy")
            elif kind == "status":
                self.icon.icon = self.images["paused" if self.paused else "watching"]
                self.icon.title = "TextCopy — " + value
                self.status.set(value)
            elif kind == "error":
                self.status.set(value)
                self.icon.icon = self.images["error"]
                self.icon.title = "TextCopy — " + value[:100]
        self.root.after(250, self.drain_events)

    def run(self, show_settings=False):
        self.icon.run_detached()
        self.worker.start()
        self.edge.update(True, self.config.copy_selection)
        self.refresh_clipboard()
        self.root.after(250, self.drain_events)
        if show_settings:
            self.root.deiconify()
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--data-dir", type=Path, default=data_directory())
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--settings", action="store_true")
    parser.add_argument("--diagnose", action="store_true", help="Write diagnostics.json without capturing prompts")
    parser.add_argument("--watch", action="store_true", help="Run without the tray (Ctrl+C to stop)")
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(args.data_dir / "textcopy.log", maxBytes=500_000,
                                  backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        cfg = load_config(args.data_dir)
        if args.output_dir:
            cfg.output_dir = args.output_dir
        if args.diagnose:
            info = {"version": VERSION, "output_dir": str(cfg.output_dir),
                    "behavior": "append_existing_daily_note", "daily_marker": cfg.daily_marker,
                    "output_available": cfg.output_dir.is_dir(),
                    "codex_root": str(cfg.codex_root), "claude_root": str(cfg.claude_root),
                    "codex_available": cfg.codex_root.is_dir(), "claude_available": cfg.claude_root.is_dir()}
            result = json.dumps(info, indent=2)
            (args.data_dir / "diagnostics.json").write_text(result, encoding="utf-8")
            if os.sys.stdout:
                print(result)
            return
        instance = SingleInstance(args.data_dir)
        try:
            if args.watch:
                with Monitor(args.data_dir, cfg) as monitor:
                    while True:
                        monitor.poll()
                        threading.Event().wait(1)
            else:
                TrayApp(args.data_dir, cfg).run(args.settings or not (args.data_dir / "config.json").exists())
        finally:
            instance.close()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        logging.exception("TextCopy could not start")
        if not args.watch and not args.diagnose:
            import tkinter.messagebox
            tkinter.messagebox.showerror("TextCopy", str(error))
        elif os.sys.stderr:
            print(str(error), file=os.sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
