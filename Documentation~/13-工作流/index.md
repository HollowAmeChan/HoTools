# 生态工作流

[HoTools](../../README.md) · [功能索引](../index.md) · [操作 ID](../00-开始使用/操作索引.md)

**按产物选择链路。** 角色模型、动作、表情规则、材质数据和模拟缓存有不同的使用方。下表区分能直接被下游识别的文件、需要主动装配的数据，以及仅供 Blender 使用的状态。

| 工作流 | 上游与产物 | 下游入口 |
| --- | --- | --- |
| [HoFBX 角色装配](1-HoFBX角色装配.md) | 人型标记、约束、集合、修型 → FBX 与相邻 JSON | HoUnityTools → HoFBX导入处理。Avatar 写入模型，其余应用到场景 |
| [服装与修型](2-服装与修型.md) | Cage 体型差、蒙皮权重、修型姿态 → 几何、BlendShape 与规则 | Unity 网格、HoBsCorrective。独立衣服骨架可用 Ho CombineArmature |
| [表情制作与面捕](3-HoFace表情与面捕.md) | BP 姿态生成表情键，Studio 管 Value / IR 与输入 | Blender 最终权重预览或 Unity 原始参数联调。角色组件执行运行时规则 |
| [动作与相机](4-动作与相机.md) | 骨架、控制器、形态键与场景相机 → 动作 FBX 和 `.hocamera` | Avatar 与动画剪辑，HoCameraAsset。HoBodyStudio 采集端另装 |
| [描边与贴图](5-描边与贴图.md) | 拆边法线、切线基与颜色属性 → Mesh COLOR、TBN 或独立纹理 | 匹配的 Shader 属性。Unity 侧也可独立重烘焙描边 |
| [物理模拟与缓存](6-模拟与缓存.md) | 碰撞属性与解算任务 → 增量变换、骨骼 Action、网格 PC2 | Blender 回放。仅当实际采样覆盖相关通道时才随动画导出 |
| [OmniNode 自动化](7-节点自动化.md) | 数据块、组接口与缓存 → 批量求值与读写 | 场景数据、文件或下一帧。节点图留在 Blender 工程中 |

## 模块与依赖

- **插件本体**　[HoTools 发布包](https://github.com/HollowAmeChan/HoTools/releases) 包含 Blender 端工具。OmniNode 可选启用，人型调试动画单独下载。功能增量见[版本更新](../00-开始使用/版本更新.md)。
- **扩展与桌面工具**　[Physics World](https://github.com/HollowAmeChan/Hotools-Omninode-Physics/releases) 需要对应 Blender Python 的二进制。HoFace 自带的表情联调与独立 [HoFaceStudio](https://github.com/HollowAmeChan/HoUnityTools/tree/master/Tools~/HoFaceStudio) 分开部署。
- **Unity 工具**　[HoUnityTools](https://github.com/HollowAmeChan/HoUnityTools/blob/master/Documentation~/index.md) 是独立 UPM 包，ID 为 `com.hollow.hounitytools`。按发行批次核对导入器和组件，尤其留意相同包版本间的差异。
- **表面与镜头**　[HoShader](https://github.com/HollowAmeChan/HoShader/blob/main/Documentation~/integration.md) 负责材质、区域、光照与分层合成。场景和角色交给 [HoLive](https://github.com/HollowAmeChan/HoShader/blob/main/HoLive/Documentation~/index.md) 配套的演出工程时，场馆清单、JSON 编排与机位回授由 Unity 侧组织。
