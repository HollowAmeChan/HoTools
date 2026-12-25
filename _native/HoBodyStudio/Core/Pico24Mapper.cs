using System;
using System.Collections.Generic;
using System.Numerics;

namespace HoBody.Studio.Core;

/// <summary>
/// Maps PICO native 24-joint PxrBodyTrackerRole (used by XRoboToolkit & pico-bridge)
/// into canonical Unity Humanoid bone slots.
/// </summary>
public static class Pico24Mapper
{
    public static readonly string[] RoleNames =
    [
        "Pelvis",          // 0
        "LEFT_HIP",        // 1
        "RIGHT_HIP",       // 2
        "SPINE1",          // 3
        "LEFT_KNEE",       // 4
        "RIGHT_KNEE",      // 5
        "SPINE2",          // 6
        "LEFT_ANKLE",      // 7
        "RIGHT_ANKLE",     // 8
        "SPINE3",          // 9
        "LEFT_FOOT",       // 10
        "RIGHT_FOOT",      // 11
        "NECK",            // 12
        "LEFT_COLLAR",     // 13
        "RIGHT_COLLAR",    // 14
        "HEAD",            // 15
        "LEFT_SHOULDER",   // 16
        "RIGHT_SHOULDER",  // 17
        "LEFT_ELBOW",      // 18
        "RIGHT_ELBOW",     // 19
        "LEFT_WRIST",      // 20
        "RIGHT_WRIST",     // 21
        "LEFT_HAND",       // 22
        "RIGHT_HAND",      // 23
    ];

    public static readonly IReadOnlyDictionary<string, string> RoleToHumanoid =
        new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["Pelvis"] = "Hips",
            ["LEFT_HIP"] = "LeftUpperLeg",
            ["RIGHT_HIP"] = "RightUpperLeg",
            ["SPINE1"] = "Spine",
            ["LEFT_KNEE"] = "LeftLowerLeg",
            ["RIGHT_KNEE"] = "RightLowerLeg",
            ["SPINE2"] = "Chest",
            ["LEFT_ANKLE"] = "LeftFoot",
            ["RIGHT_ANKLE"] = "RightFoot",
            ["SPINE3"] = "UpperChest",
            ["LEFT_FOOT"] = "LeftToes",
            ["RIGHT_FOOT"] = "RightToes",
            ["NECK"] = "Neck",
            ["LEFT_COLLAR"] = "LeftShoulder",
            ["RIGHT_COLLAR"] = "RightShoulder",
            ["HEAD"] = "Head",
            ["LEFT_SHOULDER"] = "LeftUpperArm",
            ["RIGHT_SHOULDER"] = "RightUpperArm",
            ["LEFT_ELBOW"] = "LeftLowerArm",
            ["RIGHT_ELBOW"] = "RightLowerArm",
            ["LEFT_WRIST"] = "LeftHand",
            ["RIGHT_WRIST"] = "RightHand",
        };

    public static CanonicalBodyFrame Convert(
        double time,
        IReadOnlyDictionary<string, TrackerPose> picoJoints,
        bool isRightHandedOpenVr)
    {
        var bones = new Dictionary<string, Quaternion>(StringComparer.Ordinal);
        Vector3 hipsPos = Vector3.Zero;
        bool hasHips = false;

        foreach (var (rawKey, pose) in picoJoints)
        {
            if (!pose.Valid) continue;
            string role = rawKey;
            if (int.TryParse(rawKey, out int idx) && idx >= 0 && idx < RoleNames.Length)
                role = RoleNames[idx];
            if (!RoleToHumanoid.TryGetValue(role, out string? humanoidSlot)) continue;

            Quaternion q = isRightHandedOpenVr
                ? HumanoidModel.OpenVrToUnityRotation(pose.Rotation)
                : HumanoidModel.SafeNormalize(pose.Rotation);
            bones[humanoidSlot] = q;

            if (humanoidSlot == "Hips")
            {
                hipsPos = isRightHandedOpenVr
                    ? HumanoidModel.OpenVrToUnityPosition(pose.Position)
                    : HumanoidModel.SafeVector(pose.Position);
                hasHips = true;
            }
        }

        return new CanonicalBodyFrame
        {
            Time = time,
            Tracked = bones.Count > 0,
            Source = "pico24",
            HipsHeight = hasHips && hipsPos.Y > 0.35f ? hipsPos.Y : 0.94f,
            HipsPos = hipsPos,
            Bones = bones,
        };
    }
}
