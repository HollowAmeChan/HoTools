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
/// Sends canonical hobody.pose v1 frames over loopback UDP (default 127.0.0.1:21416)
/// to Blender's HoTools/HoBody thin receiver.
/// </summary>
public sealed class BlenderPoseSender : IDisposable
{
    private UdpClient? socket;
    private IPEndPoint? destination;
    private long sequence;
    private double lastTime;
    private bool lastTracked;

    public bool Running => socket != null;
    public long SentFrames { get; private set; }
    public int TargetPort { get; private set; } = 21416;
    public string Status { get; private set; } = "未发送至 Blender";

    public void Start(string address = "127.0.0.1", int port = 21416)
    {
        Stop();
        if (!IPAddress.TryParse(address, out IPAddress? ip))
            throw new FormatException("目标 IP 无效：" + address);
        if (port < 1 || port > 65535)
            throw new ArgumentOutOfRangeException(nameof(port));
        socket = new UdpClient();
        destination = new IPEndPoint(ip, port);
        TargetPort = port;
        sequence = 0;
        SentFrames = 0;
        lastTracked = false;
        Status = $"发送至 {destination}";
    }

    public void Send(CanonicalBodyFrame frame)
    {
        if (socket == null || destination == null) return;
        lastTime = frame.Time;
        lastTracked = frame.Tracked;
        byte[] payload = SerializePosePacket(frame, ++sequence);
        socket.Send(payload, payload.Length, destination);
        SentFrames++;
    }

    public static byte[] SerializePosePacket(CanonicalBodyFrame frame, long sequence)
    {
        using var stream = new System.IO.MemoryStream(2048);
        using (var w = new Utf8JsonWriter(stream))
        {
            w.WriteStartObject();
            w.WriteString("type", "hobody.pose");
            w.WriteNumber("version", 1);
            w.WriteNumber("sequence", sequence);
            w.WriteNumber("time", frame.Time);
            w.WriteBoolean("tracked", frame.Tracked);
            w.WriteString("source", frame.Source);
            w.WriteString("space", "unity_tpose_world_delta");
            w.WriteNumber("hips_height", frame.HipsHeight);

            w.WriteStartArray("hips_pos");
            w.WriteNumberValue(frame.HipsPos.X);
            w.WriteNumberValue(frame.HipsPos.Y);
            w.WriteNumberValue(frame.HipsPos.Z);
            w.WriteEndArray();

            w.WriteStartObject("bones");
            foreach (var (slot, qRaw) in frame.Bones)
            {
                Quaternion q = HumanoidModel.SafeNormalize(qRaw);
                w.WriteStartArray(slot);
                w.WriteNumberValue(q.X);
                w.WriteNumberValue(q.Y);
                w.WriteNumberValue(q.Z);
                w.WriteNumberValue(q.W);
                w.WriteEndArray();
            }
            w.WriteEndObject();

            if (frame.FaceWeights != null && frame.FaceWeights.Count > 0)
            {
                w.WriteStartObject("weights");
                foreach (var (k, v) in frame.FaceWeights)
                    if (float.IsFinite(v)) w.WriteNumber(k, v);
                w.WriteEndObject();
            }

            w.WriteEndObject();
        }
        return stream.ToArray();
    }

    public void Stop()
    {
        if (socket != null && destination != null && lastTracked)
        {
            try
            {
                var release = new CanonicalBodyFrame
                {
                    Time = lastTime,
                    Tracked = false,
                    Source = "release",
                };
                byte[] payload = SerializePosePacket(release, ++sequence);
                socket.Send(payload, payload.Length, destination);
            }
            catch (SocketException) { }
        }
        socket?.Close();
        socket?.Dispose();
        socket = null;
        destination = null;
        lastTracked = false;
        Status = "未发送至 Blender";
    }

    public void Dispose() => Stop();
}
