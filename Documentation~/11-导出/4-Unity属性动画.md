# Unity 属性动画与开关片段

[HoTools](../../README.md) · [功能索引](../index.md) · [HoFBX、动画与相机交付](index.md) · [生态工作流](../13-工作流/index.md) · [操作 ID](../00-开始使用/操作索引.md)

Blender 4.5 发行版未注册独立的 Unity `.anim` 导出器。**HoUnityTools → 开关动画生成器** 可直接从 Unity Prefab 资产或场景根物体生成成对的 On / Off 片段。

## 开关片段的绑定范围

| 类型 | 收集范围 | Unity 曲线 | On / Off |
| --- | --- | --- | --- |
| BS | 整个根层级的 SkinnedMeshRenderer，含未激活子物体，不受物体列表勾选限制 | 同名 `blendShape.<键名>` 合在一对片段 | `100 / 0` |
| GB | 列表中勾选的物体 | GameObject 的 `m_IsActive` | `1 / 0` |
| GBC | 勾选物体上的 Behaviour 或 Renderer，跳过 Animator，默认关闭 | 组件的 `m_Enabled` | `1 / 0` |

默认目录 `Assets/HoSwitchClips`，默认跳过仅有 Transform 的空物体，并原位覆盖同名片段。本次不再生成的旧片段只报告，不删除。GB、GBC 使用离散值。关闭挂有 Animator 的根物体会同时停掉负责重新开启它的动画器。

[多网格同名形态键](../04-形态键/2-多物体工作流.md) 在这里会联动。只希望单独控制一处时，需要区分键名或调整曲线绑定路径。

## 时间曲线与旧属性

开关生成器从当前层级生成状态，不解析 Blender 时间线。`mmd_root.show_meshes` 无自动到 `m_IsActive` 的转换。中途显隐、材质参数、自定义字段需在 Unity 可编辑片段中明确指定目标路径和时间。启用「第 0 帧使用静置姿态」时，源动作首帧落在 FBX 第 1 帧。

| 数据 | 对应入口 |
| --- | --- |
| 骨骼运动、连续表情 | [人型动画 FBX](5-人形动画.md)，保留「导出形态键动画」并复用主模型 Avatar |
| 骨骼约束、姿态驱动修型 | [模型 FBX](1-FBX导出.md) 随附[约束](2-骨骼约束导出.md)与[BS 修型](../12-RBF传递/2-BS修型.md) JSON |
| 相机位置、旋转、镜头参数 | [HoCamera](6-相机与STL.md) |
| 在 Blender 调试已有 Unity 动作 | [人型动画调试与 ARP](../05-骨骼工具/7-人型动画调试与ARP.md) |
