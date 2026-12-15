# 从实录和模型判断表情如何叠加

先找出异常帧，再分开检查设备给了什么、每个键实际移动了什么、组合在相机里呈现什么。用 [measure_mix.py](../scripts/measure_mix.py) 只读检查。普通 Python 可读复查目录，Blender 后台还能读场景或临时导入一个 FBX。输出用新文件。参数与录制软件无关。

## 同一只眼

```powershell
$probe = Join-Path $skill 'scripts\measure_mix.py'
python -B $probe --sequence $sequence --out (Join-Path $work 'input.json')
```

- `$sequence` 指向包含 `sequence.json`、`index.csv`、`review.mp4` 的复查目录。脚本核对后两者的哈希、帧编号和范围。计数取自成片时间轴，含保持帧，`over_one_excluding_holds` 单列排除保持的结果。原始行要另外数，不能把最近邻采样的帧数写成原始行数。
- 逐侧看 `eyeBlink` 和 `eyeSquint` 的峰值、同帧 `cheekSquint`、`noseSneer` 与源行。两项和大于 1 是查图的线索。不要将它们强制分摊成 1，可能把已经闭合的眼睛重新拉开。左右眼也各自独立。
- 核对真实录制时的输入开关。羽啾用户在输入端关闭左右 `eyeSquint` 和 `noseSneer`，保留 `cheekSquint` 和完整眨眼。不要把开关固化到姿态、模型、烘焙或导出。用旧实录试算时单列“模拟关四项”。全片为零也不能单凭数值判定设备是否支持该项。
- 选眨眼峰值、半闭和回弹三段。查虹膜漏光、上眼线折叠、下睫尖是否断开。全闭与笑闭可共用闭合量，另调弧线高度。分别检查控制器求值和烘焙键的线性叠加。

## 比较本机不同方案

已有案例先查[面捕参考库](面捕参考库/README.md)，用 `reference_shelf.py --case M03` 读取闭唇与张颌同帧的权重和机位。换模型后重新确认部件分区。

```powershell
& $blender -b --factory-startup --disable-autoexec -t 4 --python-exit-code 1 -P $probe -- --fbx $fbx --out (Join-Path $work 'reference.json')
& $blender -b --factory-startup --disable-autoexec -t 4 $copy --python-exit-code 1 -P $probe -- --scene --sequence $sequence --probe Body 1464 1469 L --probe Body 384 389 R --island Body 2574 upper --island Body 2709 lower --island Body 2220 tongue --out (Join-Path $work 'geometry.json')
```

第二条只适用于已核实点序的羽啾 v006 面捕副本。更换模型后先查连通块和眼睑测点。测几何可以单用 `--scene`。模型哈希不符时不能把旧成片与新模型测点合并。只读取相对键的原始局部位移，换算到世界坐标和毫米。评估带驱动的最终结果时，还要在可信环境里启用对应的依赖后渲染。

1. 先区分原版、补丁版、控制器、原生 52 键。核对包内文件与散装文件的摘要。逐个确认实际写入哪个网格和通道，是否有同步、修正或混合树。只读提取，保留作者资源原状。局部检查可用 `--mesh Body`，此时缺键和空键统计也只代表选中网格。
2. 默认按通道名精确匹配。局部语义参考可显式写 `--alias eyeBlinkLeft EyeClosedLeft`。别名只作检索，不会重建控制器。不能用带别名的模型回放实录。检查 `missing`、`flat` 和 `raw_only`。默认位移阈值 0.02 mm。静音、遮罩或相对另一形态键的原始几何不能当作最终效果。
3. 对同一网格，令 A 是闭眼位移，B 是被比较键。报告中 `cosine` 是方向余弦，`parallel` 是点积 A·B / A·A，`shared` 是两者都超过阈值的顶点数。不要把投影系数当成闭合百分比。不同网格的密度、拆分、睫毛和眉毛权重会影响整脸指标。用 `--island 网格 种子点 标签` 分区确认。用 `--probe 网格 上点 下点 标签` 取世界 Z 向有符号间距。负值可能来自遮挡。最终闭合看指定机位的实际可见虹膜。
4. 整排牙弓要连同中间门牙、两侧后牙和沿边牙根检查。连通块的 `rigid_rms_mm` 为最佳刚体拟合后的残差。牙根有意延长时单独测牙冠。零残差也要看镜头里的牙根断口、斜侧白尖和舌面。先排除组合驱动，再改权重。
5. 模型和参考各自留检查记录。用同一输入、同一时刻和机位复测，保留原值。详见[实录复查](review.md)。工具自检可运行 `python -B "$skill\tests\test_measure_mix.py"`，需 NumPy。
