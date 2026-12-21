namespace Timbre;

record LiveInfo(string actor, int key, long seq, long done, bool dirty, string status, double tick, string? rig = null, long bakedSeq = 0,
                int[]? outputs = null, int[]? editable = null);

/// <summary>One Blender session, one rig. The only outgoing message contains an id and a pose index.</summary>
sealed class Link
{
    readonly Library books;
    LiveInfo? last;
    long knownSeq = -1, request, stamp;
    public string Message { get; private set; } = "等待 Blender 同步";
    public long BakedSeq
    {
        get; private set;
    }
    public bool Dirty => last?.dirty ?? false;
    public bool Connected
    {
        get; private set;
    }
    public bool Invalid
    {
        get; private set;
    }
    public bool Pending => request > (last?.done ?? 0);
    public int EditKey => last?.key ?? -1;
    public bool HasOutput(int key) => last?.outputs?.Contains(key) ?? true;
    public bool HasPose(int key) => last?.editable?.Contains(key) ?? true;
    static bool Valid(int[]? a) => a == null || (a.Length <= 52 && a.All(k => k >= 0 && k < 52)
                                                   && a.Distinct().Count() == a.Length);
    public Link(Library bank) => books = bank;

    public void Ping()
    {
        try
        {
            Invalid = false;
            var path = Path.Combine(Cache, "state.json");
            long write = File.GetLastWriteTimeUtc(path).Ticks;
            if (write == 0 || !File.Exists(path))
            {
                Connected = false;
                Message = last == null ? "等待 Blender 同步" : "已断开，保留末次预览";
                return;
            }
            if (stamp != write)
            {
                var v = JsonSerializer.Deserialize<LiveInfo>(ReadSized("state.json", -65536)) ??
                    throw new InvalidDataException("未收到 Blender 状态");
                if (v.actor != Role || v.key is < -1 or > 51 || v.seq < 0 || v.bakedSeq < 0 || v.done < 0 || !double.IsFinite(v.tick) ||
                   v.status == null || v.status.Length > 4096 || !Valid(v.outputs) || !Valid(v.editable))
                    throw new InvalidDataException("会话信息无效");
                if ((v.seq > 0 || v.bakedSeq > 0) && v.rig != Bank.rig[Role])
                    throw new InvalidDataException("当前表情骨架已更换，请重新启动联调");
                if (v.seq < knownSeq)
                    throw new InvalidDataException("会话已经重置，请重新启动联调");
                bool live = v.seq > 0 && knownSeq != v.seq, baked = v.bakedSeq > BakedSeq;
                if (live || baked)
                {
                    var mesh = books.Model(Role);
                    int size = mesh.D.Length * 4;
                    // Read and verify both publications before exposing either update to the UI.
                    var newBake = baked ? ReadSized("baked.bin", size) : Array.Empty<byte>();
                    var old = MemoryMarshal.Cast<byte, float>(newBake.AsSpan());
                    if (baked)
                        mesh.Validate(old);
                    if (live)
                    {
                        var bytes = ReadSized("bank.bin", size);
                        mesh.ApplyBank(MemoryMarshal.Cast<byte, float>(bytes.AsSpan()));
                        knownSeq = v.seq;
                    }
                    if (baked)
                    {
                        mesh.ApplyBaked(old);
                        BakedSeq = v.bakedSeq;
                    }
                    books.Notify(Role);
                }
                last = v;
                request = Math.Max(request, v.done);
                stamp = write;
                Message = v.status;
            }
            var alive = last != null && Math.Abs(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000d - last.tick) < 5 &&
                !last.status.Contains("已断开");
            Connected = alive && knownSeq > 0;
            if (!alive)
                Message = knownSeq < 0 ? "等待 Blender 同步" : "已断开，保留末次预览";
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or JsonException)
        {
            Connected = false;
            Invalid = true;
            Message = "同步暂停 · " + ex.Message;
        }
    }
    public void Request(int key)
    {
        Ping();
        if (key < -1 || key > 51 || !Connected)
            throw new InvalidOperationException("请从 Blender 的 HoFace 栏重新启动联调");
        if (key >= 0 && !HasPose(key))
            throw new InvalidOperationException("请先在此工程的 HoFace 清单补回 " + Pose(key));
        if (Dirty)
            throw new InvalidOperationException("请先在 Blender 写回或还原当前姿态");
        if (Pending)
            throw new InvalidOperationException("正在等待 Blender 切换姿态");
        CheckFolder(Cache);
        long id = Math.Max(checked(request + 1), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
        string dst = Path.Combine(Cache, "request.json"), tmp = Path.Combine(Cache, Guid.NewGuid().ToString("N") + ".part");
        try
        {
            using (var f = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                f.Write(JsonSerializer.SerializeToUtf8Bytes(new
                {
                    id,
                    key
                }));
            File.Move(tmp, dst, true);
            request = id;
        }
        finally
        {
            if (File.Exists(tmp))
                File.Delete(tmp);
        }
    }
}
