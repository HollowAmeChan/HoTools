using System;
using System.Collections.Generic;
using System.IO;
using System.Numerics;
using System.Text;
using System.Text.Json;
using HoBody.Studio.Core;

namespace HoBody.Studio.Transport;

/// <summary>
/// Writes and reads hobody.record v1 JSONL recordings.
/// Mirrors HoFaceRecording.cs so body + optional face weights share one monotonic timeline
/// and can be replayed in HoBodyStudio or baked directly into a Blender Action.
/// </summary>
public sealed class BodyRecordingWriter : IDisposable
{
    private readonly StreamWriter writer;
    private readonly double startTime;
    public string FilePath { get; }
    public int Frames { get; private set; }

    public BodyRecordingWriter(string path, string source, double startTimeSeconds)
        : this(CreateFileStream(path), Path.GetFullPath(path), source, startTimeSeconds)
    {
    }

    public BodyRecordingWriter(Stream stream, string displayPath, string source, double startTimeSeconds, bool leaveOpen = false)
    {
        FilePath = displayPath;
        startTime = startTimeSeconds;
        writer = new StreamWriter(stream, new UTF8Encoding(false), bufferSize: 4096, leaveOpen: leaveOpen);

        using var ms = new MemoryStream(256);
        using (var w = new Utf8JsonWriter(ms))
        {
            w.WriteStartObject();
            w.WriteString("type", "hobody.record");
            w.WriteNumber("version", 1);
            w.WriteString("kind", "header");
            w.WriteString("source", source);
            w.WriteString("space", "unity_tpose_world_delta");
            w.WriteString("startedUtc", DateTime.UtcNow.ToString("O"));
            w.WriteEndObject();
        }
        writer.WriteLine(Encoding.UTF8.GetString(ms.ToArray()));
        writer.Flush();
    }

    private static Stream CreateFileStream(string path)
    {
        string full = Path.GetFullPath(path);
        string? dir = Path.GetDirectoryName(full);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        return new FileStream(full, FileMode.Create, FileAccess.Write, FileShare.Read);
    }

    public void Write(CanonicalBodyFrame frame)
    {
        double relTime = Math.Max(0.0, frame.Time - startTime);
        using var ms = new MemoryStream(2048);
        using (var w = new Utf8JsonWriter(ms))
        {
            w.WriteStartObject();
            w.WriteString("type", "hobody.record");
            w.WriteNumber("version", 1);
            w.WriteString("kind", "frame");
            w.WriteNumber("time", relTime);
            w.WriteBoolean("tracked", frame.Tracked);
            w.WriteNumber("hips_height", frame.HipsHeight);
            w.WriteStartArray("hips_pos");
            w.WriteNumberValue(frame.HipsPos.X);
            w.WriteNumberValue(frame.HipsPos.Y);
            w.WriteNumberValue(frame.HipsPos.Z);
            w.WriteEndArray();

            w.WriteStartObject("bones");
            foreach (var (slot, qRaw) in frame.Bones)
            {
                Quaternion q = HumanoidModel.SafeNormalize(qRaw);
                w.WriteStartArray(slot);
                w.WriteNumberValue(q.X);
                w.WriteNumberValue(q.Y);
                w.WriteNumberValue(q.Z);
                w.WriteNumberValue(q.W);
                w.WriteEndArray();
            }
            w.WriteEndObject();

            if (frame.FaceWeights != null && frame.FaceWeights.Count > 0)
            {
                w.WriteStartObject("weights");
                foreach (var (k, v) in frame.FaceWeights)
                    if (float.IsFinite(v)) w.WriteNumber(k, v);
                w.WriteEndObject();
            }

            w.WriteEndObject();
        }
        writer.WriteLine(Encoding.UTF8.GetString(ms.ToArray()));
        Frames++;
    }

    public void Dispose()
    {
        writer.Flush();
        writer.Dispose();
    }
}

public static class BodyRecordingReader
{
    public static List<CanonicalBodyFrame> Read(string path) =>
        ReadLines(File.ReadLines(path, Encoding.UTF8));

    public static List<CanonicalBodyFrame> Read(Stream stream)
    {
        using var reader = new StreamReader(stream, Encoding.UTF8, detectEncodingFromByteOrderMarks: true, leaveOpen: true);
        var lines = new List<string>();
        while (reader.ReadLine() is { } line) lines.Add(line);
        return ReadLines(lines);
    }

    private static List<CanonicalBodyFrame> ReadLines(IEnumerable<string> lines)
    {
        var frames = new List<CanonicalBodyFrame>();
        foreach (string line in lines)
        {
            if (string.IsNullOrWhiteSpace(line)) continue;
            using JsonDocument doc = JsonDocument.Parse(line);
            JsonElement root = doc.RootElement;
            if (!root.TryGetProperty("type", out JsonElement t) || t.GetString() != "hobody.record" ||
                !root.TryGetProperty("version", out JsonElement v) || v.GetInt32() != 1)
                throw new FormatException("不支持的 HoBody 录制格式（需要 hobody.record v1）。");
            if (!root.TryGetProperty("kind", out JsonElement k) || k.GetString() != "frame")
                continue;

            double time = root.GetProperty("time").GetDouble();
            bool tracked = root.TryGetProperty("tracked", out JsonElement tr) && tr.GetBoolean();
            float hipsHeight = root.TryGetProperty("hips_height", out JsonElement hh) ? hh.GetSingle() : 0.94f;
            Vector3 hipsPos = Vector3.Zero;
            if (root.TryGetProperty("hips_pos", out JsonElement hp) && hp.GetArrayLength() >= 3)
                hipsPos = new Vector3(hp[0].GetSingle(), hp[1].GetSingle(), hp[2].GetSingle());

            var bones = new Dictionary<string, Quaternion>(StringComparer.Ordinal);
            if (root.TryGetProperty("bones", out JsonElement bObj) && bObj.ValueKind == JsonValueKind.Object)
            {
                foreach (JsonProperty p in bObj.EnumerateObject())
                {
                    if (p.Value.ValueKind == JsonValueKind.Array && p.Value.GetArrayLength() >= 4)
                    {
                        bones[p.Name] = HumanoidModel.SafeNormalize(new Quaternion(
                            p.Value[0].GetSingle(), p.Value[1].GetSingle(),
                            p.Value[2].GetSingle(), p.Value[3].GetSingle()));
                    }
                }
            }

            Dictionary<string, float>? weights = null;
            if (root.TryGetProperty("weights", out JsonElement wObj) && wObj.ValueKind == JsonValueKind.Object)
            {
                weights = new Dictionary<string, float>(StringComparer.Ordinal);
                foreach (JsonProperty p in wObj.EnumerateObject())
                    if (p.Value.TryGetSingle(out float f) && float.IsFinite(f))
                        weights[p.Name] = f;
            }

            frames.Add(new CanonicalBodyFrame
            {
                Time = time,
                Tracked = tracked,
                Source = "replay",
                HipsHeight = hipsHeight,
                HipsPos = hipsPos,
                Bones = bones,
                FaceWeights = weights,
            });
        }
        frames.Sort((a, b) => a.Time.CompareTo(b.Time));
        return frames;
    }
}
