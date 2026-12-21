using System.Numerics;
namespace Timbre;

enum BankMode
{
    Current, Initial, Old, Patch, Oral, Hand, Pose
}
sealed class Mesh
{
    public readonly string Role;
    public readonly int N, TW, TH, NT, Count;
    public readonly float Scale;
    public readonly int[] Tri;
    public readonly byte[] Texture;
    public readonly float[] UV, B, D, BasePose = [], Bprev = [], Dprev = [], Oral = [];
    public float[] Current, Diff = [];
    public int Revision, BakedRevision;
    public int[] ChangedKeys = [];
    public Mesh(string role)
    {
        Role = role;
        using var s = OpenLocal(role + ".bin");
        using var r = new BinaryReader(s);
        N = r.ReadInt32();
        NT = r.ReadInt32();
        TW = r.ReadInt32();
        TH = r.ReadInt32();
        int extra = r.ReadInt32();
        Scale = r.ReadSingle();
        if (N < 3 || N > 100000 || TW < 1 || TH < 1 || TW > 4096 || TH > 4096 || NT < 1 || NT > 200000 || !float.IsFinite(Scale) || Scale is < .001f or > 10000f || extra != (role == "M" ? 27 : 0))
            throw new InvalidDataException("预览缓存头无效");
        Count = N * 3;
        long bytes = 24L + 36L * NT + (TW + 1L) * TH * 4 + (long)Count * 4 * (role == Util.Role ? 158 : 53 + extra);
        if (s.Length != bytes)
            throw new InvalidDataException("预览网格数据长度异常");
        U[] Fetch<U>(int n) where U : unmanaged
        {
            U[] a = new U[n];
            s.ReadExactly(MemoryMarshal.AsBytes(a.AsSpan()));
            return a;
        }
        Tri = Fetch<int>(NT * 3);
        if (Tri.Any(i => i < 0 || i >= N))
            throw new InvalidDataException("三角形索引无效");
        UV = Fetch<float>(NT * 6);
        if (UV.Any(f => !float.IsFinite(f) || Math.Abs(f) > 200))
            throw new InvalidDataException("预览 UV 无效");
        Texture = Fetch<byte>((TW + 1) * TH * 4);
        B = Fetch<float>(Count);
        D = Fetch<float>(Count * 52);
        if (role == Util.Role)
        {
            BasePose = Fetch<float>(Count * 52);
            Bprev = Fetch<float>(Count);
            Dprev = Fetch<float>(Count * 52);
        }
        if (extra > 0)
            Oral = Fetch<float>(extra * Count);
        if (s.Position != s.Length || new[] { B, D, BasePose, Bprev, Dprev, Oral }.Any(a => a.Any(x => !float.IsFinite(x) || Math.Abs(x) > 100000)))
            throw new InvalidDataException("预览网格数据无效");
        Current = D;
    }
    public bool HasBaked { get; private set; } = Bank.hasBaked;
    public void ApplyBaked(ReadOnlySpan<float> bank)
    {
        // A completed bake stores deltas relative to this session's neutral.
        // Never change the live pose baseline or the pending hand edits.
        Validate(bank);
        B.CopyTo(Bprev, 0);
        bank.CopyTo(Dprev);
        HasBaked = true;
        BakedRevision++;
    }
    float maxSingle;
    public void Validate(ReadOnlySpan<float> bank)
    {
        if (bank.Length != D.Length)
            throw new InvalidDataException("Blender 返回的姿态长度不符");
        foreach (float value in bank)
            if (!float.IsFinite(value) || Math.Abs(value) > 100000)
                throw new InvalidDataException("Blender 返回的姿态数值无效");
    }
    public void ApplyBank(ReadOnlySpan<float> bank)
    {
        Validate(bank);
        // Updates and paints run on the same dispatcher. Reuse the large arrays between moves.
        if (ReferenceEquals(Current, D))
            Current = new float[D.Length];
        if (Diff.Length == 0)
            Diff = new float[D.Length];
        List<int> changed = [];
        for (int key = 0; key < 52; key++)
        {
            int start = key * Count;
            float max = 0;
            for (int p = start; p < start + Count; p++)
            {
                var value = bank[p] - BasePose[p];
                Diff[p] = value;
                max = MathF.Max(max, MathF.Abs(value));
            }
            // Ignore only numerical noise across a whole channel.
            if (max < .00025f)
                Array.Clear(Diff, start, Count);
            else
                changed.Add(key);
            for (int p = start; p < start + Count; p++)
                Current[p] = D[p] + Diff[p];
        }
        ChangedKeys = changed.ToArray();
        Revision++;
        maxSingle = changed.Count == 1 ? Peak(Diff.AsSpan(changed[0] * Count, Count)) : 0;
    }
    public bool HasMapping(int key)
    {
        return key >= 0 && key < 52 && Peak(D.AsSpan(key * Count, Count)) >= .00025f;
    }
    static float Peak(ReadOnlySpan<float> values)
    {
        float peak = 0;
        for (int i = 0; i < values.Length; i += 3)
            peak = MathF.Max(peak, values[i] * values[i] + values[i + 1] * values[i + 1] + values[i + 2] * values[i + 2]);
        return MathF.Sqrt(peak);
    }
    public static float[] OralWeights(float[] w)
    {
        static float R(float x, float l = .1f, float h = 1f) => Math.Clamp((x - l) / (h - l), 0, 1);
        float j = R(w[24]), t = w[51], p = w[29], z = R(t, .35f, .75f), x = w[31] - w[30], y = w[27] - w[26];
        float u = R((w[43] + w[44]) * .5f, .1f, .9f), l = R((w[45] + w[46]) * .5f, .1f, .9f);
        float[] c = [p,j,R(w[25])*(1-z),R(w[36]),l,w[32],w[33],R(w[35],.1f,.9f)*(1-j),
          R(t,.35f,.55f)*(1-p),R(t,.55f,.75f)*(1-p),z*j,u*l,u*l*j,0,0,0,0,0,0,0,0,0,0,0,0,0,0];
        for (int a = 0; a < 2; a++)
        {
            int h = 13 + 7 * a;
            float sign = a * 2 - 1, f = w[37 + a] - w[39 + a];
            c[h] = R(f, .1f, .8f);
            c[h + 1] = c[h + 2] = R(-f, .1f, .8f);
            c[h + 3] = R(w[19], 0, .8f);
            c[h + 4] = u * (1 - t) * (1 - R(-sign * x));
            c[h + 5] = R(sign * x) * (1 - z);
            c[h + 6] = R(sign * y) * (1 - z);
        }
        return c;
    }
    void Add(float[] v, float[] d, int k, float w)
    {
        if (w == 0)
            return;
        int p = Count * k, j = 0, end = Count - Vector<float>.Count;
        var f = new Vector<float>(w);
        for (; j <= end; j += Vector<float>.Count)
            (new Vector<float>(v, j) + f * new Vector<float>(d, p + j)).CopyTo(v, j);
        for (; j < Count; j++)
            v[j] += w * d[p + j];
    }
    public void Evaluate(float[] w, BankMode mode, float[] dest)
    {
        var d = mode switch
        {
            BankMode.Current => Current,
            BankMode.Old => Dprev,
            BankMode.Oral => Oral,
            BankMode.Pose => BasePose,
            _ => D
        };
        (mode == BankMode.Old ? Bprev : B).CopyTo(dest, 0);
        var coef = mode == BankMode.Oral ? OralWeights(w) : w;
        for (int j = 0; j < coef.Length; j++)
            Add(dest, d, j, coef[j]);
    }
    float[] _scratch = [];
    public float MaxChange(float[] w)
    {
        if (ChangedKeys.Length == 0)
            return 0;
        if (ChangedKeys.Length == 1)
            return maxSingle * Math.Abs(w[ChangedKeys[0]]);
        if (_scratch.Length != Count)
            _scratch = new float[Count];
        else
            Array.Clear(_scratch);
        float[] scratch = _scratch;
        foreach (int j in ChangedKeys)
            Add(scratch, Diff, j, w[j]);
        return Peak(scratch);
    }
}
sealed class Camera
{
    public bool Mouth = true;
    public int Yaw; public double Zoom = 1;
    public Camera Copy() => (Camera)MemberwiseClone();
    public int Height(int w) => (int)Math.Round(w * (Mouth ? .55 : .90));
}
sealed class Screen
{
    [DllImport("toon.dll", CallingConvention = CallingConvention.Cdecl, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32)]
    static extern unsafe void paint_hoface_v1(int w, int h, int nv, int nt, int tw, int th, float* pt, int* tri, float* uv, byte* tex, byte* col, float* depth, int* tag, int cull);
    // Only the copied bitmap belongs to a tile. Share transient CPU buffers on the render thread.
    sealed class Workspace
    {
        public float[] Value = [], Depth = [];
        public byte[] Rgb = [];
        public int[] Labels = [];
        public void Grow(int count, int len)
        {
            if (Value.Length < count)
                Value = new float[count];
            if (Depth.Length < len)
            {
                Rgb = new byte[len * 3];
                Depth = new float[len];
                Labels = new int[len];
            }
        }
    }
    [ThreadStatic] static Workspace? pool;
    WriteableBitmap? bitmap;
    const byte GreyR = 168, GreyG = 181, GreyB = 191;
    public unsafe WriteableBitmap Draw(Mesh m, float[] weights, BankMode mode, Camera camera, int width, int height = 0, int basis = 0)
    {
        if (height <= 0)
            height = camera.Height(width);
        int len = width * height;
        if (width < 10 || width > 2400 || height < 4 || height > 2400)
            throw new ArgumentOutOfRangeException();
        var scratch = pool ??= new Workspace();
        scratch.Grow(m.Count, len);
        var value = scratch.Value;
        var depth = scratch.Depth;
        var rgb = scratch.Rgb;
        var labels = scratch.Labels;
        if (bitmap == null || bitmap.PixelWidth != width || bitmap.PixelHeight != height)
        {
            bitmap = new WriteableBitmap(width, height, 96, 96, PixelFormats.Rgb24, null);
        }
        m.Evaluate(weights, mode, value);
        float a = camera.Yaw * MathF.PI / 180, c = MathF.Cos(a), s = MathF.Sin(a), S = m.Scale;
        float sc = (float)((basis > 0 ? basis : width) * camera.Zoom / (S * (camera.Mouth ? .795 : 2.26)));
        float cy = (camera.Mouth ? (float)(-.049 / Math.Pow(camera.Zoom, 1.75)) : .446f) * S, cz = (camera.Mouth ? .012f : -.26f) * S;
        for (int i = 0; i < m.Count; i += 3)
        {
            float x = value[i], y = value[i + 1] - cy, z = value[i + 2] - cz;
            value[i] = (width - 1) * .5f + sc * (x * c - z * s);
            value[i + 1] = (height - 1) * .5f - sc * y;
            value[i + 2] = x * s + z * c;
        }
        for (int i = 0; i < len * 3; i += 3)
        {
            rgb[i] = GreyR;
            rgb[i + 1] = GreyG;
            rgb[i + 2] = GreyB;
        }
        Array.Fill(depth, float.NegativeInfinity, 0, len);
        fixed (float* f = value, uv = m.UV, d = depth)
        fixed (byte* pix = rgb, t = m.Texture)
        fixed (int* tx = m.Tri, lab = labels)
            paint_hoface_v1(width, height, m.N, m.NT, m.TW, m.TH, f, tx, uv, t, pix, d, lab, 1);
        bitmap.WritePixels(new Int32Rect(0, 0, width, height), rgb, width * 3, 0);
        return bitmap;
    }
}
