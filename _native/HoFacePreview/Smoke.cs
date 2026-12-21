namespace Timbre;

/// <summary>Offscreen-only packaging test. Never requests a pose or launches a child process.</summary>
static class Smoke
{
    static void Output(string name, Action<Stream> write)
    {
        CheckFolder(Cache);
        var tmp = Path.Combine(Cache, Guid.NewGuid().ToString("N") + ".part");
        try
        {
            using (var f = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                write(f);
            File.Move(tmp, Path.Combine(Cache, name), true);
        }
        finally { if (File.Exists(tmp)) File.Delete(tmp); }
    }
    static void Report(string message) => Output("smoke.log", s => s.Write(Encoding.UTF8.GetBytes(message + "\n")));
    public static void Error(Exception e)
    {
        var message = "FAIL " + e.GetType().Name + " " + e.Message;
        Console.Error.WriteLine(message);
        try
        {
            if (Cache != null)
                Report(message);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
    static void Require(bool test, string name)
    {
        if (!test)
            throw new InvalidDataException(name);
    }
    public static int Run(Workbench w)
    {
        const int width = 1310, height = 820;
        w.Bridge.Ping();
        Require(!w.Bridge.Invalid, w.Bridge.Message);
        var size = new Size(width, height);
        w.Layout.Measure(size);
        w.Layout.Arrange(new Rect(size));
        w.Layout.UpdateLayout();
        w.Render(true);
        w.Layout.UpdateLayout();
        var target = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
        var visual = new DrawingVisual();
        using (var drawing = visual.RenderOpen())
        {
            drawing.DrawRectangle(Color(Bg), null, new Rect(size));
        }
        target.Render(visual);
        target.Render(w.Layout);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(target));
        Output("smoke.png", enc.Save);
        var b = w.Books;
        Require(w.Tiles.Count == Bank.tags.Length, "状态数量不符");
        var next = Bank.tags[^1];
        w.Select(next);
        Require(w.Player.Frame == next.frame && w.Player.Clip.Id == next.take, "状态定位失败");
        var playback = w.Player;
        var pose = (playback.Frame, playback.Start, playback.End, playback.Camera.Yaw,
                    playback.Camera.Zoom, playback.Camera.Mouth, playback.Tag);
        // Try a real shared output. Partially populated manifests are legitimate.
        w.View.MatchReference(1);
        int common = Enumerable.Range(0, 52).FirstOrDefault(k =>
            w.Bridge.HasOutput(k) && (Bank.initialOutputs == null || Bank.initialOutputs.Contains(k)), -1);
        if (common >= 0)
        {
            w.FocusKey(common);
            w.Layout.UpdateLayout();
            w.Render(false);
            Require(w.View.IsSplit && w.View.MainImage.Source != null && w.View.CompareImage.Source != null &&
                    w.View.SingleImage.Source != null && w.View.SingleCompare.Source != null, "组合 / 单键四格绘制失败");
            Require(pose == (playback.Frame, playback.Start, playback.End, playback.Camera.Yaw,
                    playback.Camera.Zoom, playback.Camera.Mouth, playback.Tag), "单键对比改变了回放或机位");
        }
        var probe = playback.Copy();
        for (int k = 0; k < 52; k++)
        {
            probe.InspectKey(k);
            probe.FollowLevel = false;
            probe.Level = .75;
            var isolated = probe.SingleInput();
            Require(isolated[k] == .75f && isolated.Count(x => x != 0) == 1, "单键混入其他通道");
            probe.FollowLevel = true;
            Require(probe.SingleInput()[k] == Math.Clamp(probe.Sample.Value[k], 0, 1), "跟帧权重不符");
        }
        probe.InspectKey(36);
        probe.AsPose = true;
        Require(probe.SingleInput()[24] == (Bank.subtractClose ? 1 : 0), "闭唇姿态还原失败");
        probe.InspectKey(51);
        Require(probe.SingleInput()[24] == 0 && !probe.AsPose, "伸舌不得附带张颌");
        w.FocusKey(-1);
        Require(!w.View.IsSplit && w.Tiles.Count == Bank.tags.Length, "未恢复组合和完整状态列表");
        for (int i = 0; i < w.View.OptionCount; i++)
        {
            w.View.Choose(i);
            w.View.Paint();
            Require(w.View.MainImage.Source != null, "图像不可用");
        }
        foreach (bool mode in new[] { false, true })
        {
            int key = Enumerable.Range(0, 52).MaxBy(k => Bank.tags.Count(t => Math.Abs(Coeff(b.Input(t), k, mode)) > 1e-6));
            w.Tiles.ChangeKey(key, mode);
            int count = Bank.tags.Count(t => Math.Abs(Coeff(b.Input(t), key, mode)) > 1e-6);
            Require(w.Tiles.Count == count, "基础键筛选不一致");
        }
        var q = w.Player.Copy();
        q.Start = 0;
        q.End = q.Clip.Max;
        q.Move(q.End);
        q.Toggle();
        Require(q.Playing && q.Frame == q.Start && q.Camera != w.Player.Camera, "独立回放未正确回到起点");
        var mini = new Floating(b, Role, q);
        mini.View.RootBox.Measure(new Size(530, 520));
        mini.View.RootBox.Arrange(new Rect(0, 0, 530, 520));
        mini.View.Paint();
        Require(mini.View.MainImage.Source != null, "独立窗口未绘制");
        if (b.ReferenceWarning != null)
            throw new InvalidDataException(b.ReferenceWarning);
        Report($"PASS vertices={w.Model.N} triangles={w.Model.NT} tags={Bank.tags.Length} options={w.View.OptionCount} connected={w.Bridge.Connected} changed={w.Model.ChangedKeys.Length} bakedSeq={w.Bridge.BakedSeq}");
        return 0;
    }
}
