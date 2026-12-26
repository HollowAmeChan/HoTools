# 配置与参考

[HoTools](../../README.md) · [功能索引](../index.md) · [生态工作流](../13-工作流/index.md) · [操作 ID](操作索引.md)

**Blender 4.5.8 LTS / Windows x64 / Python 3.11**　本文档的发布基线为 [v20261226-154933](https://github.com/HollowAmeChan/HoTools/releases/tag/v20261226-154933)。同一插件版本号可对应多个构建，差异按发布标签记录。

| 参考 | 范围 |
| --- | --- |
| [版本更新](版本更新.md) | 发布增量、组件范围、旧入口和工程迁移 |
| [安装与兼容性](安装与更新.md) | Blender / Python 对应关系、发行物、更新与回退 |
| [模块与入口](偏好设置与入口.md) | 默认开关、编辑器上下文、活动对象和写入范围 |
| [操作索引](操作索引.md) | 按 `bl_idname`、注册名称查询插件操作与所属模块 |
| [快捷键表](快捷键与饼菜单.md) | HoPie、HoTab、直接操作与原生键位冲突 |
| [资源与搜索](内置资源与节点搜索.md) | HoGN、HoMN、HoMat、HoCN、节点别名和拼音检索 |
| [已知问题](常见问题.md) | 注册、原生依赖、界面上下文、版本差异 |
| [样例工程](练习文件.md) | 重新分段、形态键传递、Humanoid、OmniNode 的输入与预期结果 |
| [封孔预览与提交](第一次补洞.md) | 模态操作的提交边界、撤销与拓扑验证 |

## 按扩展范围定位

- **HoTools 本体**　常规模型、骨架、形态键、导出与烘焙功能随包提供。内置资源库需单独注册。
- **[OmniNode](../20-OmniNode/1-启用与界面.md)**　内置可选模块。[Physics World](../20-OmniNode/物理世界/index.md) 作为扩展独立安装。
- **[外部工作流](../13-工作流/index.md)**　Studio、Unity 组件和 Shader 分别维护。各接口的数据约定、运行位置和导入方式见对应工作流。

## 检索与引用

- [操作索引](操作索引.md)、[内置节点](../20-OmniNode/节点参考/内置节点清单.md)与[物理扩展节点](../20-OmniNode/节点参考/物理扩展节点清单.md)按功能分组。用浏览器查找注册名或 `bl_idname`。例如 `bpy.ops.ho.mesh_flatten()` 对应 [`ho.mesh_flatten`](操作索引.md#ho.mesh_flatten)。
- 分享单条操作或节点可右键复制表内 ID 链接。GitHub 锚点使用小写，Blender 调用保留原始大小写。图像点开可看原始尺寸，场景下载在[样例工程](练习文件.md)。
- 本机检索从仓库根运行 `python tools/manual/lookup.py "Shape Key 镜像"`，可搜索术语、操作调用或节点，输出匹配小节和相对路径。
