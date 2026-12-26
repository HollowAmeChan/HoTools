# HoFBX、动画与相机交付

[HoTools](../../README.md) · [功能索引](../index.md) · [生态工作流](../13-工作流/index.md) · [操作 ID](../00-开始使用/操作索引.md)

Blender **文件 → 导出** 提供四个 HoTools 入口。角色模型、运行时规则、动作片段分别交付。Unity 侧的接收能力取决于已安装的 HoUnityTools 版本。

## 格式与处理范围

| 导出器 | 采样或选择 | 交付物 | 接收端 |
| --- | --- | --- | --- |
| [HoFbx(.fbx)](1-FBX导出.md) | 选中的主骨架、模型、附件及必要空物体祖先 | 模型 FBX、可选 `HoFBX/` 元数据 | Unity ModelImporter、HoFBX导入处理 |
| [HoFBX-Anim-Humannoid](5-人形动画.md) | 同一主骨架的动作、NLA、控制架、相对形态键 | 单片段动画 FBX | 复用模型 Avatar，核对第 `0` 帧和表情路径 |
| [HoCamera(.hocamera)](6-相机与STL.md) | 当前场景相机，场景帧区间 | Unity 坐标的逐帧相机数据 | HoCameraAsset、AnimationClip |
| [HoStl(.stl)](6-相机与STL.md) | 所选几何、可选修改器和实例 | 合并或逐物体三角面 | STL 工具，核对单位转化 |

[![文件导出菜单中的 HoFbx、人型动画、HoStl 和 HoCamera](../images/11/data-menu.png)](../images/11/data-menu.png?raw=true)

## HoTools → HoUnityTools

模型交付以 [物体检查](../10-检查/1-物体检查.md) 覆盖的资产范围为参考，实际导出看选择。模型 FBX 与同次生成的 `HoFBX/` 目录一起进入 Unity。**HoUnityTools → HoFBX导入处理 → FBX 处理** 扫描配套文件，勾选处理项目并「应用配置」才写入。

| Blender 来源 | 元数据 | Unity 写入目标 |
| --- | --- | --- |
| [人型映射](../05-骨骼工具/1-人型.md) | `_humanoid.json` | FBX 资产的 Avatar 映射与参考姿态 |
| [普通辅助骨与约束 IR v4](2-骨骼约束导出.md) | `_constraint.json` | 场景骨架的 Unity 内置、HoAux Rig 或 VRC 约束 |
| [骨骼集合](3-骨骼集合导出.md) | `_collection.json` | HoBoneRenderer 分组 |
| [BS 修型中控](../12-RBF传递/2-BS修型.md) | `_bs_corrective.json` | HoBsCorrective 运行时规则 |

[描边](../02-顶点色/法线与属性.md) 经 FBX 顶点流传递，独立于这四类 JSON。物体显隐、组件启停及同名 BS 开关由 Unity 侧[开关动画生成器](4-Unity属性动画.md)生成，当前 Blender 导出菜单无独立 `.anim` 项。
