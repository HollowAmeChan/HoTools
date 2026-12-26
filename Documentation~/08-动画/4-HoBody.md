# HoBody 全身动捕与动作烘焙

[HoTools](../../README.md) · [功能索引](../index.md) · [动画、表情与动捕](index.md) · [生态工作流](../13-工作流/index.md) · [操作 ID](../00-开始使用/操作索引.md)

HoBodyStudio 将不同追踪来源统一到 Humanoid 的 T-Pose 世界空间增量，经校准、平滑后同时支持实时预览和离线录制。Blender 的 **形态键工具 → HoBody** 负责角色重定向和 Action 烘焙。

> [!NOTE]
> **版本范围**
> `v20261226-133505` 的 Blender 4.5 安装包包含 HoBody 接收端，未附 `HoBodyStudio.exe`。已有 `hobody.record` v1 录制时，Blender 可直接烘焙，无需启动 Studio。

**独立程序**　Windows x64 上使用 .NET 10 SDK，在[同版本源码](https://github.com/HollowAmeChan/HoTools/tree/v20261226-133505)根目录运行 `python tools/build_hobody_studio.py`。脚本构建并自测，输出到源码目录下的 `HoBody/runtime/win-x64`。在 **HoBody · 本机工具** 指定这个目录。运行时需要 .NET 10 桌面运行时。设备输入另见[桥接程序说明](https://github.com/HollowAmeChan/HoTools/blob/v20261226-133505/_native/HoBodyStudio/bridges/README.md)。

## Studio 输入与校准

| 输入 | 默认端口 | 数据和处理 |
| --- | --- | --- |
| VMC 协议 | UDP `39539` | OSC 身体追踪，可同时携带表情权重 |
| JSON Raw | UDP `21417` | `hobody.raw`。`pico24` 从 `joints` 映射 24 关节，`trackers6` 从 `trackers` 解算六点 IK，`humanoid` 读取骨骼旋转与髋部数据 |
| 内置测试动作 | 无 | 标准 T-Pose、呼吸待机、右手挥手、原地踏步，用于隔离硬件和重定向问题 |
| 载入回放 | 本地 JSONL | 重放已处理的 `hobody.record` v1。回放期间停止实时输入 |

采集侧用 **3秒倒计时校准 T-Pose** 或 **立即校准** 记录基准。默认面向归零，平滑时间 0.03 秒，位移倍率 1。**扣除初始骨偏置** 默认关闭，适用于需要抵消来源初始旋转的情况。PICO24 与 SteamVR 六点需要对应桥接程序向 Studio 发包。

## 身体架与重定向

角色侧使用 [Humanoid 映射与保存 T-Pose](../05-骨骼工具/1-人型.md)。最低要求是 `Hips`、`Spine`、`Head`，左右各有肩或上臂，两侧肩点不重合。**身体架** 可直接指定骨架，或由活动骨架、蒙皮网格拾取。

[![HoBody 已识别身体架和标定姿态，实时接收与录制烘焙面板已展开](../images/08/motion-body.png)](../images/08/motion-body.png?raw=true)

图中 19 根骨是当前映射数。只有所有已映射骨都有标定数据，才使用保存的 T-Pose，否则整套参考回退到静置姿态。A-Pose 模型出现肩臂固定偏角时，分别核对角色参考和采集侧校准。

| 身体帧字段 | Blender 应用规则 |
| --- | --- |
| `space`、`bones` | `unity_tpose_world_delta`。按 Humanoid 槽传入 `[x, y, z, w]` 四元数，转到角色参考空间后由父到子求局部姿态。缺少的通道沿用参考基底 |
| `hips_pos`、`hips_height` | **骨盆位移** 默认开。换轴后乘以「角色髋高 ÷ 源髋高 × 位移倍率」。倍率范围 0–3，默认 1，和 Studio 的倍率叠乘。源髋高越界时回退到 0.94 |
| 手指骨 | **驱动手指** 默认开，需来源提供对应旋转且角色已映射 |
| `weights` | 按 [HoFace 面捕列](3-HoFace.md) 的同名形态键写入。实时 **同步面部权重** 默认关，导入 **同时烘焙面部权重** 默认开 |
| `tracked=false` | 身体恢复参考姿态，随包给出的面部权重归零 |

## 实时姿态与录制分流

> [!WARNING]
> **实时接收会临时接管骨架**
> **实时期间静音动作与约束** 默认开启。接收期间解除当前 Action 并静音 NLA、驱动和骨约束。正常**停止**后恢复原状态，保存或换场景前应先停止。避免 HoFace 和 HoBody 同时驱动同一组键。

- **实时**　Studio 的 **发往 Blender** 与 Blender 的 **实时接收** 分别启用，默认回环 UDP `21416`，协议 `hobody.pose` v1。接收器每次轮询最多读取 64 包，只应用最新有效解析帧。换场景或身体架会结束接收。
- **录制**　Studio 的 **开始录制 .jsonl** 写入校准和平滑后的输出，录制频率独立于 Blender 显示。**录制目录** 可定位文件。只需要离线烘焙时无需启动 Blender 监听。
- **诊断**　Studio 已有骨数和 FPS，Blender 无帧时检查发往 Blender 开关、端口、协议。挥手正常但踏步幅度错误时，分别检查两端倍率、源髋高和目标身高。

## JSONL → Action → FBX

> [!WARNING]
> **导入会分配新动作并改场景时间**
> 保留已有骨架和形态键动作后再执行 **导入 .jsonl 烘焙为 Action**。参与骨骼切换到四元数模式。当前帧回到 0，场景 FPS、起止帧按采样结果重设。

导入接受 `hobody.record` v1，读取 `kind=frame` 的记录并按 `time` 排序。采样率默认 60 FPS，范围 12–120。每个输出时刻取不晚于该时刻的最后一个样本，帧数为 `ceil(首尾时间差 × FPS) + 1`。0.5 秒录制在 30 FPS 下得到第 0–15 帧，共 16 帧。

- 骨架 Action `HoBody_录制名` 写入映射骨骼的四元数旋转。启用位移时另写 `Hips.location`。
- 启用面部烘焙且录制含权重时，为面捕列中带形态键的网格分配 `HoBody_录制名_物体名_Shape`，只给匹配到的键写帧。
- 角色基础资产用 [HoFBX 模型导出](../11-导出/1-FBX导出.md)。追加片段用 [HoFBX-Anim-Humannoid](../11-导出/5-人形动画.md) 为已有 Avatar 采样骨架与相对形态键。导出器默认在第 0 帧插入静置姿态，源动作从第 1 帧开始。Unity 端接收导出的动画资产，无需直接读取 Studio 的 UDP 或 JSONL。
