# 原画局部还原与准出

完整角色项目采用本页的清单和证据流程。比例模式、像素对齐模式、两档着色均适用。单件返修只对涉及部件和遮挡它们的邻件执行相同的比对，可单独运行探针，无需给整角打勾。纯咨询、无建模的影片工作不启动整套关卡。

## 1. 先从原画冻结细节

Gate 0 将用户原画逐区放大，从头面、发型、服饰、肢体到道具复核两遍。第二遍沿接缝、空隙和遮挡边界逆向查漏。用户圈出的差异、非对称特征、可辨轮廓和色区必须覆盖。左右用角色自身定义，屏幕顺序另记。对照正背图、拆件图记录失真和修正依据，禁止从已生成对象列表反推验收要求。无原画的原创项目用已确定的设计图作为基线，注明来源。不可见的背面按明确的补全设计验收，不声称原画证实。

把每个可独立遗漏的实例或区域单列一行，区分头结、颈结、结心、左右结翼、内色区等。对象内的细节可用独立面区。为连续的同一区域列出全部可辨特征并在观察记录中逐点回答。每个必有部件至少一行，每行指向 Gate 00 的一条终验条款。另在立项记录中核对条款和特征之间有无遗漏。自动检查无法发现从未登记的特征。

以下 `details.json` 示例只展示一对装饰。坐标、视角和可见比例须按当前参考实测设定，禁止复制示例值凑数。

```json
{
  "face":{"reference":"ref/face.png","eyes":[0.12,0.29,0.88,0.55],
          "skin":[0.35,0.57,0.43,0.66],"blush":[0.22,0.57,0.31,0.64],
          "eyeliner":[0.21,0.33,0.38,0.40]},
  "evidence":{"2":"texture","3":"motion"},
  "motion":{"display_frame":1,"action":[2,38],"contacts":[],"structural":[],
            "no_contacts_reason":"本片段只演示分离的装饰样件，完整角色须按实际接触登记"},
  "roles":{"叶片":"accessory","珠心":"accessory"},
  "views":{"front":{"camera":"Showcase","frame":1,"tolerance":0.025,"use":"fit"},
           "turn":{"camera":"Turn","frame":1,"tolerance":0.035,"use":"holdout"}},
  "items": [
    {"id":"pin.leaf","part":"Pin","object":"叶片","criterion":1,
     "view":"front","box":[0.21,0.12,0.28,0.19],"due":"Gate4",
     "kind":"formed","section":"横切根部与叶腹，检查折脊和薄边",
     "aspects":{"折脊":"从扣座连到外尖","缺口":"叶尖与相邻珠心有透空"},"basis":"左翼有明显折脊和反翘的叶尖",
     "expect":"外尖内圆，折脊连到扣座，左翼位于珠心左侧","min_visible":0.55,
     "observations":[{"view":"turn","box":[0.27,0.14,0.34,0.22],"min_visible":0.33,
                      "aspects":{"翻边":"叶背向内回折"},"expect":"转面后叶尖仍高于扣座，可见翻边"}]},
    {"id":"pin.pearl","part":"Pin","object":"珠心","criterion":1,
     "view":"front","box":[0.27,0.14,0.32,0.19],"due":"Gate4",
     "kind":"regular","aspects":{"珠心":"圆形单珠突出叶面"},"shape":"ellipsoid","basis":"原图为圆形珍珠","expect":"单珠凸出叶面，底部略被遮住","min_visible":0.6}
  ],
  "order":[{"before":"pin.leaf","after":"pin.pearl","axis":"x"}]
}
```

- 每个视角分别用 `aspects` 登记可独立遗漏的设计属性，用简短、可在观察中自然说出的属性名。逐项覆盖位置、颜色、纹样、尖端、负空间等实际辨识点。几何阶段先核宿主与图案落点，着色阶段检查成片。所有 formed 项写 `section` 指明能检出体积、厚薄和转折问题的截面。按 [09](09_shaping.md) 选择最有区分力的检查。
- 视觉条款由 `criterion` 指定。其余条款在 `evidence` 逐一按编号指定 motion、texture、face、physics、anatomy、uv 或 delivery。碰撞必须独立指定 motion 并按 [11](11_motion.md) 冻结 `motion`。条款应单一明确，合并条款拆开核销。uv 使用 [03](03_geometry_and_uv.md) 的正式报告。delivery 用单独的交付清单，含 `audit_signature="anime-character-pipeline/delivery-v1"`、`blend`（含终版工程绝对路径 `path` 和 `sha256`）及非空 `files` 数组，各文件按 `{"path":"工程相对路径","sha256":"文件摘要"}` 登记。审查者核对实际交付内容。
- `box` 是原图左上为原点、向右向下递增的归一化左右边界与上下边界，顺序为左、上、右、下。`criterion` 从 1 开始。每个展示视图可指定独立相机和帧号。主画面能看到的部件必须用主相机，禁止改用无遮挡的特写过关。背面或推定细节指定相应的验收视角。
- 用眼角、肩线或道具挂点等独立锚点统一配准画面。每个视图必须指定 `tolerance`，限制特征包围框中心在横、纵轴上分别偏离原画中心的最大比例。若姿态或构图确实不能配准，用 `unregistered` 说明具体原因代替该字段，保留方向、可见性和宿主相对位置读图核验。不得在失败后随意放宽阈值。
- `id` 全局唯一，数量按独立实例登记，`part` 对应粗清单。`object` 为区分大小写的完整对象名，合并几何可另指定 `"material":"完整材质名"` 或 `"faces":"FACE 域布尔属性名"`。同一面区不能重复充数。同帧独立造型的面集应互斥，表面纹样可占承载件的一部分。区分镜像实例时先在求值网格保留独立面区。曲线可转求值网格。形态键需另附驱动前后对照。表面图案可按承载面分区并另验实际色块。不要把多个不同特征都绑到整件衣服。
- `due` 指承载几何最迟就绪时间。素体、衣装、道具为 Gate2，后合入的头发和头饰为 Gate4。早期按已到期范围检查，Gate4 起全量复核。`order` 用于同视图的明显顺序关系，有方向的重复实例必须登记相邻次序。没有顺序约束时显式填空数组。x 从左到右，y 从上到下。靠近重叠时另看相对宿主锚点的位置及穿插。
- `min_visible` 为 (0,1] 内的最低可见比例，以该区域单独投影为分母。按设计遮挡程度留测量裕量，写入 `basis`。不得因测试失败自行降低。透明、透纱或材质镂空导致几何首命中不可靠时，预先写 `mask_reason`，补同相机、同分辨率、同帧的单件与整装可见二值 ID 蒙版，两份独立的单通道图像只含 0 和 255，白色代表目标。整装白区须为单件白区的子集，不能超出几何投影框。禁止靠隐藏遮挡物制作整装蒙版。
- `formed` 为需要特定起伏、收束或扭转的形体。`regular` 用于原设确实规则的几何。对可明确判定的简单形体加 `shape` 指定 `box`、`ellipsoid`、`cylinder` 或 `flat`。`surface` 用于不改变剪影和厚度的图案、缝线或色区。分类须附原画依据。遮挡、孔隙、折返、外轮廓或视差不能用平面色块代替。

### 实例、观察与诊断

- 每个对象或面区仅登记一次。主视角参与拟合，附加 `observations` 各自提供视角、位置、最低可见比例、预期及需要时的 `mask_reason`。使用不同机位或帧。Gate 2/4 只计几何，Gate 5/6 为每个额外观察生成 `特征ID#视角`，分别实测与读图。同视角顺序约束可引用这些 ID。保留独立 `holdout` 查最弱转面，禁止从同一拟合机位换名复制。同帧仅平移正交相机或把拟合机位改名重复使用会被拦截。不同帧仍须核实实际转角。
- `roles` 以完整对象名标注 face、body、hair、hair_back（从冠顶下落的主后发）、bangs、hair_cap、accessory、forehead（贴额件）、strap、ribbon、skirt、garment 或 other。发束与饰品、固定带与自由带必须分开。按网格整体做头发或物理诊断时分开不同职能的对象。旧资产缺失语义时按名称提示，在解剖报告复查 `part_roles`，禁止靠改名调结果。
- 露出指甲或趾甲必须把甲床或甲片的真实面区登记为 `"nail":true`，使用 `material` 或 `faces`，到期 Gate2，Gate1 就要存在。名字与未用材质槽均不算。全覆盖的角色需在顶层 `covered_nails` 冻结理由并显式传 `--allow-no-nails`。仍需手足装配特写。脚本不能识别任意面区是否画出了甲床。
- 默认不推断风格。正面主视图明确要求时，顶层 `style` 以诊断名为键、原画依据为值，按需选用 `tapered_dome`、`layered_bangs`、`lash_length`、`wide_arc`、`splayed_strap`、`thin_edge`、`head_roll`、`contrapposto`。这些是特定症状的经验筛查。裙型偏离默认时可预先登记 `"skirt_flare":{"degrees":55,"basis":"正侧面可见外撑结构，按腰线与下摆半径差测得"}`。不能事后放宽以取得通过。
- `proportions` 可在定标时按侧视依据登记 `basis` 与具体上限。默认 `short_heads` 为 4.9，短身压缩时检测躯干前突相对肋部的 `torso_mm` 上限 18，贴额件的 `forehead_mm` 上限 56。单位按 1 Blender 单位等于 1 米，角色居中、竖直、面朝 -Y。偏离此基准时先归一化并核对截面。严禁沿用其他角色的身高与附件尺度。
- 读 `blockers` 按首命中次数定位遮挡者、求值面和示例像素，结合 [pixel_ray_probe.py](../scripts/pixel_ray_probe.py) 查真实来源。修实际遮挡对象，复测同一相机、帧和邻角。透明面用前述蒙版证据，不能把几何首命中直接当成着色可见率。

## 2. 曲面与基元

允许以球、盒、柱、环或程序曲线起稿。原设为规则珍珠、金属杆、几何切面时保留精确造型。代理笼、碰撞体和隐藏辅助物不计入交付细节。对需要塑形的部位，沿受力与结构检查特征截面，例如结根的压紧、翼腹的膨起和内翻边，或上翻尖瓣、中央收束和下垂褶边。检查法线、厚薄变化、峰谷方向、局部不对称及弯曲后的压缩。禁止仅拉伸、磨圆、细分、扰动顶点或重复同一模板交付。可选控制网、放样、雕刻或程序建模，验收以实际形状为准。

探针基于求值顶点检查明显的平面、盒体、椭球和等径柱形。它无法识别所有倒角体、圆环、轻微加噪或规律褶边。每件仍需查斜视白模和关键截面，确认起伏真实存在。误报时核对选区、原设和诊断，确需改分类须重新冻结并留理由。

## 3. 运行与复验

在工程根目录执行。设 `$S` 为脚本目录绝对路径，`$Py` 为装有 Pillow、NumPy 和 SciPy 的宿主 Python，`$Blender` 为可执行文件。先按 [01](01_evidence_and_pose.md) 初始化并登记原图。以下示例替换为真实部件和条款。

```powershell
& $Py "$S/update_progress_site.py" lock-parts --parts Pin --details details.json
if ($LASTEXITCODE) { throw '清单不完整' }
# 按 10 页生成独立审查表，实际审查通过后再提交
& $Py "$S/update_progress_site.py" log --gate Gate0 --peer checks/plan-peer.json --gate-status done --title "原图逐区复核完成"
```

### Gate 1、1.5 和 6 面部证据

冻结与主立绘对应的方形脸部裁图 `face.reference`，保留裁图来源。固定头部锚点、焦距、前发和表情。禁止以眼睛自身为配准点消除眼距误差，禁止裸头对带发立绘、裁掉问题部位或用原图代渲染。四个区域都按示例的归一化框实测，eyes 一次覆盖双眼，skin 取亮肤，blush 取颊部，eyeliner 覆盖上睑。脚本固定到 768 方格，整体和双眼膨胀边缘 IoU 默认均 ≥0.25，亮肤 p10/p90 ≥0.84，颊部饱和增量 ≤0.15，眼线明度下限 0.10 并参考原色。IoU 是错位筛查，不是完成度。确有设计依据时在冻结前用 `face.limits` 中同名参数 `min_iou`、`min_flat_ratio`、`max_blush_delta_sat`、`min_eyeliner_val` 与 `face.basis` 登记。缺项一律未测。

在项目根目录按关卡运行。替换下例的实际素体部件、快照、着色档与图片，`$Observation` 填本次同部位读图差异与复测结论。Gate 1 与 1.5 各自跑解剖，指定本关到期的真实部件族。Gate 1.5 先通过四图检查再停顿。Gate 6 另用最终带发整装帧重跑面部，交给 [07](07_texture_production.md) 终验。

```powershell
$Gate = 'Gate1'   # 依次取 Gate1、Gate1.5、Gate6
$Anatomy = "checks/$Gate-anatomy.json"
$Parts = @()
if ($Gate -ne 'Gate6') { $Parts = @('--require-parts','Body','Face') }
& $Blender -b --factory-startup --disable-autoexec $Blend --python-exit-code 1 -P "$S/audit_anatomy_aesthetics.py" -- --gate $Gate --shader-tier $Tier --strict --commercial-audit --out $Anatomy @Parts
if ($LASTEXITCODE) { throw '解剖未通过' }
if ($Gate -eq 'Gate1') {
  & $Py "$S/update_progress_site.py" log --gate Gate1 --gate-status done --title "连续素体" --anatomy $Anatomy
} else {
  & $Py "$S/check_face_likeness.py" --gate $Gate --blend $Blend --render-crop "checks/$Gate-crop.png" --out-board "checks/$Gate-board.png" --out-json "checks/$Gate-face.json" --strict
  if ($LASTEXITCODE) { throw '面部未通过' }
}
# 先打开四图完成读图与确认，再执行 Gate1.5 的 log
if ($Gate -eq 'Gate1.5') {
  & $Py "$S/update_progress_site.py" log --gate Gate1.5 --peer checks/head-peer.json --gate-status done --title "面部与手足" --anatomy $Anatomy --face checks/Gate1.5-face.json --wire checks/wire.png --hand checks/hand.png --ankle checks/ankle.png --summary $Observation
}
```

### Gate 2 起逐特征核验

依次验收 Gate0、1、1.5、2、3、4、5、6。Gate2 检查到期几何，若没有到期项可省该关探针和复核表，本页仅含头饰的例子即属此类。Gate4 复查全部几何。Gate5、6 在冻结视图查方向与可见性，按 [10](10_independent_review.md) 用 `--full` 传各视图的完整渲染。每关用单独的已保存工程快照、报告文件和证据目录，保留上关文件。Gate4–6 与贴图报告使用同一工程。执行探针后**实际打开原画局部和同版证据图**，检查原图、整装、宿主锚点、局部放大与交付尺寸。禁止逐件单独配准来掩盖落位偏差。

```powershell
$Gate = 'Gate2'
$Blend = '04_Studio/g2.blend'
& $Blender -b --factory-startup --disable-autoexec $Blend --python-exit-code 1 -P "$S/audit_details.py" -- --gate $Gate --out "checks/$Gate-details.json" --draft "checks/$Gate-draft.json"
if ($LASTEXITCODE) { throw '返修后另存新快照和复核表' }
# 按 10 页填图像路径、生成送审表并由子 agent 逐项审查，返回独立的 Gate2-review.json 后执行 log。Gate4–6 还需同时传入 07 页相应报告
& $Py "$S/update_progress_site.py" log --gate Gate2 --gate-status done --title "白模与局部造型复核" --details checks/Gate2-details.json --review checks/Gate2-review.json
```

按 [10 独立审查](10_independent_review.md) 对照草稿按 ID 逐属性填写 `observation`，写清对应原画的方向、层次、色区、遮挡、差异与返修结果。分别提供本项专用的 `clay` 正面白模局部、`angle` 斜视或截面局部、`beauty` 最终着色局部，按草稿出现的字段填写工程相对路径。需要蒙版的另填 `solo_mask`、`scene_mask`。不得用相同图片重复核销，禁止套话。状态默认 pending，失败记 fail，修复复测并确认后填 pass。保存工程后改变相机、灯光、姿势、材质或网格须重新测量、出图和读图。不得修改旧报告来迎合新结果。

Gate6 前解决全部商业美术和物理警告。真实缺陷必须返修重跑。仅原设明确要求或确属误报时，复核表顶层 `warnings` 数组逐项填 `source`（anatomy 或 physics）、`message`（对应报告的完整原消息）、`status`（by_design 或 false_positive）、`basis`（依据）及 `image`（同版复核图路径）。硬失败不能豁免。

Gate6 用 `check-item --index 1 --status pass --evidence checks/Gate6-review.json --note "逐项观察与其他证据位置"` 核销关联条款。多项可引用同一份逐项复核表。碰撞、物理、贴图、全身 IoU 和两次渲染相同均不能替代局部证据。[07](07_texture_production.md) 的终审命令会同时验证两套证据。资料不足、自动检查失败或尚未读图时回到最早受影响工序，保留未验收状态。用户明确免确认只免等待，所有原有目检改为逐项自主读图、返修和复验。

旧项目需补独立审查、属性、截面、条款类型与动作计划。先备份，重新执行 lock-parts 并加 `--reason "迁移旧版清单"`。缺少原图登记时补传 `--master-ref`。原清单按摘要留档，重锁退回 Gate0 并清空旧核销。原始工程和历史日志保留。执行 `update_progress_site.py build` 复核已签署的细节证据，发现变更会退回受影响的关卡。探针使用活动视图层的可求值几何与像素中心采样，大区域限量采样。确保视口与渲染几何一致，实例先实现，检查外链资产和透明区域。文件摘要只能关联证据，不能证明人或模型确实读懂了图像。
