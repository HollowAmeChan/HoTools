# 批量查口腔、唇线与鼻下侧影

先选目标机位、输入和允许变形范围，见[批量验收](batch.md)。以下用 PowerShell，`$blender` 是可执行文件，`$skill` 是本技能目录，`$work` 是 Git 外已建的本机测试目录，`$rig`、`$capture` 分别是保存好的动画版与面捕版。先用一个小样确认坐标系与可见面。采集脚本只读，`--api-text` 会执行指定的内嵌脚本，仅用于可信工程。

## 每套拓扑做一次映射

`oral.json` 使用评估网格的零基顶点。按 `objects` 中的顺序拼接，每个对象的索引加上前面所有对象的顶点总数。不要按点在世界空间的位置猜牙床或舌尖。用材质、连通块、选边和局部图确认。

| 字段 | 值与检查 |
| --- | --- |
| `objects` / `counts` | 网格名与相同顺序的顶点数。可选 `drive` 列出面捕时应同时驱动的 52 键网格，其余物件不动。 |
| `mm_per_unit` / `face_from_world` | 可选单位换算、固定 4×4 仿射矩阵。先转头部空间，再换算毫米。正前 −Y，向上 +Z，固定头位。 |
| `skin`，`rim`，`wall` | 三角面索引数组 `[[a,b,c],…]`，分别为遮挡用的完整外脸、唇缘、口腔内壁。包含对侧腮帮、眼下至鼻梁。不要拿裁出的口周做遮挡。 |
| `upper`，`lower`，`tongue` | 上牙、下牙、舌体各自的三角面数组。 |
| `root_upper` / `root_lower` | 牙根自由边 `[[i,j],…]`，从门齿到两侧后槽。必须是对应牙列的真实边，不要混入咬合缘。 |

`contour.json` 复用同一顶点编号。`rings` 填外、内两圈唇缝切边，两个等长无重复点的数组，同方向同起点对应且不共点。`corners` 填两个口角在环上的**位置**。`skip` 是口角附近不计局部折角的邻点数。`rails` 填从鼻下到上唇逐步下降的等长点列，把中线放在第一条，左右各补一条。`yaws` 可取 `[90,78,-78]`。顶点增删、重排、三角化方式、单位或头部基准变化后重建映射。采集器会核对求值前后点数与连接，允许多边形内的三角化对角线。映射仍要和工程一起做版本管理。

## 先采集，再并行复测

```powershell
$tools = Join-Path $skill scripts
$get = Join-Path $tools collect_oral.py
$oral = Join-Path $tools batch_oral.py
$line = Join-Path $tools batch_contour.py
$map = Join-Path $work oral.json
$rim = Join-Path $work contour.json
$api = 'Face.py'  # 换成本工程内嵌的脚本名
& $blender -b --factory-startup --disable-autoexec $rig --python-exit-code 1 -P $get -- --map $map --api-text $api --out "$work\library.npz"
if ($LASTEXITCODE) { throw '姿态采样失败' }
& $blender -b --factory-startup --disable-autoexec $capture --python-exit-code 1 -P $get -- --map $map --csv "$work\take1\samples.csv" "$work\take2\samples.csv" --out "$work\live.npz"
if ($LASTEXITCODE) { throw '实录采样失败' }
foreach ($group in 'library','live') {
    $points = Join-Path $work "$group.npz"
    & $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P $oral -- $points --out "$work\${group}_oral.json" --pitches -10 0 10 --divisions 7 --limit-mm 0 --self-zones upper lower tongue --reuse
    if ($LASTEXITCODE) { throw "口腔检测失败 $group" }
    python -B $line $points --map $rim --out "$work\${group}_lines.json" --reuse
    if ($LASTEXITCODE) { throw "轮廓检测失败 $group" }
}
```

- 动画版默认逐条复位并使用内嵌 `index()['library']['items']`。另存一份加 `--sequential` 测真实连续替换。`--cases cases.json` 可填 `[{"id":"tilt/open","use":["A25"],"shot":65}]`，也可给 `values`、`points_mm`。只在接口支持时给 `shot`。每行 ID 唯一，斜杠前是汇总分组。脚本试摆不能替代原生动作读回。
- 面捕版从[预处理](review.md)的完整 52 列表读取 0–1 有限数。原录与模拟关项分开跑。只有明确需要时加 `--disable eyeSquintLeft eyeSquintRight noseSneerLeft noseSneerRight`，不改变原表。用真实组合对线性叠加抽检，默认误差上限 0.003 mm。有非线性、变换依赖或抽检失败时改用 `--exact` 逐行求值。大段拆开跑，分段保留源行号。
- 输出使用新路径。`--reuse` 仅复用哈希、版本与选项一致的扫描报告。相同口部几何只做一次 BVH 测试，但保留每条来源。输出 `flagged` 代表待看，并不表示命令失败。报告中 `neutral` 单列中性。缓存、坐标、帧图留在研究区。

## 先跑同一组口型

[合成口型](../scripts/oral_cases.py) 用一组编号生成动画版参数 JSON 和面捕版 52 列 CSV。两份都只供测试，不带采集时间。默认 60 项检查中性、咀嚼、鼻下、两侧偏嘴、噘嘴与伸舌。下面的路径要尚未存在。

```powershell
$grid = Join-Path $skill 'scripts\oral_cases.py'
python -B $grid rig "$work\rig_mix.json"
python -B $grid capture "$work\capture_mix.csv"
python -B $grid rig "$work\dense_mix.json" --dense
python -B $grid capture "$work\dense_mix.csv" --dense
python -B $grid rig "$work\corners.json" --corners
python -B $grid capture "$work\corners.csv" --corners
python -B $grid capture "$work\negative.csv" --negative
```

- 交给采集脚本时，动画工程使用 `--api-text` 配合 `--cases "$work\rig_mix.json"`，面捕副本使用 `--csv "$work\capture_mix.csv"`。默认以中性为起点。两边按 ID 对比。动画接口需支持表内同名控制和 `jawChew`，异名工程先做映射。
- 动画版以 `jawOpen` 的剩余量加上 `jawChew` 表示咀嚼混合。面捕版保持原张颌量再叠加闭唇差量。单推 `mouthClose` 属于单独的反例，不能让它混进有效通过率。
- `--wide` 共 123 项，3 个大张口量各取 41 档吐舌。搭配[实录组合](combination-review.md)复核下唇遮挡、牙齿、舌腹和侧面轮廓。
- `--dense` 共 1,107 项，适合验证新模型的操作范围与半途穿插。先用默认组确认坐标系和通道，再加密。用户原始输入另外测，不能用这些合成值取代实录。眼睑、鼻皱及其他通道不在这组口部测试的评价范围内。
- `--corners` 单独测 576 项。相邻两行按角色左右镜像，固定偏嘴、噘嘴、伸舌和张颌四项的强度。适合找舌缘穿过口角的起点，也能查只改一侧造成的不对称。含极端合成值，与实录分开统计。
- 动画和面捕都用相同组别各跑一遍。单键外观一致也可能在混合后产生差别。实测有过面捕全过、骨架在噘嘴满值叠加偏嘴和大幅吐舌时仍擦到唇缘的情况。先检查舌尖有没有跟到唇口中心。用局部平滑联动补偏移后复查正侧、两边的斜侧、单通道与手调覆盖，避免在全局缩窄舌头。
- 局部修改后先比较各端点的顶点变化，找出姿态库里用到这些通道的条目。只重出涉及的预览，随后全库重读，核对姿态、缩略图及控制值。不要拿上次的渲染哈希给改过的文件背书。

## 怎样处理命中

1. `contacts` 覆盖 11 种部件组合，`--self-zones` 追加指定部件内部非邻接面的相交。共享顶点跳过。内衬两侧对脸皮单独看，唇线与内壁不能只看牙舌。闭眼片、眉片和唇内衬可能原本重叠，自交检测要先看中性和部件范围。
2. `roots` 是沿牙根边采样、向机位发射正交射线后的可见投影长度估计。默认九个偏航，补三个俯仰共 27 视角。若只在远侧后槽和俯视时成批出现，用完整头部追最坏样本的落点，排除遮挡面截断。再看同帧实际着色。`--limit-mm 0` 也受离散采样限制。镜头修形按目标偏航单独分组，可用 `--yaws 65 78 90`。故意开正侧修形再看正脸的异常单列。
3. `limits` 设在轮廓映射中，每个值为 `[下限,上限]`，不用的一端写 `null`。先跑中性和满意样本，再标定。示例 `{"lip_crossings":[null,0],"nose_rise_mm":[null,0.02],"seam_min_ratio":[0.1,null],"profile_back_mm":[null,0.25]}`。`lip_crossings` 是正投影严格相交。`lip_turn_deg`、环宽比和反向厚度用来找唇边尖角、夹薄和翻带。`nose_rise_mm` 找鼻下纵向次序反转，`profile_back_mm` 和 `profile_turn_deg` 找切片外轮廓的回折与突变。圆鼓的脸颊也可能抢到最外轮廓，结合局部点列、左右视角和画面判断。缺切片先补齐映射。
4. 对命中的峰值、首末帧和镜像取图，复现同一条输入和相机再改权重。多帧集中在同一片三角面时优先改共同来源。复测原姿态、上下游过渡、相反方向和实录。通过只说明已测的输入、采样密度和角度满足条件。
4. 牙根射线没有命中时仍要看牙冠的白色小块。把斜侧画面的小块反投影回可见三角形，分清牙冠、牙根、舌面反光与背景缝隙。偏口吐舌时尤其要看舌下和后槽。调整整排牙的运动幅度后，核对 30°–50° 近侧与反面机位。

## 从画面查回网格

[像素定位](../scripts/probe_visible.py) 用评估后的采样文件查正交机位。先用反馈帧复现原始相机，记录中心、画面宽度和偏航。取未缩放、无字幕、无二次裁剪的单机位 PNG。下例是一个 484×484 唇部特写的标定值，替换为本次渲染的值。

```powershell
$probe = Join-Path $skill 'scripts\probe_visible.py'
python -B $probe "$work\poses.npz" --label "组合/B03" --center 0 -108 1392 --size 484 484 --span 71 --yaw 46 --box 260 255 11 7
```

- `--center`、`--span` 是与采样同空间的相机目标点和整幅横向跨度，单位毫米。正前方在 −Y，Z 朝上，角度按度。相机无滚转、无偏移，像素为方形。Blender 使用纵向适配时先按画幅比例换算实际横向跨度。
- 像素从左上角的 (0, 0) 开始。单点可重复传 `--point 267 257`，返回部件、三角形顶点、重心坐标和相对深度。矩形用 `--box 左 上 宽 高` 汇总可见部件。可用 `--row` 指定 NPZ 的零基行号，源录制行号看 `labels`。
- 只计算分区表中三角面的几何遮挡。`unmapped` 表示没有击中所提供的面，不能据此判定露底。材质透明度、反光、抗锯齿和未映射的物件仍要看成图。用细小选框排除边缘混色，复测时保持机位、分辨率和输入一致。
