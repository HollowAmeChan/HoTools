# HoTools 仓库导航

用户手册和 AI 共用 [Documentation~/index.md](Documentation~/index.md)。先确认目标 Blender 版本、插件发布标签和扩展状态。默认参考 Windows x64 上的 Blender 4.5.8，发布包有独立的 Python ABI。

## 按任务选择技能

| 任务 | 入口 |
| --- | --- |
| 查功能、操作 ID、菜单条件、节点输入输出、版本差异或跨端交付 | [hotools-reference](.agents/skills/hotools-reference/SKILL.md) |
| 制作或审查面部绑定、BP 姿态、表情烘焙、设备回放与 HoFBX 主架动作 | [ho-face-rig](.agents/skills/ho-face-rig/SKILL.md) |
| 在原始工程副本调整辅助骨、骨骼集合、人型标记或局部键，烘焙 HoFace 并交给 Unity 回读 | [ho-character-handoff](.agents/skills/ho-character-handoff/SKILL.md) |

## 资料与验证

- [生态工作流](Documentation~/13-工作流/index.md)按交付物查接收端，说明自动导入、手动应用和运行时求值的边界。
- [研发索引](docs/README.md)收录实现、协议、实验和维护命令。功能可用性用目标发布版本的源码与实际注册结果核对，设计稿仅作背景。
- 功能变化同步更新相关手册页、清单和[版本记录](Documentation~/00-开始使用/版本更新.md)。技能放在 `.agents/skills/<name>/`，同一事实优先链接手册，避免在提示词里复制参数表。
- 从仓库根运行 `python -B -X utf8 tools/manual/check.py`，新增文件须已纳入 Git。注册变化按[维护说明](docs/README.md#运行时核对)在独立的 Blender 后台进程复查。
- 新增或迁移技能时，把「验收后清理」写进各自的 `SKILL.md`，确保单独安装也能区分交付、回退依赖和任务独占的临时产物。跨对话借用结束前保留现场。
