global using static Timbre.Ui;
using System.Windows.Controls.Primitives;
namespace Timbre;

static class Ui
{
    static Dictionary<string, Brush> map = new();
    public static Brush Color(string c)
    {
        if (!map.TryGetValue(c, out var brush))
        {
            brush = (Brush)new BrushConverter().ConvertFromString(c)!;
            brush.Freeze();
            map[c] = brush;
        }
        return brush;
    }
    public const string Bg = "#10141C", PanelBg = "#191F2A", Surface = "#202937", White = "#F1F6FA", Text = "#D3DFEA", Mute = "#9EACBE", Line = "#333F51", Mint = "#84E1C1", Tint = "#22443F", Amber = "#FFC085", Black = "#12271F";
    public static readonly FontFamily Font = new FontFamily("Microsoft YaHei UI,Microsoft YaHei,Segoe UI");
    public static readonly FontFamily Mono = new FontFamily("Consolas,Microsoft YaHei UI");
    public static TextBlock Label(string s = "", double px = 13, string c = Text, bool heavy = false) => new()
    {
        Text = s,
        FontSize = px,
        Foreground = Color(c),
        FontWeight = heavy ? FontWeights.SemiBold : FontWeights.Normal,
        TextTrimming = TextTrimming.CharacterEllipsis,
        VerticalAlignment = VerticalAlignment.Center
    };
    public static TextBlock Digits(string s = "", double px = 13, string c = Text) => new()
    {
        Text = s,
        FontFamily = Mono,
        FontSize = px,
        Foreground = Color(c),
        VerticalAlignment = VerticalAlignment.Center
    };
    public static Grid GridOf(string widths = "*", string heights = "*")
    {
        Grid g = new();
        static GridLength Size(string s) => s == "a" ? GridLength.Auto : s.EndsWith('*') ? new(s == "*" ? 1 : double.Parse(s[..^1], CultureInfo.InvariantCulture), GridUnitType.Star) : new GridLength(double.Parse(s, CultureInfo.InvariantCulture));
        foreach (var v in widths.Split(" "))
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = Size(v) });
        foreach (var v in heights.Split(" "))
            g.RowDefinitions.Add(new RowDefinition { Height = Size(v) });
        return g;
    }
    public static T Put<T>(this Grid owner, T item, int x = 0, int y = 0, int cols = 1, int rows = 1) where T : FrameworkElement
    {
        Grid.SetColumn(item, x);
        Grid.SetRow(item, y);
        Grid.SetColumnSpan(item, cols);
        Grid.SetRowSpan(item, rows);
        owner.Children.Add(item);
        return item;
    }
    public static T Pad<T>(this T a, double l, double t = 0, double r = 0, double b = 0) where T : FrameworkElement
    {
        a.Margin = new(l, t, r, b);
        return a;
    }
    public static T Wide<T>(this T a, double w) where T : FrameworkElement
    {
        a.Width = w;
        return a;
    }
    public static T Tip<T>(this T a, string s) where T : FrameworkElement
    {
        a.ToolTip = s;
        ToolTipService.SetInitialShowDelay(a, 340);
        return a;
    }
    public static T VisibleIf<T>(this T a, bool shown) where T : FrameworkElement
    {
        a.Visibility = shown ? Visibility.Visible : Visibility.Collapsed;
        return a;
    }
    public static T Center<T>(this T a) where T : FrameworkElement
    {
        a.VerticalAlignment = VerticalAlignment.Center;
        return a;
    }
    public static T Right<T>(this T a) where T : FrameworkElement
    {
        a.HorizontalAlignment = HorizontalAlignment.Right;
        return a;
    }
    public static Border Box(UIElement item, string bg = PanelBg, double rad = 10, int p = 0, string? stroke = null) => new()
    {
        Child = item,
        Background = Color(bg),
        CornerRadius = new CornerRadius(rad),
        Padding = new Thickness(p),
        BorderThickness = new Thickness(stroke == null ? 0 : 1),
        BorderBrush = Color(stroke ?? "Transparent")
    };
    public static StackPanel Row(params FrameworkElement[] nodes)
    {
        var h = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
        foreach (var n in nodes)
            h.Children.Add(n);
        return h;
    }
    public static StackPanel Col(params FrameworkElement[] nodes)
    {
        var h = new StackPanel { Orientation = Orientation.Vertical };
        foreach (var n in nodes)
            h.Children.Add(n);
        return h;
    }
    public static void Warn(Exception ex) => MessageBox.Show(ex.Message, "表情联调", MessageBoxButton.OK, MessageBoxImage.Warning);
    public static Button Btn(string title, Action action, string tip = "")
    {
        var b = new Button { Content = title, VerticalAlignment = VerticalAlignment.Center, FontFamily = Font };
        b.Click += (_, _) => { try { action(); } catch (Exception e) { Warn(e); } };
        return tip == "" ? b : b.Tip(tip);
    }
    public static Button Small(string title, Action action, string tip = "")
    {
        var b = Btn(title, action, tip);
        b.Padding = new Thickness(8, 3, 8, 3);
        b.MinHeight = 26;
        b.FontSize = 12;
        return b;
    }
    public static Button Mark(this Button b, bool on, bool strong = false)
    {
        b.Background = Color(on ? (strong ? Mint : Tint) : "#28313F");
        b.BorderBrush = Color(on ? (strong ? "#A7F4D6" : "#428577") : Line);
        b.Foreground = Color(on ? (strong ? Black : Mint) : Text);
        return b;
    }
    public static ComboBox Choices(IEnumerable<string> names, int index, Action<int> select)
    {
        var box = new ComboBox { ItemsSource = names.ToList(), SelectedIndex = index, VerticalAlignment = VerticalAlignment.Center };
        box.SelectionChanged += (_, _) => { if (box.SelectedIndex >= 0) select(box.SelectedIndex); };
        return box;
    }
    public static readonly int[] Angles = [-90, -47, 0, 47, 90];
    public static string Side(int a) => a > 0 ? $"+{a}°" : $"{a}°";
    public static void Configure(Window w, int width, int height, string title, int minWidth, int minHeight)
    {
        var work = SystemParameters.WorkArea;
        w.Width = work.Width > 100 ? Math.Min(width, work.Width - 28) : width;
        w.Height = work.Height > 100 ? Math.Min(height, work.Height - 30) : height;
        w.MinWidth = Math.Min(w.Width, minWidth);
        w.MinHeight = Math.Min(w.Height, minHeight);
        w.Background = Color(Bg);
        w.Foreground = Color(Text);
        w.FontFamily = Font;
        w.Title = title;
        w.UseLayoutRounding = true;
        w.SnapsToDevicePixels = true;
        w.WindowStartupLocation = WindowStartupLocation.CenterScreen;
        TextOptions.SetTextFormattingMode(w, TextFormattingMode.Display);
        w.SourceInitialized += (_, _) => { try { int yes = 1; DwmSetWindowAttribute(new System.Windows.Interop.WindowInteropHelper(w).Handle, 20, ref yes, 4); } catch { } };
    }
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(nint h, int attr, ref int v, int size);
    public static Image ViewImage()
    {
        var i = new Image { Stretch = Stretch.Uniform, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Center };
        RenderOptions.SetBitmapScalingMode(i, BitmapScalingMode.HighQuality);
        return i;
    }
    public static ScrollViewer Scroll(FrameworkElement el) => new() { Content = el, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, PanningMode = PanningMode.VerticalOnly, CanContentScroll = false };
}
sealed class Playback
{
    public Clip Clip;
    public int Frame, Start, End;
    public bool Playing;
    public double Rate = 1;
    public Marker? Tag;
    public bool Oral = true;
    public int MuteKey = -1;
    // Isolated channel, independent of the take, loop range, camera, and playback.
    public int Inspect = -1;
    public bool FollowLevel, AsPose;
    public double Level = 1;
    public float Strength => Inspect < 0 ? 0 : (float)(FollowLevel ?
        Math.Clamp(Sample.Value[Inspect], 0, 1) : Level);
    public float[] SingleInput()
    {
        var w = new float[52];
        if (Inspect < 0) return w;
        w[Inspect] = Strength;
        // The correction is a real output channel. Reconstruct a *pose* only
        // by explicit request; tongueOut never silently opens a jaw.
        if (AsPose && Inspect == 36 && Bank.subtractClose)
            w[24] = w[36];
        return w;
    }
    public void InspectKey(int key)
    {
        if (key < -1 || key >= 52)
            throw new ArgumentOutOfRangeException(nameof(key));
        if (Inspect != key)
        {
            AsPose = false;
            Level = 1;
            FollowLevel = false;
        }
        Inspect = key;
        MuteKey = -1;
    }
    public Camera Camera = new();
    public Sample Sample => Clip.Samples[Frame];
    public float[] Input
    {
        get
        {
            var v = Sample.Value;
            if (MuteKey < 0)
                return v;
            var q = (float[])v.Clone();
            q[MuteKey] = 0;
            return q;
        }
    }
    public Playback(Clip clip)
    {
        Clip = clip;
        End = clip.Max;
    }
    public Playback Copy()
    {
        var q = (Playback)MemberwiseClone();
        q.Camera = Camera.Copy();
        q.last = Stopwatch.GetTimestamp();
        q.phase = 0;
        return q;
    }
    public void Select(Clip clip, Marker? tag)
    {
        Clip = clip;
        Tag = tag;
        Frame = tag?.frame ?? 0;
        Playing = false;
        phase = 0;
        if (tag != null)
        {
            Camera.Mouth = tag.Mouth;
            Camera.Zoom = AutoZoom(tag, Sample.Value);
            Oral = tag.Oral;
            Range();
        }
        else
        {
            Start = 0;
            End = Clip.Max;
            Oral = Camera.Mouth;
        }
    }
    public void Range()
    {
        int half = (int)Math.Round(Clip.Rate * 1.25);
        Start = Math.Max(0, Frame - half);
        End = Math.Min(Clip.Max, Frame + half);
    }
    long last = 0; double phase = 0;
    public void Toggle()
    {
        Playing = !Playing;
        last = Stopwatch.GetTimestamp();
        phase = 0;
        if (Playing && (Frame < Start || Frame >= End))
            Frame = Start;
    }
    public void Move(int n)
    {
        Playing = false;
        Frame = Math.Clamp(n, 0, Clip.Max);
        phase = 0;
    }
    public bool Tick()
    {
        if (!Playing)
            return false;
        long n = Stopwatch.GetTimestamp();
        double dt = Stopwatch.GetElapsedTime(last, n).TotalSeconds;
        last = n;
        phase += Math.Min(.2, dt) * Rate * Clip.Rate;
        if (phase < 1)
            return false;
        int step = (int)phase;
        phase -= step;
        Frame = Start + (Math.Max(Frame - Start, 0) + step) % Math.Max(End - Start + 1, 1);
        return true;
    }
    public void Hook(FrameworkElement target, Action invalidate)
    {
        int? start = null;
        Point down = default;
        target.Cursor = Cursors.SizeWE;
        target.MouseLeftButtonDown += (_, e) =>
        {
            if (e.ClickCount == 2)
            {
                Camera.Zoom = 1;
                Camera.Yaw = 0;
                invalidate();
                return;
            }
            start = Camera.Yaw;
            down = e.GetPosition(target);
            target.CaptureMouse();
        };
        target.MouseMove += (_, e) => { if (start != null && target.IsMouseCaptured) { Camera.Yaw = Math.Clamp(start.Value + (int)((e.GetPosition(target).X - down.X) * .45), -95, 95); invalidate(); } };
        target.MouseLeftButtonUp += (_, _) => { start = null; target.ReleaseMouseCapture(); };
        target.LostMouseCapture += (_, _) => start = null;
        target.MouseWheel += (_, e) => { Camera.Zoom = Math.Clamp(Camera.Zoom * Math.Pow(1.12, e.Delta / 120d), .55, 4.5); e.Handled = true; invalidate(); };
    }
}
