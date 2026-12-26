# HoFBX 角色装配 · Blender 到 Unity

[HoTools](../../README.md) · [功能索引](../index.md) · [生态工作流](index.md) · [操作 ID](../00-开始使用/操作索引.md)

**一份模型，四路装配数据。** [HoFbx](../11-导出/1-FBX导出.md) 传几何、骨架和蒙皮。同级 `HoFBX/` 保存 Blender 侧的定义，Unity 侧由 [HoUnityTools](https://github.com/HollowAmeChan/HoUnityTools) 的 **HoFBX导入处理 → FBX 处理** 解析。模型设置和场景组件分开应用。

| HoTools · Blender | HoFBX / JSON | HoUnityTools · Unity |
| --- | --- | --- |
| [Humanoid 标记与 T-Pose](../05-骨骼工具/1-人型.md) | `_humanoid.json` | ModelImporter / Avatar |
| [普通辅助骨与 copyR](../05-骨骼工具/8-copyR与约束审查.md) | [_constraint.json · v4](../11-导出/2-骨骼约束导出.md) | Unity / HoAux Rig / VRC |
| [骨骼集合与分组](../11-导出/3-骨骼集合导出.md) | `_collection.json` | HoBoneRenderer |
| [关节角度与修型键](../12-RBF传递/2-BS修型.md) | `_bs_corrective.json · v5` | HoBsCorrective |

## 文件边界

**自动导出Unity元数据** 默认开启。以 `Hero.fbx`、骨架 `Rig` 为例，所有定义均有实际数据时对应下列文件。传工程时保持 FBX 和旁边的目录一起移动。

```text
Hero.fbx
HoFBX/
  Hero_unity.json
  Hero_humanoid.json
  Hero_Rig_constraint.json
  Hero_Rig_collection.json
  Hero_bs_corrective.json
```

> [!WARNING]
> **打包时保留整个 HoFBX 目录**
> `v20261226-133505` 先写 `_unity.json`，再落盘 `_humanoid.json`。只按清单的 `files` 拷贝可能漏掉人型映射。Unity 会按固定后缀补找，交付前核对真实文件。

`Hero_unity.json` 是版本 `3.0` 的文件清单，`files` 给出类型和文件名。清单版本、普通约束 IR 版本和修型版本相互独立。约束与集合按骨架分文件，人型映射与修型按 FBX 命名。关闭自动开关后，各项由独立开关决定。新旧导出共用同一目录时，注意过期的同名配置也可能被读取。

## Unity 装配与写入范围

自动导出只负责 Blender 侧写文件。Unity 的 **FBX 处理** 初始勾选 Humanoid。约束、骨骼集合和修型都要指定场景目标并勾选对应项。

| 目标 | 处理范围 | 关键限制 |
| --- | --- | --- |
| 模型资产 | 切到 `Create From This Model`，用映射和可用 T-Pose 重建 Avatar | 映射整表重建，未映射的旧槽被清空。空映射拒绝应用 |
| 场景骨架 | 由 v4 约束计划生成 Unity 内置约束、HoAux Rig 或 VRC 约束 | 选择一个后端，查看计划中的跳过项和近似项。VRC 后端需要对应 SDK |
| 视图与选择 | HoBoneRenderer 恢复骨骼分组、绘制和选择控制 | 依赖场景中可定位的目标骨架，不参与蒙皮计算 |
| 运行时修型 | HoBsCorrective 根据最终骨骼姿态写目标 BlendShape | 目标网格必须带对应形态键。使用 HoAux Rig 时，修型应读其最终姿态 |

**约束兼容性**　v4 还校验约束注册表的标识、版本和 SHA-256。任一不匹配都会被拒绝。Blender 默认生成的局部空间 copyR 需要 HoAux Rig，Unity 内置后端不能直接表达该组合。支持范围见[约束后端对照](../11-导出/2-骨骼约束导出.md)。

**名称相近的两套 HoAux**　Unity 的 HoAux Rig 是普通约束 v4 的执行后端之一。Blender 的[整臂流水线](../05-骨骼工具/4-HoAux.md)生成模块、Source IR 和驱动关系，不能把它们当成 `_constraint.json` 直接导入。需要只交付动画结果时，核对[人型动作采样](../11-导出/5-人形动画.md)覆盖的骨骼与表情范围。

## 装配排查

- Avatar 错位先查映射名、父子层级、T-Pose 与导出坐标轴。动作包沿用主模型 Avatar。
- 场景里只有网格，先查是否带齐 `HoFBX/`、是否指定了目标骨架、是否在导入处理窗口执行了对应项。单独拖入 FBX 不能替代这三路场景装配。
- 多骨架 FBX 可切换「约束骨架」候选。集合自动填入首份，需核对选中的文件与实际骨架。向同一目标切换约束后端或候选并重导时，会先回收上次导入的约束。
- Blender 端若已启用「应用约束」，即使带着约束文件，Unity 也拒绝重复应用。约束目标解析失败，优先对比导出时的骨名、MCH 替换和 v4 定义。修型无输出则继续查[修型规则、目标网格和键名](2-服装与修型.md)。

对应实现见 [HoFBX 导出器](https://github.com/HollowAmeChan/HoTools/tree/main/Exporter/FbxExporter) 和 [Unity 导入处理](https://github.com/HollowAmeChan/HoUnityTools/tree/master/Editor/HoFbxImport)。

---

[工作流索引](index.md) · [Unity 装配与版本边界](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/hofbx.md) · [功能手册](../index.md)
