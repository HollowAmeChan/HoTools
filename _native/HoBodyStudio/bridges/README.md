# HoBodyStudio 接入说明

`HoBodyStudio` 是 HoTools 配套的独立全身动捕中枢（对标 `HoFaceStudio`），负责接收外部身体追踪流、做 T-Pose 校准/平滑/录制（`.jsonl`），并通过本机回环 UDP（`127.0.0.1:21416`，`hobody.pose` v1）驱动 Blender 里的 `HoTools → HoBody` 骨架。

## 三种推荐接入方式

### 方式 1：VMC 协议（OSC UDP `39539`，最省事）
适用于 **PICO Connect / Virtual Desktop → SteamVR → VirtualMotionCapture (VMC) / Warudo / SlimeVR / MocapForAll**：
1. 在 VMC / Warudo / SlimeVR 中开启 **VMC Protocol 发送**，目标设为 `127.0.0.1:39539`。
2. 在 Blender `形态键工具 → HoBody` 面板点击 **HoBodyStudio** 启动本软件，选 **VMC 协议 (OSC · 39539)** 并点 **启动接收**。
3. 在 Blender `HoBody` 面板选好已做过 HoTools Humanoid 映射和 T-Pose 标定的骨架，点 **开始** 监听 `21416`。

### 方式 2：SteamVR 直连 6 点（不装 VMC，用内置 6 点解析 IK）
适用于 **PICO 4 Pro + 手柄 + PICO 腰追/腿追 → PICO Connect → SteamVR**：
1. 在普通 Python 环境安装官方绑定：`pip install openvr`
2. 在 `HoBodyStudio` 选择 **JSON Raw (PICO24/6点 · 21417)** 并启动接收。
3. 运行 `python bridges/steamvr_openvr_to_hobody.py`。
4. 戴好设备站成标准 T-Pose，在 `HoBodyStudio` 点击 **3秒倒计时校准 T-Pose**。

### 方式 3：PICO 原生 24 关节 / 离线多机位接入（`hobody.raw` UDP `21417`）
- **PICO 24 关节**：参考 `bridges/xrobotoolkit_pico24_to_hobody.py`（对应 `XR-Robotics/XRoboToolkit` / `BotRunner64/pico-bridge`）。
- **离线多机位（Pose2Sim / FreeMoCap）**：只需输出相同的 `hobody.record` v1 `.jsonl`（每行包含 `time`、`tracked`、`hips_height`、`hips_pos`、`bones` 字典），即可直接在 `HoBodyStudio` 回放或在 Blender `HoBody` 面板一键烘焙为 Action。

## 录制与导出工作流
1. 在 `HoBodyStudio` 点击 **● 开始录制 .jsonl** 录下原始动作（不影响 Blender 帧率）。
2. 停止录制后，回到 Blender `HoBody` 面板点击 **导入 .jsonl 烘焙为 Action**。
3. 修帧完成后直接用 HoTools 现成的 **HoFBX-Anim-Humannoid** 导出给 Unity。
