# 原生 HoFace 指定键烘焙

先查[HoFace 手册](../../../../Documentation~/13-工作流/3-HoFace表情与面捕.md)。此脚本读取场景已登记的当前表情骨架、清单和姿态，不按 Action 名猜归属，不运行工程内代码或启动面捕。原生清单不存在时优先找作者已烘焙版。旧式工程由 `ho-face-rig` 单独检查。

变量见[工程副本](plan.md)。`$inputCopy` 是可信的表情工程副本。在本技能目录执行。

```powershell
$tool = (Resolve-Path -LiteralPath 'scripts/bake_hoface.py').Path
$flags = @('-b','--factory-startup','--disable-autoexec','--python-exit-code','3','--python',$tool,'--','--hotools',$HoTools,'--blend',$inputCopy)
& $Blender @flags --out (Join-Path $Work 'book')
if ($LASTEXITCODE -ne 0) { throw '先核对原生清单' }
$book = Get-Content -Encoding utf8 -Raw -LiteralPath (Join-Path $Work 'book/book.json') | ConvertFrom-Json
& $Blender @flags --source-sha256 $book.sourceSha256 --uid $book.uid --mesh Head --mesh Teeth --key jawOpen --out (Join-Path $Work 'baked')
```

1. 确认 `book.json` 的对象范围、`available` 和依赖。命令必须逐一列出**当前勾选烘焙的全部网格**。只处理其中一些时先在独立版本中明确修改清单范围，再重新盘点。
2. `--key` 可重复。底层调用 HoFace 的 `bake.prepare` 和 `bake.commit`，使用该清单内的中性姿势、口闭扣除与舌头背景规则。指定 `jawOpen` 后要检查其牵连的 `mouthClose` 等输出，不擅自多烘。旧键冲突会停止。核对后为每个允许重烘的现有目标增加一项，例如 `--replace Head/jawOpen`。不允许通配。
3. 交付条件为进程成功、`Baked.blend` 可复开、存在 `baked.json` 且范围和变化满足要求。复查牙齿、闭口、半开口、露舌、双侧眼睛与原 MMD 表情。试运行与真实姿态分别记录。
4. 多个骨架修改器共存时，保留制作工程。在干净的同拓扑主架副本上使用[指定键转移](plan.md)接收新键。禁止把表情控制器作为第二个 Humanoid 导入。已在成键主架的网格可直接做静态交接。

权重流另行核对。Blender 预览接收的是最终键值；HoUnityTools 的参数接收器读取原始信号，经 Value 后交 IR 输出到显式网格。直接把最后的键值再套原设备曲线会造成重复处理。
