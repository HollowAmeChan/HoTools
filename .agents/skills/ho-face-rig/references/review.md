# 从实录参数复查形态键

先确认用户提供的是已经停止写入的参数记录。保留文件名和哈希，优先用已有数据。设备、软件版本、镜像约定和段落说明只写已知信息，未知留空。输入和复查视频留在本地。这里不采集摄像头、连接设备、运行作品规则、改偏好或保存 Blender 文件。测试夹具必须写 `--kind test`，来源不明写 `unknown`，仅已确认的实录用 `recorded`。测试片禁止当作实录验收。

## 录什么

首次只需一段日常表演，顺手录 20 秒左右即可。建议放松看镜头，往边上瞟一眼，笑着说一句“我才没有在意”，顺手鼓一下腮再放松。有哪段用哪段，忘了动作、做不到单边或追踪给不出某个通道都照常回放。不要求逐项对码或用嘴刻意控制下巴。

下表供分析者按缺失能力选取复测动作。先从已有录制找峰值、相邻帧和近中性段，只有实录确实无法覆盖某个待决问题时，再建议一个简单补录动作。左右按表演者本人。

| 编号 | 表演 | 观察重点 |
| --- | --- | --- |
| 01 眼睛 | 交替单眨、慢闭、侧看眨眼、大笑眨眼 | 漏瞳、高光与眼皮 |
| 02 眉眼 | 挑眉、八字眉、皱眉，交替只动眼与只动嘴 | 眉眼错拍、左右串动 |
| 03 颌与闭唇 | 慢慢张嘴，模仿嚼东西，再咧嘴笑 | 张颌和闭唇的叠加，牙根、咬合线 |
| 04 嘴形 | 嘟嘴、圆唇、展宽、呜咿交替、卷唇、上下露齿，设备支持时吐舌 | 唇缘、牙弓、舌出中途和退回 |
| 05 不对称 | 单侧笑与撇嘴、嘴和下巴反向、单眨配对侧嘴角 | 方向、嘴角折线 |
| 06 腮 | 缓慢鼓气放气，交替鼓腮和嘟嘴，转大笑、笑闭 | 腮袋与苹果肌，组合串动 |
| 07 说话 | 慢、快两遍五元音和短句，换表情说同一句 | 唇齿过渡和高速闭合 |
| 08 表演 | 先侧眼，再嘴硬说“我才没有在意”。躲开视线、鼓腮、突然反驳、憋笑、放松 | 眼神先动，眉眼和嘴错开，强度变化 |

## 1　整理输入

`$skill` 指向本技能目录。`$inputFile` 是本地参数文件，`$ready`、`$output` 是两个尚不存在的目录。先看报告，再决定取哪一段渲染。

```powershell
$prepare = Join-Path $skill 'scripts\prepare_capture.py'
$render = Join-Path $skill 'scripts\review_capture.py'
python $prepare $inputFile $ready --kind recorded --fps 30
Get-Content -Raw -LiteralPath (Join-Path $ready 'quality.json')
```

- 支持 UTF-8 CSV、JSON 帧数组、`{"metadata":{},"frames":[...]}`、每行一帧的 JSONL，兼容 HoFaceStudio 的 `hoface.record` v1。每帧可直接写列，或把通道放在 `values`、`weights`、`coefficients`、`parameters`、`BlendShapes`。支持命名字典、`[{ "k":"JawOpen", "v":0.2 }]` 或配有 `names` 顺序表的数值数组。
- 读顶层 `time`、`timestamp`、`time_ms` 等字段，支持带时区的 ISO 8601。亦可指定 `--time-key` 和 `--time-unit s|ms|us|ns`。无单位时按秒。时间码支持 `HH:MM:SS.sss` 和带帧号的非丢帧格式 `HH:MM:SS:FF`，后者需 `--source-fps`。无时间列时只根据已知源帧率及帧号或行序推算，报告标为 `inferred_clock`，字幕标 `est.`。`--fps` 是输出帧率，可填 `30000/1001`。`--start`、`--end` 按首个有效时间起的秒数选窗，含起点、不含终点。
- `--device` 和 `--software` 填型号和版本即可。标准通道自动忽略大小写、空格、连字符与下划线，左右按角色自身。特殊命名用 `--mapping 文件.json` 显式映射，例如 `{"open":"jawOpen","unused":null}`。百分数输入加 `--scale 0.01`。同一行多项指向同一通道会停止。
- HoFaceStudio 选「连接与回放 → 开始录制」，用新文件并在完成后「停止录制」。读 `kind=frame` 的 `time` 会话秒、`tracked` 与 `values` 原始参数。起始时间可以很大。作品的 `.value.json`、`.ir.json` 和仅有头部旋转的记录都无法替代面部通道。先确认确实有脸、`JawOpen` 或眨眼等通道随表演变化。

`raw.jsonl` 保留源行号、原时间和原值。`samples.csv` 是按源顺序排列的 52 列数值，空项保留为空。`quality.json` 记录来源与哈希、映射、采样间距、失踪行、异常时间、缺失值、越界、静止通道和颌唇配对。逐通道统计排除明确丢脸的行。规则采样时用标称源帧率或正时间差中位数估算，间距超过 1.5 个周期记为疑似丢帧。若间距呈明显分簇，脚本记录 `bursty_clock`、到达时间与长间隔，`estimated_drops` 留空。短时间内连续到达的多条记录不意味着摄像头帧率特别高。

`timeline.csv` 单独保留复查输入。按恒定帧率取最近实测行，等距取早，重复时间用最后一行，末帧允许至多 1 ms 的时间舍入。时间倒退需拆开会话。规则输入的最近邻阈值为 0.75 个周期，成批到达时至少为时间差第 95 百分位数的 60%。可用 `--max-distance-ms` 指定阈值。超出距离标 `GAP`，未追踪标 `LOST`，缺全部通道标 `EMPTY`，默认仅在复查视频中回中性。若按前值保持检查断档，可显式给 `--on-gap hold`。这时只在远离实测点的时间空档使用紧邻的上一条记录并标 `HOLD`，不会寻找更早的值跨过已知丢脸或空数据。`PARTIAL` 将缺项置零，`CLIP` 标示越界压到 0–1。`PAIR` 指 `mouthClose > jawOpen`，仍独立直通，不暗改为同量。脚本不做平滑、镜像、曲线修饰或头眼姿态推断。

**先验证时序再长渲。** 羽啾的一次实录中，毫秒内连续收到多行，随后几十毫秒没有新行。按旧的中位间隔直接置零曾让首段 2148 帧中 782 帧误回中性。该批使用 `--fps 30 --max-distance-ms 33 --on-gap hold`，全片 8270 帧中 47 帧标注了保持。复查必须用样本自身的时间和状态，不能对其他设备照搬阈值。除了视频，还要扫描全部原始行的峰值。一个很短的吐舌可能只在两帧出现。

## 2　后台直接驱动

场景中有多个头、旧版网格或隐藏的法线源时，用 `--mesh Body --mesh 眉` 这种方式逐个列出本次驱动的全部网格。省略时扫描当前场景。列出的每件都要有完整的 52 键。此选项只限定驱动对象，不隐藏其他物件，不改通道值。离线几何检查可用[采样与批测](batch-tools.md)的显式关项选项，录屏与数值对照要注明使用哪份输入。

只打开已中性复位且各面部网格都带 52 个同名相对键的烘焙副本。`$blender` 为 Blender 可执行文件，`$copy` 为副本路径。`$ffmpegDir` 指向含 FFmpeg 和 ffprobe 的目录，FFmpeg 需支持 libass、libx264。已在 PATH 时可省略 `--ffmpeg-dir $ffmpegDir`。

```powershell
& $blender -b --factory-startup --disable-autoexec $copy -t 4 --python-exit-code 1 -P $render -- $ready $output --view yujiu --size 384 --samples 8 --ffmpeg-dir $ffmpegDir
```

`--view yujiu` 复用羽啾整脸机位和着色，可加 `--yaw 30`。要看接触局部可加 `--focus mouth` 或 `--focus eyes`。后两者仅在一次性渲染中隐藏对应遮挡物，不启用机位修形。加 `--height 396 --size 816` 可构图为横向特写。默认 CPU 和降噪。平涂材质先做同帧试渲，确认后可用 `--no-denoise` 保住线条，支持的设备可选 `--compute OPTIX`，仅影响后台进程。二次合成可用 `--crf 12`。其他角色用默认 `--view scene`，先在副本安排好相机。渲染保持场景当前帧，直接写入所有受控网格的键值。输出 `review.mp4` 烧录来源类别、零基视频帧号、相对秒、源行和状态。`review.csv` 关联到原始时间和采样偏差，`review.json` 记录网格、版本、哈希和解码验证结果。加 `--keep-frames` 可留无字幕 PNG。

### 长片加速与回退

固定机位、静止骨架、线性形态键的长片可加 `--linear-preview`。先用同一输入跑短窗，检查 `review.json` 的 `evaluation`。默认保留逐帧直接求值。头部动画、可见性动画、动态变形、光照或材质参数联动等情况用原场景直接渲染。

`fixed_linear` 会在独立临时场景还原各受控网格的求值坐标。几何抽检包含首尾、各通道峰值、总量峰值和沿时间分布的样本，偏差须在 0.003 毫米内。按输入差异选至多五帧，和原场景同机位比较 RGB。8 位平均绝对差至多 0.02，峰值至多 64，任一分量差超过 4 的像素比例至多 0.02%。这些是加速验收条件，不能代替美术判断。

不符合条件会退回 `direct` 并记录原因。先查视口与渲染开关、法线传递、遮挡和图层。几何一致仍可能因自定义法线变化而需要直接渲染，保留原有阈值。复核争议帧时用原场景重放。缓存仅用于出片，不能写回资产或作为交付几何。

## 3　核对

从 `F → review.csv → timeline.csv → raw.jsonl` 回查疑帧，并看前后帧和邻近原值。先查左右、缺项、失踪、时间跳变和过界，再评估眨眼遮挡、瞳孔、牙舌、闭唇与张颌叠加。优先复测同一小窗的正面和斜侧。固定机位直驱只验证烘焙后线性组合，无法验证设备端识别、实时延迟、其他软件的混合规则或完整骨骼修形。

遇到半闭、双重闭眼或牙列断开时，先按[实录与几何测量](measure.md)查输入峰值、实际受影响部件和遮挡。同眼眨眼与挤眼的和允许超过 1。保留原始通道，输入端关项与旧录制的模拟对照分开标注。记录是哪一侧、哪一帧及使用的输入开关。

需要横向审查时，按[面捕参考库](面捕参考库/README.md)选择相同动作。用合成案例分离输入、控制器和部件联动，保留目标角色的源行、时刻和视角。合成案例不能取代实录复测。

## 4　收到反馈后迭代

收到截图先确认视频版本和帧号，再按[实录口型横评](combination-review.md)取这一行、相邻过程和同类代表行。将手拉基线、上一版、新版和合适的 VRC 参考并排。新的验收组合记下源行、通道禁用项与角度。

1. 用视频帧号和画面侧别定位。记录当前机位、输入源行、顶点或网格和前后各 3–6 帧。查原值、空值、方向和设备饱和。无法区分的情况先用同一组参数看另一角度。本流程只读取表情通道，录制中即使有头部旋转也保持固定机位。
2. 保留原文件与同一份 `timeline.csv`。单项有偏差先改源姿态或烘焙修正，叠加才出错就隔离最小组合，单独检验加法与原生驱动差异。不得靠重录、改原始输入或另选好看的帧掩盖回归。静态中性 OBJ 只能核对结构。动态参考脸需要确实支持对应通道并注明来源。
3. 重烘新副本，固定视角、分辨率和采样复渲。指定新的目录 `$before`、`$after`，各包含一次上述流程的成片、索引和报告。下面的脚本会逐帧核对来源、时间线、源行、帧率、投影和两段视频的哈希。若仅比较同一模型的两个机位，加 `--views`。不同来源、不同时间窗、测试与实录混用都应当拒绝。

```powershell
$compare = Join-Path $skill 'scripts\compare_reviews.py'
python $compare $ready $before $after $newOut --left "调整前" --right "调整后" --ffmpeg-dir $ffmpegDir
```

4. 输出 `compare.mp4`、同帧的 52 项 `compare.csv` 和 `compare.json`。字幕下方只显示当前最大的几项，精确定位查 CSV。先看原疑帧和相邻帧，再把同一版跑回中性、03/04/06/08 与旧反例。记清什么修好了、哪些条件仍会穿、输入是否缺失。只交付用户需要看的对照，过程文件留在研究目录。

## 5　同帧三机位交片

只在需要集中定位问题时合成。主片只放正脸与同角度的眉眼、唇齿。脚本强制三机位同模型、同记录、同采样时间轴。每段都有全片零基帧号和章节，底部通道顺序固定。左、右按角色自身。闭唇数值变橙仅提示配对关系。右侧特写为检查临时移开局部遮挡。输出为 `review.mp4`、`index.csv` 和 `sequence.json`，后两项供脚本定位。

```powershell
# $ready 直接用同一份预处理输入。四个输出目录均新建
& $blender -b --factory-startup $copy --python-exit-code 1 -P $render -- $ready $front --view yujiu --size 816 --samples 16 --no-denoise --crf 12 --ffmpeg-dir $bin
& $blender -b --factory-startup $copy --python-exit-code 1 -P $render -- $ready $eyes --view yujiu --focus eyes --yaw 42 --size 816 --height 396 --samples 10 --no-denoise --crf 12 --ffmpeg-dir $bin
& $blender -b --factory-startup $copy --python-exit-code 1 -P $render -- $ready $mouth --view yujiu --focus mouth --yaw 42 --size 816 --height 396 --samples 10 --no-denoise --crf 12 --ffmpeg-dir $bin
python "$skill\scripts\compose_review.py" $sequence --title "面捕复查" --clip "自然表演" $ready $front $eyes $mouth --ffmpeg-dir $bin
python "$skill\scripts\review_page.py" $sequence --prepared $ready --jump 0 "开头|jawOpen"
```

多段时按顺序重复 `--clip` 和 `--prepared`。核对分段、源行、标记、所有帧时间戳和首尾画幅。页面把 52 路数值和原始行嵌入本地 HTML，无需服务器。把 `review.html` 和 `review.mp4` 放一起。页面含实录参数，按私有工作文件管理。网页按 ← → 逐帧，输入帧号后回车，点击曲线跳到最近的回放帧。使用“复制定位”再粘贴给协作者。该按钮本身不会发送消息。建议按疑点少量设置 `--jump 帧号 "说明|通道名"`，可以只写说明。

### 额外检查左右正侧和反向斜侧

在羽啾烘焙副本上用下面的可选工具。主片和转面短片使用同一个 `$ready`。多段时给两个脚本都按主片顺序重复 `--prepared`，全局帧号从 0 计。主片章节起点见 `sequence.json`。每个 `--frame` 在生成页面时都要有对应的 `--jump`。请在尚未生成 HTML 的复查目录里运行，已有页面先在新目录用同版主片、索引和报告复测。

```powershell
$views = Join-Path $work 'profiles'
& $blender -b --factory-startup --disable-autoexec $copy --python-exit-code 1 -P "$skill\scripts\profile_cases.py" -- $views --view yujiu --prepared $ready --frame 36 --radius 12 --size 576 --samples 14 --no-denoise --ffmpeg-dir $bin
python "$skill\scripts\review_page.py" $sequence --prepared $ready --jump 36 "斜侧牙列|jawOpen" --profiles $views --ffmpeg-dir $bin
```

- 当前布局依次是角色右侧 −90°、右斜侧 −42°、左侧 +90°。为检查眼口临时隐藏部分头发及耳机。窗口以目标帧为中心，遇到章节边界自动截短。短片不叠 `shot()`，因此能区分牙根断开、脸部遮挡和动画镜头专用的嘴角让位。
- 工具将各角度的同一帧横向并排。合入页面前核对模型、来源、各段时间轴、逐帧输入、视频哈希、画幅和解码帧数。合计限 32 MiB，短片嵌入 HTML。可在“看侧面”里慢放或用方向键逐帧，选“定位到主片”回到同一全局帧并复制定位。未渲染到的帧会显示附近复查点，核对 F 号再评论。
- 同一实录在正侧可能只剩嘴缝，斜侧却能看见两排牙。这时先查遮挡，避免为了让镜头看见牙而把牙弓推出脸外。单独在动画母版上检查镜头修形的适配，不能把改过造型的画面混入面捕验收。

## 6　原始行与反馈短窗

- 同一毫秒中不同输入可能被恒帧率回放略过。比较附近原始行，确认变化到底来自采集、预处理还是网格。必要时另跑 `prepare_capture.py ... --row-window 1078 1102 --fps 8`。这是零基半开区间，每行一帧，字幕标为 `ROW`。只用于慢看，保持原始时间标签，不按实时时序播放。对该预处理目录再运行 `review_capture.py`。生成复查页时可加 `--detail 6 $rowReady $rowVideo --detail-key tongueOut`，把第 6 段中同源同模型的短窗随页内嵌。`--detail-key` 可省略，指定后逐行窗口可以跳到该通道在有效行中的峰值，用“复制源行”保留原始值和段号。如果主片没取到该行，按源行复测，不拿相邻的 F 号冒充。
- 收到全片帧号后先运行 `python "$skill\scripts\feedback_window.py" $sequence F007479` 查对应文件与时间轴摘要。追加 `--prepared $ready --out $case --radius 6` 从该段截出严格同输入短窗。首尾只留本段内的帧。复用原来的实录系数、时间和源行，将短窗局部帧号从 0 排起。查看 `case.json` 里的前后差、附近较高原值和机位设置。用 `$case` 作为前后两次回放的输入，最后运行 `compare_reviews.py`，不要重新从任意秒数开始采样。
- 羽啾 v006 中要看低张颌配强笑时的下牙后侧、抬颊叠眨眼时上眼线的黑点、闭唇量稍大于张颌时短暂的唇缝变化。该批数据第 6 段约 18 秒的吐舌峰值只有几行，30 fps 最近邻可见值明显小于源记录。先展示实录证据，再决定是否需要改键。

## 7　长期保留同一份输入

将停止写入的原件按文件名留在输入目录。每次正式整理的四个文件 `quality.json`、`raw.jsonl`、`samples.csv`、`timeline.csv` 放在同一子目录，每段一份，便于下次复测。复查成片 `review.mp4` 与 `index.csv`、`sequence.json` 一起保留。羽啾 v006 的这组六段取自复查目录的同级 `输入\采样_v006`。复测时沿用同一标定、机位和输入，换模型版本必须另存。

```powershell
$extract = Join-Path $skill 'scripts\feedback_window.py'
$shelf = Join-Path (Split-Path $sequence) '输入\采样_v006'
# 按主片 F 号，保留原来的时间与逐帧取值
python $extract $sequence F007479 --prepared $shelf --out (Join-Path $work 'main_7479')
# 按第 6 段第 1089 号源行，50 毫秒内可能有多条记录
python $extract $sequence 6:1089 --prepared $shelf --out (Join-Path $work 'row_6_1089') --row-fps 8
```

`--prepared` 可指向对应段，也可指向直接包含各段的目录。后者严格匹配来源、类别与时间轴哈希，匹配到多份时改指向唯一目录。段号从 1 计，F 和源行从 0 计。两种窗口都能在新版本副本上用同一渲染命令复测。逐行窗口的 `case.json` 另列 `matching_movie_frames`，未被主片采到时为空。缺时间、明确丢失追踪的原始行不能当成有效信号峰值。

拿到用户的反馈先用现有输入复现，给出对应眼睛、牙列或唇缝的前后结果。只有判定设备端没有输出关键通道或确实需要不同动作时才提最短的补录建议。

## 8　改动工具后的自检

在新环境可直接运行 `python -B "$skill\tests\test_timeline.py"`。这组人工数据不需要 Blender、录制器或用户素材，用来检查通道映射、重复时刻、成批到达、缺帧、丢脸、跳过的短峰、篡改时间线及输入保护。之后仍需用实际录制做同帧渲染核对。羽啾 v006 的几个检查点如下。

| 主片位置 | 复查内容 |
| --- | --- |
| F001728 | 低张颌叠强笑，斜侧下牙的后边缘 |
| F002105–F002115 | 首段最长保持区，连续 11 个 HOLD，勿误判为骨架卡住 |
| F003792、F004106 | 张口牙弓，闭唇与下颌分离 |
| F005638 | 极小唇缝变化，查闭唇与张颌的差 |
| F006149、F006326 | 腮袋的斜侧轮廓，鼓腮转嘟嘴时查看原始行 |
| F007479、6:1089 | 约 18 秒，主片取到 0.658，附近原始行到过 0.942，区分输入和几何 |
