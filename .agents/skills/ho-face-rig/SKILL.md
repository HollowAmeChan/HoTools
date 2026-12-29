---
name: ho-face-rig
description: Blender 二次元面部绑定与表情制作。用于检查拓扑、可选的四权重上限、牙舌和眼神光，制作手调骨架、ARKit、VRC、VRM、已有 MMD 原键的骨骼近似与姿态资产，分析本地动画或 Live2D 片段，把骨骼表情烘焙成 ARKit 52 形态键，或通过 HoTools 的 HoFBX 烘焙主架动作。也用于面捕审查、查阅本机面捕参考库、对照 VRCFT 和原生 52 键，以及把设备实录的 CSV、JSON 或 JSONL 参数离线回放成复查视频并按反馈复测。
---

# 面部骨骼与表情制作

已有原生 HoFace 清单，只需挑选指定键重烘，或准备交给 Unity 检查时，使用 [ho-character-handoff](../ho-character-handoff/SKILL.md) 的无界面分版流程。旧工程先按本技能辨明标记和姿态归属。

从用户这一轮的目标选一条路线。先读对应的短文档。沿用角色自己的模型、名称、坐标、工程目录、控制方式与可接受的夸张程度。已做的表情优先作视觉基准，参考表多出的条目要单列，不能默认为待做项。

| 入口 | 打开 | 可直接运行 |
| --- | --- | --- |
| 盘点真实表情、拓扑、牙舌和拆分网格 | [模型处理](references/model.md) | [audit_face.py](scripts/audit_face.py) |
| 检查四影响上限并试算权重 | [四影响试算](references/model.md) | [fit_four.py](scripts/fit_four.py) |
| 调控制能力、分层、布线或修穿插 | [绑定](references/rig.md) | [镜像、唇线与权重验收](scripts/check_mirror.py) |
| 批量制作姿态、混合和缩略图 | [表情制作](references/poses.md) | [batch_poses.py](scripts/batch_poses.py) · [批量缩略图](scripts/batch_preview.py) |
| 从片段找时序和机位特化 | [视频逆向](references/video.md) | [sample_video.py](scripts/sample_video.py) |
| 确认动画、面捕的交接范围 | [交接边界](references/delivery.md) | 核对版本与目标 |
| 烘焙面捕专用相对形态键，核对咀嚼差量 | [ARKit 烘焙](references/bake.md) | [bake_arkit.py](scripts/bake_arkit.py) |
| 烘焙骨骼动画、排除控制架并复读 FBX | [HoFBX 动画](references/hofbx.md) | [check_hofbx.py](scripts/check_hofbx.py) |
| 批量查牙槽、舌、眨眼与角度，减少重复求值 | [批量验收](references/batch.md) | [采样与命令](references/batch-tools.md) · [合成输入](scripts/oral_cases.py) · [采集](scripts/collect_oral.py) · [牙舌与内壁](scripts/batch_oral.py) · [唇缘与鼻下](scripts/batch_contour.py) · [像素定位](scripts/probe_visible.py) |
| 从实录找代表组合、对照手拉版和原生模型 | [实录口型横评](references/combination-review.md) | [取实际样本](scripts/measured_cases.py) · [张嘴吐舌](scripts/oral_cases.py) `--wide` |
| 面捕审查、查经验与同帧对照 | [面捕参考库](references/面捕参考库/README.md) · [接入与管理](references/references-local.md) | [reference_shelf.py](scripts/reference_shelf.py) `--status` 或 `--case M03` |
| 检查同眼叠加、牙弓刚性和参考模型的实际键 | [实录与几何测量](references/measure.md) | [measure_mix.py](scripts/measure_mix.py) |
| 安排录制、用参数渲染视频、定位和迭代 | [实录复查](references/review.md) | [整理](scripts/prepare_capture.py) · [回放](scripts/review_capture.py) · [固定机位加速](scripts/linear_preview.py) · [对照](scripts/compare_reviews.py) |
| 交付多段视频、逐帧核查用户反馈 | [复查第 5–8 节](references/review.md) | [合成](scripts/compose_review.py) · [侧面短片](scripts/profile_cases.py) · [本地播放器](scripts/review_page.py) · [抽取疑帧](scripts/feedback_window.py) |

## 工作流程

1. 确认这次要改的版本、原件和交付范围。研究中间件留在研究工作区，实际绑定在角色工程的新版本里。原始美术文件只读，调用后台 Blender 优先。避免碰用户正在编辑的场景、恢复文件、偏好与资产库路径。新增快捷键或改变默认操作前先确认，获准的接管项要在 HoTools 偏好设置可见。
2. 核对模型的单位、头坐标系、角色左右、网格与相对形态键。先运行无需项目脚本的盘点工具。独立检查原有第三方衣物、身体驱动和本轮面部驱动，区分报错来源。
3. 用真实镜头判读正面、斜侧、正侧的差异。面捕审查遇到同眼叠加、牙舌或闭唇联动问题，查[面捕参考库](references/面捕参考库/README.md)隔离变量，再回到目标角色复测。常规能力先覆盖原表情，特写修形单独可关，保留手调层。遇到穿插先复现具体权重、角度、对应骨与相交三角形，再调整信号。
4. 每次新绑、重排、改权重或重拟合后，另存并重开，用 [check_mirror.py](scripts/check_mirror.py) 验证静置位置、局部轴、支点、权重与原生 X 镜像。记录无法确认的配对和设计性偏差。按[控件显示与原生集合](references/rig.md#控件显示与原生集合)检查形状、尺寸、镜像、层级和实际点选。用原生姿态和脚本各摆一次，检查局部替换、同时输入、关键帧回放、运动中间值、头部随动、牙舌以及高光方向。仅在不会保存的独立后台进程中移除形态键验证骨骼独立性。
5. 按用户指定的展示方式交付。优先姿态资产和内嵌缩略图，附一份轻量索引。只把影响使用的限制、未覆盖场景与自主选择写给用户。

`$skill` 表示本文件所在目录。脚本支持 `--help`。当前 HoFace 工作流在一份工程内保存姿态清单和面捕形态键。场景里的清单按指定骨架索引本地 Action。烘焙只读已保存的姿态。单键只写选中输出，不自动重烘关联键。旧工程的独立副本脚本仍可单独使用。实录复查只依赖时间、通道与设备说明。无需连接录制程序，不能把测试信号说成实录。批量建库调用可信工程中的面部脚本接口，不能把一个角色的骨名、毫米数、顶点序号、VRC 扩展或默认相机直接套到下一个角色。新角色先对接该接口或写适配器。

## 验收后清理

- 需要临时产物时，新建本任务独占的目录，登记路径和借用方，交付另存。只读排查不删文件。
- 保留原始 `.blend`、动作、面捕原片、姿态库、烘焙结果与回退版。复开确认外部文件引用和最终表情样本，保护自动保存和恢复文件。
- 只按登记清单逐项核对真实绝对路径、目录内容、跨对话交接、任务队列、进程和锁。路径越界、涉及符号链接或目录联接、混有外来文件或未交付改动、仍在用或归属不清时跳过。进程退出不代表借用结束。不要停其他任务或清扫共享目录。
- 验收通过、确认交付不依赖临时目录且所有借用方已释放后，直接删除本轮独占且不再需要的临时工程及缓存、逐帧图和验证视频。保留正式工程、源文件、恢复备份和用户指定内容。待复核或验收未过时保留现场。清后复查交付引用，简述结果及跳过原因。
