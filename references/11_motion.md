# 接触关系与全帧碰撞

## 定标时冻结

先问角色在做什么，沿受力路径登记谁碰谁。握物、捏衣角、抓发束、提裙、贴肤环带、托举与踩踏均适用。硬物对握逐指登记拇指末节、各承力指腹与握把面区，按造型确认约 0.5–1.0 mm 的间隙和零穿插。捏软布要确认拇指和指腹处于布的两侧，布有受力后的压折。贴身件分段标前后、内外和固定点，查看最远端及斜视轮廓。支撑面检查接触位置和重心。放松或松手时不要强迫接触。审查者应从原画和约定反查，尤其注意物品和衣物属于同一角色的情况。

把下面的 `motion` 写入 [08](08_reference_details.md) 的 details.json。参数只作格式示例，按实际尺度、缝口、时间轴和接触动作确定。每个角色必须有独立的展示帧和完整的动作区间，动作区间至少两帧且登记网格确有运动。展示帧可在动作区间外，场景范围要么等于动作区间，要么还包含相邻展示帧。未留独立展示帧时先在制作副本安排时间轴。

```json
{
  "motion":{
    "display_frame":1,"action":[2,38],
    "contacts":[
      {"id":"thumb","kind":"pinch","frames":"display","source":"Hand","group":"ThumbPad","target":"Cloth","target_group":"Fold","max_gap_mm":1,"max_depth_mm":0,"basis":"展示姿拇指捏住折面背侧"},
      {"id":"index","kind":"pinch","frames":"display","source":"Hand","group":"IndexPad","target":"Cloth","target_group":"Fold","max_gap_mm":1,"max_depth_mm":0,"basis":"食指相对拇指压住正侧"},
      {"id":"heel","kind":"wrap","frames":"all","source":"Band","group":"InnerHeel","target":"Body","target_group":"Heel","max_gap_mm":1,"max_p95_mm":2,"max_depth_mm":0,"basis":"后跟部贴紧"}
    ],
    "structural":[
      {"objects":["Cloth","Button"],"groups":["Seat","Base"],"basis":"缝入扣底的窄面环","max_pairs":24,"max_depth_mm":1}
    ]
  }
}
```

- `kind` 取 grip、pinch、wrap、fit、support 或 other。`frames` 取 display、action 或 all。仅动作片段有接触时拆分验证，不得宣称未测时段持续接触。无接触才可填空数组并另写 `no_contacts_reason`。结构连接没有时填 `structural: []`。
- 使用求值后仍存在的局部顶点组，权重 ≥0.5 的顶点应覆盖完整面。仅采样这些完整面的顶点，忽略孤立权重点。源组必填。同一源网格的不同接触组需分离，复用同一组测两个目标时保持同名。目标是整件独立物品才可省略 `target_group`。宽阔宿主优先圈定真实承载区。先核对组所在指节、对应手和物件正反面，不能把全部手指或全身合成一组。
- `gap_mm` 表示源组顶点到目标面最近距离，可设 `min_gap_mm` 和 `max_gap_mm`。`p95_mm` 反映大部分区域的贴合，wrap、fit、support 要设置 `max_p95_mm`。局部与目标网格相交或同一源的登记指组互穿会失败。穿入估值按场景单位换算，利用外向法线及六向射线判断封闭体内部点，取其到表面的最近距离。薄片、非闭合体和未采到的极小区域不保证深度准确。即使估值为零也要看交面和正交截面。
- 仅允许有设计依据的结构连接穿插。两侧都圈局部缝合区，对象名不能代替面区。严禁将整份输出反填为允许列表。展示帧和动作起始帧各自检查未登记、越界、超量和过深相交。动作后续帧还要求相对动作起始帧零新增对象对。展示与动作须保持求值拓扑稳定。脚本逐对象比对顶点数、面数和有序面顶点索引摘要，拓扑或面序发生变化须修复后重扫。

## 终审

```powershell
& $Blender -b --factory-startup --disable-autoexec $Blend --python-exit-code 1 -P "$S/scan_bvh_motion.py" -- --production --out checks/motion.json
```

在工程根目录运行，或加 `--project-dir`。每轮使用新路径。后台全测活动视图层中可见的网格和转网格曲面，实例先实现。仅临时排除反向法线、材质偏移非零且修改器名称含 outline、ink 或描边的 Solidify 描边壳，技术审查者须确认其余真实厚度仍在。检查视口与渲染一致。传统 `--baseline-frame`、前缀排除、抽帧和 `--clearance` 只供诊断，不能用于封版。

发生硬失败时修模型再扫。只剩 `baseline_pair_polygon_shifts` 时，交给 [10](10_independent_review.md) 的技术审查者。对比每个变化帧的 added、removed、穿入深度、邻帧和局部渲染，面数不变也要查。确定为合理滑动后提交独立文件，每个变化帧和对象对一条。

```json
{"scan_sha256":"使用首轮输出中的 scan_sha256","reviewer":"同一技术审查者的实际 ID",
 "reviews":[{"frame":7,"objects":["Button","Cloth"],"observation":"扣底向缝口内滑，新增面仍在座圈内，侧面无外露","status":"pass"}]}
```

用相同参数加 `--review checks/seams.json`，改用新输出文件。动作缓存必须可重复回放。仅终审通过的报告可提交对应 `check-item` 并传给 `--motion`。若用户指定日常动作，说明场景与范围，另列 [06](06_qa_handoff_and_film.md) 压力测试失败或未验项目。不能将日常测试外推到所有姿势。
