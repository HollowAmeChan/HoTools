using System;
using System.Collections.Generic;
using System.Numerics;

namespace HoBody.Studio.Core;

/// <summary>
/// Analytic 6-point VR Full-Body Tracking solver (Head + L/R Hands + Waist + L/R Feet).
/// Designed for PICO 4 Pro + Controllers + PICO Motion Trackers (Waist + Ankles).
/// Outputs canonical Unity world-space T-Pose delta rotations.
/// </summary>
public sealed class SixPointFbtSolver
{
    public bool IsCalibrated { get; private set; }
    public float HipsHeight { get; private set; } = 0.94f;
    public float TorsoHeight { get; private set; } = 0.56f;
    public float ShoulderHalfWidth { get; private set; } = 0.18f;
    public float HipHalfWidth { get; private set; } = 0.10f;
    public float UpperArmLength { get; private set; } = 0.28f;
    public float LowerArmLength { get; private set; } = 0.26f;
    public float UpperLegLength { get; private set; } = 0.44f;
    public float LowerLegLength { get; private set; } = 0.43f;

    private Vector3 refHipsPos = new(0f, 0.94f, 0f);
    private Quaternion roomYawInv = Quaternion.Identity;
    private readonly Dictionary<string, Quaternion> mountOffsets = new(StringComparer.Ordinal);
    private Vector3 headToNeckOffset = new(0f, -0.10f, -0.04f);

    public void Reset()
    {
        IsCalibrated = false;
        roomYawInv = Quaternion.Identity;
        mountOffsets.Clear();
    }

    public void CalibrateTPose(IReadOnlyDictionary<string, TrackerPose> trackers)
    {
        mountOffsets.Clear();
        bool hasHmd = trackers.TryGetValue("hmd", out TrackerPose? hmd) && hmd.Valid;
        bool hasWaist = trackers.TryGetValue("waist", out TrackerPose? waist) && waist.Valid;
        bool hasLH = trackers.TryGetValue("left_hand", out TrackerPose? lh) && lh.Valid;
        bool hasRH = trackers.TryGetValue("right_hand", out TrackerPose? rh) && rh.Valid;
        bool hasLF = trackers.TryGetValue("left_foot", out TrackerPose? lf) && lf.Valid;
        bool hasRF = trackers.TryGetValue("right_foot", out TrackerPose? rf) && rf.Valid;

        // Establish room forward (+Z) from HMD (or waist) yaw at T-Pose.
        float yaw = hasHmd ? HumanoidModel.ExtractYawRadians(hmd!.Rotation)
            : hasWaist ? HumanoidModel.ExtractYawRadians(waist!.Rotation)
            : 0f;
        roomYawInv = HumanoidModel.SafeNormalize(Quaternion.CreateFromAxisAngle(Vector3.UnitY, -yaw));

        foreach (var (key, pose) in trackers)
        {
            if (!pose.Valid) continue;
            Quaternion aligned = HumanoidModel.SafeNormalize(roomYawInv * HumanoidModel.SafeNormalize(pose.Rotation));
            mountOffsets[key] = Quaternion.Inverse(aligned);
        }

        Vector3 headPos = hasHmd ? Vector3.Transform(hmd!.Position, roomYawInv) : new(0f, 1.60f, 0f);
        float floorY = 0f;
        if (hasLF && hasRF) floorY = MathF.Min(lf!.Position.Y, rf!.Position.Y) - 0.08f;
        else if (hasLF) floorY = lf!.Position.Y - 0.08f;
        else if (hasRF) floorY = rf!.Position.Y - 0.08f;
        floorY = Math.Clamp(floorY, -0.2f, 0.3f);

        Vector3 hipsPos = hasWaist
            ? Vector3.Transform(waist!.Position, roomYawInv)
            : new Vector3(headPos.X, floorY + (headPos.Y - floorY) * 0.56f, headPos.Z);
        refHipsPos = hipsPos;

        float totalHeight = Math.Clamp(headPos.Y - floorY, 1.1f, 2.2f);
        HipsHeight = Math.Clamp(hipsPos.Y - floorY, 0.55f, 1.35f);
        TorsoHeight = Math.Clamp((headPos.Y - 0.12f) - hipsPos.Y, 0.35f, 0.85f);
        ShoulderHalfWidth = Math.Clamp(totalHeight * 0.11f, 0.12f, 0.25f);
        HipHalfWidth = Math.Clamp(totalHeight * 0.06f, 0.07f, 0.15f);

        if (hasLH && hasRH)
        {
            Vector3 lhp = Vector3.Transform(lh!.Position, roomYawInv);
            Vector3 rhp = Vector3.Transform(rh!.Position, roomYawInv);
            float armSpan = Vector3.Distance(lhp, rhp);
            float singleArm = Math.Clamp((armSpan * 0.5f) - ShoulderHalfWidth, 0.38f, 0.85f);
            UpperArmLength = singleArm * 0.52f;
            LowerArmLength = singleArm * 0.48f;
        }
        else
        {
            UpperArmLength = totalHeight * 0.17f;
            LowerArmLength = totalHeight * 0.16f;
        }

        float legTotal = Math.Clamp(HipsHeight - 0.07f, 0.55f, 1.25f);
        if (hasLF && hasRF)
        {
            Vector3 lfp = Vector3.Transform(lf!.Position, roomYawInv);
            Vector3 rfp = Vector3.Transform(rf!.Position, roomYawInv);
            float avgLeg = 0.5f * ((hipsPos.Y - lfp.Y) + (hipsPos.Y - rfp.Y));
            if (avgLeg > 0.45f && avgLeg < 1.3f) legTotal = avgLeg;
        }
        UpperLegLength = legTotal * 0.51f;
        LowerLegLength = legTotal * 0.49f;
        headToNeckOffset = new Vector3(0f, -0.10f * (totalHeight / 1.65f), -0.03f);
        IsCalibrated = true;
    }

    public CanonicalBodyFrame Solve(double time, IReadOnlyDictionary<string, TrackerPose> trackers, string sourceName)
    {
        bool hasHmd = trackers.TryGetValue("hmd", out TrackerPose? hmd) && hmd.Valid;
        bool hasWaist = trackers.TryGetValue("waist", out TrackerPose? waist) && waist.Valid;
        bool hasLH = trackers.TryGetValue("left_hand", out TrackerPose? lh) && lh.Valid;
        bool hasRH = trackers.TryGetValue("right_hand", out TrackerPose? rh) && rh.Valid;
        bool hasLF = trackers.TryGetValue("left_foot", out TrackerPose? lf) && lf.Valid;
        bool hasRF = trackers.TryGetValue("right_foot", out TrackerPose? rf) && rf.Valid;

        if (!hasHmd && !hasWaist)
        {
            return new CanonicalBodyFrame
            {
                Time = time,
                Tracked = false,
                Source = sourceName,
                HipsHeight = HipsHeight,
                Trackers = new Dictionary<string, TrackerPose>(trackers, StringComparer.Ordinal),
            };
        }

        if (!IsCalibrated) CalibrateTPose(trackers);

        Quaternion GetAlignedRot(string key, TrackerPose pose)
        {
            Quaternion r = HumanoidModel.SafeNormalize(roomYawInv * HumanoidModel.SafeNormalize(pose.Rotation));
            if (mountOffsets.TryGetValue(key, out Quaternion offset))
                r = HumanoidModel.SafeNormalize(r * offset);
            return r;
        }

        Vector3 GetAlignedPos(TrackerPose pose) => Vector3.Transform(HumanoidModel.SafeVector(pose.Position), roomYawInv);

        Quaternion headRot = hasHmd ? GetAlignedRot("hmd", hmd!) : Quaternion.Identity;
        Vector3 headPos = hasHmd ? GetAlignedPos(hmd!) : refHipsPos + new Vector3(0f, TorsoHeight + 0.12f, 0f);
        Vector3 neckPos = headPos + Vector3.Transform(headToNeckOffset, headRot);

        Quaternion hipsRot;
        Vector3 hipsPos;
        if (hasWaist)
        {
            hipsRot = GetAlignedRot("waist", waist!);
            hipsPos = GetAlignedPos(waist!);
        }
        else
        {
            float headYaw = HumanoidModel.ExtractYawRadians(headRot);
            hipsRot = HumanoidModel.SafeNormalize(Quaternion.CreateFromAxisAngle(Vector3.UnitY, headYaw));
            hipsPos = neckPos - new Vector3(0f, TorsoHeight, 0f);
        }

        // Spine chain from Hips -> Neck with smooth orientation blend
        Vector3 torsoVec = neckPos - hipsPos;
        if (torsoVec.LengthSquared() < 1e-4f) torsoVec = Vector3.UnitY * TorsoHeight;
        Vector3 hipsFwd = Vector3.Transform(Vector3.UnitZ, hipsRot);
        Vector3 headFwd = Vector3.Transform(Vector3.UnitZ, headRot);
        Vector3 chestFwd = Vector3.Normalize(hipsFwd * 0.45f + headFwd * 0.55f);
        Quaternion torsoAlign = HumanoidModel.FromToRotation(Vector3.UnitY, Vector3.Normalize(torsoVec));
        Quaternion upperChestRot = HumanoidModel.SafeNormalize(torsoAlign * Quaternion.Slerp(hipsRot, headRot, 0.55f));
        // Align chest yaw slightly toward blended forward without unnatural twist
        Vector3 curFwd = Vector3.Transform(Vector3.UnitZ, upperChestRot);
        Vector3 spineAxis = Vector3.Normalize(torsoVec);
        Vector3 pCur = curFwd - spineAxis * Vector3.Dot(curFwd, spineAxis);
        Vector3 pDst = chestFwd - spineAxis * Vector3.Dot(chestFwd, spineAxis);
        if (pCur.LengthSquared() > 1e-5f && pDst.LengthSquared() > 1e-5f)
        {
            Quaternion twistFix = HumanoidModel.FromToRotation(pCur, pDst);
            upperChestRot = HumanoidModel.SafeNormalize(Quaternion.Slerp(Quaternion.Identity, twistFix, 0.5f) * upperChestRot);
        }

        Quaternion spineRot = HumanoidModel.SafeNormalize(Quaternion.Slerp(hipsRot, upperChestRot, 0.35f));
        Quaternion chestRot = HumanoidModel.SafeNormalize(Quaternion.Slerp(hipsRot, upperChestRot, 0.70f));
        Quaternion neckRot = HumanoidModel.SafeNormalize(Quaternion.Slerp(upperChestRot, headRot, 0.55f));

        var bones = new Dictionary<string, Quaternion>(StringComparer.Ordinal)
        {
            ["Hips"] = hipsRot,
            ["Spine"] = spineRot,
            ["Chest"] = chestRot,
            ["UpperChest"] = upperChestRot,
            ["Neck"] = neckRot,
            ["Head"] = headRot,
            ["LeftShoulder"] = upperChestRot,
            ["RightShoulder"] = upperChestRot,
        };

        // Arms (Two-bone analytic IK)
        Vector3 shoulderCenter = hipsPos + Vector3.Transform(new Vector3(0f, TorsoHeight * 0.90f, 0f), upperChestRot);
        if (hasLH)
        {
            Vector3 lShoulder = shoulderCenter + Vector3.Transform(new Vector3(-ShoulderHalfWidth, 0f, 0f), upperChestRot);
            Vector3 lHandPos = GetAlignedPos(lh!);
            Quaternion lHandRot = GetAlignedRot("left_hand", lh!);
            Vector3 poleHint = Vector3.Transform(new Vector3(-0.35f, -0.55f, -0.75f), upperChestRot);
            var (uRot, lRot) = SolveTwoBoneLimb(lShoulder, lHandPos, UpperArmLength, LowerArmLength,
                -Vector3.UnitX, poleHint, Vector3.Transform(Vector3.UnitY, upperChestRot));
            bones["LeftUpperArm"] = uRot;
            bones["LeftLowerArm"] = lRot;
            bones["LeftHand"] = lHandRot;
        }
        if (hasRH)
        {
            Vector3 rShoulder = shoulderCenter + Vector3.Transform(new Vector3(ShoulderHalfWidth, 0f, 0f), upperChestRot);
            Vector3 rHandPos = GetAlignedPos(rh!);
            Quaternion rHandRot = GetAlignedRot("right_hand", rh!);
            Vector3 poleHint = Vector3.Transform(new Vector3(0.35f, -0.55f, -0.75f), upperChestRot);
            var (uRot, lRot) = SolveTwoBoneLimb(rShoulder, rHandPos, UpperArmLength, LowerArmLength,
                Vector3.UnitX, poleHint, Vector3.Transform(Vector3.UnitY, upperChestRot));
            bones["RightUpperArm"] = uRot;
            bones["RightLowerArm"] = lRot;
            bones["RightHand"] = rHandRot;
        }

        // Legs (Two-bone analytic IK)
        if (hasLF)
        {
            Vector3 lHip = hipsPos + Vector3.Transform(new Vector3(-HipHalfWidth, -0.04f, 0f), hipsRot);
            Vector3 lFootPos = GetAlignedPos(lf!);
            Quaternion lFootRot = GetAlignedRot("left_foot", lf!);
            Vector3 kneePole = Vector3.Transform(Vector3.UnitZ, hipsRot) * 0.45f
                + Vector3.Transform(Vector3.UnitZ, lFootRot) * 0.55f;
            var (uRot, lRot) = SolveTwoBoneLimb(lHip, lFootPos, UpperLegLength, LowerLegLength,
                -Vector3.UnitY, kneePole, Vector3.Transform(Vector3.UnitZ, hipsRot));
            bones["LeftUpperLeg"] = uRot;
            bones["LeftLowerLeg"] = lRot;
            bones["LeftFoot"] = lFootRot;
            bones["LeftToes"] = lFootRot;
        }
        if (hasRF)
        {
            Vector3 rHip = hipsPos + Vector3.Transform(new Vector3(HipHalfWidth, -0.04f, 0f), hipsRot);
            Vector3 rFootPos = GetAlignedPos(rf!);
            Quaternion rFootRot = GetAlignedRot("right_foot", rf!);
            Vector3 kneePole = Vector3.Transform(Vector3.UnitZ, hipsRot) * 0.45f
                + Vector3.Transform(Vector3.UnitZ, rFootRot) * 0.55f;
            var (uRot, lRot) = SolveTwoBoneLimb(rHip, rFootPos, UpperLegLength, LowerLegLength,
                -Vector3.UnitY, kneePole, Vector3.Transform(Vector3.UnitZ, hipsRot));
            bones["RightUpperLeg"] = uRot;
            bones["RightLowerLeg"] = lRot;
            bones["RightFoot"] = rFootRot;
            bones["RightToes"] = rFootRot;
        }

        return new CanonicalBodyFrame
        {
            Time = time,
            Tracked = true,
            Source = sourceName,
            HipsHeight = HipsHeight,
            HipsPos = hipsPos - refHipsPos,
            Bones = bones,
            Trackers = new Dictionary<string, TrackerPose>(trackers, StringComparer.Ordinal),
        };
    }

    /// <summary>
    /// Analytic 2-bone IK returning world-space T-Pose delta rotations for upper & lower limb segments.
    /// restDir is the bone direction in canonical Unity T-Pose (-X left arm, +X right arm, -Y legs).
    /// </summary>
    public static (Quaternion upper, Quaternion lower) SolveTwoBoneLimb(
        Vector3 rootPos,
        Vector3 targetPos,
        float len1,
        float len2,
        Vector3 restDir,
        Vector3 poleDir,
        Vector3 fallbackHint)
    {
        Vector3 toTarget = targetPos - rootPos;
        float dist = toTarget.Length();
        if (dist < 1e-5f) return (Quaternion.Identity, Quaternion.Identity);

        float minDist = MathF.Abs(len1 - len2) + 0.01f;
        float maxDist = (len1 + len2) - 0.002f;
        float clampedDist = Math.Clamp(dist, minDist, maxDist);
        Vector3 axisDir = toTarget / dist;

        // Project pole direction orthogonal to root->target axis
        Vector3 bend = poleDir - axisDir * Vector3.Dot(poleDir, axisDir);
        if (bend.LengthSquared() < 1e-6f)
            bend = fallbackHint - axisDir * Vector3.Dot(fallbackHint, axisDir);
        if (bend.LengthSquared() < 1e-6f)
        {
            Vector3 ortho = MathF.Abs(axisDir.Y) < 0.9f ? Vector3.UnitY : Vector3.UnitX;
            bend = Vector3.Cross(axisDir, ortho);
        }
        bend = Vector3.Normalize(bend);

        // Law of cosines for shoulder/hip angle
        float cosA = Math.Clamp((len1 * len1 + clampedDist * clampedDist - len2 * len2) / (2f * len1 * clampedDist), -1f, 1f);
        float sinA = MathF.Sqrt(MathF.Max(0f, 1f - cosA * cosA));
        Vector3 midPos = rootPos + axisDir * (len1 * cosA) + bend * (len1 * sinA);

        Vector3 upperDir = Vector3.Normalize(midPos - rootPos);
        Vector3 lowerDir = Vector3.Normalize(targetPos - midPos);

        // Build twist-stabilized delta rotation from canonical T-Pose restDir
        Quaternion upper = BuildLimbDelta(restDir, upperDir, bend);
        Quaternion lower = BuildLimbDelta(restDir, lowerDir, bend);
        return (upper, lower);
    }

    private static Quaternion BuildLimbDelta(Vector3 restDir, Vector3 curDir, Vector3 bendNormalHint)
    {
        Quaternion swing = HumanoidModel.FromToRotation(restDir, curDir);
        // Keep secondary axis smoothly aligned with the limb bend plane
        Vector3 restSecondary = MathF.Abs(restDir.Y) > 0.9f ? Vector3.UnitZ : -Vector3.UnitZ;
        Vector3 curSecondary = Vector3.Transform(restSecondary, swing);
        Vector3 pCur = curSecondary - curDir * Vector3.Dot(curSecondary, curDir);
        Vector3 pDst = bendNormalHint - curDir * Vector3.Dot(bendNormalHint, curDir);
        if (pCur.LengthSquared() > 1e-6f && pDst.LengthSquared() > 1e-6f)
        {
            Quaternion twist = HumanoidModel.FromToRotation(pCur, pDst);
            return HumanoidModel.SafeNormalize(twist * swing);
        }
        return HumanoidModel.SafeNormalize(swing);
    }
}
