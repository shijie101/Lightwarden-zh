using System.Globalization;
using System.Reflection;
using System.Text;
using Newtonsoft.Json;

namespace Lightwarden;

/// One English string per line, translated in a JSON file next to the plugin.
/// Anything the file does not cover is shown exactly as the author wrote it.
internal static class Tr
{
    public const string FileName = "Language.zh-CN.json";

    private static Dictionary<string, string> map = new(StringComparer.Ordinal);
    private static string file = "";
    private static long stamp;
    private static int tick;

    private static readonly Dictionary<string[], string[]> arrays = new(new ByReference());
    private static readonly Dictionary<string, string> rows = new(StringComparer.Ordinal);

    /// <summary>The file in use, or "" when there is none.</summary>
    public static string LoadedFrom => file;
    public static int Count => map.Count;

    public static void Init()
    {
        // Dalamud loads plugins from a byte stream, so the assembly has no Location; ask it instead.
        string? folder = null;
        try { folder = Plugin.PluginInterface?.AssemblyLocation?.FullName; } catch { }
        if (string.IsNullOrEmpty(folder)) folder = Assembly.GetExecutingAssembly().Location;
        var dir = string.IsNullOrEmpty(folder) ? "" : Path.GetDirectoryName(folder) ?? "";
        if (dir.Length == 0)
        {
            Plugin.Log?.Warning("Lightwarden: the plugin's folder is unknown — showing English.");
            return;
        }

        foreach (var path in new[] { Path.Combine(dir, FileName), Path.Combine(dir, "lang", FileName) })
            if (Load(path, true))
            {
                Plugin.Log?.Info("Lightwarden: {0} 条译文已从 {1} 载入。", map.Count, path);
                return;
            }

        Plugin.Log?.Warning("Lightwarden: no " + FileName + " in " + dir + " — showing English.");
    }

    private static bool Load(string path, bool force)
    {
        try
        {
            if (!File.Exists(path)) return false;
            var when = File.GetLastWriteTimeUtc(path).Ticks;
            if (!force && path == file && when == stamp) return true;
            var read = JsonConvert.DeserializeObject<Dictionary<string, string>>(File.ReadAllText(path, Encoding.UTF8));
            if (read == null) return false;
            var next = new Dictionary<string, string>(read.Count, StringComparer.Ordinal);
            foreach (var kv in read)
                if (!string.IsNullOrEmpty(kv.Key) && !string.IsNullOrEmpty(kv.Value)) next[kv.Key] = kv.Value;
            map = next;
            file = path;
            stamp = when;
            arrays.Clear();
            rows.Clear();
            return true;
        }
        catch (Exception ex)
        {
            Plugin.Log?.Warning(ex, "Lightwarden: could not read " + path + " — showing English.");
            return false;
        }
    }

    /// <summary>Picks up an edited translation file without a restart.</summary>
    public static void Tick()
    {
        if (++tick % 120 != 0) return;
        if (file.Length == 0)
        {
            Init();
            return;
        }
        Load(file, false);
    }

    /// <summary>The translation of one string, or the string itself.</summary>
    public static string T(string text)
    {
        if (string.IsNullOrEmpty(text) || map.Count == 0) return text;
        var i = text.IndexOf("##", StringComparison.Ordinal);
        if (i > 0)
        {
            if (map.TryGetValue(text[..i], out var tail) && tail.Length > 0) return tail + text[i..];
            if (map.TryGetValue(text, out var exact) && exact.Length > 0) return exact;
            return text;
        }
        return map.TryGetValue(text, out var zh) && zh.Length > 0 ? zh : text;
    }

    /// <summary>The translations of dropdown entries, cached per call site.</summary>
    public static string[] Arr(string[] items)
    {
        if (items.Length == 0 || map.Count == 0) return items;
        if (arrays.TryGetValue(items, out var done) && done.Length == items.Length) return done;
        var out_ = new string[items.Length];
        for (var i = 0; i < items.Length; i++) out_[i] = T(items[i]);
        if (arrays.Count > 512) arrays.Clear();
        arrays[items] = out_;
        return out_;
    }

    /// <summary>Zero-separated dropdown entries, translated part by part.</summary>
    public static string Rows(string itemsSeparatedByZeros)
    {
        if (itemsSeparatedByZeros.Length == 0 || map.Count == 0) return itemsSeparatedByZeros;
        if (rows.TryGetValue(itemsSeparatedByZeros, out var done)) return done;
        if (rows.Count > 256) rows.Clear();
        var parts = itemsSeparatedByZeros.Split('\0');
        for (var i = 0; i < parts.Length; i++) parts[i] = T(parts[i]);
        var joined = string.Join('\0', parts);
        rows[itemsSeparatedByZeros] = joined;
        return joined;
    }

    /// <summary>A whole sentence in a fixed format, e.g. a number in the middle of it.</summary>
    public static string F(string format, params object[] args)
    {
        var shaped = format;
        var i = format.IndexOf("##", StringComparison.Ordinal);
        if (i > 0) shaped = format[..i];
        if (map.Count > 0 && map.TryGetValue(shaped, out var zh) && zh.Length > 0)
        {
            try
            {
                return string.Format(CultureInfo.InvariantCulture, zh, args) + (i > 0 ? format[i..] : "");
            }
            catch (FormatException)
            {
                // a translation whose braces do not line up must never break the frame
            }
        }
        try
        {
            return string.Format(CultureInfo.InvariantCulture, format, args);
        }
        catch (FormatException)
        {
            return format;
        }
    }

    /// <summary>A format argument: translate it when it is text, leave numbers and other values alone.</summary>
    public static object? A(object? value) => value is string text ? T(text) : value;

    private sealed class ByReference : IEqualityComparer<string[]>
    {
        public bool Equals(string[]? a, string[]? b) => ReferenceEquals(a, b);
        public int GetHashCode(string[] a) => System.Runtime.CompilerServices.RuntimeHelpers.GetHashCode(a);
    }
}
