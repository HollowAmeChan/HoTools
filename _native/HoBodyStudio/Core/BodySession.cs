using System;
using System.Collections.Generic;
using System.Diagnostics;
using HoBody.Studio.Transport;

namespace HoBody.Studio.Core;

public enum InputSourceKind
{
    VmcOsc,
    RawJson,
    SyntheticTest,
}

/// <summary>
/// Central body motion session orchestrating input receivers, 6-point IK, T-Pose calibration,
/// smoothing, .jsonl recording/replay, and loopback UDP streaming to Blender HoBody.
/// </summary>
public sealed class BodySession : IDisposable
{
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly Stopwatch replayClock = new();
    private BodyRecordingWriter? recorder;
    private List<CanonicalBodyFrame>? replayFrames;
    private int replayIndex;
    private double replayOffset;
    private double calibrationCountdownEnd = -1;
    private bool calibrationCaptureBoneOffsets;
    private double fpsWindowStart;
    private int fpsWindowFrames;

    public readonly VmcOscReceiver Vmc = new();
    public readonly RawJsonReceiver RawJson = new();
    public readonly SixPointFbtSolver SixPointSolver = new();
    public readonly BodyCalibration Calibration = new();
    public readonly BlenderPoseSender Blender = new();

    public InputSourceKind SourceKind { get; set; } = InputSourceKind.VmcOsc;
    public TestMotionPreset TestPreset { get; set; } = TestMotionPreset.IdleBreath;
    public bool InputRunning { get; private set; }
    public bool Recording => recorder != null;
    public string? LastRecordingPath { get; private set; }
    public int RecordedFrames => recorder?.Frames ?? 0;
    public bool ReplayLoaded => replayFrames != null && replayFrames.Count > 0;
    public bool ReplayPlaying { get; private set; }
    public int ReplayCount => replayFrames?.Count ?? 0;
    public int ReplayIndex => replayIndex;
    public double CurrentFps { get; private set; }
    public long ProcessedFrames { get; private set; }
    public CanonicalBodyFrame? LatestRawFrame { get; private set; }
    public CanonicalBodyFrame? LatestOutputFrame { get; private set; }
    public double CalibrationCountdownRemaining =>
        calibrationCountdownEnd > 0 ? Math.Max(0.0, calibrationCountdownEnd - clock.Elapsed.TotalSeconds) : 0.0;
    public bool IsCountingDownCalibration => calibrationCountdownEnd > 0;

    public string InputStatus => SourceKind switch
    {
        InputSourceKind.VmcOsc => Vmc.Status,
        InputSourceKind.RawJson => RawJson.Status,
        InputSourceKind.SyntheticTest => InputRunning ? $"内置测试 · {TestPreset}" : "未启动",
        _ => "未连接",
    };

    public event Action<CanonicalBodyFrame>? FrameUpdated;

    public void StartInput(int listenPort)
    {
        StopInput();
        StopReplay();
        clock.Restart();
        fpsWindowStart = 0;
        fpsWindowFrames = 0;
        ProcessedFrames = 0;
        Calibration.ResetSmoothing();

        switch (SourceKind)
        {
            case InputSourceKind.VmcOsc:
                Vmc.Start(listenPort);
                break;
            case InputSourceKind.RawJson:
                RawJson.Start(listenPort);
                break;
            case InputSourceKind.SyntheticTest:
                break;
        }
        InputRunning = true;
    }

    public void StopInput()
    {
        Vmc.Stop();
        RawJson.Stop();
        InputRunning = false;
        calibrationCountdownEnd = -1;
        CurrentFps = 0;
        if (Recording) StopRecording();
    }

    public void StartBlender(string address = "127.0.0.1", int port = 21416) =>
        Blender.Start(address, port);

    public void StopBlender() => Blender.Stop();

    public void StartCalibrationCountdown(double delaySeconds, bool captureBoneOffsets)
    {
        calibrationCaptureBoneOffsets = captureBoneOffsets;
        if (delaySeconds <= 0.01)
        {
            calibrationCountdownEnd = -1;
            ExecuteCalibrationNow(captureBoneOffsets);
            return;
        }
        calibrationCountdownEnd = clock.Elapsed.TotalSeconds + delaySeconds;
    }

    public void ExecuteCalibrationNow(bool captureBoneOffsets)
    {
        if (LatestRawFrame == null) return;
        if (LatestRawFrame.Trackers.Count > 0 &&
            (LatestRawFrame.Source.Contains("trackers") || SourceKind == InputSourceKind.RawJson))
        {
            SixPointSolver.CalibrateTPose(LatestRawFrame.Trackers);
        }
        Calibration.Calibrate(LatestRawFrame, captureBoneOffsets);
    }

    public void ResetCalibration()
    {
        calibrationCountdownEnd = -1;
        SixPointSolver.Reset();
        Calibration.Reset();
    }

    public void StartRecording(string filePath)
    {
        StopRecording();
        recorder = new BodyRecordingWriter(filePath, SourceKind.ToString(), clock.Elapsed.TotalSeconds);
        LastRecordingPath = recorder.FilePath;
    }

    public string? StopRecording()
    {
        if (recorder == null) return null;
        string path = recorder.FilePath;
        recorder.Dispose();
        recorder = null;
        LastRecordingPath = path;
        return path;
    }

    public int LoadReplay(string filePath)
    {
        StopReplay();
        replayFrames = BodyRecordingReader.Read(filePath);
        replayIndex = 0;
        replayOffset = 0;
        LastRecordingPath = filePath;
        return replayFrames.Count;
    }

    public void PlayReplay()
    {
        if (!ReplayLoaded) return;
        if (InputRunning) StopInput();
        if (replayIndex >= replayFrames!.Count)
        {
            replayIndex = 0;
            replayOffset = 0;
        }
        replayClock.Restart();
        ReplayPlaying = true;
    }

    public void PauseReplay()
    {
        if (!ReplayPlaying) return;
        replayOffset += replayClock.Elapsed.TotalSeconds;
        replayClock.Stop();
        ReplayPlaying = false;
    }

    public void StopReplay()
    {
        ReplayPlaying = false;
        replayClock.Reset();
        replayIndex = 0;
        replayOffset = 0;
    }

    public void Poll()
    {
        double now = clock.Elapsed.TotalSeconds;

        if (ReplayPlaying && replayFrames != null)
        {
            double t = replayOffset + replayClock.Elapsed.TotalSeconds;
            CanonicalBodyFrame? lastReplay = null;
            while (replayIndex < replayFrames.Count && replayFrames[replayIndex].Time <= t)
                lastReplay = replayFrames[replayIndex++];
            if (lastReplay != null)
                EmitOutputFrame(lastReplay, record: false);
            if (replayIndex >= replayFrames.Count)
            {
                // Loop cleanly
                replayIndex = 0;
                replayOffset = 0;
                replayClock.Restart();
            }
            return;
        }

        if (!InputRunning) return;

        CanonicalBodyFrame? incoming = null;
        switch (SourceKind)
        {
            case InputSourceKind.VmcOsc:
                Vmc.Poll(now, out incoming, SixPointSolver);
                break;
            case InputSourceKind.RawJson:
                RawJson.Poll(now, SixPointSolver, out incoming);
                break;
            case InputSourceKind.SyntheticTest:
                incoming = TestPoseGenerator.Evaluate(TestPreset, now);
                break;
        }

        if (incoming == null) return;
        LatestRawFrame = incoming;

        if (calibrationCountdownEnd > 0 && now >= calibrationCountdownEnd)
        {
            calibrationCountdownEnd = -1;
            ExecuteCalibrationNow(calibrationCaptureBoneOffsets);
        }

        CanonicalBodyFrame processed = Calibration.Process(incoming);
        EmitOutputFrame(processed, record: true);
    }

    private void EmitOutputFrame(CanonicalBodyFrame frame, bool record)
    {
        LatestOutputFrame = frame;
        ProcessedFrames++;
        fpsWindowFrames++;
        double now = clock.Elapsed.TotalSeconds;
        if (now - fpsWindowStart >= 0.5)
        {
            CurrentFps = fpsWindowFrames / Math.Max(0.01, now - fpsWindowStart);
            fpsWindowFrames = 0;
            fpsWindowStart = now;
        }

        if (record && recorder != null) recorder.Write(frame);
        if (Blender.Running) Blender.Send(frame);
        FrameUpdated?.Invoke(frame);
    }

    public void Dispose()
    {
        StopRecording();
        StopBlender();
        StopInput();
    }
}
