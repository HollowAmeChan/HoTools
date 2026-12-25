#!/usr/bin/env python3
"""Direct SteamVR/OpenVR -> HoBodyStudio 6-point tracker bridge (PICO Connect + Motion Trackers).

Requires: pip install openvr
Usage:
  1. Start PICO Connect + SteamVR (with PICO waist & ankle trackers enabled as Vive Trackers).
  2. Open HoBodyStudio -> select "JSON Raw (PICO24/6点 · 21417)" -> click "启动接收".
  3. Run: python steamvr_openvr_to_hobody.py
  4. Stand in T-Pose and click "3秒倒计时校准 T-Pose" in HoBodyStudio.
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import sys
import time


def mat34_to_pos_quat(m):
    """Extract position [x,y,z] and Hamilton quaternion [x,y,z,w] from OpenVR HmdMatrix34_t."""
    pos = [float(m[0][3]), float(m[1][3]), float(m[2][3])]
    m00, m01, m02 = float(m[0][0]), float(m[0][1]), float(m[0][2])
    m10, m11, m12 = float(m[1][0]), float(m[1][1]), float(m[1][2])
    m20, m21, m22 = float(m[2][0]), float(m[2][1]), float(m[2][2])
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * s
        qx = (m21 - m12) / s
        qy = (m02 - m20) / s
        qz = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        qw = (m21 - m12) / s
        qx = 0.25 * s
        qy = (m01 + m10) / s
        qz = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        qw = (m02 - m20) / s
        qx = (m01 + m10) / s
        qy = 0.25 * s
        qz = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        qw = (m10 - m01) / s
        qx = (m02 + m20) / s
        qy = (m12 + m21) / s
        qz = 0.25 * s
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    return pos, [qx / norm, qy / norm, qz / norm, qw / norm]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=21417)
    parser.add_argument("--hz", type=float, default=90.0)
    args = parser.parse_args()

    try:
        import openvr
    except ImportError:
        print("缺少 openvr 包，请先安装：pip install openvr", file=sys.stderr)
        return 1

    vr = openvr.init(openvr.VRApplication_Background)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dest = (args.host, args.port)
    interval = 1.0 / max(10.0, args.hz)
    print(f"SteamVR OpenVR 已连接 -> 推送至 {dest} ({args.hz:.0f} Hz)，按 Ctrl+C 退出")

    try:
        while True:
            t0 = time.perf_counter()
            poses = vr.getDeviceToAbsoluteTrackingPose(
                openvr.TrackingUniverseStanding, 0.0, openvr.k_unMaxTrackedDeviceCount
            )
            trackers = {}
            generic = []

            for i in range(openvr.k_unMaxTrackedDeviceCount):
                p = poses[i]
                if not p.bDeviceIsConnected or not p.bPoseIsValid:
                    continue
                cls = vr.getTrackedDeviceClass(i)
                pos, rot = mat34_to_pos_quat(p.mDeviceToAbsoluteTracking)
                if cls == openvr.TrackedDeviceClass_HMD:
                    trackers["hmd"] = {"pos": pos, "rot": rot, "valid": True}
                elif cls == openvr.TrackedDeviceClass_Controller:
                    role = vr.getControllerRoleForTrackedDeviceIndex(i)
                    if role == openvr.TrackedControllerRole_LeftHand:
                        trackers["left_hand"] = {"pos": pos, "rot": rot, "valid": True}
                    elif role == openvr.TrackedControllerRole_RightHand:
                        trackers["right_hand"] = {"pos": pos, "rot": rot, "valid": True}
                elif cls == openvr.TrackedDeviceClass_GenericTracker:
                    generic.append((i, pos, rot))

            # Auto-assign Waist (highest) and Left/Right Feet (lower two by X)
            if len(generic) == 1:
                trackers["waist"] = {"pos": generic[0][1], "rot": generic[0][2], "valid": True}
            elif len(generic) == 2:
                generic.sort(key=lambda item: item[1][0])
                trackers["left_foot"] = {"pos": generic[0][1], "rot": generic[0][2], "valid": True}
                trackers["right_foot"] = {"pos": generic[1][1], "rot": generic[1][2], "valid": True}
            elif len(generic) >= 3:
                generic.sort(key=lambda item: item[1][1], reverse=True)
                trackers["waist"] = {"pos": generic[0][1], "rot": generic[0][2], "valid": True}
                feet = sorted(generic[1:3], key=lambda item: item[1][0])
                trackers["left_foot"] = {"pos": feet[0][1], "rot": feet[0][2], "valid": True}
                trackers["right_foot"] = {"pos": feet[1][1], "rot": feet[1][2], "valid": True}

            packet = {
                "type": "hobody.raw",
                "mode": "trackers6",
                "coord": "openvr",
                "tracked": bool(trackers),
                "trackers": trackers,
            }
            sock.sendto(json.dumps(packet).encode("utf-8"), dest)

            dt = time.perf_counter() - t0
            if dt < interval:
                time.sleep(interval - dt)
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
        openvr.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
