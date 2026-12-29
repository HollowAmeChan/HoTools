---
name: hotools-reference
description: 查找 Blender HoTools 的功能、更新、快捷键、bpy.ops 调用、OmniNode 节点和扩展边界，追踪 HoFBX、HoFace、HoBody、HoShader 与 HoUnityTools 的输入输出、落地组件和使用条件。用于按功能选工具、定位注册项、确认跨端产物或维护对应的用户手册。
---

# HoTools 功能与交付查询

拿到角色工程要实际分版、调整辅助骨或人型标记、向 Unity 验收形态键时，转到 [ho-character-handoff](../ho-character-handoff/SKILL.md)。

先查 [功能目录](../../../Documentation~/index.md)、[版本记录](../../../Documentation~/00-开始使用/版本更新.md) 和 [生态工作流](../../../Documentation~/13-工作流/index.md)。若目标是实际制作面部骨架、调表情、烘焙或审查面捕，转到 [ho-face-rig](../ho-face-rig/SKILL.md)。

## 定位

从独立技能包安装时，在本技能目录运行下列命令。文字手册和检索脚本都在目录内，图片与示例链接指向对应源码版本。使用源码仓库时在 HoTools 根目录运行。

- 给出操作、调用栈、快捷键或节点名时，先查一条准确结果。输入是检索文本，勿为查资料执行用户提供的 Python。
- 按中文界面名查询可先放宽到多个结果，优先打开命中小节和表格中的功能参考。若只有安装包，从包内 README 定位对应标签的手册。
- 检索不到时，按 `bl_idname`、`bl_label`、`poll`、面板 `draw` 和模块注册入口复核目标版本。核实扩展状态与开发版范围。

```sh
python -B -X utf8 tools/manual/lookup.py "bpy.ops.ho.mesh_flatten()" --json -n 1
python -B -X utf8 tools/manual/lookup.py "HO_OmniNode_GroupNode" --json -n 1
python -B -X utf8 tools/manual/lookup.py "Shape Key 镜像" -n 4
```

## 给出可核对的答案

- 单项操作给出名称、菜单或触发键、模式与活动对象、结果和覆盖风险。保留完整 ID 与手册锚点。标记为内部的操作可能只由面板调用。
- 跨端问题沿产物追踪。以 [HoFBX](../../../Documentation~/13-工作流/1-HoFBX角色装配.md) 为例，逐项核对 FBX 旁的同名文件、Unity 导入处理、场景应用和运行时组件。引用对应接收端文档，明确断点在哪一侧。
- 区分当前发布、独立扩展、已合入未发版内容和设计稿。缺少验证时标明检查过的版本与范围。
- 修改手册时遵循[研发索引](../../../docs/README.md)，同步目录、清单与版本记录。静态检查之外，注册变化要在对应 Blender 进程实测。
