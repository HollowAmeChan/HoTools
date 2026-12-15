# 将面部骨骼姿态烘焙成 ARKit 52 键

[脚本](../scripts/bake_arkit.py) 在后台从已有骨骼工程另存直驱形态键的 Blender 副本。原工程继续用于骨骼手调。它不写面捕动画，不接收实时数据，也不导出 FBX 或 VRM。

## 输入与运行

- 选一份已检查的工作副本，核对外链贴图路径。跨目录复制时建议用 Blender 另存副本并重映射相对路径。面部控制骨架不要挂活动动作或 NLA，原有形态键全归零，关闭“仅显示当前形态键”。脚本会在后台复位手调、镜头与面部参数。
- 工程内的 Python 文本须提供 `host / reset / use / std / ARKIT`。例中有 A01–A52 里除 A37 外的 51 张姿态，另有 D01。脚本显式执行 `--api-text` 指定的文本，`--disable-autoexec` 不会阻止该调用。只对可信文件运行。
- 当前适配由宿主的父骨架蒙皮、输出骨直接约束到面部宿主、各输出骨有上游变形骨的结构。每个网格须是单用户本地数据，使用单个线性骨架修改器。可保留三角化。原键须为统一 Basis 的相对键，未静音、未遮罩、无驱动和实际动画。遇到其他结构先核对变形顺序，不能直接套用。
- `$skill` 为本技能目录，`$work` 为独立测试目录，`$source` 和 `$blender` 为输入与程序的绝对路径。下面的上游控制名适用于羽啾示例。换角色时先盘点。省略 `--head-control` 或 `--eye-bone` 会跳过对应随动测试。

```powershell
$tool = Join-Path $skill 'scripts\bake_arkit.py'
$out = Join-Path $work 'arkit-review.blend'
$report = Join-Path $work 'arkit-review.json'
$samples = Join-Path $work 'arkit-review.npz'
& $blender -b --factory-startup --disable-autoexec -t 4 $source --python-exit-code 1 -P $tool -- --api-text YQ_Face.py --output $out --report $report --samples $samples --head-control 'Armature-Chu2u_ARP:c_head.x' --eye-bone eye.L --eye-bone eye.R
if ($LASTEXITCODE -ne 0) { throw '烘焙或验证失败，检查终端与报告' }
```

`--output` 必填。默认报告与副本同目录，后缀为 `.bake.json`。`--samples` 可省略。任何指定产物已存在、输入网格已有同名 ARKit 键时，脚本都拒绝覆盖。运行中途失败可能留下诊断数据，重开验证失败时可能已有未通过的副本。以进程成功且报告 `passed=true` 为准。

## 可选参数

- `--park-face-rig` 适用于交给面捕的副本。保存前在当前视图层隐藏原面部宿主、禁止鼠标选中它，选中 Body 并把当前形态键切到 `jawOpen`。只切换当前项，权重保持零。原宿主和文本仍在文件里。仅将主槽属于该宿主的单槽姿态取消资产标记，并以假用户保留为普通动作，以免两份工程在同一资产库中重复。其它资产不动。羽啾面捕副本内置 `YQ_Review.py`。在 Blender 控制台执行 `face = bpy.data.texts["YQ_Review.py"].as_module().apply` 后，可用 `face(jawOpen=.6, mouthClose=.4)` 同时写入 11 个网格，`face()` 清空 52 路值。它不注册驱动器、后台服务或面板。
- `--lower-wall-gain 0.6` 只适用于已校验的羽啾 v006。默认 0，允许 0 到 0.6。采样张颌加双侧下唇下拉相对于线性叠加的内壁余量，将其按比例分到 `mouthLowerDownLeft/Right`。只改下唇内壁 13 个点，双侧分别有一部分跨中线影响，保留外皮、唇线、牙舌及咀嚼差量。校正量和索引见报告 `lower_wall`。
- `--tongue-profile source` 为默认设置，逐点保留原吐舌终点。骨骼版的抬起、伸出、下勾轨迹无法由同一个线性键完整表达。在羽啾上从零插到满值时会穿过下牙和唇。可改用 `--tongue-profile clearance`，只在 `tongueOut` 的舌体使用较高的舌背形成外伸，保留中性、唇线、牙位及其它键。代价是正面下勾轮廓变弱。这个选项只为已核对的羽啾 v006 设计。与横移、挤唇等其它键叠加时仍需抽查。具体终点偏差见报告 `tongue`。
- `--tongue-profile dorsal` 适用于需要正面读出舌尖的羽啾 v006 副本。将中性舌背一部分不可见的点抬高，最大 3.35 mm，再将另一段舌面绕出唇线。改变 Basis 和吐舌终点。固定张颌 O、咀嚼 C 的舌位，`mouthClose` 的相对差量仍等于 C−O。原嘴型中实际移动唇环或舌体的旧键保持单键满值的绝对终点，名单见 `tongue.legacy_oral_fixed`。这些旧键和 `jawOpen` 相对新 Basis 的舌位会随之改变，混合多张替代口型时应复查。无关通道跟随新 Basis，保持原来的相对量。报告 `tongue.neutral_indices` 和 `neutral_lift_mm` 逐点列出变化，`motion_corrections` 记录根据原始随动对每个已调整部件拟合的刚性变换误差。
- `--lower-arch-profile aligned` 将下牙整排 162 个点放进同一朝向。以门牙为支点旋转整排，单独将 54 个牙根边缘沿局部深度后收，保留 108 个牙冠点之间的距离。正常开颌、移颌、伸舌均复用同一牙弓形状，位移取自各姿态的门牙。即使只笑不张颌，斜侧也不应多出单颗白尖。这个姿态校准会改变隐藏的 Basis，不写回动画工程。原有口型在满值保留绝对终点。其它旧键只携带原有微小相对变化，避免眨眼时牙弓倒回原姿态。复查 `lower_arch`。
- `--lining-profile guarded` 仅调整口腔内壁。按内唇环相邻三角形找前三带共 96 个顶点，将舌出、张颌、漏斗口型的内壁向内收。两圈唇线均不动。固定 D01，最后重新计算 `mouthClose`。复查 `lining` 的分区和唇线位移。
- `--lash-profile tuck` 只在眨眼时将同侧 66 个下睫毛顶点向面内收，左右各自随权重渐变，满值为 1.30 mm。用力闭眼叠挤眼、抬腮时检查上眼线之上的小黑点。单看眨眼峰值容易漏检。
- 以上数值仅适用核对过的羽啾 v006 拓扑、朝向与比例，默认全部关闭。该版面捕副本的完整参数为 `--park-face-rig --lower-wall-gain 0.6 --tongue-profile dorsal --lower-arch-profile aligned --lining-profile guarded --lash-profile tuck`。单独吐舌、与张口同时推进、张口后吐舌、少量横移中吐舌都要检查中间值。强横移、嘟嘴或闭唇同时吐舌仍有穿插风险。用保留的原始输入和校正前副本定位，禁止静默裁剪实录系数。
- 打开任一几何校正后，`memory` 和 `reopened` 比较的是校正后的目标。若需要追溯原始姿态，同时指定 `--samples`。数组 `original_lower_names / original_lower_body` 和 `original_tongue_body` 分别保留启用相应校正前的 Body 数据。关闭对应开关时这两类可选数组为空。`original_lower_arch_body` 为校准牙弓前的张颌样本，`original_lining_names` 和 `original_lining_body` 为内壁修正前的各键，`original_blink_lower_lash` 为左右眨眼的下睫毛记录。`original_neutral_body` 保留几何校正前的 Body 中性坐标，便于与 `coords` 中的实际 Basis 对照。原文件始终不写入。

### 羽啾 v006B 的对照选项

在上面的 v006 参数中将两项替换为 `--lower-arch-profile rounded --lash-profile tuck-tips`。两项默认都不启用。

- `rounded` 要求 v006B 标记和整排下牙位移检查通过。在 `aligned` 的基础上也跟随拢口、噘唇。整排下牙在局部 Y、Z 分别平移 (+0.31, −1.75) 和 (+0.185, −1.05) mm。上牙沿用骨骼取样。单独确认闭唇差量不移动上下牙，D01 的牙位跟随张颌。
- `tuck-tips` 在 `tuck` 基础上，把每侧两块各 10 点的下睫尖整体向上移 0.85 mm、向前移 0.16 mm。仅在相应侧闭眼键生效。遇到岛拆分或点序变化先重测。检查 F001450 和 F001489 两段的斜侧半闭，眼睑间距无法反映下睫断点。
- B01 咬合的让位撤销、镜头修形与 B02 整排下牙的组合调整属于动画控制。单键烘焙不会自动把多输入条件变成新的 ARKit 通道。检查[同帧几何与实录](measure.md)，别用降低面捕信号去隐藏资产端的穿插。

## 副本如何工作

1. 按输出骨的权重找网格，覆盖面部父对象外的光点与其它附属件。每次都从中性取完整姿态。把形变后的顶点留在对应网格局部空间，检查采样期间物体变换不漂移。
2. 记录旧键单独作用时的结果。将面部输出骨权重并入第一层上游非面部变形骨，保留头、颈混合及左右眼骨关系。用三个单位方向测量重分配后的逐顶点线性变换，再逆算校准后的 Basis 与旧键坐标。静态牙位只计入一次。副本中旧键名和形状继续可用，原面部骨架不会再驱动同一批点。
3. 每个承载网格追加 [ARKit 标准名](https://developer.apple.com/documentation/arkit/arfaceanchor/blendshapelocation) 的 52 个键。某个部件不参与某项运动时，保留一个与 Basis 重合的键。按报告 `names` 的准确大小写同时写入全部承载网格。替换表情时把退出的通道归零。眼球骨另有运动时，先确认是否与视线通道叠加了同一转向。
4. 取中性 B、A25 张颌 O、D01 闭唇降颌 C。`jawOpen` 的位移为 O−B，`mouthClose` 为 C−O，后者的完整形态为 B+C−O。输入张颌 a、闭唇 t，建议测试 0 ≤ t ≤ a ≤ 1。两者都为 1 时回到 C，牙列在 O 的位置。单独把闭唇差量拉满可能反向埋唇。D01 只作采样依赖。参见 [hinzka 的闭唇示例](https://hinzka.hatenablog.com/entry/2021/12/02/005814)。

## 重开后检查头部随动

- 摆中性、单键、眨眼叠注视、张颌叠闭唇，以及几行真实输入。先检查视口与渲染中每个受控网格的骨架和法线传递是否按预期启用。面部各部件可能沿用不同开关，尤其是独立下睫毛、眉片和鼻尖。不批量打开原件的隐藏修改器。
- 用实际头控骨做左右转头与少量俯仰，验证主架头骨确实转动。把新旧坐标变换到主架头骨局部，再比较眉毛、上下睫、瞳孔、唇齿和脸皮。头颈过渡环要按原权重及蒙皮方式预测，另看表情差量随转头发生多少变化。不能为消除头颈柔性过渡的残差而重刷成刚性权重。
- 手 K 版和面捕版分别重开。烘焙后对照本来的中性与 52 个端点，确认只有预期区域变动。对 `mouthLeft`、`mouthRight`、`mouthPucker` 的口内修正，核对外唇线位移差、整排牙的刚体残差、舌宽和口腔内壁。单个 `tongueOut` 仍可搭配其他键让位，无需新设备通道。
- 用同一组短实录检验 HoFBX 带形态键的导出。读回全部目标网格每个通道。分别校验原始起帧和启用零帧静止姿态后多出的一帧。手 K 导出另查主架动画和控制架排除标记。

## 保留面捕端的校正

骨骼姿态经过[实录组合校正](combination-review.md)后，单独保存中性差量与每个端点相对中性的差量。记录来源工程摘要、物体、顶点顺序、比例与通道映射。咀嚼用 D01 作为校正目标，最后再减校正后的张颌得到 `mouthClose`。更新姿态时先用未改动版本验证能还原上一份交付，再在副本中试新端点，核对原有键、实录和压力样本。直接重跑基础烘焙会丢失后来单独做的面捕修形。

## 看报告

- `meshes` 按物体列出顶点、重分配数、旧键数、拓扑摘要和确有位移的键。`original_nonzero` 为原键中实际发生位移的名称并集，可能含角色自定义项。检查 `geometry`、`baked_geometry` 中源姿态与校正后的目标是否都识别到牙齿与唇环。缺失时须另查角色自己的顶点分组。
- `memory` 是保存前验证，`reopened` 是重开实测。看 `neutral`、`endpoints`、`original_keys`、`chew`、`linear`、`motion`。误差按物体变换与场景单位换算为毫米，记录最大值、均方根、最差网格及点号。`isolation` 测试已写入形态键后再动旧面骨有无二次位移。默认写入阈值 `--tolerance-mm` 为 0.003 mm。随动另测中性、张颌与左眼外看三种姿态。保留头颈混合权重时，形态键先变形再蒙皮，转头中的局部位移可能与原骨骼求值有细微差异。`mixed_vertices` 记录这类顶点。只有它们的随动误差单独按 `--motion-tolerance-mm` 默认 0.01 mm 验收，纯上游骨的顶点仍按较严阈值检查。
- `source_asset_vs_std` 记录完整姿态与原生标准参数的差异。`rig_difference` 对比形态键线性混合与源骨骼的组合求值，单独报告，不计入写入精度。闭眼加挤眼、半咀嚼、张口加笑等组合可能与原来的非线性修形差别很大。看实际镜头再决定是否增加独立修形。报告通过不代表所有组合均无穿插。
- 可选 NPZ 以 `objects` 和 `sizes` 记录各网格与顶点区间，`channels / coords` 保存中性、52 个完整形态及 D01，`legacy / legacy_coords` 保存原键逐名称的求值。各数组记录网格求值后的局部坐标，使用 Blender 场景单位，其中 `coords` 和 `legacy_coords` 含启用的几何校正。读取时用 `numpy.load(path, allow_pickle=False)`。
