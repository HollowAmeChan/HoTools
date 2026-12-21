# 制作与验证表情

## HoFace 手调

- 本地标准资产用 `BP-` 加小驼峰 ARKit 键名，例如 `BP-jawOpen`。基准为 `BP-neutral`，闭唇依赖为 `BP-chew`。计算结果 `mouthClose` 无对应姿态。旧编号仅供脚本兼容。
- 制作工具直接显示表情架的原生骨骼集合树，箭头与骨架属性共享展开状态。点名称切换显示，左侧星标开关独显，允许多组同时独显。独显期间以实际可见状态显示，退出后保留原开关。
- 同行「全选」覆盖该集合及可见子集合。有可选骨骼时进入姿态模式，Shift 追加。跳过隐藏和禁止选择的点，保持集合开关与独显状态。需要分组时直接在骨架属性里建立、改名或重排子集合。
- [tongueOut](https://developer.apple.com/documentation/arkit/arfaceanchor/blendshapelocation/tongueout) 只表达伸舌量。标准底稿仅动舌体，不自动开颌、不挤窄舌面。分开检查纯键的位移范围、手动开口叠加的外观和面捕的线性组合。用户有意混合的组合可另存，也可明确覆盖目标。
- 先用角色自己的张口范围扫张颌和伸舌两个系数，再叠实录，不把测试区间写成驱动阈值。例如从张颌 0.60–1.00 和伸舌 0–1 分别按 0.025 取样。查舌腹与下牙、上牙、唇缝、内壁和舌体自交。另看正面、斜侧、正侧的宽度、圆尖、下唇覆盖与侧面曲线。小开口强伸舌作为单独边界记录。调整优先动舌体的高度和前后曲线，避免尖折、突然变窄或挪牙补偿。

## 从实录定位到单个姿态

1. 在表情联调选代表状态或停在录制帧。左列是该帧的组合，右列是选中键，上排是当前模型，下排是所选参考。共用一个机位。先看正面，再到斜侧和正侧。按住 B 核对改前。联调使用当前网格，缩略图只用于识别资产。
2. 点本帧输入反查受影响的状态，切到「姿态影响」查看差量带来的依赖。用 Ctrl + F 搜名称，回车选中，再回车或双击载入本地姿态。右列默认满值，可拖强度或选择「跟帧」。暂关只影响自己的组合。尚未写回时先确认改动或还原，禁止用跳转覆盖试调。
3. 先逐键看方向，再按真实权重看叠加。单看 `mouthClose` 读差量，显式选完整 `BP-chew` 才加回张颌。伸舌仅看 `tongueOut`，另用原始张口组合看遮挡。若参考提供口部混合和独立映射两套路径，核对单键时切到直连。缺失映射标记为不可对照，不能据此把输出调成零。
4. 写回目标姿态，烘焙指定输出，在「上次烘焙」对比。复验时同一输入和机位下只改一个姿态，自己的组合和单键应同步更新，参考不应随之变化。确认未保存的修改能拦住切换，移出清单后缺项可见，恢复后可重新载入。联调不替用户保存或烘焙。

## 先建角色清单

- 把协议名、角色语义、输入通道、实际控制、姿态名、推荐观察角分列。MMD 姿态只取角色已有的有效键。原键继续保留，用于视觉对照。完全相同名称跨多个网格是一项，日文半角、全角以及大小写保持原样。
- [ARKit 标识](https://developer.apple.com/documentation/arkit/arfaceanchor/blendshapelocation) 与风格设计分开。可参考 [hinzka 的分项图示](https://hinzka.hatenablog.com/entry/2020/06/15/072929) 和 [修订笔记](https://hinzka.hatenablog.com/entry/2021/12/02/005814)。例如笑眯以抬下睑为主，与闭眼相乘才做笑闭。夹眉心可承担皱鼻意图，大开口时可用 Stretch 稳住口角。阈值按当前模型测试。
- 经典 VRC 口型按 [Meta 发音表](https://developers.meta.com/horizon/documentation/unity/audio-ovrlipsync-viseme-reference/) 排列，保留 sil。I、O、U 与 ih、oh、ou 建立别名表，语言补充独立分组。按 [VRChat Avatar 配置](https://creators.vrchat.com/avatars/) 将上下看眼睑与眼球方向分开，避免双重运动。完整 VRCFT 另按需求立项。
- 对照 [VRM 1.0 表情规范](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/expressions.md) 与 [0.x 名称表](https://github.com/vrm-c/vrm-specification/blob/master/specification/0.0/schema/vrm.blendshape.group.schema.json)。1.0 的 18 个预设分成中性、5 张整脸情绪、5 个元音、3 个眨眼、4 个视线。0.x 的 17 个预设名可做别名。保留自定义项的单独入口。预设用于摆姿态，不包含 VRM 文件的二值设置、override 或 LookAt 配置。
- 角色姿态库与协议槽位要分开。羽啾 v006 在 ARKit 中直接制作 51 个。编号 A37 留空，咀嚼 D01 为烘焙依赖。张颌 A25、闭唇降颌 D01 是两个完整目标。动画从张颌转咀嚼时按比例交叉淡化两个参数，避免下颌重复下降。差量在[同文件烘焙或旧版独立导出](bake.md)时生成。HoFace 的计算项可在列表选中并单独烘焙，没有可覆盖的 A37 姿态。
- 先搭姿态和通道。若要制作动画，对前后帧使用相同参数并集，离开的通道也在终点打零。MMD 残差、原生标准输入、手调、机位各自保留清除与关键帧边界。对原生姿态库，局部动作内要有同一区域旧输入的归零曲线。

## 唇齿互相影响时

先按角色自己的咬合高度定中性。只做嘴角、唇形变化时保留自然颌位。张口和移颌必须带动整排下牙。允许互斥口型各自移动整排上下牙和舌头，仍要交叉淡化测中途。峰值拍到牙齿无法证明根缘藏住了，牙冠之间的单条咬合线也不能靠牙槽断面替代。

1. B01 让上下唇退开。看门齿上下连续、咬合线清楚、两端没有缝出第三条白带，再看正侧能否分辨两排。上下牙重合时先看颌位和牙距。露根只调牙槽内缘。
2. B02 在最大张颌上再展唇。看下唇到下牙的白带、舌与内壁，不允许两个后槽像獠牙一样翘起。45° 后排突出时先看牙弓在相机平面上的投影，分开检查转动、缩宽和根部退让。
3. V05 用舌根构后部接触，舌尖留在低位。FF 看下唇与上齿，TH 看舌在两排牙的间隙。M31、A52 再检查伸舌的起步、最窄间隙、前探、下卷与退回。
4. 分开验收直接骨骼姿态、带机位的姿态和烘焙形态键。用同一记录驱动新旧形态键副本，避免把骨骼求解器的限幅、联动、避让当作形态键的默认能力。

## 现成接口

本仓的批处理脚本适配工程内提供 `host / reset / index / values / set_values / store_pose / apply_asset` 的 Python 文本。额外按配方使用 `std`、`mmd`、`vrm`、`live`、`pose`、`use`、`point` 与 `camera`。仅在检查并信任该文本后指定 `--api-text`。该参数会显式执行文本，一般的 `--disable-autoexec` 不会拦住主动调用。未带接口的新模型先走模型盘点与绑定。

用 Blender Python 控制台查看当前工程。以下名称对应羽啾 v006 接口，其他版本以文件内清单为准。

```python
f = bpy.data.texts['YQ_Face.py'].as_module()
print(f.standard_names(), f.mmd_names(), f.vrm_names(), f.index()['library']['regions'].keys())
print(f.points('Lip'))  # 从文件读取实际 C_ 骨名称
f.use('B01')
f.set_values({'upper_socket':1.2})       # 额外的牙根延长量，毫米
f.point('C_Teeth_Lower',(0,0,-.15))     # 整排下牙微调
f.reset()
f.std({'jawOpen': .8, 'mouthSmileLeft': .5})
f.std('eyeBlinkRight', layer=True)
names = ['jawOpen', 'jawChew', 'mouthSmileLeft', 'eyeBlinkRight']
f.std_key(names, frame=12)
f.std({'jawChew': .8}, groups=f.MOUTH)
f.std_key(names, frame=18)
```

另开未挂工作动作的文件副本测试分区叠加。内置姿态按编号 `use`，复用别名可用 `vrm` 或 `live`。脚本 `mmd` 默认沿用原牙位作视觉对照。制作动画选 `polish=True`，对应的 `mmd_key` 同样传入这个参数。仅有面部手调时继续使用 `point`，角度修形仅在 `shot` 显式设置时参与。改变观察角可以单独用 `view`。

```python
f.reset()
f.vrm('Joy')                 # 0.x joy 对应 happy
f.vrm('aa')                  # 情绪保留，替换唇齿
f.use('R12')                 # 左眨
f.live(2)                    # 整脸
f.use('M31')                 # 动画版吐舌，只换唇齿
f.shot(45)
f.view(45)
f.reset()
f.mmd({'怒り左': .7, 'い': .8}, polish=True)
```

## 批处理

清单是 UTF-8 JSON 数组，每项使用唯一名称和区域。按需选起始配方，`std` 给标准参数，`mmd` 给既有键名或混合字典，`polish` 仅与 `mmd` 同用。`vrm` 给预设名，`live` 给样本编号，`pose` 用已有表演名，`use` 按顺序叠用不同分区的姿态编号。用 `values` 精修原生参数，`points_mm` 调整 C 骨的绝对局部位置。默认记录手调，缺省配方为中性。预览用 `view`，或用相对清单路径 `preview` 指向已有 PNG / JPEG。相机中心与宽度按接口使用毫米，角度用度。隐藏项只改临时缩略图画面。

```json
[
  {"name":"口型测试 微张","region":"唇齿","std":{"jawOpen":0.46,"mouthSmileLeft":0.3},"points_mm":{"C_Lip_Corner_L":[0.35,0,0.5]},"view":{"width_mm":75,"center_mm":[0,-105,1273]}},
  {"name":"表情测试 轻松","region":"整脸","vrm":"relaxed"},
  {"name":"表情测试 偏嘴","region":"整脸","live":2},
  {"name":"口型测试 吐舌","region":"唇齿","mmd":"ぺろっ","polish":true},
  {"name":"口型测试 咀嚼","region":"唇齿","std":{"jawChew":1.0}},
  {"name":"眉形测试","region":"眉形","mmd":{"怒り左":0.8},"view":{"hide":["头发-前"],"width_mm":152,"center_mm":[0,-95,1360]}}
]
```

```powershell
$tool = Join-Path $skill 'scripts\batch_poses.py'
$list = Join-Path $work 'poses.json'
$out = Join-Path $work 'pose-review.blend'
& $blender -b --factory-startup --disable-autoexec $source --python-exit-code 1 -P $tool -- --manifest $list --api-text YQ_Face.py --check
& $blender -b --factory-startup --disable-autoexec $source --python-exit-code 1 -P $tool -- --manifest $list --api-text YQ_Face.py --output $out
```

脚本拒绝同名动作或覆盖文件。检查模式在后台内存中验证，输出模式另存副本。若已有工作动作，先在制作副本中解除对面部骨架的播放占用。每张缩略图从独立临时场景渲染，姿态复位后再应用资产，检查原始输入和手调通道是否完整。区域太窄时按未记录通道拆分或扩大区域。用盘点脚本重读副本并检查动作、缩略图与路径，再对比实际渲染和网格。


### 复用渲染好的缩略图

机位、材质和姿态已核过时，给清单每项补上 `preview` 指向该姿态的方形 8 位 RGB 或 RGBA PNG。相对路径按清单所在目录解析。一批必须一一对应，改造型后重渲对应图片。用现成索引图给其余动作代填会掩盖错误。

```powershell
$bank = Join-Path $work previews.npz
python -B "$skill\scripts\batch_preview.py" --manifest $list --out $bank
if ($LASTEXITCODE) { throw '缩略图预处理失败' }
& $blender -b --factory-startup --disable-autoexec $source --python-exit-code 1 -P $tool -- --manifest $list --api-text YQ_Face.py --preview-bank $bank --check
if ($LASTEXITCODE) { throw '资产预检失败' }
& $blender -b --factory-startup --disable-autoexec $source --python-exit-code 1 -P $tool -- --manifest $list --api-text YQ_Face.py --preview-bank $bank --output $out
```

仅打包时需要 NumPy 与 FFmpeg。校验清单、每张图和像素摘要，写入 256×256 原生预览。已建好的动作可在制作脚本中用 `batch_preview.Bank(bank, manifest)` 的 `set(action)` 写入，另开 Blender 用 `verify(action)` 逐张核对。检查闭眼、偏嘴、正侧的缩略图与实际动作。缩略图缓存和图片留在项目研究区。口部回归见[批量采样与轮廓检查](batch-tools.md)。

## 重点组合

可将[实录代表行](combination-review.md)另存为组合姿态。口部姿态记录参与的嘴、颌、舌与鼓腮参数，给本区域未参与的旧偏移或修形轨道明确归零。切换时保留区域外的眼眉和独立手调。至少试一次从夸张姿态切入，确认和从中性切入一致。标清来源，避免与标准单键混用。

- 视线右移、半闭、全闭、笑闭，高光与瞳孔同向，特殊眼型可以切回普通眼。
- 张颌向咀嚼过渡，颌和两排牙保持终点。单独横移嘴线时牙列不应意外漂移。为让位而侧移的牙弓应整排协调。加上下展唇检查大张口，加拢口与展唇弧检查合颌露齿。
- 双侧和单侧微笑、撇嘴、压唇与扯平。检查中线连续、深开口压住笑角、闭唇不漏光。
- 上齿抵唇、舌尖齿间、窄齿擦音、伸舌及其连续过渡。记录峰值、接触前后、左右不同角度与中途的反例。
- 单独从中性出发与两张姿态直接互切都要测。至少含笑脸转 aa、吐舌转窄 I 或 ss、咬合转张颌、i 转 u、鼓腮叠提颊。对照 0°、45°、90°，逐层确认齿弓有没有消失或穿过唇线。VRC、VRM、MMD 允许有不同的开度和牙位。
