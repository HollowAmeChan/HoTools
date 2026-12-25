using System;
using System.Collections.Generic;
using System.Numerics;

namespace HoBody.Studio.Core;

/// <summary>
/// T-Pose calibration, room-yaw alignment, and exponential smoothing for body frames.
/// </summary>
public sealed class BodyCalibration
{
    public bool IsCalibrated { get; private set; }
    public bool ZeroYaw { get; set; } = true;
    public bool ApplyBoneReferenceOffsets { get; set; }
    public float SmoothingSeconds { get; set; } = 0.03f;
    public float RootScale { get; set; } = 1.0f;

    public float ReferenceHipsHeight { get; private set; } = 0.94f;
    public Vector3 ReferenceHipsPos { get; private set; }
    public Quaternion YawCorrection { get; private set; } = Quaternion.Identity;
    private readonly Dictionary<string, Quaternion> boneRestInverse = new(StringComparer.Ordinal);

    private bool hasSmoothState;
    private double lastSmoothTime = -1;
    private Vector3 smoothHipsPos;
    private readonly Dictionary<string, Quaternion> smoothBones = new(StringComparer.Ordinal);

    public void Reset()
    {
        IsCalibrated = false;
        ReferenceHipsHeight = 0.94f;
        ReferenceHipsPos = Vector3.Zero;
        YawCorrection = Quaternion.Identity;
        boneRestInverse.Clear();
        ResetSmoothing();
    }

    public void ResetSmoothing()
    {
        hasSmoothState = false;
        lastSmoothTime = -1;
        smoothHipsPos = Vector3.Zero;
        smoothBones.Clear();
    }

    public void Calibrate(CanonicalBodyFrame rawFrame, bool captureBoneOffsets)
    {
        if (rawFrame == null) return;
        ReferenceHipsPos = HumanoidModel.SafeVector(rawFrame.HipsPos);
        ReferenceHipsHeight = rawFrame.HipsHeight > 0.3f && rawFrame.HipsHeight < 2.2f
            ? rawFrame.HipsHeight
            : (rawFrame.HipsPos.Y > 0.35f && rawFrame.HipsPos.Y < 1.8f ? rawFrame.HipsPos.Y : 0.94f);

        float yaw = 0f;
        if (rawFrame.Bones.TryGetValue("Hips", out Quaternion hipsQ))
            yaw = HumanoidModel.ExtractYawRadians(hipsQ);
        else if (rawFrame.Bones.TryGetValue("Head", out Quaternion headQ))
            yaw = HumanoidModel.ExtractYawRadians(headQ);

        YawCorrection = ZeroYaw
            ? HumanoidModel.SafeNormalize(Quaternion.CreateFromAxisAngle(Vector3.UnitY, -yaw))
            : Quaternion.Identity;

        boneRestInverse.Clear();
        ApplyBoneReferenceOffsets = captureBoneOffsets;
        if (captureBoneOffsets)
        {
            foreach (var (slot, rot) in rawFrame.Bones)
            {
                Quaternion aligned = HumanoidModel.SafeNormalize(YawCorrection * HumanoidModel.SafeNormalize(rot));
                boneRestInverse[slot] = Quaternion.Inverse(aligned);
            }
        }
        IsCalibrated = true;
        ResetSmoothing();
    }

    public CanonicalBodyFrame Process(CanonicalBodyFrame rawFrame)
    {
        Quaternion yaw = IsCalibrated && ZeroYaw ? YawCorrection : Quaternion.Identity;
        Vector3 rawPos = HumanoidModel.SafeVector(rawFrame.HipsPos);
        Vector3 deltaPos = IsCalibrated ? rawPos - ReferenceHipsPos : rawPos;
        Vector3 alignedPos = Vector3.Transform(deltaPos, yaw) * Math.Clamp(RootScale, 0f, 3f);

        var alignedBones = new Dictionary<string, Quaternion>(rawFrame.Bones.Count, StringComparer.Ordinal);
        foreach (var (slot, q) in rawFrame.Bones)
        {
            Quaternion rot = HumanoidModel.SafeNormalize(yaw * HumanoidModel.SafeNormalize(q));
            if (IsCalibrated && ApplyBoneReferenceOffsets && boneRestInverse.TryGetValue(slot, out Quaternion inv))
                rot = HumanoidModel.SafeNormalize(rot * inv);
            alignedBones[slot] = rot;
        }

        if (!rawFrame.Tracked)
        {
            ResetSmoothing();
            return new CanonicalBodyFrame
            {
                Time = rawFrame.Time,
                Tracked = false,
                Source = rawFrame.Source,
                HipsHeight = IsCalibrated ? ReferenceHipsHeight : rawFrame.HipsHeight,
                HipsPos = Vector3.Zero,
                Bones = alignedBones,
                Trackers = rawFrame.Trackers,
                FaceWeights = rawFrame.FaceWeights,
            };
        }

        float dt = lastSmoothTime >= 0 && rawFrame.Time >= lastSmoothTime
            ? (float)Math.Clamp(rawFrame.Time - lastSmoothTime, 0.0, 0.25)
            : 0f;
        lastSmoothTime = rawFrame.Time;

        if (SmoothingSeconds <= 0.0005f || !hasSmoothState || dt <= 0f)
        {
            smoothHipsPos = alignedPos;
            smoothBones.Clear();
            foreach (var (slot, rot) in alignedBones) smoothBones[slot] = rot;
            hasSmoothState = true;
        }
        else
        {
            float alpha = 1f - MathF.Exp(-dt / SmoothingSeconds);
            smoothHipsPos = Vector3.Lerp(smoothHipsPos, alignedPos, alpha);
            foreach (var (slot, targetRot) in alignedBones)
            {
                if (smoothBones.TryGetValue(slot, out Quaternion prevRot))
                    smoothBones[slot] = HumanoidModel.SafeNormalize(Quaternion.Slerp(prevRot, targetRot, alpha));
                else
                    smoothBones[slot] = targetRot;
            }
        }

        return new CanonicalBodyFrame
        {
            Time = rawFrame.Time,
            Tracked = true,
            Source = rawFrame.Source,
            HipsHeight = IsCalibrated ? ReferenceHipsHeight : rawFrame.HipsHeight,
            HipsPos = smoothHipsPos,
            Bones = new Dictionary<string, Quaternion>(smoothBones, StringComparer.Ordinal),
            Trackers = rawFrame.Trackers,
            FaceWeights = rawFrame.FaceWeights,
        };
    }
}
