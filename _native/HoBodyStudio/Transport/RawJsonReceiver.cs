using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Numerics;
using System.Text;
using System.Text.Json;
using HoBody.Studio.Core;

namespace HoBody.Studio.Transport;

/// <summary>
/// Receives universal JSON body packets (hobody.raw v1, default UDP port 21417) from external bridges:
/// - mode "humanoid": canonical Unity Humanoid bone quaternions (e.g. Pose2Sim / FreeMoCap / custom)
/// - mode "pico24": PICO native 24-joint PxrBodyTrackerRole (e.g. XRoboToolkit / pico-bridge)
/// - mode "trackers6": 6-point raw trackers (hmd, left_hand, right_hand, waist, left_foot, right_foot)
///   solved automatically by SixPointFbtSolver (e.g. pyopenvr SteamVR direct bridge).
/// </summary>
public sealed class RawJsonReceiver : IDisposable
{
    private UdpClient? socket;
    public bool Running => socket != null;
    public int Port { get; private set; }
    public long Packets { get; private set; }
    public long InvalidPackets { get; private set; }
    public string Status { get; private set; } = "未连接";
    public string? LastError { get; private set; }

    public void Start(int port = 21417)
    {
        Stop();
        if (port < 1 || port > 65535) throw new ArgumentOutOfRangeException(nameof(port));
        var client = new UdpClient(new IPEndPoint(IPAddress.Any, port));
        client.Client.Blocking = false;
        socket = client;
        Port = port;
        Packets = 0;
        InvalidPackets = 0;
        LastError = null;
        Status = $"监听 JSON Raw :{port}";
    }

    public void Stop()
    {
        socket?.Close();
        socket?.Dispose();
        socket = null;
        Port = 0;
        Status = "未连接";
    }

    public bool Poll(double now, SixPointFbtSolver solver, out CanonicalBodyFrame? frame)
    {
        frame = null;
        if (socket == null) return false;
        CanonicalBodyFrame? latest = null;
        int guard = 0;
        while (socket.Available > 0 && guard++ < 64)
        {
            IPEndPoint remote = new(IPAddress.Any, 0);
            byte[] bytes;
            try { bytes = socket.Receive(ref remote); }
            catch (SocketException) { break; }
            if (TryParseJson(Encoding.UTF8.GetString(bytes), now, solver, out CanonicalBodyFrame? parsed, out string? error))
            {
                Packets++;
                latest = parsed;
                Status = $"JSON Raw 运行中 ({parsed!.Source}) · {Packets} 帧";
            }
            else
            {
                InvalidPackets++;
                LastError = error;
            }
        }
        frame = latest;
        return latest != null;
    }

    public static bool TryParseJson(
        string json,
        double now,
        SixPointFbtSolver solver,
        out CanonicalBodyFrame? frame,
        out string? error)
    {
        frame = null;
        error = null;
        try
        {
            using JsonDocument doc = JsonDocument.Parse(json);
            JsonElement root = doc.RootElement;
            if (!root.TryGetProperty("type", out JsonElement typeEl) || typeEl.GetString() != "hobody.raw")
            {
                error = "type 必须为 hobody.raw";
                return false;
            }
            string mode = root.TryGetProperty("mode", out JsonElement modeEl)
                ? (modeEl.GetString() ?? "humanoid").ToLowerInvariant()
                : "humanoid";
            bool openVrSpace = root.TryGetProperty("coord", out JsonElement coordEl) &&
                               string.Equals(coordEl.GetString(), "openvr", StringComparison.OrdinalIgnoreCase);
            bool tracked = !root.TryGetProperty("tracked", out JsonElement trackedEl) || trackedEl.GetBoolean();

            Dictionary<string, float>? faceWeights = null;
            if (root.TryGetProperty("weights", out JsonElement weightsEl) && weightsEl.ValueKind == JsonValueKind.Object)
            {
                faceWeights = new Dictionary<string, float>(StringComparer.Ordinal);
                foreach (JsonProperty p in weightsEl.EnumerateObject())
                    if (p.Value.TryGetSingle(out float v) && float.IsFinite(v))
                        faceWeights[p.Name] = v;
            }

            if (mode == "trackers6")
            {
                var trackers = ParseTrackers(root, "trackers", openVrSpace);
                CanonicalBodyFrame solved = solver.Solve(now, trackers, "raw:trackers6");
                frame = faceWeights != null
                    ? new CanonicalBodyFrame
                    {
                        Time = solved.Time, Tracked = tracked && solved.Tracked, Source = solved.Source,
                        HipsHeight = solved.HipsHeight, HipsPos = solved.HipsPos,
                        Bones = solved.Bones, Trackers = solved.Trackers, FaceWeights = faceWeights,
                    }
                    : solved;
                return true;
            }

            if (mode == "pico24")
            {
                var joints = ParseTrackers(root, "joints", false);
                CanonicalBodyFrame mapped = Pico24Mapper.Convert(now, joints, openVrSpace);
                frame = new CanonicalBodyFrame
                {
                    Time = mapped.Time, Tracked = tracked && mapped.Tracked, Source = "raw:pico24",
                    HipsHeight = mapped.HipsHeight, HipsPos = mapped.HipsPos,
                    Bones = mapped.Bones, Trackers = joints, FaceWeights = faceWeights,
                };
                return true;
            }

            // Default: mode == "humanoid"
            Vector3 hipsPos = ReadVec3(root, "hips_pos");
            if (openVrSpace) hipsPos = HumanoidModel.OpenVrToUnityPosition(hipsPos);
            float hipsHeight = root.TryGetProperty("hips_height", out JsonElement hhEl) && hhEl.TryGetSingle(out float hh)
                ? hh : 0.94f;
            var bones = new Dictionary<string, Quaternion>(StringComparer.Ordinal);
            if (root.TryGetProperty("bones", out JsonElement bonesEl) && bonesEl.ValueKind == JsonValueKind.Object)
            {
                foreach (JsonProperty p in bonesEl.EnumerateObject())
                {
                    if (!HumanoidModel.TryCanonicalize(p.Name, out string slot)) continue;
                    Quaternion q = ReadQuat(p.Value);
                    bones[slot] = openVrSpace ? HumanoidModel.OpenVrToUnityRotation(q) : q;
                }
            }
            bool localSpace = root.TryGetProperty("local", out JsonElement locEl) && locEl.GetBoolean();
            if (localSpace)
                bones = HumanoidModel.ComposeLocalToWorldDeltas(Quaternion.Identity, bones);

            frame = new CanonicalBodyFrame
            {
                Time = now,
                Tracked = tracked && bones.Count > 0,
                Source = "raw:humanoid",
                HipsHeight = hipsHeight,
                HipsPos = hipsPos,
                Bones = bones,
                FaceWeights = faceWeights,
            };
            return true;
        }
        catch (Exception ex)
        {
            error = ex.Message;
            return false;
        }
    }

    private static Dictionary<string, TrackerPose> ParseTrackers(JsonElement root, string propName, bool convertOpenVr)
    {
        var map = new Dictionary<string, TrackerPose>(StringComparer.OrdinalIgnoreCase);
        if (!root.TryGetProperty(propName, out JsonElement obj) || obj.ValueKind != JsonValueKind.Object)
            return map;
        foreach (JsonProperty p in obj.EnumerateObject())
        {
            if (p.Value.ValueKind != JsonValueKind.Object) continue;
            bool valid = !p.Value.TryGetProperty("valid", out JsonElement vEl) || vEl.GetBoolean();
            Vector3 pos = ReadVec3(p.Value, "pos");
            Quaternion rot = p.Value.TryGetProperty("rot", out JsonElement rEl) ? ReadQuat(rEl) : Quaternion.Identity;
            if (convertOpenVr)
            {
                pos = HumanoidModel.OpenVrToUnityPosition(pos);
                rot = HumanoidModel.OpenVrToUnityRotation(rot);
            }
            map[p.Name] = new TrackerPose(pos, rot, valid);
        }
        return map;
    }

    private static Vector3 ReadVec3(JsonElement obj, string prop)
    {
        if (!obj.TryGetProperty(prop, out JsonElement arr) || arr.ValueKind != JsonValueKind.Array || arr.GetArrayLength() < 3)
            return Vector3.Zero;
        return HumanoidModel.SafeVector(new Vector3(arr[0].GetSingle(), arr[1].GetSingle(), arr[2].GetSingle()));
    }

    private static Quaternion ReadQuat(JsonElement arr)
    {
        if (arr.ValueKind != JsonValueKind.Array || arr.GetArrayLength() < 4)
            return Quaternion.Identity;
        return HumanoidModel.SafeNormalize(new Quaternion(
            arr[0].GetSingle(), arr[1].GetSingle(), arr[2].GetSingle(), arr[3].GetSingle()));
    }

    public void Dispose() => Stop();
}
