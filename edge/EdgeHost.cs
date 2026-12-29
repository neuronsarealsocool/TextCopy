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
        public string text { get; set; }
        public string id { get; set; }
        public string submitted { get; set; }
    }

    static string Handle() {
        var reader = new BinaryReader(Console.OpenStandardInput());
        int length = reader.ReadInt32();
        if (length <= 0 || length > 2000000) return "invalid";
        var bytes = reader.ReadBytes(length);
        if (bytes.Length != length) return "invalid";
        var serializer = new JavaScriptSerializer();
        var req = serializer.Deserialize<Request>(Encoding.UTF8.GetString(bytes));
        if (!Enabled("HappyWeb")) return "inactive";
        if (req.kind == "selection") return Enabled("HappyCopy") ? "copy" : "disabled";
        Guid id;
        DateTimeOffset stamp;
        if (req.kind != "submitted" || !Guid.TryParseExact(req.id, "D", out id)
            || String.IsNullOrWhiteSpace(req.text) || !DateTimeOffset.TryParse(req.submitted, out stamp))
            return "invalid";
        var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                  "TextCopy", "edge-inbox");
        Directory.CreateDirectory(folder);
        var path = Path.Combine(folder, id.ToString("D") + ".json");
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
