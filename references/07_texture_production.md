# 07 · 多通道贴图分层制造、实接审计与七阶段同机位验收

**入口** · Gate 00 定档 → Gate 1.5 先核五官 → Gate 2 冻结 UV → Gate 3 衣装与脸眼 → Gate 4 薄发 → Gate 5 七阶段与 A/B/C → Gate 6 终版回读。与 [04 双轨烘焙](04_ai_tex_and_npr_shaders.md)、[05 薄面头发](05_hair_and_dynamics.md)、[06 封版与交接](06_qa_handoff_and_film.md) 联用。局部返修只验涉及的材质与不动对照，不把局部结论登记成全角色准出。

## 一、先冻结职责，再按交付载体打包

- **面衣分离、原画优先**。下表给出 Blender 母版默认布局，列名为图像纹理节点名，括号内为审计职责。一个分量可以复用到多个下游节点。保留可编辑分层源稿、UV 版本、几何烘焙源、通道预览、目标端重排与降级记录。多张遮罩可合图，**严禁以贴图张数充当质量判据**。
- **两档共通**：分区净边底色、主衣明暗色阶、眼部目影。多色跨度大的同网格启用 `multicolor`，真实镂空图案启用 `cutout`。眼白高光、眉睫、描边、薄纱沿用独立层。主衣、脸、虹膜、主发束按材质分别登记，不得把主材质归入辅件。
- **Tier-Cel**：主衣允许节点 `ColorRamp`；面部用圆柱代理与水平光，头发用椭球法线混合。按原画增补手绘暗部、SDF、天使环等，已选的职责照常实接核验。
- **Tier-Micro**：主衣必做 `base paint normal metal rough ao gloss id ramp matcap`，主发必做 `base hair_normal hair_wide band strand`，脸必做 `base left right normal_area chin nose line rim blush`。近景能分辨的织物启用 `weave`。唇部微光与皱眉气色随原画和表情需求启用 `lip / frown`。眼睛两档均做 `base eye_shade`。鼻影、腮红等可用强度滑块归零，保留可调遮罩。
- **交付裁决**：先在母版验证，再按实际着色器逐项核对。EEVEE 专用节点不得作为 Cycles 或跨端唯一实现。VRM/MToon 优先映射底色、分区暗色、法线、裁切、描边及支持的球面高光；PMX 按目标材质与 SPA/效果文件能力落地；FBX 另附通道表与目标端重建要求。无自定义着色器时用已批准的代理法线、材质分区或简化色阶替代，记录损失及目标端重导入同机位对照。**禁止将动态光、高光或衣装投影烘死进共用底色**。无对应能力且契约要求保真时标为受限，禁止宣称跨端等效。

## 二、Gate 3 · 双轨底稿之后逐张制作

沿用 [03 UV 门控](03_geometry_and_uv.md) 及 [04 净边与接缝](04_ai_tex_and_npr_shaders.md)。AI 正交烘焙只供设计色底稿。按最终细分、三角化、切线基与 UV 烘焙数据，逐岛扩边，抽查镜像、跨缝、内壁及远近镜头。颜色图用 sRGB，数据图用 Non-Color，数据 Alpha 用 `CHANNEL_PACKED`，禁止预乘、透明清零或二次伽马。图集边界留过滤余量，ID 用最近邻或离散阈值，Ramp 各行采中心并夹紧边界。

| 贴图与职责 | 制作 → 接入 → 核验 |
| :--- | :--- |
| `D.RGB` 固有色（`base`） | 正交投影或原生 Emit → 去伪光、矢量净边、补盲区与颈缝校色 → 无光输出查印花与肤色。 |
| `D.A` 手绘暗部（`paint`） | 依领口翻折、蝴蝶结内折、压褶根部手绘灰度，母版约定白放行、黑偏暗，先以中性白试接。只调局部入影倾向，禁止误接透明度、重复叠黑或画死活动投影。 |
| `SHADE.RGB` 分区暗色（`shade`）与 `RAMP.RGB` 阴影色阶（`ramp`） | 前者按色区指定暗部目标色；后者按皮肤、发、白布、深布、丝缎、金属绘制亮暗过渡行。按 ID 选行，以受光量叠加手绘偏置后查表。可用 Ramp 亮度作为暗色与亮色之间的混合权重，禁止重复乘暗色。 |
| `N.RG` 切线法线（`normal`） | 高低模套笼分件烘焙次褶、压线，排查穿投。XY 从 [0,1] 解码至 [-1,1]，按目标端约定校正 Y，正 Z 用 `sqrt(max(0,1-x²-y²))` 重建并归一化。进 Blender Normal Map 前重新编码到 [0,1]。斜光查凹凸方向。 |
| `M.R/G/B` 金属、粗糙、遮蔽（`metal rough ao`） | ID 派生金属分区，按参考高光宽度精绘粗糙度，光滑度仅在明确反相约定下转换。AO 分件烘焙，白为无遮挡，仅克制压暗接触与间接光；换装接触影随衣开关，卸装检查皮肤。 |
| `N.B` 高光遮罩（`gloss`）、`ID.R` 材质分区（`id`） | 用缝边、印花、硬扣的独立蒙版绘制镜面强度。ID 清楚分出棉布、丝缎、皮革、金属、宝石；同面暗纹可只改高光，避免把粗糙度、金属度与高光强度混成一项。 |
| `ALPHA.R` 镂空（`cutout`） | 独立绘制蕾丝孔、睫毛或发卡边缘，白保留、黑裁切。按引擎设置阈值及投影，远近查白边、漏影和闪烁；薄纱连续透光走 [04](04_ai_tex_and_npr_shaders.md) 混合分支。 |
| `MATCAP.RGB` 球面高光（`matcap`） | 按材质分别绘制或渲染球面查找图，视空间法线查球面 UV，ID 选区、Gloss 限强。移动相机及主灯，检查与动态镜面叠加后无过曝。 |

### 织物库与防摩尔纹

1. 按实物经纬尺度建可平铺高度源，沿裁片经纬统一 UV 方向与重复次数。棉布细哑、丝缎顺向宽光、针织闭环沟槽、尼龙细密弱光、欧根纱低强度透光；皮革改用不规则微纹，金属与皮肤剔除。
2. `N.A`（`weave_mask`）白启用、黑关闭，缝边与异材交界净边。`WEAVE.RG`（`weave_normal`）由高度导出切线细法线，`WEAVE.B`（`groove`）取纱线交错凹槽，`WEAVE.A`（`weave_rough`）画经纬粗糙变化。沟槽只作局部调制，避免与 AO、几何缝线三重压黑。
3. 先解码再用重定向法线混合或高度叠加，遮罩分别控制微法线、沟槽和粗糙度。远景按像素足迹降频衰减并检查连续帧；不可辨时只保留整体光泽，登记原因。展示用的 ×2、×3、×7 不直接当生产倍率。

## 三、Gate 1.5 → Gate 3 · 面部专用图集

Gate 1.5 先用原画五官、独立眼神光与平净受光过神态关；Gate 3 在冻结的脸部 UV 上定稿。**严禁写实凹凸、眼窝 AO 与鼻翼成对黑线**。

- **左右光 SDF**：按头部局部前、右轴校准灯向，分别在正面、左右 45°、90°、后斜绘制脸颊亮暗关键形状，清理碎斑并保证向背光方向有序收暗。对相邻遮罩做有符号距离场插值，按像素求首次入影角，归一化存入 `Face_SDF.R/G`（`left/right`）。以头部局部水平光的左右符号选通道，再比较归一化偏航角与阈值，窄带柔化；正面接缝连续，顶光水平投影接近零时回退正面。**独立左右图禁止再镜像求均值**。旧资产只有确认采用对称镜像编码时才按其原解码器读取。
- **区域隔离**：`Face_SDF.B`（`normal_area`）白区切回普通皮肤受光，黑区保留 SDF；`Face_SDF.A`（`chin`）局限颌下，控制下巴与颈部交界暗形。双耳另走皮肤分支。左右转头和固定头旋灯各测一次，正面平净、侧光三角连贯、鼻口不串到耳朵。
- **局部开关**：`Face_HET.R`（`nose`）柔边鼻尖小区，仅限极淡点影或微光；`Face_HET.A`（`line`）控制局部线条保留与抑制，避开眼口；`Face_M.A`（`rim`）限制深度边缘光，排除鼻唇内缘；`Face_M.B`（`lip`）仅给唇线小范围微润。主轮廓继续用固有色混染与权重收尖。
- **气色与眼睛**：`Face_Tint.R/G`（`blush/frown`）分别沿下睑外侧、眉间羽化，按表情滑块或形态键单独驱动，检查中性、皱眉与复位。沿用 [02](02_head_body_hands.md) 腮红饱和度与虹膜层次。`Eye_Shade.A`（`eye_shade`）由上睑冷灰蓝柔影渐变控制，也可保留独立半透明目影网格。查眨眼、斜视与眼神光视差，避免底图二次压影。

## 四、Gate 4 · HN 双法线与 HM 发束控制

按 [05](05_hair_and_dynamics.md) 先过发流、主束截面与原设压盖关系。沿发流 UV 烘焙疏密有别的浅脊至 `HN.RG`（`hair_normal`）；把头壳包络平滑法线转入同一发片切线基，编码至 `HN.BA`（`hair_wide`），两组各自重建正 Z。沿束弧绘制断续高光带 `HM.R`（`band`），用 `HM.A`（`strand`）分出主次束、分叉与发梢收尖，配合 LineMap 与 RS 限制各向异性天使环。禁止把高光画进底色或整头铺满等距拉丝。五向转头查断带、接缝、白发暗阶与额冠遮挡。

## 五、母版实接与硬门控

将项目清单存为 `00_Acceptance/textures.json`，`runtime` 原样复制契约的目标端文字，键名对应实际材质名。示例为同一角色的四个材质槽。

```json
{
  "tier": "Tier-Micro", "runtime": "Blender Cycles",
  "materials": {
    "Face": {"kind": "face", "features": ["lip", "frown"]},
    "Iris": {"kind": "eye", "equivalent": {"eye_shade": "mesh:EyeShadow"}},
    "Dress": {"kind": "garment", "features": ["weave", "multicolor"],
              "maps": {"metal": "P.B", "rough": "P.G", "ao": "P.R"},
              "constant": {"metal": "主布整片非金属，硬扣独立材质"}},
    "Hair": {"kind": "hair"}
  },
  "exclude": {"EyeShadowMat": "独立目影，随上睑联动", "Floor": "展示地面"},
  "absent": {}, "unchanged": {"7": "纯角色交付，无舞台后期"}
}
```

- 每个启用渲染视图层中的可渲染网格材质（含仅在视口隐藏的对象）均须分类。其他贴图辅件用 `other`，另加 `maps` 明列所用职责。辅助几何、纯节点描边与环境逐项写入 `exclude`。确无某类部件才在 `absent` 填类别与理由。Gate 3 仅暂缓 `hair`。按契约核对这些例外及 `features`，不得漏报应启用的职责。默认绑定见 [texture_contract.py](../scripts/texture_contract.py)，`maps` 可重排或增选职责，如 `"paint":"Paint.R"`。少量确为常量的 `metal/rough/id/base/gloss/ao/shade` 要逐项说明。
- 在 **Image Texture 节点 Name** 填上表图名。颜色从 Color 直出，单分量取 Separate Color（RGB）或 Alpha；在原始输出与解码器之间插入 **Reroute，Label** 填 `TX.职责`，如 `TX.base`、`TX.rough`。双分量分为 `TX.normal.x` 和 `TX.normal.y`，其余 XY 同理。每个职责入口唯一，之后再分支。节点组可用。档位以项目为准，局部增加职责用 `maps`，勿在材质内另写 `tier`。仅 Tier-Cel 可用节点色阶替代 Ramp 图，在 `equivalent` 填 `"ramp":"ColorRamp"`，独立目影按上例填对象名。审计面向 Blender 母版的单图 FILE 资源，先保存或打包，UDIM、序列及自定义压缩解码需另做等效验证，未验证不得报通过。
- **检查边界**：脚本核查活动 Surface 上游的结构连接、输入分量、色彩空间、数据范围、常量、资源及版本。它不能判断绘制意图、每个条件分支的实际权重或目标端兼容性。必须再逐项旁路并看差分图，固定相机转灯、固定灯转头，检查脸、发、织物近远景与卸装复原；附单通道灰度预览和自审记录。遇到异常沿用 [04 四通道剥离](04_ai_tex_and_npr_shaders.md)。

## 六、Gate 5 · 七阶段同机位累加展板

在每个受检材质的活动图内以 Label 为 `NPR_STAGE` 的 Value 驱动诊断 Mix，允许共享节点组。将 Value 直接接入 Math 的 Greater Than 第一输入，第二输入固定为 k−0.5，结果作 Mix 因子。第 2–6 层在全角至少各有一个对应开关，切入第 k 层，保留前层，保存值为 7，不挂动画。不得用总亮度渐变冒充分层。舞台附加灯与布景放入可选集合 `NPR_Stage`，保持交付时开启。第 7 层才恢复原合成器，景深等相机效果须确保前六层对照条件一致。锁定机位、姿态、帧、主灯、采样与曝光。

1. 无贴图灰模，查造型、轮廓与异常折痕。
2. 无光底色，查纹样、净边、接缝与裁切。
3. 法线、手绘暗部、Ramp 与脸部 SDF，查明暗形状。
4. 主灯投影、接触 AO 与织物微表面，查重影与摩尔纹。
5. 分区镜面、MatCap 与头发高光，查材质区分和过曝。
6. 深度边缘光、收尖描边、眼部层次，查内缘漏光和眼神。
7. 舞台补光、焦点、辉光与 LUT，另验不依赖后期的裸材质。第 4、5、7 层确无新增效果时在 `unchanged` 用序号写明原因。

**先展示候选七阶段与 A/B/C 并按原停点等选档，选定后再做驱动同像素复核。** 如换版，用新目录重出最终七阶段。七阶段解释各层贡献，A/B/C 只改选档参数，四通道用于定位故障，三者不得互相替代。

## 七、可执行准出示例

在角色工程根目录执行。`$S` 为本技能 scripts 的实际绝对路径，`$Blender`、`$Py`、`$Blend` 为已登记的 Blender、外部 Python（NumPy、Pillow ≥ 10.1）与本关另存的工程路径。每次运行先检查退出码，失败只记 `blocked` 或 `in_progress`。

```powershell
$env:CUDA_VISIBLE_DEVICES = '-1'
$Gate = 'Gate3'   # 依当前关卡分别取 Gate3、Gate4、Gate5、Gate6
$Report = "checks/$Gate-texture.json"
& $Blender -b --factory-startup --disable-autoexec $Blend --python-exit-code 1 -P "$S/audit_texture_channels.py" -- --gate $Gate --manifest 00_Acceptance/textures.json --strict --out $Report
if ($LASTEXITCODE) { throw '贴图审计失败' }
# Gate 4 还须按 08 实测、完成五向复核并填写复核表
$DetailArgs = @()
if ($Gate -eq 'Gate4') {
  $DetailArgs = @('--details','checks/Gate4-details.json','--review','checks/Gate4-review.json')
}
if ($Gate -in 'Gate3','Gate4') {
  & $Py "$S/update_progress_site.py" log --gate $Gate --gate-status done --title "逐通道实接复核" --texture $Report @DetailArgs
}
```

Gate 4、5、6 先按 [08](08_reference_details.md) 使用当关同版工程生成细节报告并填写读图记录。下列文件名按实际路径调整。

Gate 5 先按 [06](06_qa_handoff_and_film.md) 运行 `check_render_grades.py --grades A.png B.png C.png`，加目标 ROI 和 `--strict --out checks/grades.json`。选档后将滑块恢复到选定值并保存，重跑 Gate 5 贴图审计。最终展板的第 7 张直接作为驱动复渲图，A/B/C 必须与第 7 张同机位、同尺寸、同灯光后期和 PNG 8 位 RGBA 输出设置。白色暗部按适用区域另测。以下命令中的展板目录必须为新路径。

```powershell
& $Py "$S/render_texture_breakdown.py" --blender $Blender --audit checks/Gate5-texture.json --dir checks/final_layers
if ($LASTEXITCODE) { throw '分层渲染失败' }
# 以用户选中 B 档为例
& $Py "$S/check_render_grades.py" --parity B.png checks/final_layers/07.png --max-diff 0 --strict --out checks/parity.json
if ($LASTEXITCODE) { throw '选档复渲不一致' }
& $Py "$S/update_progress_site.py" log --gate Gate5 --gate-status done --details checks/Gate5-details.json --review checks/Gate5-review.json --title "材质封版" --texture checks/Gate5-texture.json --breakdown checks/final_layers/breakdown.json --grades checks/grades.json --parity checks/parity.json
```

Gate 6 先按 [08](08_reference_details.md) 生成同版整装面部证据并填写读图结论 `$Observation`。在同一终版工程重跑贴图、解剖（`--gate Gate6 --shader-tier Tier-Micro --strict --commercial-audit`，平涂改为 `Tier-Cel`）和物理审计，按 [11](11_motion.md) 完成全帧 BVH、[06](06_qa_handoff_and_film.md) 目标端复核与全部 `check-item` 核销。按 [10](10_independent_review.md) 取得同版技术审查表。报告路径相对工程根目录，严禁混用旧版。

```powershell
& $Py "$S/update_progress_site.py" log --gate Gate6 --motion checks/motion.json --peer checks/final-peer.json --gate-status done --details checks/Gate6-details.json --review checks/Gate6-review.json --title "终版核销" --texture checks/Gate6-texture.json --anatomy checks/Gate6-anatomy.json --physics checks/physics_audit.json --face checks/Gate6-face.json --summary $Observation
```

旧项目按 [08](08_reference_details.md) 迁移并补齐逐关证据。不得删去上关已验材质或职责；Gate 5 至 Gate 6 保留选档原图、七阶段全图和报告，沿用同一份已验清单。Gate 6 还比对渲染引擎、已审计的像素摘要、活动节点连接、常量和色阶。改动材质回到 Gate 5 重新选档，涉及贴图制作或上游造型时回到更早的相关关卡。摘要未覆盖所有驱动、外链和着色器内部参数，仍需同版复渲。重开或重签 Gate 2–5 后，下游已完成状态退回待验。局部审查与非角色任务不执行整角 `done`。
