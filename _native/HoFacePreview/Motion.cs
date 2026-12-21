namespace Timbre;

static class Motion
{
    // Independent of the recorder. JSON lines may contain ARKit values directly or under values, channels or blendShapes.
    static Dictionary<string, int> names = Bank.keys.Select((key, i) => (key, i)).ToDictionary(t => t.key, t => t.i, StringComparer.OrdinalIgnoreCase);
    static IEnumerable<string> SplitRow(string line)
    {
        var s = new StringBuilder();
        bool quoted = false;
        for (int j = 0; j < line.Length; j++)
        {
            char c = line[j];
            if (c == '"')
            {
                if (quoted && j + 1 < line.Length && line[j + 1] == '"')
                {
                    j++;
                    s.Append(c);
                }
                else
                    quoted = !quoted;
                continue;
            }
            if (!quoted && c is ',' or '\t')
            {
                yield return s.ToString().Trim();
                s.Clear();
                continue;
            }
            s.Append(c);
        }
        yield return s.ToString().Trim();
    }
    public static Clip Open(string path, Library? existing = null)
    {
        var info = new FileInfo(path);
        if (!info.Exists || info.Length > 384L * 1024 * 1024)
            throw new InvalidDataException("请使用 384 MB 以内的本机录制");
        if (existing != null)
        {
            using var s = File.OpenRead(path);
            string hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(s));
            var spec = Bank.takes.FirstOrDefault(t => string.Equals(t.source, hash, StringComparison.OrdinalIgnoreCase));
            if (spec != null)
                return existing.Clips[spec.id];
        }
        var src = new List<(double t, Sample row)>();
        string[]? fields = null;
        bool csv = Path.GetExtension(path).Equals(".csv", StringComparison.OrdinalIgnoreCase);
        foreach (var text in File.ReadLines(path))
        {
            if (text.Length > 1024 * 1024)
                throw new InvalidDataException("输入文件单行过长");
            if (string.IsNullOrWhiteSpace(text))
                continue;
            var raw = new float[52];
            int count = 0;
            double when = double.NaN;
            int status = 1;
            if (csv)
            {
                if (fields == null)
                {
                    fields = SplitRow(text).ToArray();
                    continue;
                }
                var cells = SplitRow(text).ToArray();
                for (int k = 0; k < Math.Min(cells.Length, fields.Length); k++)
                {
                    if (fields[k] == "status" && cells[k].Contains("GAP"))
                        status = 0;
                    if (!double.TryParse(cells[k], NumberStyles.Float, CultureInfo.InvariantCulture, out double u))
                        continue;
                    if (fields[k] is "elapsed_s" or "time" or "seconds" or "time_s")
                        when = u;
                    else if (names.TryGetValue(fields[k], out int j))
                    {
                        raw[j] = (float)u;
                        count++;
                    }
                }
            }
            else
            {
                using var doc = JsonDocument.Parse(text);
                var r = doc.RootElement;
                if (r.ValueKind != JsonValueKind.Object)
                    continue;
                if (r.TryGetProperty("tracked", out var tr) && tr.ValueKind == JsonValueKind.False)
                    status = 0;
                foreach (var tok in new[] { "elapsed_s", "time", "time_s", "seconds" })
                if (r.TryGetProperty(tok, out var tt) && tt.ValueKind == JsonValueKind.Number)
                {
                    when = tt.GetDouble();
                    break;
                }
                foreach (var tok in new[] { "values", "channels", "blendShapes" })
                if (r.TryGetProperty(tok, out var obj) && obj.ValueKind == JsonValueKind.Object)
                {
                    r = obj;
                    break;
                }
                foreach (var item in r.EnumerateObject())
                if (names.TryGetValue(item.Name, out int j) && item.Value.ValueKind == JsonValueKind.Number)
                {
                    raw[j] = item.Value.GetSingle();
                    count++;
                }
            }
            if (count == 0 && status != 0)
                continue;
            if (status == 0 && src.Count == 0)
                continue;
            if (!double.IsFinite(when))
                when = src.Count == 0 ? 0 : src[^1].t + 1 / 30d;
            if (src.Count > 0 && when < src[^1].t - .025)
                throw new InvalidDataException("时间列需要按秒递增");
            if (src.Count > 0)
                when = Math.Max(when, src[^1].t);
            src.Add((when, SampleFor(src.Count, status, status == 0 ? src[^1].row.Raw : raw)));
            if (src.Count > 360000)
                throw new InvalidDataException("请分段载入较长录制");
        }
        if (src.Count == 0)
            throw new InvalidDataException("未找到具名 ARKit 通道，请检查文件格式");
        double duration = src[^1].t - src[0].t;
        if (duration > 7200)
            throw new InvalidDataException("每段最长 2 小时。请确认时间单位是秒");
        // Keep the last sample at duplicate timestamps. Long gaps are held and visibly flagged.
        int kept = 0;
        for (int k = 0; k < src.Count; k++)
        {
            if (kept > 0 && src[k].t == src[kept - 1].t)
                src[kept - 1] = src[k];
            else
                src[kept++] = src[k];
        }
        if (kept < src.Count)
            src.RemoveRange(kept, src.Count - kept);
        var dt = Enumerable.Range(1, src.Count - 1).Select(n => src[n].t - src[n - 1].t).Order().ToArray();
        double median = dt.Length == 0 ? 1.0 / 30 : (dt[(dt.Length - 1) / 2] + dt[dt.Length / 2]) * .5;
        double tolerance = .75 * median;
        if (dt.Length >= 16 && dt[dt.Length / 10] < median / 3 && dt[19 * dt.Length / 20] > 1.75 * median)
            tolerance = Math.Max(tolerance, dt[19 * dt.Length / 20] * .6);
        tolerance = Math.Max(.033, Math.Min(.1, tolerance));
        var output = new List<Sample>();
        int j0 = 0;
        for (int k = 0; k <= Math.Floor((duration + .001) * 30); k++)
        {
            double t = src[0].t + k / 30d;
            while (j0 + 1 < src.Count && src[j0 + 1].t <= t)
                j0++;
            double err = t - src[j0].t;
            int ii = j0;
            if (j0 + 1 < src.Count && src[j0 + 1].t - t < err)
                ii++;
            output.Add(Math.Abs(src[ii].t - t) > tolerance ? src[j0].row with
            {
                Flag = src[j0].row.Gap ? 0 : 2
            } : src[ii].row);
        }
        return new Clip(Path.GetFileNameWithoutExtension(path), output, 30, true);
    }
}
