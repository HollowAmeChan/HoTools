#!/usr/bin/env python3
"""Adapter template for PICO native 24-joint (XRoboToolkit / pico-bridge) -> HoBodyStudio.

Streams PxrBodyTrackerRole (indices 0..23) as hobody.raw mode="pico24" over UDP 21417.
Reference: https://github.com/XR-Robotics/XRoboToolkit-PC-Service-Pybind
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import time


def send_pico24_frame(sock: socket.socket, dest: tuple[str, int], body_poses, coord: str = "openvr"):
    """body_poses: sequence of 24 items, each [px, py, pz, qx, qy, qz, qw]."""
    joints = {}
    for idx, pose in enumerate(body_poses):
        if len(pose) < 7:
            continue
        joints[str(idx)] = {
            "pos": [float(pose[0]), float(pose[1]), float(pose[2])],
            "rot": [float(pose[3]), float(pose[4]), float(pose[5]), float(pose[6])],
            "valid": True,
        }
    packet = {
        "type": "hobody.raw",
        "mode": "pico24",
        "coord": coord,
        "tracked": bool(joints),
        "joints": joints,
    }
    sock.sendto(json.dumps(packet).encode("utf-8"), dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=21417)
    parser.add_argument("--hz", type=float, default=90.0)
    args = parser.parse_args()

    try:
        import xrobotoolkit_sdk as xrt
    except ImportError:
        print(
            "未检测到 xrobotoolkit_sdk。请先按 XR-Robotics/XRoboToolkit-PC-Service-Pybind 安装，"
            "或直接在你现有的 pico-bridge 脚本里调用本文件的 send_pico24_frame()。",
            file=sys.stderr,
        )
        return 1

    xrt.init()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dest = (args.host, args.port)
    interval = 1.0 / max(10.0, args.hz)
    print(f"XRoboToolkit PICO 24-Joint 已连接 -> {dest}")
    try:
        while True:
            t0 = time.perf_counter()
            if xrt.is_body_data_available():
                poses = xrt.get_body_joints_pose()
                send_pico24_frame(sock, dest, poses, coord="openvr")
            dt = time.perf_counter() - t0
            if dt < interval:
                time.sleep(interval - dt)
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
        xrt.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
