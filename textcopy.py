"""Automatically save submitted Codex Desktop and Claude Code prompts to Markdown."""

import argparse
import ctypes
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import threading

from capture import Config, Monitor, VERSION, data_directory, load_config, save_config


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
        ttk.Label(frame, text="Save submitted prompts to Markdown", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 14))
        ttk.Label(frame, text="Obsidian / output folder").grid(row=1, column=0, columnspan=3, sticky="w")
        self.output = tk.StringVar(value=str(config.output_dir))
        ttk.Entry(frame, textvariable=self.output, width=65).grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Button(frame, text="Browse…", command=self.browse_output).grid(row=2, column=2, padx=(8, 0))
        ttk.Label(frame, text="Markdown template (optional; must contain {{prompt}})").grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.template = tk.StringVar(value=config.template_path)
        ttk.Entry(frame, textvariable=self.template, width=65).grid(row=4, column=0, columnspan=2, sticky="ew")
        ttk.Button(frame, text="Browse…", command=self.browse_template).grid(row=4, column=2, padx=(8, 0))
        self.codex = tk.BooleanVar(value=config.codex_enabled)
        self.claude = tk.BooleanVar(value=config.claude_enabled)
        self.notify = tk.BooleanVar(value=config.notify)
        ttk.Checkbutton(frame, text="Codex Desktop", variable=self.codex).grid(row=5, column=0, sticky="w", pady=(14, 0))
        ttk.Checkbutton(frame, text="Claude Desktop — Code tab", variable=self.claude).grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(frame, text="Notify when a note is saved", variable=self.notify).grid(row=7, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Only submitted prompts. Drafts and assistant replies are excluded.").grid(
            row=8, column=0, columnspan=3, sticky="w", pady=(12, 4))
        ttk.Label(frame, textvariable=self.status, wraplength=530).grid(row=9, column=0, columnspan=3, sticky="w")
        ttk.Button(frame, text="Save settings", command=self.save_settings).grid(row=10, column=2, pady=(14, 0))
        ttk.Button(frame, text="Open notes folder", command=self.open_folder).grid(row=10, column=0, sticky="w", pady=(14, 0))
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

    def browse_template(self):
        path = self.filedialog.askopenfilename(parent=self.root,
            filetypes=[("Markdown templates", "*.md"), ("All files", "*.*")])
        if path:
            self.template.set(path)

    def open_folder(self):
        try:
            os.startfile(str(self.config.output_dir))
        except OSError as error:
            self.messagebox.showerror("TextCopy", str(error), parent=self.root)

    def save_settings(self):
        try:
            cfg = Config.from_dict({**self.config.to_dict(), "output_dir": self.output.get(),
                "template_path": self.template.get(), "codex_enabled": self.codex.get(),
                "claude_enabled": self.claude.get(), "notify": self.notify.get()})
            cfg.read_template()
            cfg.output_dir.mkdir(parents=True, exist_ok=True)
            save_config(self.directory, cfg)
        except (ValueError, OSError) as error:
            self.messagebox.showerror("Cannot save settings", str(error), parent=self.root)
            return
        self.config = cfg
        self.commands.put(("config", cfg))
        self.root.withdraw()

    def toggle_pause(self, *_):
        self.paused = not self.paused
        self.commands.put(("pause", self.paused))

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
                self.root.deiconify()
                self.root.lift()
            elif kind == "folder":
                self.open_folder()
            elif kind == "quit":
                self.stop.set()
                self.worker.join(timeout=5)
                self.icon.stop()
                self.root.destroy()
                return
            elif kind == "saved":
                self.status.set("Saved: " + value.name)
                if self.config.notify:
                    self.icon.notify("Saved a submitted prompt to " + value.name, "TextCopy")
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
