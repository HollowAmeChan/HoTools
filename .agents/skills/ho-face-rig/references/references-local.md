# 面捕审查 · 本地库管理

[面捕参考库](面捕参考库/README.md)集中管理审查经验和案例索引。用 `python -X utf8 -B "$skill\scripts\reference_shelf.py" --status` 查当前库，优先复用已有结果。

## 连接本机资料

技能内的 `references/面捕参考库/本机` 是本地目录链接。脚本读取链接的实际目标，未挂接时默认查用户目录下的 `.hotools/ho-face-rig/面捕参考库`。状态查询和动作查询都不创建目录。若重新安装技能，已有数据可以直接接回。

```powershell
$refRoot = Join-Path $HOME '.hotools\ho-face-rig\面捕参考库'
$entry = Join-Path $skill 'references\面捕参考库\本机'
python -X utf8 -B "$skill\scripts\reference_shelf.py" $refRoot
if ($LASTEXITCODE -eq 0 -and !(Test-Path -LiteralPath $entry)) {
    New-Item -ItemType Junction -Path $entry -Target $refRoot
}
python -X utf8 -B "$skill\scripts\reference_shelf.py" --status
```

链接只供本机访问。不要把模型和报告复制进技能仓库。初始化只建立空目录和说明，已有综合对照库的模型接入按本机 `接入说明.md` 执行。

## 让第三方资源留在本机

在 Git 工作树外指定 `$refRoot`，用 [reference_shelf.py](../scripts/reference_shelf.py) 初始化。没有内置模型，脚本不联网，不覆盖同名文件。它拒绝把仓库当作模型库。不要提交路径清单、素材衍生的图像、录制、控制器原文、网格数组或参考模型。不得执行模型、补丁或附件自带的脚本、插件和可执行文件。查询使用技能的只读脚本，复算仅使用已核对来源的本机审查工具。

```powershell
python -B "$skill\scripts\reference_shelf.py" $refRoot
python -B "$skill\scripts\reference_shelf.py" $refRoot --inventory initial.json --hash
```

- `models/角色名/` 接受用户自行放入的本机资产。可改用本地 `profiles/角色名.json` 记录现有文件的位置、摘要、版本和映射，避免重复复制。清单命令只枚举 models 内的文件。
- `cache` 放适配时的临时文件和私有几何，`results` 放测量数据、横向画面与报告。若素材须严格离线，选择用户认可的非同步目录。对外分享前检查素材许可与用户授权。
- 先查原生 52 键、补丁、映射动画、控制器、修正层、默认参数和实际承载网格。补丁的基底按摘要辨认，散装 FBX 与包内同名文件可能不同。无匹配版本时标记未验证。分清真实引擎回放、按混合树复算、直接设形态键、别名近似和未知。未知项留空。

## 同帧验收

1. 保留一套固定对照动作。选单眼半闭、双眼笑闭、睁大看侧方、闭唇降颌、圆嘴张颌、露齿到张口、偏嘴吐舌。补上用户实录的高风险帧。只做有依据的对应关系。按角色自身的左右。不要按同名硬套 VRCFT、ARKit 和 MMD。
2. 每个模型的中性脸分别定正交缩放。用眼距、嘴宽、中性可见虹膜作各自的尺度基准。统一动作标签、相机偏角和帧序。手 K 的镜头修形与捕捉的纯形态键分栏。隐藏头发、牙齿或高光时显式标记。
3. 对照页每行一个动作，每列一个参考角色，最后一列为目标。标来源、驱动方式、输入、时间和观察部位。没有对应能力就写未验证。可比较眼裂和虹膜可见比例、齿带与舌面的相对高度、露根边长、口角偏移。检查眼睛、牙齿和舌的部件是否一起动。
4. 参考只提供对照范围。多个参考的设计互相矛盾时，依据角色风格和预定镜头选择。仅把有意义的差异排入返工队列。不要复刻第三方几何或把一个角色的权重、点号、毫米数套给下一个。
5. 本地 MANUKA 的一套 FT 控制器把普通闭眼与笑闭做端点混合，挤眼另走通道，口内有整排牙与舌的联动。采用这个检查思路前确认实际版本。它不代表其他 MANUKA 包和所有 VRC 模型。对应数值和证据留在本地研究库。

另见[实录与几何测量](measure.md)和[实录复查](review.md)。
