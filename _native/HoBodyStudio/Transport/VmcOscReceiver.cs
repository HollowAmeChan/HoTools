using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Numerics;
using HoBody.Studio.Core;

namespace HoBody.Studio.Transport;

/// <summary>
/// Non-blocking VMC Protocol (OSC over UDP, default port 39539) receiver.
/// Consumes /VMC/Ext/Root/Pos, /VMC/Ext/Bone/Pos, /VMC/Ext/Hmd|Con|Tra/Pos, and /VMC/Ext/Blend/Val.
/// Compatible with VirtualMotionCapture, Warudo, SlimeVR, MocapForAll, XRAnimator, and VSeeFace.
/// </summary>
public sealed class VmcOscReceiver : IDisposable
{
    private UdpClient? socket;
    private readonly List<OscMessage> scratchMessages = new(64);
    private Vector3 rootPos = Vector3.Zero;
    private Quaternion rootRot = Quaternion.Identity;
    private Vector3 hipsLocalPos = Vector3.Zero;
    private bool hasHipsPos;
    private readonly Dictionary<string, Quaternion> localBones = new(StringComparer.Ordinal);
    private readonly Dictionary<string, TrackerPose> rawTrackers = new(StringComparer.Ordinal);
    private readonly Dictionary<string, float> pendingBlendshapes = new(StringComparer.Ordinal);
    private Dictionary<string, float>? committedBlendshapes;

    public bool Running => socket != null;
    public int Port { get; private set; }
    public long Packets { get; private set; }
    public long Messages { get; private set; }
    public string Status { get; private set; } = "未连接";
    public bool HasBoneStream => localBones.Count > 0;
    public IReadOnlyDictionary<string, TrackerPose> RawTrackers => rawTrackers;

    public void Start(int port = 39539)
    {
        Stop();
        if (port < 1 || port > 65535) throw new ArgumentOutOfRangeException(nameof(port));
        var client = new UdpClient(new IPEndPoint(IPAddress.Any, port));
        client.Client.Blocking = false;
        socket = client;
        Port = port;
        Packets = 0;
        Messages = 0;
        ResetState();
        Status = $"监听 VMC OSC :{port}";
    }

    public void Stop()
    {
        socket?.Close();
        socket?.Dispose();
        socket = null;
        Port = 0;
        ResetState();
        Status = "未连接";
    }

    private void ResetState()
    {
        rootPos = Vector3.Zero;
        rootRot = Quaternion.Identity;
        hipsLocalPos = Vector3.Zero;
        hasHipsPos = false;
        localBones.Clear();
        rawTrackers.Clear();
        pendingBlendshapes.Clear();
        committedBlendshapes = null;
    }

    public bool Poll(double now, out CanonicalBodyFrame? frame, SixPointFbtSolver? fallbackSolver = null)
    {
        frame = null;
        if (socket == null) return false;

        bool receivedAny = false;
        int guard = 0;
        while (socket.Available > 0 && guard++ < 128)
        {
            IPEndPoint remote = new(IPAddress.Any, 0);
            byte[] bytes;
            try { bytes = socket.Receive(ref remote); }
            catch (SocketException) { break; }
            Packets++;
            receivedAny |= ProcessDatagram(bytes);
        }

        if (!receivedAny) return false;

        if (localBones.Count > 0)
        {
            var worldBones = HumanoidModel.ComposeLocalToWorldDeltas(rootRot, localBones);
            Vector3 totalHipsPos = rootPos + (hasHipsPos ? Vector3.Transform(hipsLocalPos, rootRot) : Vector3.Zero);
            frame = new CanonicalBodyFrame
            {
                Time = now,
                Tracked = true,
                Source = "vmc",
                HipsHeight = totalHipsPos.Y > 0.35f && totalHipsPos.Y < 1.8f ? totalHipsPos.Y : 0.94f,
                HipsPos = totalHipsPos,
                Bones = worldBones,
                Trackers = new Dictionary<string, TrackerPose>(rawTrackers, StringComparer.Ordinal),
                FaceWeights = committedBlendshapes != null
                    ? new Dictionary<string, float>(committedBlendshapes, StringComparer.Ordinal)
                    : null,
            };
            Status = $"VMC 运行中 · {localBones.Count} 骨 · {Packets} 包";
            return true;
        }

        if (rawTrackers.Count > 0 && fallbackSolver != null)
        {
            var mapped = MapRawTrackersToSixPoint(rawTrackers);
            frame = fallbackSolver.Solve(now, mapped, "vmc_trackers");
            Status = $"VMC 追踪器解算 · {rawTrackers.Count} 设备";
            return true;
        }

        return false;
    }

    public bool ProcessDatagram(ReadOnlySpan<byte> bytes)
    {
        scratchMessages.Clear();
        OscParser.ParsePacket(bytes, scratchMessages);
        if (scratchMessages.Count == 0) return false;

        bool touched = false;
        foreach (OscMessage msg in scratchMessages)
        {
            Messages++;
            switch (msg.Address)
            {
                case "/VMC/Ext/Root/Pos":
                    if (TryReadTransform(msg.Arguments, out _, out Vector3 rp, out Quaternion rq))
                    {
                        rootPos = rp;
                        rootRot = rq;
                        touched = true;
                    }
                    break;
                case "/VMC/Ext/Bone/Pos":
                    if (TryReadTransform(msg.Arguments, out string boneName, out Vector3 bp, out Quaternion bq) &&
                        HumanoidModel.TryCanonicalize(boneName, out string slot))
                    {
                        localBones[slot] = bq;
                        if (slot == "Hips")
                        {
                            hipsLocalPos = bp;
                            hasHipsPos = true;
                        }
                        touched = true;
                    }
                    break;
                case "/VMC/Ext/Hmd/Pos":
                case "/VMC/Ext/Con/Pos":
                case "/VMC/Ext/Tra/Pos":
                    if (TryReadTransform(msg.Arguments, out string serial, out Vector3 tp, out Quaternion tq))
                    {
                        string prefix = msg.Address.Contains("Hmd") ? "hmd:" : msg.Address.Contains("Con") ? "con:" : "tra:";
                        rawTrackers[prefix + serial] = new TrackerPose(tp, tq, true);
                        touched = true;
                    }
                    break;
                case "/VMC/Ext/Blend/Val":
                    if (msg.Arguments.Length >= 2 && msg.Arguments[0] is string bsName && TryAsFloat(msg.Arguments[1], out float bsVal))
                        pendingBlendshapes[bsName] = bsVal;
                    break;
                case "/VMC/Ext/Blend/Apply":
                    committedBlendshapes = new Dictionary<string, float>(pendingBlendshapes, StringComparer.Ordinal);
                    break;
            }
        }
        return touched;
    }

    private static bool TryReadTransform(object[] args, out string name, out Vector3 pos, out Quaternion rot)
    {
        name = string.Empty;
        pos = Vector3.Zero;
        rot = Quaternion.Identity;
        if (args.Length < 8 || args[0] is not string s) return false;
        if (!TryAsFloat(args[1], out float px) || !TryAsFloat(args[2], out float py) || !TryAsFloat(args[3], out float pz) ||
            !TryAsFloat(args[4], out float qx) || !TryAsFloat(args[5], out float qy) ||
            !TryAsFloat(args[6], out float qz) || !TryAsFloat(args[7], out float qw))
            return false;
        name = s;
        pos = HumanoidModel.SafeVector(new Vector3(px, py, pz));
        rot = HumanoidModel.SafeNormalize(new Quaternion(qx, qy, qz, qw));
        return true;
    }

    private static bool TryAsFloat(object obj, out float value)
    {
        switch (obj)
        {
            case float f: value = f; return float.IsFinite(f);
            case double d: value = (float)d; return float.IsFinite(value);
            case int i: value = i; return true;
            default: value = 0f; return false;
        }
    }

    private static Dictionary<string, TrackerPose> MapRawTrackersToSixPoint(Dictionary<string, TrackerPose> raw)
    {
        var result = new Dictionary<string, TrackerPose>(StringComparer.Ordinal);
        var controllers = new List<(string key, TrackerPose pose)>();
        var trackers = new List<(string key, TrackerPose pose)>();

        foreach (var (key, pose) in raw)
        {
            if (key.StartsWith("hmd:")) result["hmd"] = pose;
            else if (key.StartsWith("con:")) controllers.Add((key, pose));
            else if (key.StartsWith("tra:")) trackers.Add((key, pose));
        }

        // Assign Left/Right controllers by name hint or X coordinate
        if (controllers.Count == 1)
            result[controllers[0].key.Contains("Right", StringComparison.OrdinalIgnoreCase) ? "right_hand" : "left_hand"] = controllers[0].pose;
        else if (controllers.Count >= 2)
        {
            controllers.Sort((a, b) => a.pose.Position.X.CompareTo(b.pose.Position.X));
            result["left_hand"] = controllers[0].pose;
            result["right_hand"] = controllers[^1].pose;
        }

        // Assign Waist (highest tracker) & Left/Right Feet (lower two by X)
        if (trackers.Count == 1)
            result["waist"] = trackers[0].pose;
        else if (trackers.Count == 2)
        {
            trackers.Sort((a, b) => a.pose.Position.X.CompareTo(b.pose.Position.X));
            result["left_foot"] = trackers[0].pose;
            result["right_foot"] = trackers[1].pose;
        }
        else if (trackers.Count >= 3)
        {
            trackers.Sort((a, b) => b.pose.Position.Y.CompareTo(a.pose.Position.Y));
            result["waist"] = trackers[0].pose;
            var feet = new List<TrackerPose> { trackers[1].pose, trackers[2].pose };
            feet.Sort((a, b) => a.Position.X.CompareTo(b.Position.X));
            result["left_foot"] = feet[0];
            result["right_foot"] = feet[1];
        }
        return result;
    }

    public void Dispose() => Stop();
}
