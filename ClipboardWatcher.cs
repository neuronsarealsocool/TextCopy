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
    bool down, multi;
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
                    ThreadPool.QueueUserWorkItem(delegate { CopySelection(ticket, window, sequence); });
                }
            }
        }
        return CallNextHookEx(hook, code, message, data);
    }

    bool Current(int ticket, IntPtr window, uint sequence) {
        return ticket == Volatile.Read(ref generation) && window != IntPtr.Zero
            && window == GetForegroundWindow() && sequence == GetClipboardSequenceNumber();
    }

    void CopySelection(int ticket, IntPtr window, uint sequence) {
        Thread.Sleep(60);
        if (!Current(ticket, window, sequence)) return;
        try {
            AutomationElement element = AutomationElement.FocusedElement;
            object pattern;
            if (element == null || element.Current.IsPassword ||
                !element.TryGetCurrentPattern(TextPattern.Pattern, out pattern)) return;
            var ranges = ((TextPattern)pattern).GetSelection();
            if (ranges == null || ranges.Length == 0) return;
            string text = String.Join(Environment.NewLine, Array.ConvertAll(ranges, r => r.GetText(-1)));
            if (text.Length == 0 || !element.Equals(AutomationElement.FocusedElement)) return;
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

    [STAThread] static void Main(string[] args) {
        try {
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
