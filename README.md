# HoTools

**[下载插件][download]** · [安装 AI 技能][skills] · [功能手册][docs] · [生态工作流][flows] · [操作索引][ops] · [更新][news]

HoTools 是一套 **Blender 角色制作工具**，覆盖绑定、服装修型、表情、动捕和节点自动化。通过 **HoFBX** 和 [HoUnityTools][unity]，Unity 可以复用 Blender 里定义的人型映射、辅助骨约束、骨骼集合和姿态修型。

<p>
<a href="Documentation~/13-工作流/1-HoFBX角色装配.md">
  <picture>
    <source media="(max-width: 680px)" srcset=".github/readme/hofbx-compact.svg">
    <img width="100%" src=".github/readme/hofbx.svg" alt="HoFBX 角色装配。人型映射生成 Avatar，普通辅助骨与 copyR 生成约束，骨骼集合交给 HoBoneRenderer，姿态修型交给 HoBsCorrective。">
  </picture>
</a>
</p>

**衣袖的屈肘修型可以跨动作复用。** FBX 携带袖子的 BlendShape，`_bs_corrective.json` 记录关节角度与修型键的对应关系。Unity 的 `HoBsCorrective` 读取最终骨骼姿态，实时计算修型权重。

## 近期新增

- **[HoBody 全身动捕][body]**　HoBodyStudio 接入 VMC、PICO24 或六点追踪。Blender 按角色 T-Pose 实时重定向，也能把 JSONL 录制重采样成骨架与面部 Action。
- **[交互式雕刻笔刷烘焙][brush]**　在视口里调整投影框、基准面和拍摄方向。支持四种高度图映射。VDM 可从对齐的原始平面 UV 恢复侧向悬垂。
- **[HoShader 材质节点][shader]**　从 `MN.blend` 生成三段明暗、AO、GGX、MatCap 和头发高光节点，组合为 Toon、Cloth、Hair、Skin、Effect 五类材质组。[生成脚本](HoAssets/build_hoshader_asset.py) · [节点结构](HoAssets/hoshader_node_architecture.md)

[版本更新][news] · [HoFace 姿态与差量烘焙][face] · [姿态骨衰减移动][pose] · [人型动画 FBX][anim]

## 七条生态工作流

| 工作流 | 输入、处理与交付 |
| --- | --- |
| **[角色装配][assembly]**<br>[HoUnityTools][unity] | Humanoid 标记与 T-Pose 用于重建 Avatar。普通辅助骨的约束、骨骼集合与修型规则在 Unity 里分别应用到目标角色。 |
| **[服装修型][clothes]**<br>RBF / KNN | RBF 用两套 Cage 的体型差适配衣物，BS 修型按关节姿态补偿蒙皮变形。Unity 的[服装装配工具][combine]可合并两副骨架，或保留独立层级并用约束跟随。 |
| **[表情与面捕][facial]**<br>[HoFaceStudio][face-studio] | HoFace 从 BP 姿态烘焙相对形态键。Studio 将 VTS 输入算成权重发给 Blender，或转发原始参数给 Unity 编辑器联调。Unity / Warudo 角色用 Value 与 IR 规则驱动表情。 |
| **[动作与相机][motion]**<br>HoBody | 从动捕录制或已有 Action 采样骨架与形态键，动作 FBX 复用主模型 Avatar。场景相机单独导出 `.hocamera`，在 Unity 生成 HoCameraAsset 与动画剪辑。 |
| **[描边与贴图][outline]**<br>[HoShader][shader-suite] | 顶点色 RGB 存描边方向，A 存宽度修正。保持三角划分、UV 和切线一致，着色器按切线基还原方向。岛 SDF、流向、ID 与遮蔽贴图独立输出。 |
| **[动力学][simulation]**<br>[Physics World][physics] | Jolt 写回刚体增量变换。MC2、XPBD 可烘焙骨骼 Action 或网格 PC2，SpringBone VRM 可烘焙骨链动作。节点图与 PC2 在 Blender 中使用。 |
| **[节点自动化][automation]**<br>OmniNode | 把网格、骨骼、材质和图像操作封装成子图，批量写回数据块、输出文件或传递跨帧状态。通过编译流程、运行追踪和计时定位实际执行的节点。 |

> **HoFBX 装配**　交付时保留模型 FBX 旁的整个 `HoFBX/` 目录。Unity 的 **HoFBX导入处理** 将人型映射写入模型。约束、集合与修型需指定场景目标并勾选应用。普通约束使用 [IR v4](RigConstraints/docs/FORMAT_V4.md)，默认局部空间 copyR 需要 HoAux Rig。[Blender 整臂 HoAux][arm] 另用 Source IR，不能直接按普通约束导入。

## Blender 工具索引

[操作索引][ops] · [内置节点][nodes] · [物理节点][physics-nodes] · [快捷键与饼菜单][keys] · [样例工程][examples]

[Blender 4.5.8 与 5.2.6 发布包][news]均已核对（2026-12-26），启用可选模块后共注册 **433 个操作、219 个节点**。Physics World 另增 **15 个操作、56 个节点**。按注册名或 `bl_idname` 查找对应表格，也可以直接引用 [`ho.mesh_flatten`](Documentation~/00-开始使用/操作索引.md#ho.mesh_flatten) 这类稳定锚点。

- **[骨骼与权重][rig]**　[Twist / Fan][twist] 生成扭转和体积保持辅助骨，可同步分权与回收。骨链拆并、骨架同步、[顶点组检查][weights]和[人型动作预览][humanoid]用于验证蒙皮。
- **[形态键][shape]**　按点序、世界位置或活动 UV 跨网格传递，支持局部编辑、镜像拆分、多物体同名联动、全键变基与 FBSF。
- **[网格与曲线][mesh]**　按环线或竖边重新分段，交互预览布线、滑切与补洞。另有布尔、曲线倒角和批量修改器工具。
- **[UV 与烘焙][uv]**　UV 岛堆栈、直化、缝合边与辅助贴图。Cycles 分组烘焙可控制网格之间的遮挡关系、修改器求值与输出通道。
- **[OmniNode][omni]**　按添加菜单查找[内置节点][nodes]和[物理扩展节点][physics-nodes]，可按名称、分类或 `bl_idname` 定位。

## 安装与配套工具

[GitHub Releases][download] 提供 Windows x64 安装包。按 Blender 版本选择 ZIP，通过 **偏好设置 → 插件 → 从磁盘安装** 加载。`Source code` 是源码快照。人型调试动画包 `HoTools-Humanoid-Animations-*.zip` 按需单独导入。

| Blender | 安装包文件名后缀 |
| --- | --- |
| 4.5 LTS · Python 3.11 | `Blender-4.5-py311.zip` |
| 5.2 · Python 3.13 | `Blender-5.2-py313.zip` |

**AI 技能**　在[同一发布页][download]下载 `HoTools-Skills-*.zip`，解压后将所需文件夹整个复制到项目的 `.agents/skills/`。选 `hotools-reference` 离线查询功能和操作 ID，选 `ho-face-rig` 制作表情并检查面捕。[安装与自检][skills]

- **Blender 端**　常用入口在 3D 视图 `N → HoTools`、右键菜单和属性编辑器。OmniNode 在[插件偏好][prefs]中启用。[Physics World][physics] 单独安装，选择匹配的 Python 版本。
- **采集与联调**　随包提供表情联调程序、HoFace 和 HoBody 接收端。[HoFaceStudio][face-studio] 与 [HoBodyStudio](_native/HoBodyStudio) 独立运行。后者可用 [构建脚本](tools/build_hobody_studio.py) 生成，详见[运行环境与路径][body]。
- **Unity 端**　[HoUnityTools 手册](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/index.md)列出装配、约束、动作和采集入口。角色与镜头进入 [HoShader 渲染与舞台](https://github.com/HollowAmeChan/HoShader/blob/main/Documentation~/integration.md) 后，由材质、相机和演出编排分别驱动。

插件偏好显示 `version_info.json` 中的发布标签。同一个 `bl_info` 版本号可对应多个构建。**检查 HoTools 更新** 只查询版本，安装包需手动更新。[兼容性与回退][install] · [已知问题][issues]

## 交流与开发

[空洞 Hollow · B 站视频](https://space.bilibili.com/60340452)　·　[QQ 交流群 1017402879](https://qm.qq.com/q/YkNEsTDQUG)　·　[手册源码](Documentation~/index.md)　·　[研发索引](docs/README.md)　·　[AI 技能](AGENTS.md)

入群请填写自己的 B 站昵称。新功能演示、问题与建议集中在群内交流。

<details>
<summary>开发文档与打包入口</summary>

- [OmniNode 架构](OmniNode/ARCHITECTURE.md) · [扩展接口](OmniNode/EXTENSIONS.md) · [自定义节点](OmniNode/Custom/README.md)
- [普通辅助骨与 copyR](RigConstraints/docs/USER_GUIDE.md) · [约束 IR v4](RigConstraints/docs/FORMAT_V4.md) · [实现覆盖矩阵](RigConstraints/docs/COVERAGE.md)
- [HoFBX 导出器](Exporter/FbxExporter/README.md) · [原生后端](_native/README.md) · [动捕桥接程序](_native/HoBodyStudio/bridges/README.md)
- [打包过滤](.releaseignore) · [安装包构建](tools/build_release_zip.py) · [发布工作流](.github/workflows/release.yml) · [版本元数据](version_info.json)

</details>

[download]: https://github.com/HollowAmeChan/HoTools/releases/latest
[unity]: https://github.com/HollowAmeChan/HoUnityTools
[combine]: https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/rig.md
[shader-suite]: https://github.com/HollowAmeChan/HoShader/blob/main/Documentation~/materials.md
[physics]: https://github.com/HollowAmeChan/Hotools-Omninode-Physics/releases
[face-studio]: https://github.com/HollowAmeChan/HoUnityTools/tree/master/Tools~/HoFaceStudio
[docs]: Documentation~/index.md
[news]: Documentation~/00-开始使用/版本更新.md
[flows]: Documentation~/13-工作流/index.md
[ops]: Documentation~/00-开始使用/操作索引.md
[keys]: Documentation~/00-开始使用/快捷键与饼菜单.md
[examples]: Documentation~/00-开始使用/练习文件.md
[body]: Documentation~/08-动画/4-HoBody.md
[brush]: Documentation~/01-杂项功能/雕刻笔刷.md
[shader]: Documentation~/00-开始使用/内置资源与节点搜索.md#hoshader-材质节点
[face]: Documentation~/08-动画/3-HoFace.md
[pose]: Documentation~/05-骨骼工具/2-骨骼操作.md#姿态衰减移动与镜像
[anim]: Documentation~/11-导出/5-人形动画.md
[assembly]: Documentation~/13-工作流/1-HoFBX角色装配.md
[clothes]: Documentation~/13-工作流/2-服装与修型.md
[facial]: Documentation~/13-工作流/3-HoFace表情与面捕.md
[motion]: Documentation~/13-工作流/4-动作与相机.md
[outline]: Documentation~/13-工作流/5-描边与贴图.md
[simulation]: Documentation~/13-工作流/6-模拟与缓存.md
[automation]: Documentation~/13-工作流/7-节点自动化.md
[arm]: Documentation~/05-骨骼工具/4-HoAux.md
[rig]: Documentation~/05-骨骼工具/index.md
[twist]: Documentation~/05-骨骼工具/3-辅助骨.md
[weights]: Documentation~/03-顶点组/2-调试.md
[humanoid]: Documentation~/05-骨骼工具/7-人型动画调试与ARP.md
[shape]: Documentation~/04-形态键/index.md
[mesh]: Documentation~/01-杂项功能/index.md
[uv]: Documentation~/07-UV烘焙与图像/index.md
[omni]: Documentation~/20-OmniNode/index.md
[nodes]: Documentation~/20-OmniNode/节点参考/内置节点清单.md
[physics-nodes]: Documentation~/20-OmniNode/节点参考/物理扩展节点清单.md
[prefs]: Documentation~/00-开始使用/偏好设置与入口.md
[install]: Documentation~/00-开始使用/安装与更新.md
[skills]: Documentation~/00-开始使用/安装与更新.md#ai-技能
[issues]: Documentation~/00-开始使用/常见问题.md
