global using System;
global using System.IO;
global using System.Linq;
global using System.Text;
global using System.Collections.Generic;
global using System.Text.Json;
global using System.Globalization;
global using System.Diagnostics;
global using System.Runtime.InteropServices;
global using System.Windows;
global using System.Windows.Controls;
global using System.Windows.Input;
global using System.Windows.Media;
global using System.Windows.Media.Imaging;
global using System.Windows.Threading;
global using static Timbre.Util;
namespace Timbre;

record TakeSpec(string id, int count, string? source = null, string? title = null);
record Marker(string id, string group, string title, string take, int frame, int row, string? @ref = null, bool? isMouth = null)
{
    public bool Mouth => isMouth ?? group != "眼眉";
    public bool Oral => @ref == "oral" || @ref == null && Mouth;
    public override string ToString() => title;
}
record Catalog(string[] keys, string[] names, int[] mute, TakeSpec[] takes, Marker[] tags,
    Dictionary<string, string> version, Dictionary<string, string> component, Dictionary<string, string> rig,
    bool hasBaked = false, float tongueJaw = 0f, bool subtractClose = true, int[]? initialOutputs = null);
record Sample(int Row, int Flag, float[] Raw, float[] Value)
{
    public bool Gap => Flag == 0;
}
record Clip(string Id, List<Sample> Samples, double Rate, bool IsImported = false, string? Title = null)
{
    public int Max => Samples.Count - 1;
    public override string ToString() => !string.IsNullOrWhiteSpace(Title) ? Title : IsImported ? Id :
        Id == "DEMO" ? "示例输入" : Id.Length == 6 && Id.All(char.IsAsciiDigit) ?
        $"录制  {Id[..2]}:{Id[2..4]}:{Id[4..]}" : Id;
}

static class Util
{
    public const string Role = "P";
    public static string Cache { get; private set; } = null!;
    public static Catalog Bank { get; private set; } = null!;
    // These positions are the contract of samples.bin and every mesh bank, including the optional references.
    static readonly string[] Channels = (
        "browInnerUp browDownLeft browDownRight browOuterUpLeft browOuterUpRight eyeLookUpLeft eyeLookUpRight " +
        "eyeLookDownLeft eyeLookDownRight eyeLookInLeft eyeLookInRight eyeLookOutLeft eyeLookOutRight eyeBlinkLeft " +
        "eyeBlinkRight eyeSquintLeft eyeSquintRight eyeWideLeft eyeWideRight cheekPuff cheekSquintLeft cheekSquintRight " +
        "noseSneerLeft noseSneerRight jawOpen jawForward jawLeft jawRight mouthFunnel mouthPucker mouthLeft mouthRight " +
        "mouthRollUpper mouthRollLower mouthShrugUpper mouthShrugLower mouthClose mouthSmileLeft mouthSmileRight " +
        "mouthFrownLeft mouthFrownRight mouthDimpleLeft mouthDimpleRight mouthUpperUpLeft mouthUpperUpRight " +
        "mouthLowerDownLeft mouthLowerDownRight mouthPressLeft mouthPressRight mouthStretchLeft mouthStretchRight tongueOut"
    ).Split(' ');

    public static void CheckFolder(string path)
    {
        if (!Path.IsPathFullyQualified(path) || path.StartsWith(@"\\", StringComparison.Ordinal) ||
           path.StartsWith("//", StringComparison.Ordinal) || !Directory.Exists(path) ||
           new DriveInfo(Path.GetPathRoot(path)!).DriveType == DriveType.Network)
            throw new IOException("请从 Blender 的 HoFace 栏启动本机联调");
        for (DirectoryInfo? d = new(path); d != null; d = d.Parent)
            if (d.Attributes.HasFlag(FileAttributes.ReparsePoint))
                throw new IOException("会话目录不能经过链接");
    }
    public static FileStream OpenLocal(string name)
    {
        var path = Path.Combine(Cache, name);
        if (Path.GetFileName(name) != name || File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
            throw new IOException("会话文件不能经过链接");
        return new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
    }
    public static byte[] ReadSized(string file, int size)
    {
        using var f = OpenLocal(file);
        if (f.Length <= 0 || (size < 0 ? f.Length > -(long)size : f.Length != size))
            throw new InvalidDataException("会话文件长度异常");
        var data = new byte[f.Length];
        f.ReadExactly(data);
        return data;
    }
    public static void Setup(string root)
    {
        CheckFolder(root);
        Cache = Path.GetFullPath(root);
        Bank = JsonSerializer.Deserialize<Catalog>(ReadSized("bank.json", -4 * 1024 * 1024)) ??
            throw new InvalidDataException("缺少会话清单");
        static bool LabelOk(string? s) => !string.IsNullOrWhiteSpace(s) && s.Length <= 256 && !s.Any(char.IsControl);
        static bool Identified(Dictionary<string, string>? table) => table != null && table.TryGetValue(Role, out var p) && LabelOk(p);
        if (Bank.keys is not { Length: 52 } || !Bank.keys.SequenceEqual(Channels, StringComparer.OrdinalIgnoreCase) ||
           Bank.names is not { Length: 52 } || !Bank.names.All(LabelOk) || Bank.mute == null || Bank.mute.Any(k => k < 0 || k >= 52) ||
           !Identified(Bank.component) || !Identified(Bank.version) || !Identified(Bank.rig) ||
           Bank.initialOutputs?.Any(k => k < 0 || k > 51) == true ||
           !float.IsFinite(Bank.tongueJaw) || Bank.tongueJaw is < 0 or > 1)
            throw new InvalidDataException("角色信息、差量规则或 ARKit 的 52 路顺序不符");
        if (Bank.takes is not { Length: > 0 and <= 512 } || Bank.takes.Any(s => s == null || !LabelOk(s.id) || s.count is < 1 or > 360000) ||
           Bank.takes.Sum(s => (long)s.count) > 360000 || Bank.takes.DistinctBy(s => s.id).Count() != Bank.takes.Length)
            throw new InvalidDataException("输入片段为空、重复或太长");
        if (Bank.tags is not { Length: > 0 and <= 512 } || Bank.tags.Any(t => t == null || !LabelOk(t.id) || !LabelOk(t.group) ||
           !LabelOk(t.title) || !LabelOk(t.take)) || Bank.tags.DistinctBy(t => t.id).Count() != Bank.tags.Length)
            throw new InvalidDataException("代表状态编号或名称无效");
    }
    public static string Pose(int k) => k switch
    {
        -1 => "BP-neutral",
        36 => "BP-chew",
        _ => "BP-" + Bank.keys[k]
    };
    public static double AutoZoom(Marker tag, float[] weights)
    {
        if (!tag.Mouth || weights[24] > .52f || weights[51] > .32f) return 1;
        if (weights[29] >= .55f && weights[24] < .21f && weights[28] < .4f) return 2.18;
        if (weights[24] < .24f && weights[28] < .5f) return weights[29] >= .12f ? 1.6 : 1.28;
        return 1.12;
    }
    public static string Nice(int k) => k < 0 ? "中性" : Bank.names[k];
    public static string ActorName(string role) => Bank.component.TryGetValue(role, out var n) && !string.IsNullOrWhiteSpace(n) ?
        n : role == "M" ? "口部参照" : "本机参照";
    public static string F(int frame) => "F" + frame.ToString("0000");
    public static string Time(int f, double rate) => (f / rate).ToString("0.00") + " s";
    public static Sample SampleFor(int row, int flag, float[] raw)
    {
        if (flag is < 0 or > 2 || raw.Length != 52 || raw.Any(f => !float.IsFinite(f) || Math.Abs(f) > 10f))
            throw new InvalidDataException("输入状态或 ARKit 数值无效");
        float[] v = (float[])raw.Clone();
        foreach (var j in Bank.mute)
            v[j] = 0;
        return new Sample(row, flag, raw, v);
    }
    public static float Coeff(float[] x, int j, bool poses) => poses && j == 24 ?
        x[24] - (Bank.subtractClose ? x[36] : 0) - Bank.tongueJaw * x[51] : x[j];
    public static Dictionary<string, Clip> LoadClips()
    {
        var clips = new Dictionary<string, Clip>();
        using var reader = new BinaryReader(OpenLocal("samples.bin"));
        if (reader.BaseStream.Length != Bank.takes.Sum(t => t.count) * 216L)
            throw new InvalidDataException("片段长度和会话清单不一致");
        foreach (var spec in Bank.takes)
        {
            List<Sample> frames = new(spec.count);
            for (int i = 0; i < spec.count; i++)
            {
                int row = reader.ReadInt32(), flag = reader.ReadInt32();
                var v = new float[52];
                reader.BaseStream.ReadExactly(MemoryMarshal.AsBytes(v.AsSpan()));
                if (flag == 0 && frames.Count != 0)
                    v = frames[^1].Raw;
                frames.Add(SampleFor(row, flag, v));
            }
            var first = frames.FirstOrDefault(s => !s.Gap) ?? throw new InvalidDataException("片段缺少有效帧");
            for (int j = 0; j < frames.Count && frames[j].Gap; j++)
                frames[j] = SampleFor(-1, 0, first.Raw);
            clips.Add(spec.id, new Clip(spec.id, frames, 30.0, false, spec.title));
        }
        foreach (var t in Bank.tags)
        {
            if (!clips.TryGetValue(t.take, out var clip) || t.frame < 0 || t.frame > clip.Max ||
               clip.Samples[t.frame].Row != t.row || clip.Samples[t.frame].Gap)
                throw new InvalidDataException("代表状态与片段中的有效帧不匹配");
        }
        return clips;
    }
}

sealed class Library
{
    readonly Dictionary<string, Mesh> store = new();
    public Dictionary<string, Clip> Clips = LoadClips();
    public List<Marker> Markers = Bank.tags.ToList();
    public bool Available(string id) => store.ContainsKey(id);
    public Mesh Model(string id) => store[id];
    public string? ReferenceWarning
    {
        get; private set;
    }
    public readonly Link Bridge;
    public Library()
    {
        store[Role] = new Mesh(Role);
        Bridge = new Link(this);
        foreach (string id in new[] { "M", "H" })
        {
            if (!File.Exists(Path.Combine(Cache, id + ".bin")))
                continue;
            try
            {
                store[id] = new Mesh(id);
            }
            catch (Exception e) when (e is IOException or InvalidDataException or UnauthorizedAccessException)
            {
                ReferenceWarning = "已跳过无效的本机参考数据";
            }
        }
    }
    public float[] Input(Marker t) => Clips[t.take].Samples[t.frame].Value;
    public event Action<string>? Changed;
    public void Notify(string role) => Changed?.Invoke(role);
    public void Import(Clip x)
    {
        if (Clips.Values.Sum(c => (long)c.Samples.Count) + x.Samples.Count > 720000)
            throw new InvalidDataException("本次联调载入的帧数过多，请重新打开会话再载入");
        var id = x.Id;
        for (int k = 2; Clips.ContainsKey(id); k++)
            id = x.Id + " (" + k + ")";
        Clips[id] = x with
        {
            Id = id
        };
    }
}
