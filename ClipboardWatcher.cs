using System;
using System.Threading;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Windows.Automation;
using Point = System.Drawing.Point;

// Runs only while enabled. The pipe to the tray carries event names only.
sealed class ClipboardWatcher : NativeWindow {
    delegate IntPtr MouseProc(int code, IntPtr message, IntPtr data);
    [DllImport("user32.dll")] static extern bool AddClipboardFormatListener(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool RemoveClipboardFormatListener(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int CountClipboardFormats();
    [DllImport("user32.dll")] static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern IntPtr SetWindowsHookExW(int type, MouseProc callback, IntPtr module, uint thread);
    [DllImport("kernel32.dll")] static extern IntPtr GetModuleHandleW(string name);
    [DllImport("user32.dll")] static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr hook, int code, IntPtr message, IntPtr data);

    readonly MouseProc callback;
    IntPtr hook;
    Point start, previous;
    int lastDown;
    bool down, multi, textCursor;
    int generation;
    uint notified;

    ClipboardWatcher(bool notify, bool copy) {
        CreateHandle(new CreateParams { Parent = new IntPtr(-3) });
        notified = GetClipboardSequenceNumber();
        if (notify && !AddClipboardFormatListener(Handle)) throw new InvalidOperationException();
        if (copy) {
            callback = Mouse;
            hook = SetWindowsHookExW(14, callback, GetModuleHandleW(null), 0);
            if (hook == IntPtr.Zero) throw new InvalidOperationException();
        }
    }

    protected override void WndProc(ref Message m) {
        if (m.Msg == 0x031D) {
            uint sequence = GetClipboardSequenceNumber();
            if (sequence != notified && CountClipboardFormats() > 0)
                Console.WriteLine("copied");
            notified = sequence;
        }
        if (m.Msg == 0x8001) {
            Action action;
            lock (this) { action = pending; pending = null; }
            if (action != null) action();
        }
        if (m.Msg == 0x8002) Application.ExitThread();
        base.WndProc(ref m);
    }

    IntPtr Mouse(int code, IntPtr message, IntPtr data) {
        if (code >= 0 && (message == (IntPtr)0x201 || message == (IntPtr)0x202)) {
            Point p = new Point(Marshal.ReadInt32(data), Marshal.ReadInt32(data, 4));
            if (message == (IntPtr)0x201) {
                Interlocked.Increment(ref generation);
                start = p;
                textCursor = IsTextCursor();
                down = true;
                int now = Environment.TickCount;
                multi = lastDown != 0 && (uint)(now - lastDown) <= SystemInformation.DoubleClickTime
                    && Math.Abs(p.X - previous.X) <= SystemInformation.DoubleClickSize.Width
                    && Math.Abs(p.Y - previous.Y) <= SystemInformation.DoubleClickSize.Height;
                previous = p;
                lastDown = now;
            } else if (down) {
                down = false;
                if (p != start || multi || GetAsyncKeyState(16) < 0) {
                    int ticket = generation;
                    IntPtr window = GetForegroundWindow();
                    uint sequence = GetClipboardSequenceNumber();
                    Point origin = start;
                    bool hint = textCursor || IsTextCursor();
                    int when = Environment.TickCount;
                    ThreadPool.QueueUserWorkItem(delegate {
                        CopySelection(ticket, window, sequence, origin, hint, when);
                    });
                }
            }
        }
        return CallNextHookEx(hook, code, message, data);
    }

    bool Current(int ticket, IntPtr window, uint sequence) {
        return ticket == Volatile.Read(ref generation) && window != IntPtr.Zero
            && window == GetForegroundWindow() && sequence == GetClipboardSequenceNumber();
    }

    [StructLayout(LayoutKind.Sequential)]
    struct CursorInfo {
        public int size, flags;
        public IntPtr cursor;
        public Point position;
    }
    [DllImport("user32.dll")] static extern bool GetCursorInfo(ref CursorInfo info);
    static bool IsTextCursor() {
        var info = new CursorInfo { size = Marshal.SizeOf(typeof(CursorInfo)) };
        return GetCursorInfo(ref info) && info.cursor == Cursors.IBeam.Handle;
    }

    static string Selected(AutomationElement element, ref bool hint) {
        var type = element.Current.ControlType;
        hint |= type == ControlType.Text || type == ControlType.Document || type == ControlType.Edit;
        try {
            object pattern;
            if (element.TryGetCurrentPattern(TextPattern.Pattern, out pattern)) {
                var ranges = ((TextPattern)pattern).GetSelection();
                if (ranges != null && ranges.Length > 0)
                    return String.Join(Environment.NewLine, Array.ConvertAll(ranges, r => r.GetText(-1)));
            }
        } catch (Exception) {
            // Some providers advertise TextPattern but reject GetSelection.
        }
        return null;
    }

    // Send the complete chord in one input batch. Ctrl+Insert avoids sending
    // an interrupt to command shells and embedded terminals.
    [StructLayout(LayoutKind.Sequential)]
    struct Keyboard {
        public ushort key, scan;
        public uint flags, time;
        public UIntPtr extra;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct MouseInput {
        public int x, y;
        public uint data, flags, time;
        public UIntPtr extra;
    }
    [StructLayout(LayoutKind.Explicit)]
    struct Payload {
        [FieldOffset(0)] public Keyboard keyboard;
        [FieldOffset(0)] public MouseInput mouse;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Input {
        public uint type;
        public Payload payload;
        public Input(ushort key, uint flags) {
            type = 1;
            payload = new Payload { keyboard = new Keyboard { key = key, flags = flags } };
        }
    }
    [DllImport("user32.dll")] static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out int pid);
    static bool IsChatWindow(IntPtr window) {
        int pid;
        if (GetWindowThreadProcessId(window, out pid) == 0) return false;
        using (var process = System.Diagnostics.Process.GetProcessById(pid)) {
            string name = process.ProcessName;
            return String.Equals(name, "ChatGPT", StringComparison.OrdinalIgnoreCase)
                || String.Equals(name, "Dot", StringComparison.OrdinalIgnoreCase);
        }
    }

    static void NativeCopy(bool useC = false) {
        foreach (int key in new int[] { 1, 2, 16, 17, 18, 91, 92 })
            if (GetAsyncKeyState(key) < 0) return;
        ushort keyCode = useC ? (ushort)67 : (ushort)45;
        uint extended = useC ? 0u : 1u;
        Input[] chord = {
            new Input(17, 0), new Input(keyCode, extended), new Input(keyCode, extended | 2), new Input(17, 2)
        };
        SendInput(4, chord, Marshal.SizeOf(typeof(Input)));
    }

    void CopySelection(int ticket, IntPtr window, uint sequence, Point origin, bool hint, int when) {
        Thread.Sleep(60);
        if (!Current(ticket, window, sequence)) return;
        try {
            var focus = AutomationElement.FocusedElement;
            if (focus != null && focus.Current.IsPassword) return;
            // Chromium can leave focus in the composer while text in the
            // conversation is selected. Ask the renderer to copy that range.
            bool chat = IsChatWindow(window);
            bool triedInsert = false;
            if (chat && hint && Current(ticket, window, sequence)
                && (uint)(Environment.TickCount - when) < 400) {
                triedInsert = true;
                NativeCopy();
                Thread.Sleep(100);
                if (!Current(ticket, window, sequence)) return;
            }
            string text = null;
            // Browser content, PDFs and read-only views often expose their
            // selection on a parent document rather than the focused control.
            try {
                var node = AutomationElement.FromPoint(new System.Windows.Point(origin.X, origin.Y));
                for (int depth = 0; node != null && depth < 8; depth++) {
                    if (node.Current.IsPassword) return;
                    if (node.Current.ControlType == ControlType.Window) break;
                    text = Selected(node, ref hint);
                    if (!String.IsNullOrEmpty(text)) break;
                    node = TreeWalker.ControlViewWalker.GetParent(node);
                }
            } catch (Exception) { /* Fall back to the active control. */ }
            if (String.IsNullOrEmpty(text) && focus != null)
                text = Selected(focus, ref hint);
            if (!Object.Equals(focus, AutomationElement.FocusedElement)
                || !Current(ticket, window, sequence) || (uint)(Environment.TickCount - when) > 800) return;
            if (String.IsNullOrEmpty(text)) {
                if (hint) {
                    // Avoid Ctrl+C in embedded terminal controls.
                    bool document = chat && focus != null &&
                        focus.Current.ControlType == ControlType.Document;
                    if ((!triedInsert || document) && Current(ticket, window, sequence)) NativeCopy(document);
                }
                return;
            }
            // Marshal clipboard writes back to the STA message loop.
            lock (this) {
                if (!Current(ticket, window, sequence)) return;
                pending = delegate {
                    if (Current(ticket, window, sequence)) {
                        try { Clipboard.SetDataObject(text, true, 2, 15); }
                        catch (ExternalException) { Console.WriteLine("busy"); }
                    }
                };
            }
            PostMessageW(Handle, 0x8001, IntPtr.Zero, IntPtr.Zero);
        } catch (Exception) {
            // Providers can disappear or reject selection queries.
        }
    }
    Action pending;
    [DllImport("user32.dll")] static extern bool PostMessageW(IntPtr hwnd, int msg, IntPtr w, IntPtr l);

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] static void Main(string[] args) {
        try {
            SetProcessDPIAware();
            var watcher = new ClipboardWatcher(args[0] == "1", args[1] == "1");
            ThreadPool.QueueUserWorkItem(delegate {
                Console.ReadLine();
                PostMessageW(watcher.Handle, 0x8002, IntPtr.Zero, IntPtr.Zero);
            });
            Application.Run();
            if (watcher.hook != IntPtr.Zero) UnhookWindowsHookEx(watcher.hook);
            RemoveClipboardFormatListener(watcher.Handle);
            watcher.DestroyHandle();
        } catch (Exception) { Environment.ExitCode = 1; }
    }
}
