# 工程副本与变更计划

## 先列清单

保留完整工程包或在私有目录重建相对关系，核对源文件和副本的 SHA-256。不要在云同步中的原工程旁试写。只解析可信本地文件。所有命令从技能目录执行，`$Blender` 指向对应版本的 Blender，`$HoTools` 指向可信插件包目录本身（目录名 HoTools，含 `__init__.py`），`$Work` 为实验目录。不能把插件 ZIP 当源码路径。

```powershell
$entry = (Resolve-Path -LiteralPath 'scripts/character_handoff.py').Path
$src = Join-Path $Work 'input/Source.blend'
$flags = @('-b','--factory-startup','--disable-autoexec','--python-exit-code','3','--python',$entry,'--','--hotools',$HoTools,'--blend',$src)
& $Blender @flags --out (Join-Path $Work 'scan')
if ($LASTEXITCODE -ne 0) { throw '先查盘点日志' }
```

看 `scan/inventory.json`。`rigs` 同时列出同场景控制架与交付架。`marks` 存原始标记和 Unity 目标名，`bones.calibration` 记录保存的 T-Pose。空映射、未知拼写、同一槽多人占用、部分标定需要核实。要改骨骼对应关系，按手册在副本重新确认 T-Pose。脚本不会猜测、自动摆正或负责换绑。`collections` 里核对父级和每根骨的多重归属。`auxiliary` 列旧辅助信息和语义组，`modules` 列 HoAux 模块。`constraints` 保留每个实际目标和影响值。`missingFiles` 包括离线图片及历史引用，检查其是否用于当前交付，缺失时不要宣称材质完整。

## 可直接生成基线

```powershell
$scan = Get-Content -Encoding utf8 -Raw -LiteralPath (Join-Path $Work 'scan/inventory.json') | ConvertFrom-Json
$plan = [ordered]@{
  version=1
  sourceSha256=$scan.sourceSha256
  armature='Main'
  meshes=@('Head','Body','Coat')
}
$base = Join-Path $Work 'baseline.json'
if (Test-Path -LiteralPath $base) { throw '改用新版本名' }
$plan | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $base -Encoding utf8
& $Blender @flags --plan $base --out (Join-Path $Work 'baseline')
```

将示例对象名换成盘点值。选本地、单用户、当前视图层可见、仅受该主架一个骨架修改器影响的网格。选全启用中 BS 修型实际写入的衣物和附件，缺少目标会拒绝交接。只做脸部对照时也要满足此约束。选不到对象先核对视图层，别自动加入全部物件。

## 一次只添加需要的段

有两版工程时，先按下面的命令逐网格查兼容性。`compatibility.json` 列出来源哈希、同名网格两版顶点数、基型和矩阵最大绝对偏差、可新增键、冲突和阻断原因。没有共同网格或阻断时保留各自版本。多个部件能接入也不保证整脸动作完整，例如只动睫毛仍可能露出虹膜。

```powershell
& $Blender @flags --compare --donor $BakedCopy --out (Join-Path $Work 'compare')
```

下表每一行是可追加到计划顶层的一项。`from`、组 ID 和拼写均来自刚才的盘点。不要照抄示例到任意模型。

| 想做什么 | 计划片段与限制 |
| --- | --- |
| 修正人型标记 | `"marks":[{"bone":"pelvis","from":"","to":"hips"}]`。清空用空字符串。同一次移槽须最终唯一。只改变映射，不改骨名。 |
| 添加到原有集合 | `"collections":[{"name":"Cloth","add":["Cuff.L"]}]`。保留其他归属，仅允许新增成员。 |
| 新建子集合 | `"collections":[{"name":"Cuffs","createUnder":"Cloth","add":["Cuff.L","Cuff.R"]}]`。新顶层用空的 `createUnder`。 |
| 微调已登记的局部复制旋转 | `"auxInfluences":[{"bone":"Cuff.L","groupId":"g_actual","constraint":"Copy","from":0.4,"to":0.38}]`。只接纳单一语义组中所属明确的启用 COPY_ROTATION，0 到 1。存在相关驱动、Action 或 NLA 时另审，不覆盖。新建扭转、扇形、模块化辅助骨交回 HoTools 生成器，保留来源与注册记录。 |
| 补登记已有驱动的服装 | `"correctiveScope":[{"mesh":"Sleeve","ruleId":"填入盘点值","count":15}]`。同一件衣服分别列出每条已确认的规则。只在全部目标的原有驱动、旋转源、姿态 ID、表达式与启用状态已核对时允许，在新版本把该物件加入原规则。不会生成新驱动，不会改键值、权重和碰撞。 |
| 单键缩放 | `"gains":[{"mesh":"Head","keys":["jawOpen"],"scale":0.9}]`。只改该网格指定键相对 Basis 的几何差量，范围 0 到 2。联动的牙舌、眼眶等是否一起改应独立决定。 |
| 接收其他工程分支的新键 | `"donorSha256":"填入该版哈希","copies":[{"mesh":"Brow","keys":["browInnerUp"]}]`，执行时另传 `--donor` 指向该副本。仅接收同名网格且顶点顺序、边、面环、基型与世界矩阵均匹配的键。坐标与矩阵逐分量绝对容差 0.000001。只复制差量和滑杆界限，不带入权重、驱动、动作、材质或控制架。已有同名键停止。 |
| 交给 Unity 逐键测量 | `"face":{"meshes":["Head","Teeth"],"keys":["jawOpen","mouthClose"]}`。要求这些网格上每个指定键都存在。不同通道集合分开跑。网格上键存在且位移为零可能合理，跨所有目标都不动时需复核。 |

修改版命令使用新的 `--plan` 和 `--out`。计划不接受任意 Python。若要移动单个顶点或调整骨骼权重，另起专用副本，固定允许变更的顶点、权重与基型，复查后将其作为新的输入。不要利用全局改名或执行工程内脚本跨过检查。

## 检查衣服修型

`rigs[].correctiveDrivers` 逐键列出驱动所属骨骼、规则 ID、是否仍在影响列表和是否与当前 HoTools 表达式匹配。`unlistedCorrectives` 列出已选择的网格中，Blender 有活动 HoTools 驱动而静态导出没有相应目标的项。先看 Blender 在已知控制姿态的实际键值，再对照 Unity 运行时的目标。拆分衣物后遗留的驱动可能需要同步，也可能是用户有意关闭。不能凭同名键或一份诊断自动补齐。

先对照没有布料的同一姿态，再独立测 Magica Cloth 2，尤其注意袖口、腋下与垂带。需要改 FBX 时先确认用户选择。不能把调阻尼当成解决漏修型的方法。

## 单独处理只供制作的外部控制

静态 Humanoid + 成键的资产常带 ARP 和面部控制。先完整导出并看 `constraints`、导出 IR 的 `sources`、`diagnostics` 和场景里的控制对象。逐项确认目标在外部、效果已由静态绑定或成键接收，且不再需要实时约束。不要按 UNKNOWN 标签一刀切，未报错的外部控制也需统计。

只有确认范围才可加入例如 `"exportOnlyOmit":[{"controlRig":"FaceRig","type":"COPY_TRANSFORMS","name":"Transfer","count":12}]`。只匹配外部控制骨架、类型和精确名称，校验预期条数与目标骨，拒绝辅助骨和已登记成员。仅支持 COPY_TRANSFORMS、COPY_LOCATION、COPY_ROTATION。先另存并复开，然后只在内存导出阶段移出。逐项记录 `export-only.json`，保存的 `Character.blend` 仍可编辑。若需要动作控制关系，走主架动作烘焙，不能用这个静态选项代替。

## 交接与回退

- 对照 `inventory.json`、`plan.json`、`reopened.json`、`export-only.json` 和 `Character.blend`。静态导出不开应用姿态、应用约束、近似转换或生成 MCH。HoFBX 清单中可能未列实际生成的 Humanoid 文件，收齐 `model/` 全部文件并核对 `handoff.json` 哈希。
- `requiresReview` 表示约束 IR 有诊断或存在未列出的活动修型驱动。输出目录即使有 FBX 也不能据此认定成功。要看进程退出码和最终交接记录。再由 Unity 实际复开 Avatar、集合、HoAux、衣物修型及表情。对照实验见[验收记录](verification.md)。
- 退回时指回上一版输入与对应装配，保留其原 `.meta`、预制体、贴图相对路径和计划。不要向已导入目录覆写新 FBX。交接记录只覆盖清点的对象和文件，不是整个工程的备份。
