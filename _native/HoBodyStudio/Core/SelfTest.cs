using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Numerics;
using System.Text;
using System.Text.Json;
using HoBody.Studio.Transport;

namespace HoBody.Studio.Core;

/// <summary>
/// Headless self-test suite invoked via `HoBodyStudio.exe --self-test`.
/// Verifies coordinate math, OSC/VMC decoding, 6-point IK, PICO 24-joint mapping,
/// JSONL recording/replay roundtrip, and Blender UDP wire protocol.
/// </summary>
public static class SelfTest
{
    private static void Assert(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException("SELF-TEST FAILED: " + message);
    }

    public static int Run(string? logPath = null)
    {
        var results = new List<string>();
        try
        {
            // 1. Quaternion Hamilton algebra & Unity yaw/pitch/roll checks
            Quaternion yawRight90 = Quaternion.CreateFromAxisAngle(Vector3.UnitY, MathF.PI * 0.5f);
            Vector3 fwdTurnedRight = Vector3.Transform(Vector3.UnitZ, yawRight90);
            Assert(Vector3.Distance(fwdTurnedRight, Vector3.UnitX) < 1e-4f, "Unity +90Y must rotate +Z to +X");

            // 2. OpenVR right-handed (-Z forward) -> Unity left-handed (+Z forward)
            Quaternion ovrTurnRight = Quaternion.CreateFromAxisAngle(Vector3.UnitY, -MathF.PI * 0.5f);
            Quaternion unityTurnRight = HumanoidModel.OpenVrToUnityRotation(ovrTurnRight);
            Assert(Vector3.Distance(Vector3.Transform(Vector3.UnitZ, unityTurnRight), Vector3.UnitX) < 1e-4f,
                "OpenVR->Unity yaw conversion mismatch");
            results.Add("math_coords");

            // 3. OSC binary encoding & VMC local->world composition
            using var vmc = new VmcOscReceiver();
            Quaternion qHips = Quaternion.CreateFromAxisAngle(Vector3.UnitY, 0.4f);
            Quaternion qSpine = Quaternion.CreateFromAxisAngle(Vector3.UnitX, 0.25f);
            byte[] m1 = OscParser.EncodeMessage("/VMC/Ext/Bone/Pos", "Hips", 0f, 0.96f, 0f, qHips.X, qHips.Y, qHips.Z, qHips.W);
            byte[] m2 = OscParser.EncodeMessage("/VMC/Ext/Bone/Pos", "Spine", 0f, 0.1f, 0f, qSpine.X, qSpine.Y, qSpine.Z, qSpine.W);
            Assert(vmc.ProcessDatagram(m1), "VMC Hips parse failed");
            Assert(vmc.ProcessDatagram(m2), "VMC Spine parse failed");
            var composed = HumanoidModel.ComposeLocalToWorldDeltas(Quaternion.Identity,
                new Dictionary<string, Quaternion> { ["Hips"] = qHips, ["Spine"] = qSpine });
            Quaternion expectedSpine = HumanoidModel.SafeNormalize(qHips * qSpine);
            Assert(MathF.Abs(Quaternion.Dot(composed["Spine"], expectedSpine)) > 0.9999f, "VMC parent*local composition mismatch");
            results.Add("vmc_osc");

            // 4. 6-Point FBT analytic solver
            var solver = new SixPointFbtSolver();
            var tpose = new Dictionary<string, TrackerPose>
            {
                ["hmd"] = new(new(0f, 1.65f, 0f), Quaternion.Identity, true),
                ["waist"] = new(new(0f, 0.95f, 0f), Quaternion.Identity, true),
                ["left_hand"] = new(new(-0.72f, 1.42f, 0f), Quaternion.Identity, true),
                ["right_hand"] = new(new(0.72f, 1.42f, 0f), Quaternion.Identity, true),
                ["left_foot"] = new(new(-0.12f, 0.08f, 0f), Quaternion.Identity, true),
                ["right_foot"] = new(new(0.12f, 0.08f, 0f), Quaternion.Identity, true),
            };
            solver.CalibrateTPose(tpose);
            var raisedRight = new Dictionary<string, TrackerPose>(tpose)
            {
                ["right_hand"] = new(new(0.30f, 1.65f, 0.35f), Quaternion.Identity, true),
                ["left_foot"] = new(new(-0.12f, 0.38f, 0.25f), Quaternion.Identity, true),
            };
            CanonicalBodyFrame solved = solver.Solve(1.0, raisedRight, "test_6pt");
            Assert(solved.Tracked && solved.Bones.ContainsKey("RightUpperArm") && solved.Bones.ContainsKey("LeftLowerLeg"),
                "6-point solver missing limbs");
            results.Add("six_point_ik");

            // 5. PICO 24-joint raw JSON parser
            string picoJson = """
            {"type":"hobody.raw","mode":"pico24","coord":"openvr","tracked":true,"joints":{
              "Pelvis":{"pos":[0,0.95,0],"rot":[0,0,0,1],"valid":true},
              "HEAD":{"pos":[0,1.65,0],"rot":[0,-0.38268,0,0.92388],"valid":true},
              "17":{"pos":[0.2,1.4,0],"rot":[0,0,0,1],"valid":true}
            }}
            """;
            Assert(RawJsonReceiver.TryParseJson(picoJson, 2.0, solver, out CanonicalBodyFrame? pFrame, out string? pErr),
                "PICO24 JSON parse failed: " + pErr);
            Assert(pFrame!.Bones.ContainsKey("Hips") && pFrame.Bones.ContainsKey("Head") && pFrame.Bones.ContainsKey("RightUpperArm"),
                "PICO24 mapping incomplete");
            results.Add("pico24_raw");

            // 6. Recording JSONL roundtrip (in-memory) + Loopback UDP Blender packet check
            using (var mem = new MemoryStream())
            {
                using (var w = new BodyRecordingWriter(mem, "<memory>", "test", 0.0, leaveOpen: true))
                {
                    for (int i = 0; i < 5; i++)
                        w.Write(TestPoseGenerator.Evaluate(TestMotionPreset.MarchInPlace, i * 0.033));
                }
                mem.Position = 0;
                var loaded = BodyRecordingReader.Read(mem);
                Assert(loaded.Count == 5 && loaded[4].Bones.ContainsKey("LeftUpperLeg"), "JSONL roundtrip failed");

                using var rx = new UdpClient(new IPEndPoint(IPAddress.Loopback, 0));
                int port = ((IPEndPoint)rx.Client.LocalEndPoint!).Port;
                rx.Client.ReceiveTimeout = 1000;
                using var tx = new BlenderPoseSender();
                tx.Start("127.0.0.1", port);
                tx.Send(loaded[2]);
                IPEndPoint src = new(IPAddress.Any, 0);
                byte[] wire = rx.Receive(ref src);
                using JsonDocument wireDoc = JsonDocument.Parse(Encoding.UTF8.GetString(wire));
                Assert(wireDoc.RootElement.GetProperty("type").GetString() == "hobody.pose" &&
                       wireDoc.RootElement.GetProperty("version").GetInt32() == 1 &&
                       wireDoc.RootElement.GetProperty("bones").TryGetProperty("Hips", out _),
                    "Blender wire packet invalid");
                results.Add("record_and_udp");
            }

            string summary = "PASS " + string.Join(" ", results);
            if (!string.IsNullOrEmpty(logPath)) File.WriteAllText(logPath, summary + Environment.NewLine, Encoding.UTF8);
            Console.WriteLine(summary);
            return 0;
        }
        catch (Exception ex)
        {
            string failure = "FAIL " + ex.Message;
            if (!string.IsNullOrEmpty(logPath)) File.WriteAllText(logPath, failure + Environment.NewLine, Encoding.UTF8);
            Console.Error.WriteLine(failure);
            return 1;
        }
    }
}
