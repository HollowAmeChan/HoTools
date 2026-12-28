# HoTools 研发与维护

[插件首页](../README.md) · [用户手册](../Documentation~/index.md) · [AI 技能路由](../AGENTS.md) · [Ho 系列目录约定](https://github.com/HollowAmeChan/HoUnityTools/blob/master/docs/repository-layout.md)

## 资料归属

| 位置 | 收录内容 | 维护时机 |
| --- | --- | --- |
| [Documentation~/](../Documentation~/index.md) | 用户与 AI 共用的功能、限制、接口、资产与示例 | 功能提交同步更新相应页面和[版本记录](../Documentation~/00-开始使用/版本更新.md) |
| [docs/](README.md) 及模块内的设计资料 | 需求草案、实验、源码协议、验证记录和开发计划 | 在草案开头记录状态、适用版本、已验证与待验证的部分 |
| [AGENTS.md](../AGENTS.md) 与 [.agents/skills/](../.agents/skills/) | 任务路由、技能、脚本和只在该任务使用的参考 | 新技能按任务分目录，在路由表声明适用条件 |
| [README.md](../README.md) | 特色功能、近期增量、交付链路和下载入口 | 影响使用者选型、安装或跨端交付时 |

## 实现与协议

| 领域 | 源码旁的研发记录 |
| --- | --- |
| 角色装配 | [HoFBX](../Exporter/FbxExporter/README.md) · [验证矩阵](../Exporter/FbxExporter/VALIDATION.md) · [Humanoid 映射](../Exporter/docs/HUMANOID_MAPPING.md) · [权重挂点约定](../Exporter/WEIGHTED_ATTACHMENT_CONSTRAINT_CONTRACT.md) |
| 约束与修型 | [IR v4](../RigConstraints/docs/FORMAT_V4.md) · [覆盖范围](../RigConstraints/docs/COVERAGE.md) · [辅助骨设计](../BoneTools/hoAux/docs/HOAUX_DESIGN.md) · [BS Corrective](../Rbf/BS_CORRECTIVE.md) |
| 资产与界面 | [HoShader 节点结构](../HoAssets/hoshader_node_architecture.md) · [UV 交付](../UvTools/UV_DELIVERY.md) · [HoPie](../HoPie/README.md) · [人型调试](../BoneTools/HumanoidDebug/README.md) |
| OmniNode | [架构](../OmniNode/ARCHITECTURE.md) · [扩展契约](../OmniNode/EXTENSIONS.md) · [自定义节点](../OmniNode/Custom/README.md) · [测试](../OmniNode/tests/README.md) |
| 原生模块 | [构建与依赖](../_native/README.md) · [Python ABI](../_Lib/README.md) · [发布打包](../tools/build_release_zip.py) |

## 手册维护

直接编辑 Markdown。目录首页使用 `index.md`，内部链接写相对路径并保留 `.md` 后缀。图片和动图放在 [images](../Documentation~/images/)，预览链接到原图。示例放在 [samples](../Documentation~/samples/)，保留下载链接。每页从上级目录可达，移动路径时同步核对外部引用与旧书签。

- 新功能写清入口、上下文、输入与产物。跨端功能标明接收组件、数据如何生效，以及会覆盖什么。
- [操作](../Documentation~/00-开始使用/操作索引.md)和[节点](../Documentation~/20-OmniNode/节点参考/index.md)清单里的 `bl_idname` 保留原始大小写，行锚点和链接使用小写以匹配 GitHub。区分内置、独立扩展和开发版。
- 查找工具直接读取当前检出的 Markdown。下列命令从仓库根运行，无需构建站点或安装 Python 第三方包。

```sh
python -B -X utf8 tools/manual/lookup.py "Shape Key 镜像"
python -B -X utf8 tools/manual/lookup.py "bpy.ops.ho.mesh_flatten()" --json -n 1
python -B -X utf8 tools/manual/check.py
python -B -X utf8 -m unittest discover -s tests -p "test_manual*.py"
```

[文档检查](../.github/workflows/manual.yml)按 Git 跟踪的路径校验大小写、链接、目录可达性和清单结构，新增文件先纳入 Git。[发版流程](../.github/workflows/release.yml)跳过纯手册与技能测试更新。修改技能会触发发版。插件和动画沿用原安装方式，[技能 ZIP](../tools/build_skills.py) 独立附在同一发布页，含检索脚本、文字手册与原许可。图片、样例和源码链接固定到该次提交。

本地验证时运行 `python -B -X utf8 tools/build_skills.py --tag local --output _dist/HoTools-Skills-local.zip` 和 `python -B -X utf8 -m unittest discover -s tests -p "test_build_release_skills.py" -v`。归档只读取 Git 已跟踪的技能文件和检索所需的手册。个人参考、面捕素材、测试和缓存保留在本地。安装后自检见[安装说明](../Documentation~/00-开始使用/安装与更新.md#ai-技能)。

## 运行时核对

将目标发布包解压到独立目录，`--addon` 指向含 `__init__.py` 的 HoTools 文件夹。使用对应版本的 Blender，以下为命令行示意。

```sh
blender --background --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 --python tools/manual/check_blender.py -- --addon "/path/to/HoTools"
```

[脚本](../tools/manual/check_blender.py)在临时场景中启用插件和 OmniNode，比较操作与节点的注册标识、名称和分组，并实际创建节点。它不会执行操作或保存场景。核对已安装的 Physics World 可追加 `--physics`，开发版可追加 `--dev`。静态检查无法代替这一步。

## 迁移记录

手册来自 [原手册快照](https://github.com/HollowAmeChan/HotoolsDoc-Quartz/tree/f3f34dba3177557524b63c2eb24ad72c217ca8bd/source/content)，保留[原许可声明](../Documentation~/LICENSE)。后续维护以本仓库为准，阅读、检索和发版均不依赖旧站工具链。
