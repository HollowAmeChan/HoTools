using System.Windows.Controls.Primitives;
namespace Timbre;

sealed class Wall
{
    sealed class Tile
    {
        public readonly Marker Tag;
        readonly Button b;
        readonly TextBlock mark = Digits("", 11.5, Mint), title;
        readonly Image preview = ViewImage();
        public float Peak, Impact;
        public string Actor = "";
        int last = -1, angle = 0; bool initial;
        readonly Camera cam;
        readonly Screen screen = new();
        readonly float[] values;
        public FrameworkElement Node => b;
        public Tile(Marker tag, float[] w, Action<Marker> select)
        {
            Tag = tag;
            values = w;
            cam = new Camera { Mouth = tag.Mouth, Zoom = AutoZoom(tag, w) };
            title = Label(tag.title, 12, Text, true);
            b = Btn("", () => select(tag));
            b.Margin = new Thickness(3);
            b.Padding = new Thickness(3);
            b.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            var layout = GridOf("*", "68 25");
            layout.Put(Box(preview, "#A8B5BF", 4));
            var strip = layout.Put(GridOf("* a"), 0, 1).Pad(3, 2, 3);
            strip.Put(title);
            strip.Put(mark, 1);
            b.Content = layout;
            b.Tip($"{tag.title}   {tag.take}   {F(tag.frame)}   原始行 {tag.row}\n单击看组合，右键单独观察");
            b.Background = Color(Surface);
        }
        public void Measure(Mesh cur, int key, bool pose)
        {
            Impact = key < 0 ? 0 : Coeff(values, key, pose);
            Peak = cur.MaxChange(values);
        }
        public void Refresh(Mesh model, int yaw, bool before)
        {
            if (Actor == model.Role && last == model.Revision && yaw == angle && initial == before)
                return;
            initial = before;
            Actor = model.Role;
            last = model.Revision;
            angle = cam.Yaw = yaw;
            preview.Source = screen.Draw(model, values, initial ? BankMode.Initial : BankMode.Current, cam, cam.Mouth ? 238 : 164);
        }
        public void Describe(bool selected, int key, bool real)
        {
            string v = real && Peak >= .0005f ? Peak >= .01f ? $"{Peak:0.00}" : "<.01" : key < 0 ? "" : Math.Abs(Impact) < .00001 ? "0" : Math.Abs(Impact) < .01 ? (Impact < 0 ? "−<.01" : "<.01") : Impact.ToString("0.00");
            mark.Text = v;
            mark.Foreground = Color(real && Peak >= .0005f ? Amber : Impact < 0 ? "#FFA397" : Mint);
            title.Foreground = Color(selected ? Mint : Text);
            b.Background = Color(selected ? Tint : Surface);
            b.BorderBrush = Color(selected ? Mint : real && Peak >= .0005f ? "#966B47" : Line);
        }
    }
    public readonly Border RootBox;
    readonly Library bank;
    readonly List<Tile> tiles = [];
    readonly UniformGrid items = new() { Columns = 2, VerticalAlignment = VerticalAlignment.Top };
    readonly TextBlock header = Label("代表状态", 15, White, true), tagline = Label("", 12, Mute);
    readonly ComboBox groups;
    readonly ScrollViewer scroll;
    readonly Button clear, sort;
    List<Tile> ordered = [];
    int at;
    readonly string[] groupNames;
    readonly Action reset;
    readonly Action<Marker> select, pin;
    public int Count => ordered.Count;
    public bool ShowChange; public bool Before;
    public int Key = -1, Yaw; public string Actor = Role;
    public Marker? Selected;
    public bool Poses = true;
    public Wall(Library book, Action<Marker> pick, Action value, Action<Marker> detach)
    {
        groupNames = ["全部", .. book.Markers.Select(t => t.group).Where(g => g != "自选").Distinct(), "自选"];
        bank = book;
        reset = value;
        select = pick;
        pin = detach;
        var g = GridOf("*", "39 37 27 *");
        RootBox = Box(g, PanelBg, 10, 9);
        var h = g.Put(GridOf("* a").Pad(5, 0, 3));
        h.Put(header);
        clear = h.Put(Small("清除", () => { groups!.SelectedIndex = 0; ShowChange = false; reset(); }, "清除基础键或已变化筛选"), 1);
        var filter = g.Put(GridOf("* a").Pad(3, 0, 3), 0, 1);
        groups = filter.Put(Choices(groupNames, 0, _ => Reorder(true)).Pad(0, 0, 5));
        sort = filter.Put(Small("改后变化", () => { ShowChange = !ShowChange; Reorder(true); }, "按实测顶点位移排序，显示各状态相对打开时底版的最大变化，单位为毫米"), 1);
        g.Put(tagline.Pad(5, 0, 2), 0, 2);
        scroll = g.Put(Scroll(items), 0, 3);
        foreach (var tag in book.Markers)
            Add(tag);
    }
    public void Add(Marker t)
    {
        var tile = new Tile(t, bank.Input(t), select);
        tile.Node.MouseRightButtonUp += (_, e) => { pin(t); e.Handled = true; };
        tiles.Add(tile);
    }
    public void Favorites(Marker? remove = null)
    {
        if (remove != null)
            tiles.RemoveAll(q => q.Tag == remove);
        Key = -1;
        ShowChange = false;
        groups.SelectedIndex = groupNames.Length - 1;
        Reorder(true);
    }
    public void ChangeKey(int j, bool poses)
    {
        Key = j;
        Poses = poses;
        ShowChange = false;
        groups.SelectedIndex = 0;
        Reorder(true);
    }
    public void Reorder(bool top, bool startup = false)
    {
        var model = bank.Model(Actor);
        foreach (var t in tiles)
            t.Measure(model, Key, Poses);
        int f = groups.SelectedIndex;
        IEnumerable<Tile> list = tiles.Where(t => f <= 0 || t.Tag.group == groupNames[f]);
        bool actual = ShowChange && model.ChangedKeys.Length > 0;
        if (actual)
            list = list.Where(t => t.Peak > .0005f).OrderByDescending(t => t.Peak);
        else if (Key >= 0)
            list = list.Where(t => Math.Abs(t.Impact) > 1e-6).OrderByDescending(t => Math.Abs(t.Impact));
        var sorted = list.ToList();
        if (!ordered.SequenceEqual(sorted))
        {
            ordered = sorted;
            items.Children.Clear();
            foreach (var t in ordered)
                items.Children.Add(t.Node);
        }
        header.Text = actual ? "已变化  " + ordered.Count : Key < 0 ? "代表状态  " + ordered.Count : "关联状态  " + ordered.Count;
        string total = Key < 0 ? "" : Poses ? Pose(Key) : Bank.keys[Key];
        tagline.Text = actual ? "累计最大位移  ·  mm    按住 B 对照" : Key >= 0 ? $"{total}   |   {ordered.Count(t => Math.Abs(t.Impact) >= .05f)} 项 ≥ 0.05" : "单击看组合，右键开独立窗";
        if (ordered.Count == 0)
            tagline.Text = f == groupNames.Length - 1 ? "可用「收藏这帧」加入自选" : "这组里没有相关状态";
        clear.VisibleIf(Key >= 0 || actual || f != 0);
        sort.IsEnabled = model.ChangedKeys.Length > 0;
        sort.Mark(actual);
        if (top)
            scroll.ScrollToTop();
        MarkTiles();
        at = 0;
        Drain(startup ? 12 : 4);
    }
    public void MarkTiles()
    {
        foreach (var t in ordered)
            t.Describe(Selected == t.Tag, Key, ShowChange && bank.Model(Actor).ChangedKeys.Length > 0);
    }
    public void Angle(int yaw)
    {
        if (Yaw != yaw)
        {
            Yaw = yaw;
            at = 0;
        }
    }
    public void Drain(int count = 6)
    {
        var a = bank.Model(Actor);
        int first = Math.Max(0, 2 * (int)(scroll.VerticalOffset / 107));
        int end = Math.Min(first + 16, ordered.Count);
        for (int i = first; i < end; i++)
            ordered[i].Refresh(a, Yaw, Before);
        for (int i = 0; i < count && at < ordered.Count; i++, at++)
            ordered[at].Refresh(a, Yaw, Before);
    }
}
sealed class Controls
{
    static string JawFormula() => "姿态系数 ≈ 张颌" + (Bank.subtractClose ? " − 闭唇" : "") +
        (Bank.tongueJaw > 0 ? $" − {Bank.tongueJaw:0.###} × 伸舌" : "");
    sealed class Entry
    {
        public readonly int Key;
        readonly Button button;
        readonly Border fill;
        readonly TextBlock value = Digits("", 13, Mint), title;
        public FrameworkElement Root => button;
        public Entry(int k, Action<int> click, Action<int> jump)
        {
            Key = k;
            var g = GridOf("* 44", "21 4");
            title = g.Put(Label("", 12.5, White));
            g.Put(value.Right(), 1);
            fill = Box(new Grid(), Mint, 1);
            fill.HorizontalAlignment = HorizontalAlignment.Left;
            var meter = Box(fill, "#303B4A", 1);
            meter.Height = 2;
            meter.ClipToBounds = true;
            meter.SizeChanged += (_, _) => ScaleMeter();
            g.Put(meter, 0, 1, 2);
            button = Btn("", () => click(k));
            button.Content = g;
            button.MinHeight = 33;
            button.Padding = new Thickness(7, 3, 7, 4);
            button.Margin = new Thickness(0, 0, 3, 2);
            button.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            button.PreviewMouseDoubleClick += (_, e) =>
            {
                if (e.ChangedButton != MouseButton.Left) return;
                e.Handled = true;
                jump(k);
            };
        }
        double amount;
        void ScaleMeter()
        {
            if (fill.Parent is FrameworkElement meter)
                fill.Width = meter.ActualWidth * amount;
        }
        public void Set(float v, float raw, bool selected, bool pose, bool muted, bool changed)
        {
            bool off = Bank.mute.Contains(Key);
            string s = off ? "关闭" : muted ? "暂关" : Math.Abs(v) < .01 && Math.Abs(v) > 1e-6 ?
                       (v < 0 ? "−<.01" : "<.01") : v.ToString("0.00");
            value.Text = s;
            value.Foreground = Color(off ? Mute : muted || changed ? Amber : v < 0 ? "#FFA397" : Mint);
            fill.Background = value.Foreground;
            amount = Math.Min(1, Math.Abs(v));
            ScaleMeter();
            button.Background = Color(selected ? Tint : PanelBg);
            button.BorderBrush = Color(selected ? Mint : PanelBg);
            title.Text = (pose ? Pose(Key) : Bank.keys[Key]) + (changed ? "  •" : "");
            title.Foreground = Color(selected ? Mint : off ? Mute : White);
            string note = Key switch
            {
                24 => JawFormula(),
                36 => "mouthClose = BP-chew − " + (Bank.subtractClose ? "BP-jawOpen" : "BP-neutral"),
                51 when Bank.tongueJaw > 0 => $"旧版姿态包含 {Bank.tongueJaw:0.###} 张颌。烘焙时减去这部分。",
                _ => Nice(Key)
            };
            button.ToolTip = $"{Bank.keys[Key]}    {raw:0.000}  →  {Pose(Key)}\n{note}\n" +
                (off ? "输入已关闭，仍可独立检查。\n" : "") + "单击对比，双击在 Blender 载入姿态";
        }
    }
    readonly Entry[] rows;
    readonly StackPanel list = new();
    readonly ScrollViewer scroll;
    readonly TextBlock title = Label("本帧输入", 15, White, true);
    readonly TextBlock chosen = Label("", 13, Mint, true), strength = Digits("", 13, Mint);
    readonly TextBlock empty = Label("没有触发的输入", 12, Mute);
    public readonly Border RootBox;
    readonly Button all, edit, test, frame, full, chew;
    readonly Grid inspector, findBar;
    readonly TextBox find = new() { BorderThickness = new Thickness(0), Background = Color(Surface),
        Foreground = Color(White), CaretBrush = Color(Mint), FontSize = 13, VerticalContentAlignment = VerticalAlignment.Center };
    readonly Slider level = new() { Minimum = 0, Maximum = 1, TickFrequency = .01, IsMoveToPointEnabled = true };
    readonly Playback player;
    public bool Full, Poses;
    readonly Action refresh;
    readonly Action<int> inspect;
    public int Key => player.Inspect;
    public bool Searching => find.IsKeyboardFocused;
    bool updating;
    int[] previous = [];
    public Controls(Playback p, Action<int> key, Action redraw, Action toggle, Action change, Action<int> send)
    {
        player = p;
        refresh = redraw;
        inspect = key;
        var g = GridOf("*", "38 37 a * a");
        RootBox = Box(g, PanelBg, 10, 10);
        var h = g.Put(GridOf("* a"));
        h.Put(title.Pad(4));
        all = h.Put(Small("全部 52", () => ShowAll(!Full), "包含未触发和输入屏蔽的键   Ctrl + F"), 1);
        g.Put(Choices(["ARKit 输入", "姿态影响"], 0, i => { Poses = i == 1; change(); })
            .Tip("输入按本帧系数排序。姿态影响按差量烘焙规则估算每个 BP 的贡献。"), 0, 1);
        findBar = g.Put(GridOf("* a", "29").Pad(0, 3, 0, 6), 0, 2);
        var searchBox = findBar.Put(GridOf());
        searchBox.Put(Box(find.Tip("按键名、BP 名或中文名搜索。Enter 选中结果"), Surface, 5, 4));
        var hint = searchBox.Put(Label("搜键名或 BP…", 12, Mute).Pad(9));
        hint.IsHitTestVisible = false;
        findBar.Put(Small("清空", () => { find.Clear(); find.Focus(); }).Pad(4), 1);
        findBar.VisibleIf(false);
        find.TextChanged += (_, _) =>
        {
            hint.VisibleIf(find.Text.Length == 0);
            if (!updating) refresh();
        };
        scroll = g.Put(Scroll(list).Pad(0, 4), 0, 3);
        g.Put(empty.Center(), 0, 3);
        inspector = g.Put(GridOf("*", "1 37 30 34 a 40"), 0, 4);
        inspector.Put(Box(new Grid(), Line, 0));
        var name = inspector.Put(GridOf("* a"), 0, 1);
        name.Put(chosen.Pad(3));
        name.Put(Small("×", () => key(-1), "结束单键对比    Esc").Wide(26), 1);
        var scale = inspector.Put(GridOf("* 41"), 0, 2);
        scale.Put(level.Tip("只调右列单键的预览强度，不会改变组合、姿态或烘焙"));
        scale.Put(strength.Right().Pad(0, 0, 2), 1);
        level.ValueChanged += (_, _) =>
        {
            if (updating) return;
            player.FollowLevel = false;
            player.Level = level.Value;
            refresh();
        };
        var opts = inspector.Put(GridOf("* * *"), 0, 3);
        frame = opts.Put(Small("跟帧", () => {
            player.Level = player.Strength;
            player.FollowLevel = !player.FollowLevel;
            refresh();
        }, "右列跟随这一键的实际输入。再点一次固定当前强度").Pad(0, 0, 3));
        full = opts.Put(Small("100%", () => { player.FollowLevel = false; player.Level = 1; refresh(); },
            "右列以完整强度观察单键").Pad(2, 0, 2), 1);
        test = opts.Put(Small("暂关", toggle, "只在本模型的组合中暂时关闭选中输入，单键和参考不变").Pad(3), 2);
        chew = inspector.Put(Small("看 BP-chew", () => { player.AsPose = !player.AsPose; refresh(); },
            "mouthClose 是差量。显式叠加等量的 jawOpen 才能还原咀嚼姿态。").Pad(0, 3, 0, 2), 0, 4);
        edit = inspector.Put(Btn("在 Blender 调整  ↗", () => send(Key),
            "切到本工程登记的姿态，不写回或烘焙。也可双击键名或按 Enter。"), 0, 5);
        rows = Enumerable.Range(0, 52).Select(k => new Entry(k, SelectEntry, j =>
        {
            if (Key != j) SelectEntry(j);
            if (edit.IsEnabled) send(j);
        })).ToArray();
    }
    void SelectEntry(int k)
    {
        if (Searching) Keyboard.ClearFocus();
        inspect(k);
    }
    public void SelectFound()
    {
        if (!Full || find.Text.Trim().Length == 0 || previous.Length == 0) return;
        SelectEntry(previous[0]);
        rows[Key].Root.BringIntoView();
    }
    public void ShowAll(bool show)
    {
        Full = show;
        updating = true;
        if (!show) find.Clear();
        findBar.VisibleIf(Full);
        updating = false;
        refresh();
        scroll.ScrollToTop();
        if (show) { find.Focus(); find.SelectAll(); }
    }
    public void EnableEdit(bool available, bool registered)
    {
        edit.IsEnabled = available && Key >= 0 && registered;
        edit.Content = registered || Key < 0 ? "在 Blender 调整  ↗" : "清单中没有此姿态";
        edit.Mark(edit.IsEnabled, true);
    }
    public void View(Playback p, Mesh m, bool reseat)
    {
        var raw = p.Sample.Raw;
        var w = p.Sample.Value;
        var v = Enumerable.Range(0, 52).Select(j => Coeff(w, j, Poses)).ToArray();
        bool arranged = reseat || !p.Playing || previous.Length == 0;
        if (arranged)
        {
            string search = find.Text.Trim();
            bool Matches(int j) => search.Length == 0 ||
                Pose(j).Contains(search, StringComparison.OrdinalIgnoreCase) ||
                Bank.keys[j].Contains(search, StringComparison.OrdinalIgnoreCase) ||
                Nice(j).Contains(search, StringComparison.OrdinalIgnoreCase);
            int[] next = Enumerable.Range(0, 52).Where(j => Full ? Matches(j) :
                         j == Key || Math.Abs(v[j]) >= .005 || j == 24 && w[j] > .005 || j == p.MuteKey)
                .OrderBy(j => Full ? j : (p.Camera.Mouth && j != 19 && j < 24 ? 2 : 0) -
                    Math.Max(Math.Abs(v[j]), j == 24 ? w[j] * .98f : 0)).ToArray();
            if (!previous.SequenceEqual(next))
            {
                list.Children.Clear();
                foreach (var j in next)
                    list.Children.Add(rows[j].Root);
                previous = next;
                if (reseat) scroll.ScrollToTop();
            }
        }
        empty.VisibleIf(previous.Length == 0);
        empty.Text = Full ? "没有匹配的键" : "本帧没有触发的输入";
        foreach (int j in previous)
            rows[j].Set(v[j], raw[j], j == Key, Poses, j == p.MuteKey, m.ChangedKeys.Contains(j));
        title.Text = Full ? "全部键" : Poses ? "姿态影响" : "本帧输入";
        all.Mark(Full);
        all.Content = Full ? "回本帧" : "全部 52";
        inspector.VisibleIf(Key >= 0);
        if (Key < 0) return;
        updating = true;
        level.Value = p.Strength;
        strength.Text = p.Strength.ToString("0.00");
        updating = false;
        test.IsEnabled = !Bank.mute.Contains(Key);
        test.Mark(p.MuteKey >= 0);
        test.Content = p.MuteKey < 0 ? "暂关" : "恢复";
        full.Mark(!p.FollowLevel && Math.Abs(p.Level-1) < .0001);
        frame.Mark(p.FollowLevel);
        frame.ToolTip = $"跟随本帧  {Bank.keys[Key]}  {w[Key]:0.000}。再点一次固定强度。";
        chosen.Text = Pose(Key);
        chosen.ToolTip = $"{Pose(Key)}  →  {Bank.keys[Key]}\n本帧输入  {w[Key]:0.000}    姿态影响  {Coeff(w, Key, true):0.000}";
        chew.VisibleIf(Key == 36 && Bank.subtractClose);
        chew.Content = p.AsPose ? "看 mouthClose 差量" : "看完整 BP-chew";
        chew.Mark(p.AsPose);
    }
}
