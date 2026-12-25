using System;
using System.Collections.Generic;
using System.Numerics;

namespace HoBody.Studio.Core;

/// <summary>
/// Canonical Unity Humanoid bone schema matching HoTools' HumanoidMappingExporter.
/// All internal poses use Unity's anatomical frame: +X Right, +Y Up, +Z Forward.
/// </summary>
public static class HumanoidModel
{
    public static readonly string[] CoreOrder =
    [
        "Hips",
        "Spine", "Chest", "UpperChest", "Neck", "Head",
        "LeftShoulder", "LeftUpperArm", "LeftLowerArm", "LeftHand",
        "RightShoulder", "RightUpperArm", "RightLowerArm", "RightHand",
        "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "LeftToes",
        "RightUpperLeg", "RightLowerLeg", "RightFoot", "RightToes",
    ];

    public static readonly string[] FingerOrder;
    public static readonly string[] CanonicalOrder;
    public static readonly IReadOnlyDictionary<string, string> ParentOf;
    public static readonly IReadOnlyDictionary<string, string> AliasToCanonical;

    /// <summary>
    /// Normalized rest bone positions (meters) for the 2D stick-figure preview viewport.
    /// Unity frame: +X right, +Y up, +Z forward.
    /// </summary>
    public static readonly IReadOnlyDictionary<string, Vector3> PreviewRestOffsets =
        new Dictionary<string, Vector3>(StringComparer.Ordinal)
        {
            ["Hips"] = new(0f, 0.94f, 0f),
            ["Spine"] = new(0f, 0.12f, 0f),
            ["Chest"] = new(0f, 0.15f, 0f),
            ["UpperChest"] = new(0f, 0.14f, 0f),
            ["Neck"] = new(0f, 0.12f, 0f),
            ["Head"] = new(0f, 0.10f, 0f),
            ["LeftShoulder"] = new(-0.07f, 0.08f, 0f),
            ["LeftUpperArm"] = new(-0.11f, 0f, 0f),
            ["LeftLowerArm"] = new(-0.27f, 0f, 0f),
            ["LeftHand"] = new(-0.25f, 0f, 0f),
            ["RightShoulder"] = new(0.07f, 0.08f, 0f),
            ["RightUpperArm"] = new(0.11f, 0f, 0f),
            ["RightLowerArm"] = new(0.27f, 0f, 0f),
            ["RightHand"] = new(0.25f, 0f, 0f),
            ["LeftUpperLeg"] = new(-0.10f, -0.04f, 0f),
            ["LeftLowerLeg"] = new(0f, -0.42f, 0f),
            ["LeftFoot"] = new(0f, -0.41f, 0f),
            ["LeftToes"] = new(0f, -0.07f, 0.12f),
            ["RightUpperLeg"] = new(0.10f, -0.04f, 0f),
            ["RightLowerLeg"] = new(0f, -0.42f, 0f),
            ["RightFoot"] = new(0f, -0.41f, 0f),
            ["RightToes"] = new(0f, -0.07f, 0.12f),
        };

    static HumanoidModel()
    {
        var fingers = new List<string>();
        var parents = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["Spine"] = "Hips",
            ["Chest"] = "Spine",
            ["UpperChest"] = "Chest",
            ["Neck"] = "UpperChest",
            ["Head"] = "Neck",
            ["LeftShoulder"] = "UpperChest",
            ["LeftUpperArm"] = "LeftShoulder",
            ["LeftLowerArm"] = "LeftUpperArm",
            ["LeftHand"] = "LeftLowerArm",
            ["RightShoulder"] = "UpperChest",
            ["RightUpperArm"] = "RightShoulder",
            ["RightLowerArm"] = "RightUpperArm",
            ["RightHand"] = "RightLowerArm",
            ["LeftUpperLeg"] = "Hips",
            ["LeftLowerLeg"] = "LeftUpperLeg",
            ["LeftFoot"] = "LeftLowerLeg",
            ["LeftToes"] = "LeftFoot",
            ["RightUpperLeg"] = "Hips",
            ["RightLowerLeg"] = "RightUpperLeg",
            ["RightFoot"] = "RightLowerLeg",
            ["RightToes"] = "RightFoot",
        };

        string[] sides = ["Left", "Right"];
        string[] fingerNames = ["Thumb", "Index", "Middle", "Ring", "Little"];
        string[] segments = ["Proximal", "Intermediate", "Distal"];
        foreach (string side in sides)
        {
            foreach (string finger in fingerNames)
            {
                string prev = side + "Hand";
                foreach (string seg in segments)
                {
                    string slot = $"{side} {finger} {seg}";
                    fingers.Add(slot);
                    parents[slot] = prev;
                    prev = slot;
                }
            }
        }

        FingerOrder = fingers.ToArray();
        CanonicalOrder = [.. CoreOrder, .. FingerOrder];
        ParentOf = parents;

        var aliases = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (string slot in CanonicalOrder)
        {
            aliases[slot] = slot;
            aliases[NormalizeKey(slot)] = slot;
        }
        // Common VMC / HumanBodyBones compact finger names (e.g. LeftIndexProximal)
        foreach (string side in sides)
        {
            foreach (string finger in fingerNames)
            {
                foreach (string seg in segments)
                {
                    string canonical = $"{side} {finger} {seg}";
                    aliases[$"{side}{finger}{seg}"] = canonical;
                    aliases[$"{finger.ToLowerInvariant()}_{seg.ToLowerInvariant()}.{(side == "Left" ? "L" : "R")}"] = canonical;
                }
            }
        }
        // HoTools dotted labels
        aliases["hips"] = "Hips";
        aliases["pelvis"] = "Hips";
        aliases["spine"] = "Spine";
        aliases["chest"] = "Chest";
        aliases["upper_chest"] = "UpperChest";
        aliases["neck"] = "Neck";
        aliases["head"] = "Head";
        foreach (var (side, dot) in new[] { ("Left", ".L"), ("Right", ".R") })
        {
            aliases["shoulder" + dot] = side + "Shoulder";
            aliases["upper_arm" + dot] = side + "UpperArm";
            aliases["lower_arm" + dot] = side + "LowerArm";
            aliases["hand" + dot] = side + "Hand";
            aliases["upper_leg" + dot] = side + "UpperLeg";
            aliases["lower_leg" + dot] = side + "LowerLeg";
            aliases["foot" + dot] = side + "Foot";
            aliases["toes" + dot] = side + "Toes";
        }
        AliasToCanonical = aliases;
    }

    public static string NormalizeKey(string name)
    {
        if (string.IsNullOrWhiteSpace(name)) return string.Empty;
        Span<char> buf = stackalloc char[name.Length];
        int len = 0;
        foreach (char c in name)
        {
            if (char.IsLetterOrDigit(c)) buf[len++] = char.ToLowerInvariant(c);
        }
        return new string(buf[..len]);
    }

    public static bool TryCanonicalize(string rawName, out string canonical)
    {
        if (string.IsNullOrWhiteSpace(rawName))
        {
            canonical = string.Empty;
            return false;
        }
        if (AliasToCanonical.TryGetValue(rawName.Trim(), out canonical!))
            return true;
        return AliasToCanonical.TryGetValue(NormalizeKey(rawName), out canonical!);
    }

    public static Quaternion SafeNormalize(Quaternion q)
    {
        float lenSq = q.LengthSquared();
        if (!float.IsFinite(lenSq) || lenSq < 1e-12f)
            return Quaternion.Identity;
        q = Quaternion.Normalize(q);
        return q.W < 0f ? new Quaternion(-q.X, -q.Y, -q.Z, -q.W) : q;
    }

    public static Vector3 SafeVector(Vector3 v) =>
        float.IsFinite(v.X) && float.IsFinite(v.Y) && float.IsFinite(v.Z) ? v : Vector3.Zero;

    /// <summary>
    /// Convert OpenVR / SteamVR right-handed (+X right, +Y up, -Z forward) pose
    /// into Unity left-handed (+X right, +Y up, +Z forward) space.
    /// </summary>
    public static Vector3 OpenVrToUnityPosition(Vector3 p) => new(p.X, p.Y, -p.Z);

    public static Quaternion OpenVrToUnityRotation(Quaternion q) =>
        SafeNormalize(new Quaternion(-q.X, -q.Y, q.Z, q.W));

    /// <summary>
    /// Shortest-arc quaternion rotating unit vector 'from' to 'to'.
    /// </summary>
    public static Quaternion FromToRotation(Vector3 from, Vector3 to)
    {
        float fLen = from.Length();
        float tLen = to.Length();
        if (fLen < 1e-6f || tLen < 1e-6f) return Quaternion.Identity;
        Vector3 a = from / fLen;
        Vector3 b = to / tLen;
        float dot = Math.Clamp(Vector3.Dot(a, b), -1f, 1f);
        if (dot > 0.999999f) return Quaternion.Identity;
        if (dot < -0.999999f)
        {
            Vector3 ortho = MathF.Abs(a.X) < 0.9f ? Vector3.UnitX : Vector3.UnitY;
            Vector3 axis = Vector3.Normalize(Vector3.Cross(a, ortho));
            return new Quaternion(axis.X, axis.Y, axis.Z, 0f);
        }
        Vector3 cross = Vector3.Cross(a, b);
        return SafeNormalize(new Quaternion(cross.X, cross.Y, cross.Z, 1f + dot));
    }

    /// <summary>
    /// Construct a rotation whose rotated +Z aligns with forward and +Y aligns near up.
    /// </summary>
    public static Quaternion LookRotation(Vector3 forward, Vector3 up)
    {
        if (forward.LengthSquared() < 1e-10f) return Quaternion.Identity;
        Vector3 z = Vector3.Normalize(forward);
        Vector3 x = Vector3.Cross(up, z);
        if (x.LengthSquared() < 1e-10f)
        {
            Vector3 alt = MathF.Abs(z.Y) < 0.9f ? Vector3.UnitY : Vector3.UnitX;
            x = Vector3.Cross(alt, z);
        }
        x = Vector3.Normalize(x);
        Vector3 y = Vector3.Normalize(Vector3.Cross(z, x));
        // Row-major Matrix4x4 in System.Numerics stores basis vectors as rows for row-vectors,
        // whereas Quaternion.CreateFromRotationMatrix expects transposed column basis for q*v*q^-1.
        // We build via exact column matrix entries:
        return FromBasisColumns(x, y, z);
    }

    /// <summary>
    /// Quaternion q such that q * UnitX = x, q * UnitY = y, q * UnitZ = z.
    /// Verified against Hamilton multiplication q * v * conj(q).
    /// </summary>
    public static Quaternion FromBasisColumns(Vector3 x, Vector3 y, Vector3 z)
    {
        float m00 = x.X, m01 = y.X, m02 = z.X;
        float m10 = x.Y, m11 = y.Y, m12 = z.Y;
        float m20 = x.Z, m21 = y.Z, m22 = z.Z;
        float trace = m00 + m11 + m22;
        Quaternion q;
        if (trace > 0f)
        {
            float s = MathF.Sqrt(trace + 1f) * 2f;
            q = new Quaternion((m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25f * s);
        }
        else if (m00 > m11 && m00 > m22)
        {
            float s = MathF.Sqrt(1f + m00 - m11 - m22) * 2f;
            q = new Quaternion(0.25f * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s);
        }
        else if (m11 > m22)
        {
            float s = MathF.Sqrt(1f + m11 - m00 - m22) * 2f;
            q = new Quaternion((m01 + m10) / s, 0.25f * s, (m12 + m21) / s, (m02 - m20) / s);
        }
        else
        {
            float s = MathF.Sqrt(1f + m22 - m00 - m11) * 2f;
            q = new Quaternion((m02 + m20) / s, (m12 + m21) / s, 0.25f * s, (m10 - m01) / s);
        }
        return SafeNormalize(q);
    }

    /// <summary>
    /// Extract yaw angle (radians) around +Y from a Unity quaternion.
    /// </summary>
    public static float ExtractYawRadians(Quaternion q)
    {
        Vector3 fwd = Vector3.Transform(Vector3.UnitZ, SafeNormalize(q));
        fwd.Y = 0f;
        if (fwd.LengthSquared() < 1e-8f) return 0f;
        return MathF.Atan2(fwd.X, fwd.Z);
    }

    /// <summary>
    /// Convert a Unity quaternion to approximate degrees (Pitch X, Yaw Y, Roll Z) for UI readout.
    /// </summary>
    public static (float pitch, float yaw, float roll) ToEulerDegrees(Quaternion q)
    {
        q = SafeNormalize(q);
        float sinp = 2f * (q.W * q.X - q.Y * q.Z);
        float pitch = MathF.Abs(sinp) >= 1f ? MathF.CopySign(MathF.PI * 0.5f, sinp) : MathF.Asin(sinp);
        float yaw = MathF.Atan2(2f * (q.W * q.Y + q.Z * q.X), 1f - 2f * (q.X * q.X + q.Y * q.Y));
        float roll = MathF.Atan2(2f * (q.W * q.Z + q.X * q.Y), 1f - 2f * (q.X * q.X + q.Z * q.Z));
        const float r2d = 180f / MathF.PI;
        return (pitch * r2d, yaw * r2d, roll * r2d);
    }

    /// <summary>
    /// Compose VMC local bone rotations into canonical Unity world-space T-Pose delta rotations.
    /// </summary>
    public static Dictionary<string, Quaternion> ComposeLocalToWorldDeltas(
        Quaternion rootRotation,
        IReadOnlyDictionary<string, Quaternion> localBones)
    {
        var world = new Dictionary<string, Quaternion>(StringComparer.Ordinal);
        Quaternion root = SafeNormalize(rootRotation);
        foreach (string slot in CanonicalOrder)
        {
            bool hasLocal = localBones.TryGetValue(slot, out Quaternion local);
            Quaternion qLocal = hasLocal ? SafeNormalize(local) : Quaternion.Identity;
            Quaternion parentWorld = root;
            if (ParentOf.TryGetValue(slot, out string? parent))
            {
                string? cursor = parent;
                while (cursor != null)
                {
                    if (world.TryGetValue(cursor, out Quaternion foundParent))
                    {
                        parentWorld = foundParent;
                        break;
                    }
                    ParentOf.TryGetValue(cursor, out cursor);
                }
            }
            if (hasLocal || slot == "Hips" || world.Count > 0 && Array.IndexOf(CoreOrder, slot) >= 0)
            {
                // Preserve full chain continuity even if intermediate spine/chest bones are omitted.
                world[slot] = SafeNormalize(parentWorld * qLocal);
            }
        }
        return world;
    }

    /// <summary>
    /// Compute preview joint 3D positions in Unity standing space from world delta rotations + hips displacement.
    /// </summary>
    public static Dictionary<string, Vector3> ComputePreviewJointPositions(
        Vector3 hipsDisplacement,
        float hipsHeight,
        IReadOnlyDictionary<string, Quaternion> worldDeltas)
    {
        float scale = hipsHeight > 0.2f ? hipsHeight / 0.94f : 1f;
        var positions = new Dictionary<string, Vector3>(StringComparer.Ordinal);
        Vector3 hipsRest = PreviewRestOffsets["Hips"] * scale;
        positions["Hips"] = hipsRest + hipsDisplacement;

        foreach (string slot in CoreOrder)
        {
            if (slot == "Hips") continue;
            if (!ParentOf.TryGetValue(slot, out string? parent)) continue;
            if (!positions.TryGetValue(parent, out Vector3 parentPos)) continue;
            if (!PreviewRestOffsets.TryGetValue(slot, out Vector3 restOffset)) continue;
            Quaternion parentRot = worldDeltas.TryGetValue(parent, out Quaternion pr)
                ? SafeNormalize(pr)
                : Quaternion.Identity;
            positions[slot] = parentPos + Vector3.Transform(restOffset * scale, parentRot);
        }

        // Terminal head-top / fingertip preview helper points
        if (positions.TryGetValue("Head", out Vector3 headPos))
        {
            Quaternion headRot = worldDeltas.TryGetValue("Head", out Quaternion hr) ? hr : Quaternion.Identity;
            positions["_HeadTop"] = headPos + Vector3.Transform(new Vector3(0f, 0.14f * scale, 0f), headRot);
            positions["_HeadNose"] = headPos + Vector3.Transform(new Vector3(0f, 0.04f * scale, 0.11f * scale), headRot);
        }
        return positions;
    }
}

public sealed record TrackerPose(Vector3 Position, Quaternion Rotation, bool Valid);

public sealed class CanonicalBodyFrame
{
    public double Time { get; init; }
    public bool Tracked { get; init; }
    public string Source { get; init; } = "none";
    public float HipsHeight { get; init; } = 0.94f;
    public Vector3 HipsPos { get; init; }
    public Dictionary<string, Quaternion> Bones { get; init; } = new(StringComparer.Ordinal);
    public Dictionary<string, TrackerPose> Trackers { get; init; } = new(StringComparer.Ordinal);
    public Dictionary<string, float>? FaceWeights { get; init; }
}
