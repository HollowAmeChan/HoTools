# HoFace · 表情制作、实时预览与运行时

[HoTools](../../README.md) · [功能索引](../index.md) · [生态工作流](index.md) · [操作 ID](../00-开始使用/操作索引.md)

**同一套表情键，两个求值位置。** Blender 制作几何与命名，HoFaceStudio 维护 Value / IR。制作时可在 Studio 直接算出键值，也可转发原始输入，让 Unity 角色组件执行同一套规则。

| 输入 | 求值与传输 | 落点 |
| --- | --- | --- |
| [表情架 · BP 姿态](../08-动画/3-HoFace.md) | HoFace 差量烘焙 | [相对形态键](../04-形态键/index.md) |
| VTS / 录制回放 | `hoface.preview` v2 | [Blender · 最终权重](../08-动画/3-HoFace.md) |
| VTS / 录制回放 | `hoface.raw` v1 | Unity · 原始参数 |
| Value / IR 与目标键 | HoVtsIrController | Unity / Warudo 角色 |

## 制作资产与规则资产

- **表情几何**　HoFace 从 `BP-neutral` 和依赖姿态计算差量，向「烘焙」列中的网格生成键。脸、舌头、牙齿的范围可不同。[跨网格传递](../04-形态键/3-形态键传递.md)与[镜像、拆分](../04-形态键/7-镜像与拆分.md)处理已经生成的键。
- **表情联调**　在 Blender 的 HoFace 面板启动随插件提供的联调工具，观察多键组合。独立的 [HoFaceStudio](https://github.com/HollowAmeChan/HoUnityTools/tree/master/Tools~/HoFaceStudio) 另行部署，负责输入、求值、规则编辑与录制回放。
- **求值规则**　`.hoface.value.json`（`ho-face-value` v1）定义输入参数处理，`.hoface.ir.json`（`ho-face-ir` v2）组合参数并输出目标权重。网格仍需通过[角色 FBX](../11-导出/1-FBX导出.md)保留目标 BlendShape。重命名形态键时同步修改输出绑定。

## 两种输出互斥

| 通道 | 默认 UDP | 数据边界 |
| --- | --- | --- |
| iPhone VTS → Studio | 手机 `21412`，Studio 接收 `21413` | Studio 也能从 `hoface.record` v1 回放输入 |
| Studio → Blender | `127.0.0.1:21414` | `hoface.preview` v2 的 `weights` 已完成求值。只写「面捕」列中同名形态键的当前值，不自动插帧 |
| Studio → Unity 编辑器 | `127.0.0.1:21415` | `hoface.raw` v1 由 HoFaceStudioRawInput 接收，保留原始参数供角色规则与 LookAt 等消费者使用 |

## Unity 侧绑定

**HoUnityTools → 面捕 → 为选中角色创建 VTS 组件** 预填角色下所有含 BlendShape 的 SkinnedMeshRenderer。LookAt 默认关闭，两份 JSON 需要单独指定。

| 接收组件 | 字段与数据 | 作用 |
| --- | --- | --- |
| `HoVtsParameterReceiver` | 面捕规则 JSON ← `.hoface.value.json` | 处理输入参数 |
| `HoVtsIrController` | IR 文件 ← `.hoface.ir.json`，驱动网格按实际范围删减 | 求值规则并写入目标 BlendShape |
| `HoFaceStudioRawInput` | 在 HoVTS 对象上挂「HoFaceStudio 原始输入」或显式指定 Receiver | 仅 Unity 编辑器 Play 模式接收本机原始转发，不随 Warudo 发布构建交付 |

正式角色保留规则和网格绑定，无需让 Blender 持续在线。

## 联调断点

Studio 有输出但 Blender 无变化，先查输出模式、接收端口和「面捕」列，再查实际键名。Blender 正常而 Unity 异常，比较两边所用的 Value / IR 版本、目标网格和 FBX 中保留下来的键。标准 52 键在 Blender 可匹配唯一的大小写变体，权重受滑块上下限约束。Unity 按 IR 目标名查找，默认「Unity 权重倍率」为 100。跨端差异还需核对大小写和权重尺度。

[HoBody](../08-动画/4-HoBody.md) 的面部同步也可以写同一批键，应避免同时启用两个写入源。

参见 [HoFace 双文件与调试通道](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/hoface.md)。

---

[工作流索引](index.md) · [面捕端口与预设](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/hoface.md) · [功能手册](../index.md)
