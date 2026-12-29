---
name: anime-character-pipeline
description: >-
  二次元/动画风格三维角色、服装、配饰、场景与短片的端到端制作、精修与证据化验收技能。
  融合本地 AI 生成与正交烘焙管线（cH3I / cQI ControlNet / VRoid / Starry3D / Ito3D）及商业级 Blender 造型、
  多通道/NPR 着色、薄面头发（联动 tressform）、骨架物理、MMD/VMD 动作适配与只读探针诊断体系。
  适用于从立绘新建角色、局部几何与穿模返修、二次元材质/黑丝/白发精修、跨会话接手体检或渲染演示短片。
---

# 二次元角色全链路制作与精修 · Anime Character Pipeline

根据用户任务范围选择最小必要入口，按需读取对应 `references/` 页面与 `scripts/` 工具。只审阅时不改原件；返修或精修一律从实际父版另存新版本工程，保留历史基线。

> [!IMPORTANT]
> **第零宪法：美术第一（Art-First Supremacy · 严禁“工程数字应试凑数”）**
> 1. **脚本指标只是底线，原立绘美感才是唯一最高判据**：`UV重叠=0`、`BVH碰撞=0`、`指腹距离=0.75mm` 仅是防止技术事故的必要非充分条件。每次查看渲染图必须与原立绘同部位并排做**美丑与气质自审**——只要出现美漫浓妆凶相、香肠无甲手指、木桩断节脚踝、汤圆脚趾、高频正弦波铁皮褶或树脂泥偶塑料感，哪怕脚本 100% 绿灯也必须判定为**美术不合格**立即重塑！
> 2. **严禁用 `orb / tube / loft` 原语手搓断肢橡皮人，严禁用“经纬柱+高斯高度场”捏假脸，严禁顶点色冒充 UV 贴图**：**绝对禁止**脱离成熟二次元人体拓扑基线（优先 `VRoid Studio`，或本机登记的 **CC0/开源授权标准日系底模库**如 `SiroinoSotai 1.0` / `MITUBASINA Sick v1.1`），在一根封闭经纬球/柱上靠高斯场顶出没有眼眶/嘴唇闭合环线的假脸（选一条线绕到后脑勺、转眼即穿模），或拼凑断肢球管、把颜色焊死在顶点色（Vertex Color）里逃避展平 UV！面部五官与全身关节必须具备真实四边面闭合功能环线，外形、标准 UV 与可调修改器栈（`Subdivision Surface` 保持未坍缩）严格解耦（由 [audit_anatomy_aesthetics.py](scripts/audit_anatomy_aesthetics.py) 硬断言一票否决）。

## 一、 全局七条铁律（任何阶段不可违背）

1. **开工开放式深度访谈（不限题量穷尽盲区 + 无时长上限永久等待）并冻结《终版总验收契约》**：拿到立绘新建角色（或启动大改）时，**允许并鼓励 Agent 向用户提出全面、详尽的多模块问题清单（不限问题数量，除体型比例、着色档位、首版高模面数预算【默认放宽至 `≤ 100 万求值三角面`】、还原精度档位、交付引擎、工具链路径外，必须针对单图看不见的后背/鞋底/内层剪裁、五官妆感气质、可拆换装边界、逐件停点偏好等所有盲区主动发问，支持多轮追问）**。**提问发出后立即彻底停止（Hard Stop），绝不设置任何超时计时器，绝不在等待用户思考期间按默认假设提前偷跑建模**！用户完整回复后再用 [update_progress_site.py](scripts/update_progress_site.py) 冻结 `FINAL_ACCEPTANCE.md` 与 `progress_hub/index.html`。
2. **“体型比例”×“着色档位”正交 + 【二游面衣分离铁律】（防美漫/盲盒公仔脸）**：
   - 头身比（4 头身萝莉 vs 8 头身成女）与着色档位（`Tier-Cel` 平涂 vs `Tier-Micro` 商业二游微表面）独立正交；
   - **面衣分离铁律**：即便选了 `Tier-Micro` 二游精细化，**微表面凹凸与 PBR 光影分化也严禁上脸！日系二游的面部与眼白在正面顺光下必须保持 2D 立绘级的平净清透（95%+ 均匀亮肤色，零眼窝灰影、零鼻梁侧柱影、零球形黑腮边、零立体厚唇黑洞）**；严禁脱离成熟日系二游拓扑从零用球体/放样硬捏欧美鼓腮盲盒脸，严禁把日系微垂圆杏眼画成 `#000000` 浓黑上挑欧美猫眼线或外凸玻璃球三白眼！
3. **证据主次分级**：角色原设立绘决定造型与细节；标准正背姿态图（`01`）约束全身比例；衍生拆图（`03`）仅补遮挡区，**严禁覆盖原设可见的星角数、露背/开口、正背朝向与裙层露边高度**。缺原设侧面时，分开报告“转面自洽”与“造型还原度”。其他角色参考模型仅借建模布线与着色工艺，不移植其比例或配色。
4. **返修先复现 + 固定第 0 轮起点 + 四通道同框剥离**：动手前用一行写清 **`要改的可见差异 / 不能跟着动的对照部位 / 哪一机位或动作能揭错`**；**连续多轮微调必须始终保留“第 0 轮动工前基准（Baseline）”同框对照**（防每轮只比上一版温水煮青蛙越改越偏）。遇到漏白/黑斑/刮痕时，固定相机做**`白模 → 无光纯底色 → 法线数据图 → 单灯旋转`四通道剥离**或跑 [pixel_ray_probe.py](scripts/pixel_ray_probe.py) 穿透定位，先找最早出错的一层再动手。若用户提出**“做一束/改一件停下来看”**，立即切换为**逐件硬停点模式**（说“下一个”仅推进一件，绝不擅自整批改完）。
5. **归属层修复与换装素体硬锁（禁跨层打假补丁、卸装零残影）**：服装遮挡不足修衣片，穿衣/改衣时**锁死已定素体与手脚顶点/UV 哈希不变**（严禁为塞进紧袖筒削窄手臂或删身体面）；衣裙、吊带、袜口投在皮肤上的阴影必须做成**随衣装独立开关的遮罩/投影层**，严禁烘死在共用皮肤贴图里（卸装后皮肤必须干净复原）。
6. **主观审美调参走【非破坏性 + A/B/C 三档梯度 + 强制停顿】**：凡涉及发丝柔化、法线混合、黑丝透肉度、色阶冷暖等无唯一数学解的美术调优，**必须锁定几何/UV（SHA-256 位移为 0）、原贴图经 `Mix` 非破坏性接入，输出 A（保守）/ B（标准）/ C（偏强）同机位三列拼图并做渲染像素阶梯自检，出图后立即停止（Hard Stop）等待用户选档**，严禁擅自删除/合并网格或往下推进。
7. **硬断言准出与异构并行**：所有红线指标（三维面法线外向性、原生分辨率精确 UV 重叠 `== 0`、实测最小岛距 $\ge 2 \times \text{dilation} + 4$、白色暗部 HSV 饱和度 $S \le 0.12$、全帧 BVH 新增相交 `== 0` 及父面对换面追踪）必须写入失败退出断言；单卡重负载推理（`cH3I` / `cQI` / `Starry3D`）分波次串行，Blender 统一走 `CUDA_VISIBLE_DEVICES=-1` 后台 CPU 模式并行。

---

## 二、 两套体系冲突时的裁决总则（Conflict Arbitration）

当“本地 AI 快速生产 / 赛璐璐技巧”与“商业级分层造型 / 严谨验证标准”出现路线冲突时，严格按以下优先级裁决：

> **总纲：一切技术取舍首先服从已冻结的 `FINAL_ACCEPTANCE.md`（交付载体与着色工艺档位）；审美上限、分层结构与微观验收判据以《商业分层工艺（案例库）》为主；算力调度、阶段排期与主观调参交互以《实战修正流水线》为主；“体型比例”与“着色工艺档位”严格正交解耦。**

| 冲突焦点 | 强制裁决规则 |
| :--- | :--- |
| **1. 几何厚度与层次**<br/>*(后期挂 `Solidify` vs 起稿真实裁片截面)* | **以分层结构为主（与头身比无关）**。无论 4 头身还是 8 头身，起稿即明确“单面布片+Solidify”还是“双面闭合壳”，**已有内外壁的闭合网格严禁再挂 `Solidify` 充当厚度**；翻领、盖片、皮带穿扣必须建真实几何开口与离布间隙（`4–6 mm`），禁止靠贴图画黑线冒充；薄面头发永久禁用 `Solidify`。 |
| **2. 法线策略**<br/>*(平滑代理笼洗法线 vs 真实主折+双法线 `HN`/`N`)* | **衣装按档位分流，面部永久执行 2.5D 日系清透受光**。绝不允许用法线代理掩盖错误侧脸或烂拓扑（必先过裸头关卡）。<br/>- **面部（`Tier-Cel` 与 `Tier-Micro` 共通红线）**：正面顺光下**严禁出现 PBR 眼窝凹陷灰影、鼻翼括号影与腮帮球面渐变暗边**！`Tier-Micro` 用 `SDF Lightmap + FaceMask` **仅做侧光下干净利落的脸颊大三角切换**（正面全亮平净，鼻子仅留单点微高光/1–2px 极淡点影）；`Tier-Cel` 用垂直圆柱代理 + 水平光驱动。<br/>- **衣装与头发**：`Tier-Cel` 可用裙钟形笼与发椭球（`0.45`）平滑代理；`Tier-Micro` 衣裙保留真实受力主折与切线法线 `N` + `P` 分区反射，头发用 `HN` 双法线（`RG` 细起伏 + `BA` 宽束平滑高光）。 |
| **3. 视角专用 Trick vs 跨场/跨引擎契约**<br/>*(固定投影刘海/相机透眉/`Shader to RGB`)* | **以 `FINAL_ACCEPTANCE.md` 的交付载体与跨场自洽为准**。若终版契约要求导出 VRM/PMX/FBX 跨引擎或 Cycles 渲染，**严禁依赖无法导出的纯 EEVEE `Shader to RGB` 或固定烘入底图的死发影作主效果**；仅在纯 Blender EEVEE 短片交付下才允许启用，且相机透眉等镜头依赖层必须独立放入可一键关闭的辅助集合，交付前过“新进程 `Append` 换场重开”测试。 |
| **4. 贴图生产路线**<br/>*(`cQI` 多视角烘焙 vs 分层绘制+像素频率预算)* | **分层职责以案例库为主，底色加速用修正管线**。<br/>- Blender 原生规则件（红绳/直杆/银戒/渐变飘带/长袜星线）直接走 **Blender 原生节点 + Cycles `Emit` 无光确定性烘焙**，不绕 AI 抽卡；<br/>- 复杂服饰可用 `cQI + Ito3D bake` 快速生成**纯固有色 `D` 层草稿**，但必须遵循**“留出安静大面 + 按交付镜头屏幕像素宽度砍高频噪点”**审美法则；在 `Tier-Micro` 档位下，**`N / P(粗糙·金属·镜面) / AO` 数据图必须补齐并由几何或显式遮罩确定性生成，严禁停留在单张 `D` 图或靠 AI 伪造法线**。 |
| **5. 阶段排期与碰撞判据**<br/>*(贴图前是否先调动态物理 & 对象对 vs 父面对)* | **排期以实战修正流程为主**：Gate 2 低模定版后**仅做轻量静态套壳尺度与关节环布线预检**，不提前深陷动态物理（留至 Gate 4/6 总装统一解算）；<br/>**碰撞微观判据以案例库为主**：不仅查新增相交对象对 `== 0`，还须追踪已知连接对的**父面集合（Polygon Pairs）是否换面/加深**，并同时验证 `0.5–1.0 mm` 真实接触间隙（防悬空假通过）。 |
| **6. 调试交互模式**<br/>*(单变量排错 vs A/B/C 三档展板停顿)* | **客观结构/穿模/通道故障** → 走案例库“复现旧病 + 单变量 A/B + 不动对照”；<br/>**主观审美浓度/色阶/透肉度/柔化比例** → 走实战修正版“锁网格 SHA-256 + A/B/C 三档并排拼图 + 像素阶梯自检 + **Hard Stop 等用户拍板** + 骨架驱动滑块封版”。 |

---

## 三、 按任务选入口（渐进加载路由表）

| 当前任务类型 | 必读参考页 | 配套核心探针 / 审计脚本 |
| :--- | :--- | :--- |
| **立项访谈（含工具链/底模库与可选像素对齐档位）、终版契约、HTML进度站与拆件** | [01_evidence_and_pose.md](references/01_evidence_and_pose.md) | [update_progress_site.py](scripts/update_progress_site.py) · [check_pixel_alignment.py](scripts/check_pixel_alignment.py) · [image_sets.py](scripts/image_sets.py) · [fit_views.py](scripts/fit_views.py) |
| **素体/CC0日系底模兜底、眼裂五项精量与反美漫约束、手足指甲/脚踝硬标准、Gate 1.5 特写停顿** | [02_head_body_hands.md](references/02_head_body_hands.md) | [audit_anatomy_aesthetics.py](scripts/audit_anatomy_aesthetics.py) · [check_face_likeness.py](scripts/check_face_likeness.py) · [check_pixel_alignment.py](scripts/check_pixel_alignment.py) · [outline_probe.py](scripts/outline_probe.py) · [eye_section.py](scripts/eye_section.py) · [hand_views.py](scripts/hand_views.py) |
| **部件三路分流、AI初模无损去污修毛刺、换装素体保护、防镜像重叠 UV 与静态套壳** | [03_geometry_and_uv.md](references/03_geometry_and_uv.md) | [audit_obj_uv.py](scripts/audit_obj_uv.py) · [flow_probe.py](scripts/flow_probe.py) · [uv_probe.py](scripts/uv_probe.py) · [garment_section.py](scripts/garment_section.py) |
| **审美分层制造、四通道剥离与像素射线探针、双轨烘焙、Hybrid NPR-PBR 多通道与场景/水体** | [04_ai_tex_and_npr_shaders.md](references/04_ai_tex_and_npr_shaders.md) | [pixel_ray_probe.py](scripts/pixel_ray_probe.py) · [check_render_grades.py](scripts/check_render_grades.py) · [scene_probe.py](scripts/scene_probe.py) |
| **薄面头发造型（联动 `/tref`）、逐束停点与同色线稿反查、发冠断色排查、Head/Spine 权重** | [05_hair_and_dynamics.md](references/05_hair_and_dynamics.md) + 同级 [../tressform/SKILL.md](../tressform/SKILL.md) | [scan_bvh_motion.py](scripts/scan_bvh_motion.py) · `../tressform/scripts/inspect_hair.py` |
| **跨会话接手体检、固定第0轮起点、A/B/C 封版驱动、全帧父面对动态验收与 MMD/短片** | [06_qa_handoff_and_film.md](references/06_qa_handoff_and_film.md) | [scan_bvh_motion.py](scripts/scan_bvh_motion.py) · [pixel_ray_probe.py](scripts/pixel_ray_probe.py) · [rig_profile.py](scripts/rig_profile.py) · [inspect_vmd.py](scripts/inspect_vmd.py) · [check_clip.py](scripts/check_clip.py) |

---

## 四、 端到端新建角色的九道关卡（Gate 00 – Gate 6，含 Gate 1.5 面部神态硬停顿）

从零制作完整角色时，严格按以下关卡推进；**每完成一关必须调用 `update_progress_site.py` 追加日志并刷新 `progress_hub/index.html`**，前一关未过硬断言禁止进入下一关：

0. **Gate 00（开放式深度访谈【不限题量·零超时等待】、工具链登记、终版契约冻结与进度站初始化）**：详尽审阅原画盲区，向用户提出涵盖**核心规格（体型比例、着色档位、首版高模 `≤100万面` 细分预算、可选像素对齐、交付载体、本地工具链）+ 角色专属盲区（遮挡背部/下装/鞋履推定、五官气质妆感、换装拆分与逐件停点偏好）**的完整问题集，**无时长上限静默等待用户思考与回复** → 运行 `update_progress_site.py init` 冻结 `FINAL_ACCEPTANCE.md` 与 `progress_hub/index.html`（见 [01](references/01_evidence_and_pose.md)）。
1. **Gate 0（设定与拆件）**：主参考图降采样防 OOM → 标准正背 A/T-Pose（核实左右不对称件未镜像翻转） → 拆件后跑《结构拓扑核对表》确认星角数、露背开口、前后摆高差与原设 100% 一致，同步更新进度站（见 [01](references/01_evidence_and_pose.md)）。
2. **Gate 1（成熟素体基线、五官/关节闭合环线与连续手足解剖）**：优先调用 `VRoid Studio` 或 CC0 授权日系素体（**严禁经纬柱高斯假脸与球管断肢橡皮人**）并洗净内搭残留黑底 → 过无发裸头正/90°正侧/45°灰模与**真实四边面网格线框（验证眼眶/口轮匝肌闭合环线）** → 套蓬裙粗壳校核下肢曲线 → 塑出**连续手掌指蹼+五指指甲**、**连续内外踝骨+跟腱+足背足弓+五趾趾甲**、落脚贴地与阶梯斜握杖姿（运行 `audit_anatomy_aesthetics.py --strict --max-tris 1000000` 硬检验）（见 [02](references/02_head_body_hands.md)）。
3. **Gate 1.5（【强制停顿 Hard Stop】面部叠图 + 白模真线框 + 含甲握姿手 + 连续脚踝 四图门控）**：在制作全身复杂服装贴图与物理之前，**必须渲染并交付**：① `check_face_likeness.py` 的 `原画｜50%红青叠图｜3D正面` 神态板；② **头脸多视角白模+真实四边面线框图（证明无经纬柱贯穿后脑勺假拓扑）**；③ 含甲阶梯握杖手特写；④ 连续踝骨跟腱与小比例配饰脚踝特写。**附自审说明后立即停止（Hard Stop，无时长上限）交用户确认美感**（见 [02](references/02_head_body_hands.md)）。
4. **Gate 2（智能几何分流、百万面高模修改器解耦、零缺陷 UV 与棋盘格多视预检）**：仅饱满闭合有机大块走 `Starry3D`；露背衣身、多层衬裙、对称硬饰、直杆丝带走 Blender 原生四边面裁片（保留未坍缩 `Subdivision Surface` 可调修改器栈，首版高模总求值面数放宽至 `≤ 100 万三角面`，严禁顶点色冒充 UV 贴图）；全部网格通过 `audit_obj_uv.py --strict` 八项硬断言，并输出**全身多视角白模真实线框图 + 带方向编号的 UV 棋盘格多视渲染图**及轻量静态套壳预检（见 [03](references/03_geometry_and_uv.md)）。
5. **Gate 3（双轨烘焙、分区暗图与颈缝校色）**：原生规则配件直接用 **Blender 节点 + Cycles `Emit` 确定性烘焙**；复杂服饰走 `Ito3D guide` → `cQI (1440²) + Fun ControlNet`（柔布 Depth / 硬饰蝴蝶结细带 Canny）→ Alpha 腐蚀交集 → `Ito3D bake` + 74 视角零漏色、环向花纹接缝校色及**按色区逐像素暗图 `shade.png`**（防深蓝二次乘黑）（见 [04](references/04_ai_tex_and_npr_shaders.md)）。
6. **Gate 4（薄面头发与物理装配）**：调用 `/tref` 制作大-中-小节奏薄面发片（禁 `Solidify`、弱描边、底发内退 `4–6 mm`），校验发冠断色；完成贴身传递、代理锥裙骨、三顶点刚体挂点与 Head/Spine 渐变混合发骨链（见 [05](references/05_hair_and_dynamics.md)）。
7. **Gate 5（NPR / 多通道精修与梯度封版）**：按锁定着色档位部署材质与法线；通过 A/B/C 三档梯度展板与 `check_render_grades.py` 锁定白发冷银度、黑丝三色标透肉渐变与材质反射分区，封装骨架驱动滑块并验证 `Pixel Parity == 0`（见 [04](references/04_ai_tex_and_npr_shaders.md)、[06](references/06_qa_handoff_and_film.md)）。
8. **Gate 6（全帧动态、终版契约逐条核销与成片交付）**：运行 `scan_bvh_motion.py` 完成全时间轴连续帧（严禁仅抽关键帧）及极限组合姿态 BVH 零新增穿模、父面对滑移与配饰离面间隙核验；外景/多着色演示视频在独立工程渲染并用 `check_clip.py` 解码核验；最后**对照 `00_Acceptance/FINAL_ACCEPTANCE.md` 逐条附上证据核销**并生成终版 `progress_hub/index.html`（见 [06](references/06_qa_handoff_and_film.md)）。
