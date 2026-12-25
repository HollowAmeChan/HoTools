using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;
using HoBody.Studio.Core;

namespace HoBody.Studio;

public partial class MainWindow : Window
{
    private readonly BodySession session = new();
    private readonly DispatcherTimer timer;
    private readonly string recordingsDir;
    private bool uiReady;
    private int uiTick;

    public MainWindow()
    {
        InitializeComponent();
        recordingsDir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "HoBodyStudio", "Recordings");
        Directory.CreateDirectory(recordingsDir);

        SourceCombo.SelectedIndex = 0;
        TestPresetCombo.SelectedIndex = 0;
        uiReady = true;

        // Default to sending straight to local Blender HoBody on port 21416
        BlenderSendToggle.IsChecked = true;

        timer = new DispatcherTimer(DispatcherPriority.Render)
        {
            Interval = TimeSpan.FromMilliseconds(16),
        };
        timer.Tick += OnTick;
        timer.Start();
    }

    protected override void OnClosed(EventArgs e)
    {
        timer.Stop();
        session.Dispose();
        base.OnClosed(e);
    }

    private void OnTick(object? sender, EventArgs e)
    {
        try
        {
            session.Poll();
        }
        catch (Exception ex)
        {
            FooterStatusText.Text = "轮询错误：" + ex.Message;
        }

        if (session.IsCountingDownCalibration)
        {
            double rem = session.CalibrationCountdownRemaining;
            CountdownOverlay.Text = Math.Ceiling(rem).ToString("0");
            CountdownOverlay.Visibility = Visibility.Visible;
            CalibStatusText.Text = $"请摆好 T-Pose... {rem:0.0}s";
        }
        else
        {
            CountdownOverlay.Visibility = Visibility.Collapsed;
            CalibStatusText.Text = session.Calibration.IsCalibrated
                ? $"已校准 · 骨盆高 {session.Calibration.ReferenceHipsHeight:0.00}m"
                : "未校准";
        }

        CanonicalBodyFrame? frame = session.LatestOutputFrame;
        Viewport.UpdateFrame(frame);

        if (++uiTick % 4 != 0) return;

        FpsText.Text = $"{session.CurrentFps:0.0} FPS";
        BoneCountText.Text = frame != null ? $"{frame.Bones.Count} 骨" : "0 骨";
        HeaderStatusText.Text = session.ReplayPlaying
            ? $"回放中 {session.ReplayIndex}/{session.ReplayCount}"
            : $"{session.InputStatus}  |  {session.Blender.Status}";

        if (session.Recording)
        {
            RecordButton.Content = $"■ 停止录制 ({session.RecordedFrames} 帧)";
            RecordButton.BorderBrush = (Brush)FindResource("RecordBrush");
        }
        else
        {
            RecordButton.Content = "● 开始录制 .jsonl";
            RecordButton.ClearValue(BorderBrushProperty);
        }

        if (frame != null)
        {
            HipsReadoutText.Text = $"Hips 位移: ({frame.HipsPos.X:+0.00;-0.00}, {frame.HipsPos.Y:+0.00;-0.00}, {frame.HipsPos.Z:+0.00;-0.00}) m · 追踪={(frame.Tracked ? "是" : "否")}";
            var lines = new List<string>(24);
            foreach (string slot in HumanoidModel.CoreOrder)
            {
                if (!frame.Bones.TryGetValue(slot, out var q)) continue;
                var (p, y, r) = HumanoidModel.ToEulerDegrees(q);
                lines.Add($"{slot,-16} P:{p,6:0.0}  Y:{y,6:0.0}  R:{r,6:0.0}");
            }
            if (frame.Trackers.Count > 0)
            {
                lines.Add("── 原始追踪器 ──");
                foreach (var (k, tp) in frame.Trackers)
                    lines.Add($"{k,-16} ({tp.Position.X:0.00}, {tp.Position.Y:0.00}, {tp.Position.Z:0.00})");
            }
            BoneList.ItemsSource = lines;
        }
    }

    private void SourceComboChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!uiReady || SourceCombo.SelectedItem is not ComboBoxItem item) return;
        string tag = item.Tag?.ToString() ?? "VmcOsc";
        bool wasRunning = session.InputRunning;
        if (wasRunning) session.StopInput();

        session.SourceKind = tag switch
        {
            "RawJson" => InputSourceKind.RawJson,
            "SyntheticTest" => InputSourceKind.SyntheticTest,
            _ => InputSourceKind.VmcOsc,
        };

        if (session.SourceKind == InputSourceKind.VmcOsc)
        {
            ListenPortBox.Text = "39539";
            PortPanel.Visibility = Visibility.Visible;
            TestPresetCombo.Visibility = Visibility.Collapsed;
            BoneOffsetCheck.IsChecked = false;
        }
        else if (session.SourceKind == InputSourceKind.RawJson)
        {
            ListenPortBox.Text = "21417";
            PortPanel.Visibility = Visibility.Visible;
            TestPresetCombo.Visibility = Visibility.Collapsed;
            BoneOffsetCheck.IsChecked = true;
        }
        else
        {
            PortPanel.Visibility = Visibility.Collapsed;
            TestPresetCombo.Visibility = Visibility.Visible;
            BoneOffsetCheck.IsChecked = false;
        }
        ConnectButton.Content = "启动接收";
    }

    private void TestPresetChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!uiReady || TestPresetCombo.SelectedItem is not ComboBoxItem item) return;
        if (Enum.TryParse<TestMotionPreset>(item.Tag?.ToString(), out var preset))
            session.TestPreset = preset;
    }

    private void ConnectClicked(object sender, RoutedEventArgs e)
    {
        if (session.InputRunning)
        {
            session.StopInput();
            ConnectButton.Content = "启动接收";
            FooterStatusText.Text = "已停止接收输入";
            return;
        }

        if (!int.TryParse(ListenPortBox.Text.Trim(), out int port)) port = 39539;
        try
        {
            session.StartInput(port);
            ConnectButton.Content = "停止接收";
            FooterStatusText.Text = session.SourceKind == InputSourceKind.SyntheticTest
                ? "内置测试动作运行中，可直接查看 Blender 骨架联动"
                : $"已开始监听端口 {port}";
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, "无法启动接收：" + ex.Message, "HoBodyStudio", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void BlenderSendChanged(object sender, RoutedEventArgs e)
    {
        if (!uiReady) return;
        if (BlenderSendToggle.IsChecked == true)
        {
            if (!int.TryParse(BlenderPortBox.Text.Trim(), out int port)) port = 21416;
            try
            {
                session.StartBlender("127.0.0.1", port);
                BlenderSendToggle.Content = $"发送中 :{port}";
            }
            catch (Exception ex)
            {
                BlenderSendToggle.IsChecked = false;
                MessageBox.Show(this, "启动 Blender 发送失败：" + ex.Message, "HoBodyStudio", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }
        else
        {
            session.StopBlender();
            BlenderSendToggle.Content = "发往 Blender";
        }
    }

    private void SettingsChanged(object sender, RoutedEventArgs e)
    {
        if (!uiReady) return;
        session.Calibration.ZeroYaw = ZeroYawCheck.IsChecked == true;
        session.Calibration.SmoothingSeconds = (float)SmoothSlider.Value;
        session.Calibration.RootScale = (float)ScaleSlider.Value;
        SmoothValueText.Text = $"{SmoothSlider.Value:0.00}s";
        ScaleValueText.Text = $"{ScaleSlider.Value:0.00}x";
    }

    private void Calibrate3sClicked(object sender, RoutedEventArgs e)
    {
        session.StartCalibrationCountdown(3.0, BoneOffsetCheck.IsChecked == true);
        FooterStatusText.Text = "3 秒后执行 T-Pose 校准，请站直并平举双臂...";
    }

    private void CalibrateNowClicked(object sender, RoutedEventArgs e)
    {
        session.ExecuteCalibrationNow(BoneOffsetCheck.IsChecked == true);
        FooterStatusText.Text = "已完成当前帧 T-Pose 校准";
    }

    private void ResetCalibrationClicked(object sender, RoutedEventArgs e)
    {
        session.ResetCalibration();
        FooterStatusText.Text = "已重置 T-Pose 校准";
    }

    private void RecordClicked(object sender, RoutedEventArgs e)
    {
        if (session.Recording)
        {
            string? path = session.StopRecording();
            FooterStatusText.Text = "录制已保存，可在 Blender HoBody 面板一键烘焙为 Action";
            if (!string.IsNullOrEmpty(path))
            {
                RecordPathText.Text = Path.GetFileName(path);
                PlayReplayButton.IsEnabled = true;
                try { session.LoadReplay(path); } catch { }
            }
            return;
        }

        string fileName = $"hobody_{DateTime.Now:yyyyMMdd_HHmmss}.jsonl";
        string fullPath = Path.Combine(recordingsDir, fileName);
        session.StartRecording(fullPath);
        RecordPathText.Text = fileName;
        FooterStatusText.Text = "正在录制：" + fullPath;
    }

    private void LoadReplayClicked(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "选择 HoBody 录制文件 (.jsonl)",
            Filter = "HoBody Recording (*.jsonl)|*.jsonl|All Files (*.*)|*.*",
            InitialDirectory = recordingsDir,
        };
        if (dlg.ShowDialog(this) != true) return;
        try
        {
            int count = session.LoadReplay(dlg.FileName);
            PlayReplayButton.IsEnabled = count > 0;
            PlayReplayButton.Content = "播放";
            RecordPathText.Text = Path.GetFileName(dlg.FileName);
            FooterStatusText.Text = $"已载入回放：{count} 帧";
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, "载入回放失败：" + ex.Message, "HoBodyStudio", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void PlayReplayClicked(object sender, RoutedEventArgs e)
    {
        if (session.ReplayPlaying)
        {
            session.PauseReplay();
            PlayReplayButton.Content = "播放";
        }
        else
        {
            session.PlayReplay();
            ConnectButton.Content = "启动接收";
            PlayReplayButton.Content = "暂停";
        }
    }

    private void OpenRecordingsFolderClicked(object sender, RoutedEventArgs e)
    {
        Directory.CreateDirectory(recordingsDir);
        Process.Start(new ProcessStartInfo("explorer.exe", recordingsDir) { UseShellExecute = true });
    }
}
