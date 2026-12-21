using Microsoft.Win32;
namespace Timbre;

sealed class Floating : Window
{
    public readonly Viewer View;
    public readonly Playback Player;
    readonly Library books;
    readonly DispatcherTimer clock = new() { Interval = TimeSpan.FromMilliseconds(17) };
    bool pending;
    public Floating(Library library, string actor, Playback playback)
    {
        books = library;
        Player = playback;
        Configure(this, Player.Inspect >= 0 ? 760 : 560, Player.Inspect >= 0 ? 650 : Player.Camera.Mouth ? 472 : 616, ActorName(actor) + " · " + (Player.Tag?.title ?? "回放"), 430, 335);
        View = new Viewer(books, actor, Player, true, _ => { pending = true; }, () =>
        {
            Topmost = !Topmost;
            if (View?.RootBox.Children[0] is Grid head && (head.Children[^1] is Button b))
                b.Mark(Topmost);
        });
        Content = View.RootBox.Pad(10, 3, 10, 9);
        SizeChanged += (_, _) => pending = true;
        clock.Tick += (_, _) => { if (WindowState != WindowState.Minimized && (Player.Tick() || pending)) { View.Paint(); pending = false; } };
        PreviewKeyDown += (_, e) =>
        {
            switch (e.Key)
            {
                case Key.I:
                    Player.Start = Player.Frame;
                    Player.End = Math.Max(Player.Start, Player.End);
                    break;
                case Key.O:
                    Player.End = Player.Frame;
                    Player.Start = Math.Min(Player.Start, Player.End);
                    break;
                case Key.B:
                    View.Before = true;
                    break;
                case Key.Space:
                    Player.Toggle();
                    break;
                case Key.Left:
                    View.Step(-1);
                    break;
                case Key.Right:
                    View.Step(1);
                    break;
                default:
                    return;
            }
            pending = true;
            e.Handled = true;
        };
        PreviewKeyUp += (_, e) => { if (e.Key == Key.B) { View.Before = false; pending = true; } };
        Deactivated += (_, _) => { View.Before = false; pending = true; };
        Loaded += (_, _) => { books.Changed += NewData; clock.Start(); View.Paint(); };
        Closed += (_, _) => { clock.Stop(); books.Changed -= NewData; };
    }
    void NewData(string role)
    {
        if (role == View.Actor)
            pending = true;
    }
}
sealed class Workbench : Window
{
    public readonly Library Books;
    public readonly Wall Tiles;
    public readonly Viewer View;
    public readonly Playback Player;
    public readonly Controls Keys;
    public readonly Grid Layout;
    public string Actor => Role;
    public Link Bridge => Books.Bridge;
    public Mesh Model => Books.Model(Actor);
    readonly Button neutral;
    readonly TextBlock status = Label("", 12, Mute), changeCount = Label("", 12, Mint, true), linkText = Label("", 12, Mute);
    readonly DispatcherTimer clock = new() { Interval = TimeSpan.FromMilliseconds(16) };
    long lastPing;
    bool pending, autoInspect = true;
    public Workbench(Library library)
    {
        Books = library;
        Configure(this, 1344, 875, "表情联调   ·   " + ActorName(Actor), 1080, 665);
        Player = new Playback(Books.Clips.Values.First());
        Layout = GridOf("268 * 258", "49 * 28").Pad(13, 0, 13);
        var header = Layout.Put(GridOf("a a * a a"), 0, 0, 3);
        header.Put(Row(Label("表情联调", 19, White, true), Label(" / ", 16, "#4E635F"), Label("ARKit", 14, Mint, true)).Pad(5, 0, 24));
        var name = header.Put(Label(ActorName(Actor), 15, Mint, true).Tip(ActorName(Actor)), 1);
        name.MaxWidth = 210;
        header.Put(linkText.Pad(18, 0, 8).Right(), 2);
        linkText.MouseLeftButtonUp += (_, e) =>
        {
            if (Bridge.EditKey >= 0 && Bridge.Connected && !Bridge.Pending)
            {
                FocusKey(Bridge.EditKey);
                e.Handled = true;
            }
        };
        neutral = header.Put(Btn("回中性", () => Connect(-1), "返回中性姿态，未写回的修改会阻止切换"), 3);
        header.Put(Small("快捷键", Help, "联调说明与快捷键").Pad(6, 0, 4), 4);

        Tiles = new Wall(Books, Select, () => FocusKey(-1), Pin);
        Layout.Put(Tiles.RootBox, 0, 1);
        View = new Viewer(Books, Actor, Player, false, Render, () => Pin(null), Bookmark, Import);
        var b = Box(View.RootBox, PanelBg, 10);
        b.Padding = new Thickness(12, 1, 12, 9);
        Layout.Put(b.Pad(10, 0, 10), 1, 1);
        Keys = new Controls(Player, FocusKey, () => Render(true), MuteKey, () => { Tiles.ChangeKey(Keys!.Key, Keys.Poses); Render(true); }, Connect);
        Layout.Put(Keys.RootBox, 2, 1);
        var footer = Layout.Put(GridOf("* a"), 0, 2, 3);
        footer.Put(status.Pad(4));
        footer.Put(changeCount.Right().Pad(6, 0, 3), 1);
        Content = Layout;
        Tiles.Actor = Actor;
        Tiles.Selected = Bank.tags[0];
        Player.Select(Books.Clips[Bank.tags[0].take], Bank.tags[0]);
        // Show a useful four-cell example without narrowing the initial state list.
        AutoInspect();
        Tiles.Reorder(true, true);
        Loaded += (_, _) => { clock.Start(); Render(true); };
        Books.Changed += OnEdit;
        clock.Tick += (_, _) => Tick();
        PreviewKeyDown += Handle;
        SizeChanged += (_, _) => pending = true;
        PreviewKeyUp += (_, e) => { if (e.Key == Key.B) SeeBefore(false); };
        Deactivated += (_, _) => SeeBefore(false);
        Closed += (_, _) => { clock.Stop(); Books.Changed -= OnEdit; };
        Render(true);
    }
    void Help()
    {
        MessageBox.Show(this,
            "① 上排是自己的模型，下排是所选参考。左列为当前组合，右列显示独立键。点右侧输入可反查关联状态，Esc 退出单键对比。\n\n" +
            "② Ctrl + F 搜键，回车选中。双击键名或再按回车，在 Blender 载入对应姿态。试调实时可见。切姿态前请在 HoFace 写回或还原。\n\n" +
            "③ 烘焙只读取已写回的姿态。未写回的试调只影响当前预览。完成烘焙后，选择「上次烘焙」查看结果。\n\n④ 「改后变化」按网格相对打开时底版的最大位移排序，单位为毫米。按住 B 对照改前。\n\n" +
            "跟帧会让右列跟随当前权重。只看单键时不附加其他输入。mouthClose 可另看咀嚼姿态。右键状态可开独立窗口。\n\n" +
            "空格播放或暂停，左右键逐帧，I 和 O 设置循环范围。横拖换角度，滚轮缩放，双击复位。\n\n" +
            "预览使用本机会话的网格和贴图。自选状态和新载入的录制仅在本次联调中使用。",
            "表情联调", MessageBoxButton.OK, MessageBoxImage.Information);
    }
    void AutoInspect()
    {
        if (!autoInspect) return;
        var input = Player.Sample.Value;
        var use = Enumerable.Range(0, 52).Where(k => !Player.Camera.Mouth || k >= 24 || k == 19);
        int strongest = use.MaxBy(k => Math.Abs(input[k]));
        Player.InspectKey(Math.Abs(input[strongest]) >= .005 ? strongest : -1);
    }
    public void Select(Marker tag)
    {
        Player.Select(Books.Clips[tag.take], tag);
        AutoInspect();
        Tiles.Selected = tag;
        Tiles.MarkTiles();
        Render(true);
    }
    public void FocusKey(int key)
    {
        autoInspect = false;
        Player.InspectKey(key);
        Tiles.ChangeKey(Keys.Key, Keys.Poses);
        Render(false);
    }
    void MuteKey()
    {
        if (Keys.Key < 0 || Bank.mute.Contains(Keys.Key))
            return;
        Player.MuteKey = Player.MuteKey == Keys.Key ? -1 : Keys.Key;
        Render(false);
    }
    void Pin(Marker? mark)
    {
        var p = Player.Copy();
        if (mark != null)
        {
            p.MuteKey = -1;
            p.Select(Books.Clips[mark.take], mark);
        }
        var clone = new Floating(Books, Actor, p) { Owner = this };
        clone.View.MatchReference(View.ReferenceMode);
        clone.Show();
    }
    void Bookmark()
    {
        var p = Player;
        if (p.Sample.Gap)
            throw new InvalidOperationException("当前是缺帧。请选有实际输入的一帧");
        var old = Books.Markers.FirstOrDefault(t => t.take == p.Clip.Id && t.frame == p.Frame && t.group == "自选");
        if (old != null)
        {
            Books.Markers.Remove(old);
            Player.Tag = null;
            Tiles.Selected = null;
            Tiles.Favorites(old);
            Player.InspectKey(-1);
            Render(true);
            return;
        }
        int ix = 1;
        while (Books.Markers.Any(q => q.title == "自选 " + ix))
            ix++;
        string name = "自选 " + ix;
        if (Books.Markers.Count(m => m.group == "自选") >= 128)
            throw new InvalidOperationException("本次自选已达 128 个，请先取消部分收藏");
        var t = new Marker("my" + ix, "自选", name, p.Clip.Id, p.Frame, p.Sample.Row, p.Oral ? "oral" : "patch", p.Camera.Mouth);
        Books.Markers.Add(t);
        Tiles.Add(t);
        Player.Tag = t;
        Tiles.Selected = t;
        Tiles.Favorites();
        Player.InspectKey(-1);
        Player.MuteKey = -1;
        Render(true);
    }
    void Import()
    {
        var dialog = new OpenFileDialog { Title = "载入 ARKit 录制", Filter = "面捕录制 (*.jsonl, *.csv)|*.jsonl;*.csv", CheckFileExists = true };
        if (dialog.ShowDialog(this) != true)
            return;
        var x = Motion.Open(dialog.FileName, Books);
        if (x.IsImported)
        {
            Books.Import(x);
            View.Reload();
            x = Books.Clips.Values.Last();
        }
        Player.Select(x, null);
        AutoInspect();
        Tiles.Selected = null;
        Tiles.MarkTiles();
        Render(true);
    }
    void Connect(int key)
    {
        try { Bridge.Request(key); }
        catch (Exception ex) { Warn(ex); }
        Footer();
    }
    public void OnEdit(string role)
    {
        if (Actor != role)
            return;
        if (Model.ChangedKeys.Length == 0)
            Tiles.ShowChange = false;
        Tiles.Reorder(false);
        pending = true;
    }
    public void Render(bool arrange)
    {
        pending = false;
        if (Tiles.Selected != Player.Tag)
        {
            Tiles.Selected = Player.Tag;
            Tiles.MarkTiles();
        }
        View.Paint();
        Tiles.Angle(Player.Camera.Yaw);
        Keys.View(Player, Model, arrange);
        Footer();
    }
    void Footer()
    {
        var link = Bridge;

        bool available = link.Connected && !link.Dirty && !link.Pending;
        neutral.IsEnabled = available && link.EditKey >= 0;
        Keys.EnableEdit(available, Keys.Key < 0 || link.HasPose(Keys.Key));
        linkText.Text = link.Pending && link.Connected ? "等待切换姿态" : link.Message;
        linkText.Foreground = Color(link.Dirty ? Amber : link.Connected ? Mint : Mute);
        bool toActive = link.EditKey >= 0 && link.Connected && !link.Pending;
        linkText.Cursor = toActive ? Cursors.Hand : Cursors.Arrow;
        linkText.ToolTip = toActive ? "查看 Blender 当前姿态的单键对比与关联状态" : linkText.Text;
        string label = Player.MuteKey >= 0 ? "临时关闭 " + Bank.keys[Player.MuteKey] + "，不影响烘焙" :
            link.Dirty ? "试调未写回，烘焙只读取已写回的姿态。按住 B 对照改前" :
            link.Connected ? (link.EditKey < 0 ? "已同步" : Pose(link.EditKey)) + "   ·   Blender → HoFace" :
            "右键状态开独立窗    ·    空格播放    ·    I / O 设循环    ·    拖动转向    ·    滚轮缩放";
        status.Text = link.Connected && !link.Dirty && Player.MuteKey < 0
            ? Keys.Key < 0 ? "选右侧输入看单键    ·    Ctrl + F 搜索"
                : "双击键名载入姿态    ·    Esc 返回组合    ·    按住 B 看改前"
            : label;
        status.Foreground = Color(link.Dirty || Player.MuteKey >= 0 ? Amber : Mute);
        changeCount.Text = Model.ChangedKeys.Length > 0 ? $"变动 {Model.ChangedKeys.Length} 键    当前帧 {Model.MaxChange(Player.Sample.Value):0.000} mm" : Books.ReferenceWarning ?? (Bank.mute.Length > 0 ? $"输入已关闭 {Bank.mute.Length} 键" : "输入未屏蔽");
    }
    public void Tick()
    {
        if (Stopwatch.GetElapsedTime(lastPing).TotalMilliseconds > 120)
        {
            lastPing = Stopwatch.GetTimestamp();
            Bridge.Ping();
            Footer();
        }
        if (WindowState == WindowState.Minimized)
            return;
        if (Player.Tick() || pending)
            Render(false);
        Tiles.Drain();
    }
    public void SeeBefore(bool v)
    {
        if (View.Before == v || v && Model.ChangedKeys.Length == 0)
            return;
        Tiles.Before = View.Before = v;
        Tiles.Drain(100);
        View.Paint();
    }
    void Handle(object sender, KeyEventArgs e)
    {
        if (Keyboard.Modifiers == ModifierKeys.Control && e.Key == Key.F)
        {
            Keys.ShowAll(true);
            e.Handled = true;
            return;
        }
        if (Keys.Searching)
        {
            if (e.Key == Key.Enter && !e.IsRepeat && Keyboard.Modifiers == ModifierKeys.None)
            {
                Keys.SelectFound();
                e.Handled = true;
            }
            else if (e.Key == Key.Escape)
            {
                Keyboard.ClearFocus();
                Keys.ShowAll(false);
                e.Handled = true;
            }
            return;
        }
        if (Keyboard.Modifiers != ModifierKeys.None || Keyboard.FocusedElement is ComboBox { IsDropDownOpen: true })
            return;
        switch (e.Key)
        {
            case Key.Space:
                Player.Toggle();
                break;
            case Key.Left:
                View.Step(-1);
                break;
            case Key.Right:
                View.Step(1);
                break;
            case Key.I:
                Player.Start = Player.Frame;
                Player.End = Math.Max(Player.Start, Player.End);
                break;
            case Key.O:
                Player.End = Player.Frame;
                Player.Start = Math.Min(Player.Start, Player.End);
                break;
            case Key.Enter:
                if (!e.IsRepeat && Keys.Key >= 0 && Bridge.HasPose(Keys.Key) &&
                    Bridge.Connected && !Bridge.Dirty && !Bridge.Pending) Connect(Keys.Key);
                break;
            case Key.Escape:
                FocusKey(-1);
                break;
            case Key.B:
                SeeBefore(true);
                break;
            default:
                return;
        }
        e.Handled = true;
        Render(true);
    }
}
static class Program
{
    [STAThread]
    public static int Main(string[] args)
    {
        bool check = args.Contains("--smoke");
        try
        {
            CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
            if (args.Length != 2 || args[0] is not ("--session" or "--smoke"))
                throw new ArgumentException("请在 Blender 的 HoFace 栏点击表情联调");
            Setup(args[1]);
            var app = new Application { ShutdownMode = ShutdownMode.OnMainWindowClose };
            app.Resources.MergedDictionaries.Add(new ResourceDictionary { Source = new Uri("/表情联调;component/Style.xaml", UriKind.Relative) });
            var main = new Workbench(new Library());
            if (check)
                return Smoke.Run(main);
            return app.Run(main);
        }
        catch (Exception e)
        {
            if (check)
                Smoke.Error(e);
            else
                Warn(e);
            return 1;
        }
    }
}
