using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

// One length-prefixed message per Edge sendNativeMessage call. The browser
// controls the allowed origin. No local server or network listeners.
static class EdgeHost {
    const string Origin = "chrome-extension://ejjogmelphpcdbpaiahanigkpdgkfcjc/";
    static bool Enabled(string name) {
        try {
            using (var ev = EventWaitHandle.OpenExisting(@"Local\TextCopy-" + name))
                return ev.WaitOne(0);
        } catch (WaitHandleCannotBeOpenedException) { return false; }
    }

    public class Request {
        public string kind { get; set; }
        public string conversationId { get; set; }
        public string conversationTitle { get; set; }
        public string text { get; set; }
        public string id { get; set; }
        public int index { get; set; }
        public string data { get; set; }
        public string[] names { get; set; }
        public string submitted { get; set; }
    }

    static string Handle() {
        var reader = new BinaryReader(Console.OpenStandardInput());
        int length = reader.ReadInt32();
        if (length <= 0 || length > 15000000) return "invalid";
        var bytes = reader.ReadBytes(length);
        if (bytes.Length != length) return "invalid";
        var serializer = new JavaScriptSerializer { MaxJsonLength = 15000000 };
        var req = serializer.Deserialize<Request>(Encoding.UTF8.GetString(bytes));
        if (!Enabled("HappyWeb")) return "inactive";
        Guid id;
        if (!Guid.TryParseExact(req.id, "D", out id) || id.ToString("D") != req.id) return "invalid";
        var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                  "TextCopy", "edge-inbox");
        Directory.CreateDirectory(folder);
        var prefix = Path.Combine(folder, req.id);
        if (req.kind == "attachment") {
            if (req.index < 0 || req.index >= 20 || req.data == null) return "invalid";
            var blob = Convert.FromBase64String(req.data);
            if (blob.Length == 0 || blob.Length > 10 * 1024 * 1024) return "invalid";
            // Only the final JSON file makes the batch visible to the watcher.
            using (var stream = new FileStream(prefix + "." + req.index + ".part",
                                               FileMode.CreateNew, FileAccess.Write, FileShare.None))
                stream.Write(blob, 0, blob.Length);
            return "staged";
        }
        DateTimeOffset stamp;
        var names = req.names ?? new string[0];
        if (req.kind != "submitted" || req.data != null || names.Length > 20 || length > 2000000
            || (String.IsNullOrWhiteSpace(req.text) && names.Length == 0)
            || !DateTimeOffset.TryParse(req.submitted, out stamp)) return "invalid";
        for (int i = 0; i < names.Length; ++i) {
            if (String.IsNullOrEmpty(names[i]) || names[i].Length > 255 ||
                !File.Exists(prefix + "." + i + ".part")) return "invalid";
        }
        var path = prefix + ".json";
        var tmp = path + "." + Guid.NewGuid() + ".tmp";
        try {
            File.WriteAllText(tmp, serializer.Serialize(req), new UTF8Encoding(false));
            if (!File.Exists(path)) File.Move(tmp, path);
        } finally { File.Delete(tmp); }
        return "queued";
    }

    static int Main(string[] args) {
        if (args.Length == 0 || args[0] != Origin) return 1;
        string status;
        try { status = Handle(); } catch (Exception) { status = "error"; }
        var bytes = Encoding.UTF8.GetBytes("\"" + status + "\"");
        using (var writer = new BinaryWriter(Console.OpenStandardOutput())) {
            writer.Write(bytes.Length);
            writer.Write(bytes);
        }
        return 0;
    }
}
