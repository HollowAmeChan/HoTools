namespace Timbre;

sealed class Viewer
{
    readonly Library books; public readonly Playback Player;
    public string Actor;
    public readonly Grid RootBox;
    readonly Screen first = new(), second = new(), third = new(), fourth = new();
    public readonly Image MainImage = ViewImage(), CompareImage = ViewImage();
    readonly TextBlock leftName = Label("", 13, White, true), rightName = Label("", 13, White, true);
    readonly Border left, right, ownSingle, refSingle;
    public readonly Image SingleImage = ViewImage(), SingleCompare = ViewImage();
    readonly TextBlock ownSingleName = Label("", 12, White, true), refSingleName = Label("", 12, White, true);
    readonly TextBlock ownMissing = Label("", 13, Black, true), refMissing = Label("", 13, Black, true);
    readonly TextBlock titleSingle = Label("", 13, White, true), amount = Digits("", 14, Mint);
    readonly Grid headings;
    readonly Grid art;
    readonly TextBlock tagTitle = Label("", 18, White, true), time = Digits("", 13), clock = Digits("", 13), yaw = Digits("", 12), clipLabel = Label("", 12, Mute);
    readonly Button toggle, crop;
    Button? star, solo;
    readonly ComboBox reference, takes;
    readonly Button[] directions;
    readonly Slider scrub = new() { Minimum = 0, TickFrequency = 1, IsSnapToTickEnabled = true };
    bool updating;
    readonly List<(int Mode, string Name)> options = [];
    public int Reference; public bool Before;
    readonly bool small;
    readonly Action<bool> change;
    readonly Action attach;
    bool altOnly;
    public Viewer(Library bank, string role, Playback player, bool mini, Action<bool> changed, Action pin, Action? bookmark = null, Action? import = null)
    {
        books = bank;
        Actor = role;
        Player = player;
        small = mini;
        change = changed;
        attach = pin;
        RootBox = GridOf("*", mini ? "39 * 36 29 34" : "49 * 44 1 43 30 38");
        var head = RootBox.Put(GridOf("* a a"));
        head.Put(tagTitle.Pad(3));
        reference = head.Put(Choices(Options(), 0, i => { if (updating) return; Reference = i; Reflow(); change(false); }).Wide(mini ? 136 : 164).Pad(4, 0, 4), 1);
        if (!mini)
            head.Put(Btn("↗  独立窗口", pin, "复制当前角度和片段。独立窗口也会接收你在 Blender 的每次手调"), 2);
        else
            head.Put(Small("置顶", pin).Pad(1), 2);
        var stage = RootBox.Put(GridOf("*", "a *"), 0, 1);
        headings = stage.Put(GridOf("* *", "31"));
        headings.Put(Label("组合", 13, Mute, true).Pad(4));
        var keyBar = headings.Put(GridOf("a * a").Pad(7, 0, 6), 1);
        keyBar.Put(Label("单键", 13, Mint, true).Pad(0, 0, 10));
        keyBar.Put(titleSingle, 1);
        keyBar.Put(amount.Right(), 2);
        art = stage.Put(GridOf(), 0, 1);
        left = Card(MainImage, leftName);
        right = Card(CompareImage, rightName);
        art.Children.Add(left);
        art.Children.Add(right);
        ownSingle = Card(SingleImage, ownSingleName, ownMissing);
        refSingle = Card(SingleCompare, refSingleName, refMissing);
        art.Children.Add(ownSingle);
        art.Children.Add(refSingle);
        Player.Hook(art, () => { change(false); });
        art.Tip("横拖转头  ·  滚轮缩放  ·  双击复位");
        var nav = RootBox.Put(GridOf("a * a"), 0, 2);
        crop = nav.Put(Small("", () => { player.Camera.Mouth = !player.Camera.Mouth; player.Camera.Zoom = 1; Reflow(); change(false); }, "切换全脸和嘴部特写"));
        directions = Angles.Select(a => Small(Side(a), () => { Player.Camera.Yaw = a; change(false); }).Pad(1)).ToArray();
        foreach (var b in directions)
            b.Padding = new Thickness(mini ? 5 : 9, 2, mini ? 5 : 9, 2);
        var buttons = nav.Put(Row(directions), 1);
        buttons.HorizontalAlignment = HorizontalAlignment.Center;
        if (!mini)
            star = nav.Put(Small("＋ 收藏这帧", bookmark!, "收藏到自选，再点一次取消。收藏仅在本次联调保留").Pad(0, 0, 1), 2);
        else
            nav.Put(yaw.Right().Pad(0, 0, 4), 2);
        var y = 4;
        if (!mini)
        {
            RootBox.Put(Box(new Border(), Line, 0), 0, 3);
            var strip = RootBox.Put(GridOf("a a * a"), 0, 4);
            takes = strip.Put(Choices(books.Clips.Values.Select(c => c.ToString()), 0, i =>
            {
                if (updating)
                    return;
                Player.Select(books.Clips.Values.ElementAt(i), null);
                change(true);
            }).Wide(160));
            strip.Put(Small("载入", import!, "读取具名 ARKit 通道的 JSONL 或 CSV。仅在本次联调中使用").Pad(5), 1);
            strip.Put(clipLabel.Pad(10, 0, 0), 2);
            strip.Put(time.Right(), 3);
            y = 5;
        }
        else
        {
            takes = new();
            y = 3;
        }
        RootBox.Put(scrub.Pad(1), 0, y);
        scrub.ValueChanged += (_, _) => { if (updating) return; Player.Move((int)Math.Round(scrub.Value)); change(true); };
        scrub.PreviewMouseLeftButtonDown += (_, _) => { Player.Playing = false; };
        var ctrl = RootBox.Put(GridOf("a * a"), 0, y + 1);
        toggle = Small("▶", () => { Player.Toggle(); change(true); }, "空格播放或暂停。循环当前片段").Wide(42);
        var prev = Small("‹", () => Step(-1), "上一帧    ←").Pad(4).Wide(28);
        var next = Small("›", () => Step(1), "下一帧    →").Pad(3).Wide(28);
        var speed = Choices(["0.25×", "0.5×", "1×", "1.5×"], Array.IndexOf(new[] { .25, .5, 1.0, 1.5 }, Player.Rate), i => Player.Rate = new[] { .25, .5, 1.0, 1.5 }[i]).Wide(68).Pad(6);
        ctrl.Put(Row(toggle, prev, next, speed));
        ctrl.Put(clock.Pad(9, 0, 3), 1);
        if (!mini)
        {
            var actions = Row(Small("入", () => { Player.Start = Player.Frame; Player.End = Math.Max(Player.Frame, Player.End); change(false); }, "用当前帧设置循环起点   I"),
            Small("出", () => { Player.End = Player.Frame; Player.Start = Math.Min(Player.Frame, Player.Start); change(false); }, "用当前帧设置循环终点   O").Pad(3),
            Small("附近", () => { Player.Range(); change(false); }, "取前后各 1.25 秒").Pad(4),
            Small("整段", () => { Player.Start = 0; Player.End = Player.Clip.Max; change(false); }).Pad(3));
            ctrl.Put(actions, 2);
        }
        else
            solo = ctrl.Put(Small("只看对照", () => { altOnly = !altOnly; Reflow(); change(false); }, "只看对照或恢复双栏"), 2);
        Reflow();
    }
    string[] Options()
    {
        options.Clear();
        if (small)
            options.Add((4, "当前"));
        if (books.Available("M"))
        {
            options.Add((0, ActorName("M")));
            options.Add((5, ActorName("M") + " · 直连"));
        }
        options.Add((1, "改前底版"));
        if (books.Model(Actor).HasBaked)
            options.Add((2, "上次烘焙"));
        if (books.Available("H"))
            options.Add((3, ActorName("H")));
        if (!small)
            options.Add((4, "只看当前"));
        return options.Select(o => small || o.Mode == 4 ? o.Name : "对照  " + o.Name).ToArray();
    }
    void RefreshOptions()
    {
        if (!books.Model(Actor).HasBaked || options.Any(o => o.Mode == 2))
            return;
        int oldMode = Method;
        updating = true;
        reference.ItemsSource = Options();
        Reference = options.FindIndex(o => o.Mode == oldMode);
        reference.SelectedIndex = Reference;
        updating = false;
    }
    public int OptionCount => options.Count;
    public void Step(int n)
    {
        Player.Move(Player.Frame + n);
        change(true);
    }
    public void Reload()
    {
        updating = true;
        takes.ItemsSource = books.Clips.Values.Select(c => c.ToString()).ToList();
        updating = false;
    }
    Border Card(Image i, TextBlock t, TextBlock? message = null)
    {
        var g = GridOf();
        g.Put(i);
        i.Stretch = Stretch.Uniform;
        i.HorizontalAlignment = HorizontalAlignment.Stretch;
        i.VerticalAlignment = VerticalAlignment.Stretch;
        if (message != null)
        {
            g.Put(message.Center().VisibleIf(false));
        }
        var cap = g.Put(Box(t, "#DD18242F", 4).Pad(7, 7));
        cap.Padding = new Thickness(8, 3, 8, 3);
        cap.VerticalAlignment = VerticalAlignment.Top;
        cap.HorizontalAlignment = HorizontalAlignment.Left;
        return Box(g, "#A8B5BF", 5);
    }
    int Method => options[Reference].Mode;
    bool Solo => Method == 4;
    bool Vertical => Player.Camera.Mouth;
    public void Choose(int mode)
    {
        reference.SelectedIndex = mode;
    }
    public bool IsSplit => Player.Inspect >= 0;
    public int ReferenceMode => Method;
    public void MatchReference(int mode)
    {
        int i = options.FindIndex(o => o.Mode == mode);
        if (i >= 0) Choose(i);
    }
    bool? lastSplit;
    public void Reflow()
    {
        bool one = Solo || small && altOnly;
        if (solo != null)
        {
            solo.VisibleIf(!Solo);
            solo.Content = altOnly ? "看双方" : "只看对照";
        }
        lastSplit = IsSplit;
        bool stack = !one && (IsSplit || Vertical);
        int rows = stack ? 2 : 1, cols = IsSplit || !one && !Vertical ? 2 : 1;
        art.RowDefinitions.Clear();
        art.ColumnDefinitions.Clear();
        for (int i = 0; i < rows; i++)
            art.RowDefinitions.Add(new RowDefinition());
        for (int i = 0; i < cols; i++)
            art.ColumnDefinitions.Add(new ColumnDefinition());
        void PutCard(Border b, bool show, int x, int y)
        {
            b.VisibleIf(show);
            if (!show) return;
            Grid.SetRow(b, y);
            Grid.SetColumn(b, x);
            b.Margin = new Thickness(x == 0 ? 0 : 3, y == 0 ? 0 : 3,
                                     x == cols-1 ? 0 : 3, y == rows-1 ? 0 : 3);
        }
        PutCard(left, !one || Solo, 0, 0);
        PutCard(right, !Solo, !stack && !one ? 1 : 0, stack ? 1 : 0);
        PutCard(ownSingle, IsSplit && (!one || Solo), 1, 0);
        PutCard(refSingle, IsSplit && !Solo, 1, stack ? 1 : 0);
        headings.VisibleIf(IsSplit);
        art.InvalidateMeasure();
    }
    // The isolated cells usually stay fixed during playback. The frame cells
    // continue to play. Any mesh edit, camera change or resize invalidates the
    // corresponding image; no Blender asset preview is ever sampled.
    readonly record struct FrameId(Mesh Model, BankMode Mode, int Revision, int Channel, float Amount,
                                   bool AsPose, int Width, int Height, int Basis, int Yaw, double Zoom, bool Mouth);
    readonly Dictionary<Image, FrameId> cache = new();
    void DrawOne(Image i, Screen screen, Mesh m, float[] w, BankMode mode, int width, bool isolated=false)
    {
        // Limit the sampling density uniformly. Capping either edge alone
        // makes a wide floating window change the apparent shape of the pose.
        var cell = (FrameworkElement)i.Parent;
        double ratio = cell.ActualWidth > 1 && cell.ActualHeight > 1
            ? Math.Clamp(cell.ActualWidth / cell.ActualHeight, .12, 12.0) : 1.0;
        double pixels = Math.Max(width, Player.Camera.Height(width)*ratio);
        double density = Math.Min(1.0, Math.Min(2200.0/pixels, 2100.0*ratio/pixels));
        int iw = (int)Math.Round(pixels*density);
        int ih = (int)Math.Round(pixels*density/ratio);
        width = (int)Math.Round(width*density);
        if (isolated)
        {
            int revision = mode == BankMode.Current ? m.Revision : mode == BankMode.Old ? m.BakedRevision : 0;
            var cam = Player.Camera;
            var key = new FrameId(m, mode, revision, Player.Inspect, Player.Strength, Player.AsPose,
                                  iw, ih, width, cam.Yaw, cam.Zoom, cam.Mouth);
            if (i.Source != null && cache.TryGetValue(i, out var last) && key == last) return;
            cache[i] = key;
        }
        var frame = screen.Draw(m, w, mode, Player.Camera, iw, ih, width);
        if (!ReferenceEquals(i.Source, frame)) i.Source = frame;
    }
    void Isolate(Image image, TextBlock message, Screen screen, Mesh m,
                 float[] w, BankMode mode, int width, string? unavailable)
    {
        message.VisibleIf(unavailable != null);
        image.VisibleIf(unavailable == null);
        if (unavailable != null)
        {
            image.Source = null;
            message.Text = unavailable;
            return;
        }
        DrawOne(image, screen, m, w, mode, width, true);
    }
    bool? lastMouth;
    public void Paint()
    {
        RefreshOptions();
        var p = Player;
        var cam = p.Camera;
        if (lastMouth != cam.Mouth || lastSplit != IsSplit)
        {
            Reflow();
            lastMouth = cam.Mouth;
        }
        string who = ActorName(Actor), title = p.Tag?.title ?? "自由回放";
        if (p.Tag != null && p.Tag.frame != p.Frame)
            title += " · 片段";
        tagTitle.Text = small ? who + "  " + title : title;
        var input = p.Input;
        var m = books.Model(Actor);
        string self = Before ? " · 改前" : books.Bridge.Dirty && books.Bridge.EditKey >= 0 ?
                      " · 试调" : m.ChangedKeys.Length > 0 ? " · 已改" : "";
        leftName.Text = who + self + (p.MuteKey >= 0 ? " · 暂关 " + Bank.keys[p.MuteKey] : "");
        var (m2, mode, name) = Method switch
        {
            0 when p.Oral => ("M", BankMode.Oral, ActorName("M")),
            0 or 5 => ("M", BankMode.Patch, ActorName("M")),
            1 => (Actor, BankMode.Initial, "改前底版"),
            2 => (Actor, BankMode.Old, "上次烘焙"),
            3 => ("H", BankMode.Hand, ActorName("H")),
            _ => (Actor, BankMode.Initial, "")
        };
        var refMesh = books.Model(m2);
        rightName.Text = name + (mode == BankMode.Oral ? " · 口部组合" : "");
        rightName.ToolTip = mode == BankMode.Oral ? "使用本机口部组合映射，眼眉不参与。选直连可让组合与单键共用独立映射。" :
                            mode == BankMode.Patch ? "本机参考的对应形态，没有独立映射的键不参与。" : "同一帧输入";
        if (IsSplit)
        {
            string key = p.AsPose ? Pose(p.Inspect) : Bank.keys[p.Inspect];
            titleSingle.Text = key;
            titleSingle.ToolTip = key + "  ·  " + Nice(p.Inspect);
            amount.Text = p.Strength.ToString("0.00");
            ownSingleName.Text = who + self;
            refSingleName.Text = name + (m2 == "M" ? " · 单键映射" : "");
            refSingleName.ToolTip = m2 == "M" ? "单键使用本机独立映射，不叠加口部混合规则。" : "和上方使用相同的单键与强度";
        }
        if (!art.IsArrangeValid || !RootBox.IsArrangeValid) RootBox.UpdateLayout();
        int ncol = Math.Max(1, art.ColumnDefinitions.Count);
        int nrow = Math.Max(1, art.RowDefinitions.Count);
        double aw = Math.Max(art.ActualWidth, 240)/ncol;
        double ah = Math.Max(art.ActualHeight, 110)/nrow;
        double target = Math.Min(aw, ah / (cam.Mouth ? .55 : .90));
        int basis = (int)(Math.Clamp(target * (p.Playing ? 1.1 : 1.7), 168, p.Playing ? 760 : 1380) / 8) * 8;
        BankMode current = Before ? BankMode.Initial : BankMode.Current;
        if (left.Visibility == Visibility.Visible)
            DrawOne(MainImage, first, m, input, current, basis);
        if (!Solo)
            DrawOne(CompareImage, second, refMesh, p.Sample.Value, mode, basis);
        if (IsSplit)
        {
            int k = p.Inspect;
            float[] single = p.SingleInput();
            string? missing = !books.Bridge.HasOutput(k) || p.AsPose && !books.Bridge.HasOutput(24)
                ? "清单中缺少所需输出" : null;
            if (ownSingle.Visibility == Visibility.Visible)
                Isolate(SingleImage, ownMissing, third, m, single, current, basis, missing);
            if (!Solo)
            {
                var singleMode = mode == BankMode.Oral ? BankMode.Patch : mode;
                string? reason = m2 != Actor && !refMesh.HasMapping(k) ? "参考无独立形变" :
                                 mode == BankMode.Initial && Bank.initialOutputs != null && !Bank.initialOutputs.Contains(k) ?
                                 "底版中缺少所需输出" : null;
                Isolate(SingleCompare, refMissing, fourth, refMesh, single, singleMode, basis, reason);
            }
        }
        crop.Content = cam.Mouth ? "看全脸" : "看口部";
        crop.Mark(cam.Mouth);
        for (int k = 0; k < Angles.Length; k++)
            directions[k].Mark(cam.Yaw == Angles[k]);
        yaw.Text = Side(cam.Yaw);
        if (star != null)
        {
            bool liked = books.Markers.Any(t => t.group == "自选" && t.take == p.Clip.Id && t.frame == p.Frame);
            star.Content = liked ? "✓ 已收藏" : "＋ 收藏这帧";
            star.Mark(liked);
            star.IsEnabled = !p.Sample.Gap;
        }
        updating = true;
        toggle.Mark(p.Playing, true);
        toggle.Content = p.Playing ? "Ⅱ" : "▶";
        time.Text = $"{F(p.Frame)}   {Time(p.Frame, p.Clip.Rate)}";
        clipLabel.Text = p.Sample.Gap ? "缺帧 · 保持前值" : $"行 {p.Sample.Row}" + (p.Sample.Flag == 2 ? " · 保持" : "");
        clock.Text = small ? F(p.Frame) : $"↻  {F(p.Start)} – {F(p.End)}";
        if (!small)
            takes.SelectedIndex = books.Clips.Values.ToList().IndexOf(p.Clip);
        scrub.Maximum = p.Clip.Max;
        scrub.Value = p.Frame;
        scrub.IsSelectionRangeEnabled = true;
        scrub.SelectionStart = p.Start;
        scrub.SelectionEnd = p.End;
        updating = false;
    }
}
