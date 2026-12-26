# 动画、表情与动捕

[HoTools](../../README.md) · [功能索引](../index.md) · [生态工作流](../13-工作流/index.md) · [操作 ID](../00-开始使用/操作索引.md)

HoTools 的动画工具维护已有 Action 和 Blender 刚体约束。**形态键工具** 下的 HoFace、HoBody 负责生产表情资产、接收追踪数据和烘焙动作。两组面板都在 **3D 视图 → N → HoTools**。

## 能力与产物

| 入口 | 上游 | 产物与使用范围 |
| --- | --- | --- |
| [动画处理](1-动画与槽.md) | 活动物体的 Action 和槽 | 多物体共用曲线、批量解绑槽，或按骨架缩放修复骨骼位移 |
| [刚体物理](2-刚体工具.md) | 两个 Blender 原生刚体 | 带 Fixed 约束的空物体，交给 Blender 刚体世界 |
| [HoFace · 姿态与烘焙](3-HoFace.md) | 表情架、网格范围、本地姿态资产 | 标准或自定义相对形态键，可随角色模型交付 |
| [HoFace · 实时接收](3-HoFace.md) | HoFaceStudio 已求值的表情权重 | 在指定网格预览同名键，实时接收不生成 Action |
| [HoBody · 全身动捕](4-HoBody.md) | VMC、PICO24、六点追踪、录制文件 | 实时重定向，或生成骨架 Action 与可选形态键 Action |

Blender 4.5 发行包 `v20261226-154933` 随附 HoFace 表情联调程序与 HoBody 接收端。HoFaceStudio、HoBodyStudio 均需单独部署。

## 角色交付

- **模型和表情基底**　HoFace 把姿态差量烘焙成形态键，经 [HoFBX 模型导出](../11-导出/1-FBX导出.md) 保留目标名称。Unity 端按导入后的 BlendShape 名称绑定。
- **运行时面捕**　HoFaceStudio 的 Value 规则处理输入，IR 组合表情。Blender 预览最终权重，Unity 角色组件在本地求值。两边分别指定驱动网格，规则文件独立于模型。
- **固定片段**　[Humanoid 映射与 T-Pose](../05-骨骼工具/1-人型.md) 决定身体重定向基准。骨架与相对形态键已有动画时，用 [HoFBX-Anim-Humannoid](../11-导出/5-人形动画.md) 为已有 Avatar 交付动作。
- **二次运动**　[OmniNode 物理世界](../20-OmniNode/物理世界/index.md) 把动画姿态或网格送入解算器。刚体写回物体增量变换，物理烘焙支持骨骼 Action 与网格 PC2 缓存。
