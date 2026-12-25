using System;
using System.Collections.Generic;
using System.Numerics;

namespace HoBody.Studio.Core;

public enum TestMotionPreset
{
    TPose,
    IdleBreath,
    WaveRightHand,
    MarchInPlace,
}

/// <summary>
/// Built-in procedural Humanoid motion generator so Blender retargeting and recording
/// can be verified end-to-end without VR hardware attached.
/// </summary>
public static class TestPoseGenerator
{
    public static CanonicalBodyFrame Evaluate(TestMotionPreset preset, double time)
    {
        var local = new Dictionary<string, Quaternion>(StringComparer.Ordinal);
        Vector3 hipsPos = Vector3.Zero;
        float t = (float)time;

        static Quaternion EulerDeg(float pitchX, float yawY, float rollZ)
        {
            const float d2r = MathF.PI / 180f;
            Quaternion qy = Quaternion.CreateFromAxisAngle(Vector3.UnitY, yawY * d2r);
            Quaternion qx = Quaternion.CreateFromAxisAngle(Vector3.UnitX, pitchX * d2r);
            Quaternion qz = Quaternion.CreateFromAxisAngle(Vector3.UnitZ, rollZ * d2r);
            return HumanoidModel.SafeNormalize(qy * qx * qz);
        }

        switch (preset)
        {
            case TestMotionPreset.TPose:
                local["Hips"] = Quaternion.Identity;
                break;

            case TestMotionPreset.IdleBreath:
            {
                float breath = MathF.Sin(t * 2.2f);
                float sway = MathF.Sin(t * 1.1f);
                hipsPos = new Vector3(sway * 0.015f, breath * 0.008f, 0f);
                local["Hips"] = EulerDeg(0f, sway * 3f, sway * 1.5f);
                local["Spine"] = EulerDeg(breath * 2f, 0f, -sway * 1f);
                local["Chest"] = EulerDeg(breath * 2.5f, 0f, 0f);
                local["Head"] = EulerDeg(-breath * 2f, MathF.Sin(t * 0.8f) * 10f, MathF.Cos(t * 0.7f) * 4f);
                // Relax arms down into a natural A-pose (~65 deg down)
                local["LeftUpperArm"] = EulerDeg(4f, 0f, 65f + breath * 2f);
                local["LeftLowerArm"] = EulerDeg(0f, 18f, 0f);
                local["RightUpperArm"] = EulerDeg(4f, 0f, -65f - breath * 2f);
                local["RightLowerArm"] = EulerDeg(0f, -18f, 0f);
                break;
            }

            case TestMotionPreset.WaveRightHand:
            {
                float wave = MathF.Sin(t * 6.5f);
                local["Hips"] = EulerDeg(0f, -6f, 0f);
                local["Spine"] = EulerDeg(-3f, 4f, -3f);
                local["Head"] = EulerDeg(-5f, 8f + wave * 3f, 6f);
                local["LeftUpperArm"] = EulerDeg(5f, 0f, 68f);
                local["LeftLowerArm"] = EulerDeg(0f, 20f, 0f);
                // Raise right arm up and wave forearm
                local["RightUpperArm"] = EulerDeg(-15f, 12f, 38f);
                local["RightLowerArm"] = EulerDeg(0f, -15f, 62f + wave * 24f);
                local["RightHand"] = EulerDeg(0f, 0f, wave * 12f);
                break;
            }

            case TestMotionPreset.MarchInPlace:
            {
                float phase = t * 4.2f;
                float s = MathF.Sin(phase);
                float c = MathF.Cos(phase);
                hipsPos = new Vector3(s * 0.03f, MathF.Abs(s) * 0.045f, 0f);
                local["Hips"] = EulerDeg(0f, -s * 8f, s * 3f);
                local["Spine"] = EulerDeg(4f, s * 6f, -s * 2f);
                local["Chest"] = EulerDeg(2f, s * 6f, 0f);
                local["Head"] = EulerDeg(-3f, -s * 4f, 0f);

                // Arms swing opposite to legs
                local["LeftUpperArm"] = EulerDeg(c * 24f, 0f, 66f);
                local["LeftLowerArm"] = EulerDeg(0f, 24f + MathF.Max(0f, -c) * 32f, 0f);
                local["RightUpperArm"] = EulerDeg(-c * 24f, 0f, -66f);
                local["RightLowerArm"] = EulerDeg(0f, -24f - MathF.Max(0f, c) * 32f, 0f);

                // Legs march: negative X rotation in Unity raises thigh forward, positive X bends knee back
                float lLift = MathF.Max(0f, s);
                float rLift = MathF.Max(0f, -s);
                local["LeftUpperLeg"] = EulerDeg(-lLift * 52f + rLift * 14f, 0f, 0f);
                local["LeftLowerLeg"] = EulerDeg(lLift * 72f + rLift * 8f, 0f, 0f);
                local["LeftFoot"] = EulerDeg(-lLift * 15f, 0f, 0f);
                local["RightUpperLeg"] = EulerDeg(-rLift * 52f + lLift * 14f, 0f, 0f);
                local["RightLowerLeg"] = EulerDeg(rLift * 72f + lLift * 8f, 0f, 0f);
                local["RightFoot"] = EulerDeg(-rLift * 15f, 0f, 0f);
                break;
            }
        }

        var world = HumanoidModel.ComposeLocalToWorldDeltas(Quaternion.Identity, local);
        return new CanonicalBodyFrame
        {
            Time = time,
            Tracked = true,
            Source = "test:" + preset.ToString().ToLowerInvariant(),
            HipsHeight = 0.94f,
            HipsPos = hipsPos,
            Bones = world,
        };
    }
}
