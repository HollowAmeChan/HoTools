# HoTools 功能手册

[插件首页](../README.md) · [更新记录](00-开始使用/版本更新.md) · [安装与兼容性](00-开始使用/安装与更新.md) · [快捷键与饼菜单](00-开始使用/快捷键与饼菜单.md) · [样例工程](00-开始使用/练习文件.md)

**Blender 4.5.8 LTS · Windows x64**　功能基线为 [v20261226-154933](https://github.com/HollowAmeChan/HoTools/releases/tag/v20261226-154933)。发布包提供 HoFace 和 HoBody 接收端。Physics World、HoBodyStudio、HoFaceStudio 和 Unity 工具各自安装。

| 按标识查找 | 随包 | 独立扩展 | 入口 |
| --- | ---: | ---: | --- |
| Blender 操作 | 433 | 15 | [操作索引](00-开始使用/操作索引.md) · [`ho.mesh_flatten`](00-开始使用/操作索引.md#ho.mesh_flatten) |
| OmniNode 节点 | 219 | 56 | [内置清单](20-OmniNode/节点参考/内置节点清单.md) · [物理清单](20-OmniNode/节点参考/物理扩展节点清单.md) · [`HO_OmniNode_GroupNode`](20-OmniNode/节点参考/内置节点清单.md#ho_omninode_groupnode) |

## 近期能力

- **近期新增** [HoBody 全身动捕](08-动画/4-HoBody.md) [交互式笔刷烘焙框](01-杂项功能/雕刻笔刷.md) [HoShader 资产脚本](00-开始使用/内置资源与节点搜索.md)
- **此前更新** [HoFace 姿态与联调](08-动画/3-HoFace.md) [姿态骨衰减移动](05-骨骼工具/2-骨骼操作.md) [人型动画导出](11-导出/5-人形动画.md)

## 生态工作流

[按交付资产查上下游](13-工作流/index.md)。一份 HoFBX 可以同时携带装配、权重修型和集合定义。表情、动画、材质与模拟有各自的交付接口。

| 任务 | Blender 侧产物 | 接收端与约束 |
| --- | --- | --- |
| [HoFBX 角色装配](13-工作流/1-HoFBX角色装配.md) | FBX 和四路同名元数据 | [HoUnityTools](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/hofbx.md) 分别处理 Avatar、约束、骨骼集合和姿态修型 |
| [服装与修型](13-工作流/2-服装与修型.md) | RBF 体型适配、权重、BlendShape、修型规则 | [服装骨架](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/rig.md) 可合并或独立跟随。屈肘修型按实际姿态求值 |
| [表情与面捕](13-工作流/3-HoFace表情与面捕.md) | BP 姿态、形态键与接收目标 | [HoFaceStudio](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/hoface.md) 求值回传 Blender，或把原始输入转发给 Unity 角色 |
| [动作与相机](13-工作流/4-动作与相机.md) | 动作 FBX、相机 `.hocamera`、HoBody 采样 | [镜头与动画](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/motion.md) 复用模型 Avatar。相机独立交付 |
| [描边与贴图](13-工作流/5-描边与贴图.md) | 顶点色 RGBA、TBN、SDF、ID 和流向图 | [HoShader 材质](https://github.com/HollowAmeChan/HoShader/blob/main/Documentation~/materials.md) 按槽位和材质模式读取网格与贴图 |
| [动力学与缓存](13-工作流/6-模拟与缓存.md) | 刚体变换、骨骼 Action、PC2 | Blender 内回放。交给动画管线时需确认实际采样通道 |
| [节点自动化](13-工作流/7-节点自动化.md) | 可复用组、跨帧缓存和批量写回 | 数据块、图像与输出文件进入下一环节，节点树留在 Blender 工程内 |

## 功能目录

| 模块 | 功能与入口 |
| --- | --- |
| [网格与物体](01-杂项功能/index.md) | [放置与对齐](01-杂项功能/物体与视图.md) [选区与拓扑](01-杂项功能/选择与拓扑.md) [重新分段与平滑](01-杂项功能/布线与平滑.md) [布尔与补洞](01-杂项功能/布尔与补洞.md) [修改器](01-杂项功能/修改器与形态键.md) [曲线](01-杂项功能/曲线编辑.md) [笔刷烘焙](01-杂项功能/雕刻笔刷.md) |
| [顶点色与法线](02-顶点色/index.md) | [按面写色](02-顶点色/快速上手.md) [拆边法线与接缝](01-杂项功能/法线与数据.md) [RGBA 描边与向量属性](02-顶点色/法线与属性.md) [TBN 交付](13-工作流/5-描边与贴图.md) |
| [UV 与烘焙](07-UV烘焙与图像/index.md) | [UV 层与缝合边](07-UV烘焙与图像/1-UV层与布局.md) [岛堆栈与直化](07-UV烘焙与图像/5-岛与边线.md) [辅助贴图](07-UV烘焙与图像/2-辅助贴图烘焙.md) [RT 烘焙](07-UV烘焙与图像/4-RT烘焙.md) [图像选区](07-UV烘焙与图像/3-图像编辑.md) |
| [顶点组与权重](03-顶点组/index.md) | [权重调整与镜像](03-顶点组/1-基础功能.md) [影响数与归一化检查](03-顶点组/2-调试.md) [分组与清理](03-顶点组/3-下拉菜单功能.md) |
| [形态键](04-形态键/index.md) | [局部修整](04-形态键/1-基础功能.md) [多物体同步](04-形态键/2-多物体工作流.md) [跨网格传递](04-形态键/3-形态键传递.md) [排序](04-形态键/4-形态键顺序.md) [批量管理](04-形态键/5-杂项.md) [变基与 FBSF](04-形态键/6-变基.md) [镜像与拆分](04-形态键/7-镜像与拆分.md) |
| [骨架与约束](05-骨骼工具/index.md) | [Humanoid](05-骨骼工具/1-人型.md) [骨链与姿态](05-骨骼工具/2-骨骼操作.md) [Twist / Fan](05-骨骼工具/3-辅助骨.md) [HoAux](05-骨骼工具/4-HoAux.md) [copyR](05-骨骼工具/8-copyR与约束审查.md) [ARP 装配](05-骨骼工具/7-人型动画调试与ARP.md) [静置姿态](05-骨骼工具/6-其他.md) |
| [命名与映射](06-映射改名/index.md) | [骨链命名](05-骨骼工具/5-命名工具.md) [映射表与批量改名](06-映射改名/1-映射改名.md) |
| [RBF 与修型](12-RBF传递/index.md) | [Cage 与 KNN 传递](12-RBF传递/1-RBF传递.md) [BS 修型与驱动](12-RBF传递/2-BS修型.md) [服装适配](13-工作流/2-服装与修型.md) |
| [动画与动捕](08-动画/index.md) | [Action 与槽](08-动画/1-动画与槽.md) [原生刚体](08-动画/2-刚体工具.md) [HoFace](08-动画/3-HoFace.md) [Studio 联调](13-工作流/3-HoFace表情与面捕.md) [HoBody](08-动画/4-HoBody.md) |
| [Mod 工具](09-Mod工具/index.md) | [吸附同名骨头部](09-Mod工具/1-杂项.md) [形态键转脸骨权重](09-Mod工具/2-形态键转骨骼.md) [图集打包](09-Mod工具/3-贴图快速合并.md) |
| [检查与调试](10-检查/index.md) | [物体检查](10-检查/1-物体检查.md) [镜像修复](10-检查/2-网格镜像检查.md) [UV、网格与权重预览](10-检查/3-检查预览.md) |
| [导出与交付](11-导出/index.md) | [HoFbx](11-导出/1-FBX导出.md) [约束 IR v4](11-导出/2-骨骼约束导出.md) [骨骼集合](11-导出/3-骨骼集合导出.md) [人型动画](11-导出/5-人形动画.md) [HoCamera / STL](11-导出/6-相机与STL.md) [Unity 装配](13-工作流/1-HoFBX角色装配.md) |
| [OmniNode](20-OmniNode/index.md) | [节点树与挂载](20-OmniNode/1-启用与界面.md) [执行与调试](20-OmniNode/3-执行调试与缓存.md) [组与批处理](20-OmniNode/4-组与批处理.md) [节点参考](20-OmniNode/节点参考/index.md) [内置清单](20-OmniNode/节点参考/内置节点清单.md) [自动化接口](13-工作流/7-节点自动化.md) |
| [Physics World](20-OmniNode/物理世界/index.md) | [碰撞属性](20-OmniNode/物理世界/2-碰撞属性与预览.md) [MC2](20-OmniNode/物理世界/3-MC2网格与骨骼布料.md) [SpringBone](20-OmniNode/物理世界/4-SpringBone-VRM.md) [Jolt](20-OmniNode/物理世界/5-Jolt刚体.md) [XPBD](20-OmniNode/物理世界/7-XPBD网格与骨骼.md) [风场](20-OmniNode/物理世界/8-风场.md) [扩展清单](20-OmniNode/节点参考/物理扩展节点清单.md) [写回与烘焙](20-OmniNode/物理世界/6-写回调试与烘焙.md) |
| [配置与参考](00-开始使用/index.md) | [安装与兼容性](00-开始使用/安装与更新.md) [偏好设置](00-开始使用/偏好设置与入口.md) [操作索引](00-开始使用/操作索引.md) [快捷键](00-开始使用/快捷键与饼菜单.md) [内置资源](00-开始使用/内置资源与节点搜索.md) [已知问题](00-开始使用/常见问题.md) [样例工程](00-开始使用/练习文件.md) |

[全部工作流](13-工作流/index.md) · [版本记录](00-开始使用/版本更新.md) · [源码仓库](https://github.com/HollowAmeChan/HoTools) · [QQ 交流群 1017402879](https://qm.qq.com/q/YkNEsTDQUG)（入群填写 B 站昵称）

[故障排查](00-开始使用/常见问题.md) · [源码检索和维护](../docs/README.md) · [AI 技能](../AGENTS.md)
