using System;
using System.Collections.Generic;
using System.Globalization;
using System.Numerics;
using System.Windows;
using System.Windows.Media;
using HoBody.Studio.Core;

namespace HoBody.Studio.UI;

/// <summary>
/// Dual orthographic (Front + Side) live skeleton viewport for instant body tracking verification.
/// </summary>
public sealed class SkeletonViewport : FrameworkElement
{
    private CanonicalBodyFrame? currentFrame;

    private static readonly (string a, string b)[] Bones =
    [
        ("Hips", "Spine"), ("Spine", "Chest"), ("Chest", "UpperChest"), ("UpperChest", "Neck"), ("Neck", "Head"),
        ("Head", "_HeadTop"), ("Head", "_HeadNose"),
        ("UpperChest", "LeftShoulder"), ("LeftShoulder", "LeftUpperArm"), ("LeftUpperArm", "LeftLowerArm"), ("LeftLowerArm", "LeftHand"),
        ("UpperChest", "RightShoulder"), ("RightShoulder", "RightUpperArm"), ("RightUpperArm", "RightLowerArm"), ("RightLowerArm", "RightHand"),
        ("Hips", "LeftUpperLeg"), ("LeftUpperLeg", "LeftLowerLeg"), ("LeftLowerLeg", "LeftFoot"), ("LeftFoot", "LeftToes"),
        ("Hips", "RightUpperLeg"), ("RightUpperLeg", "RightLowerLeg"), ("RightLowerLeg", "RightFoot"), ("RightFoot", "RightToes"),
    ];

    private static readonly Brush BgBrush = Freeze(new SolidColorBrush(Color.FromRgb(0x13, 0x19, 0x1F)));
    private static readonly Pen GridPen = Freeze(new Pen(new SolidColorBrush(Color.FromArgb(48, 0x9E, 0xAD, 0xB9)), 1));
    private static readonly Pen FloorPen = Freeze(new Pen(new SolidColorBrush(Color.FromRgb(0x36, 0x42, 0x4E)), 1.5));
    private static readonly Pen DividerPen = Freeze(new Pen(new SolidColorBrush(Color.FromRgb(0x2A, 0x35, 0x40)), 1));
    private static readonly Pen SpinePen = Freeze(new Pen(new SolidColorBrush(Color.FromRgb(0x68, 0xB7, 0xA8)), 3.0) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round });
    private static readonly Pen LeftPen = Freeze(new Pen(new SolidColorBrush(Color.FromRgb(0x78, 0xB4, 0xE6)), 2.6) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round });
    private static readonly Pen RightPen = Freeze(new Pen(new SolidColorBrush(Color.FromRgb(0xE9, 0xB5, 0x78)), 2.6) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round });
    private static readonly Brush JointBrush = Freeze(new SolidColorBrush(Color.FromRgb(0xE2, 0xE7, 0xEC)));
    private static readonly Brush TrackerBrush = Freeze(new SolidColorBrush(Color.FromRgb(0xE8, 0x6F, 0x6F)));
    private static readonly Brush LabelBrush = Freeze(new SolidColorBrush(Color.FromRgb(0x9E, 0xAD, 0xB9)));
    private static readonly Typeface LabelFont = new("Microsoft YaHei UI");

    private static T Freeze<T>(T f) where T : Freezable { f.Freeze(); return f; }

    public void UpdateFrame(CanonicalBodyFrame? frame)
    {
        currentFrame = frame;
        InvalidateVisual();
    }

    protected override void OnRender(DrawingContext dc)
    {
        double w = ActualWidth;
        double h = ActualHeight;
        if (w <= 4 || h <= 4) return;

        dc.DrawRectangle(BgBrush, null, new Rect(0, 0, w, h));

        double halfW = w * 0.5;
        dc.DrawLine(DividerPen, new Point(halfW, 12), new Point(halfW, h - 12));

        var frame = currentFrame;
        var joints = frame != null && frame.Bones.Count > 0
            ? HumanoidModel.ComputePreviewJointPositions(frame.HipsPos, frame.HipsHeight, frame.Bones)
            : HumanoidModel.ComputePreviewJointPositions(Vector3.Zero, 0.94f, new Dictionary<string, Quaternion>());

        DrawPane(dc, new Rect(0, 0, halfW, h), "正面视图  (X / Y)", joints, frame?.Trackers, sideView: false, tracked: frame?.Tracked ?? false);
        DrawPane(dc, new Rect(halfW, 0, halfW, h), "侧面视图  (Z / Y)", joints, frame?.Trackers, sideView: true, tracked: frame?.Tracked ?? false);
    }

    private void DrawPane(
        DrawingContext dc,
        Rect rect,
        string title,
        Dictionary<string, Vector3> joints,
        IReadOnlyDictionary<string, TrackerPose>? trackers,
        bool sideView,
        bool tracked)
    {
        double dpi = VisualTreeHelper.GetDpi(this).PixelsPerDip;
        var label = new FormattedText(title, CultureInfo.CurrentUICulture, FlowDirection.LeftToRight,
            LabelFont, 11, LabelBrush, dpi);
        dc.DrawText(label, new Point(rect.Left + 12, rect.Top + 10));

        double scale = Math.Min(rect.Width * 0.42, rect.Height * 0.40);
        double cx = rect.Left + rect.Width * 0.5;
        double floorY = rect.Bottom - Math.Max(34, rect.Height * 0.12);

        // Floor and subtle meter grid
        dc.DrawLine(FloorPen, new Point(rect.Left + 16, floorY), new Point(rect.Right - 16, floorY));
        for (int meter = 1; meter <= 2; meter++)
        {
            double gy = floorY - meter * scale;
            if (gy > rect.Top + 28)
                dc.DrawLine(GridPen, new Point(rect.Left + 16, gy), new Point(rect.Right - 16, gy));
        }
        dc.DrawLine(GridPen, new Point(cx, rect.Top + 28), new Point(cx, floorY));

        Point Project(Vector3 p)
        {
            // Front view looks at the character facing the viewer: character's +X (right) is on screen left (mirror).
            double px = sideView ? cx + p.Z * scale : cx - p.X * scale;
            double py = floorY - p.Y * scale;
            return new Point(px, py);
        }

        dc.PushOpacity(tracked ? 1.0 : 0.45);
        foreach (var (a, b) in Bones)
        {
            if (!joints.TryGetValue(a, out Vector3 pa) || !joints.TryGetValue(b, out Vector3 pb))
                continue;
            Pen pen = (a.StartsWith("Left") || b.StartsWith("Left")) ? LeftPen
                : (a.StartsWith("Right") || b.StartsWith("Right")) ? RightPen
                : SpinePen;
            dc.DrawLine(pen, Project(pa), Project(pb));
        }

        foreach (var (name, pos) in joints)
        {
            if (name.StartsWith('_')) continue;
            double r = name is "Hips" or "Head" ? 4.2 : 2.8;
            dc.DrawEllipse(JointBrush, null, Project(pos), r, r);
        }

        if (trackers != null)
        {
            foreach (var (_, tp) in trackers)
            {
                if (!tp.Valid) continue;
                dc.DrawEllipse(TrackerBrush, null, Project(tp.Position), 3.6, 3.6);
            }
        }
        dc.Pop();
    }
}
