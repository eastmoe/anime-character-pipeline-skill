---
name: anime-character-pipeline
description: >-
  二次元/动画风格三维角色、服装、配饰、场景与短片的端到端制作、精修与证据化验收技能。
  融合本地 AI 生成与正交烘焙管线（cQI + Fun ControlNet 首选主力 / VRoid / Starry3D / Ito3D，严控生图引擎质量分级）及商业级 Blender 造型、
  多通道贴图制作、NPR 着色与七阶段实接验收、薄面头发（自包含并联动 tressform）、末期双态解耦物理体系（实时弹簧骨 / 真布代理笼 / NeDO 神经优化求解器）、MMD/VMD 动作适配与只读探针诊断体系。
  适用于从立绘新建角色、局部几何与穿模返修、二次元材质/黑丝/白发精修、跨会话接手体检或渲染演示短片。
---

# 二次元角色全链路制作与精修 · Anime Character Pipeline

根据用户任务范围选择最小必要入口，按需读取对应 `references/` 页面与 `scripts/` 工具。只审阅时不改原件；返修或精修一律从实际父版另存新版本工程，保留历史基线。

> [!IMPORTANT]
> **第零宪法：美术第一（Art-First Supremacy · 严禁“工程数字应试凑数”）**
> 1. **脚本指标只是底线，原立绘美感才是唯一最高判据**：`UV重叠=0`、`BVH碰撞=0`、`指腹距离=0.75mm` 仅是防止技术事故的必要非充分条件。每次查看渲染图必须与原立绘同部位并排做**美丑与气质自审**——只要出现美漫浓妆凶相、香肠无甲手指、木桩断节脚踝、汤圆脚趾、高频正弦波铁皮褶或树脂泥偶塑料感，哪怕脚本 100% 绿灯也必须判定为**美术不合格**立即重塑！
> 2. **严禁用 `orb / tube / loft` 原语手搓断肢橡皮人，严禁“经纬柱高斯假脸”，严禁“极坐标公式车飞碟裙与折纸条悬空头发”，严禁顶点色冒充 UV 贴图**：**绝对禁止**脱离成熟二次元人体拓扑基线（优先 `VRoid Studio` 或 CC0 授权标准日系底模），在一根封闭经纬柱上靠高斯场捏假脸、拼凑断肢球管、用初等旋转体公式车出 `>42°` 外翘塑料飞碟裙、用无细分无平滑法线的 `for` 循环扁纸带从半脑勺平切生出折纸悬空后发、或把颜色焊死在顶点色里！
> 3. **生图引擎质量分级铁律（多工具并存强制首选 `cQI`、封存劣质 `cH3I`）+ GPU 离线熔断 + 部件防删锁**：
>    - **多生图工具严禁默认调 `cH3I`**：经 S1–S3 与 Step 8 双重实测，`cH3I` 存在油腻素描脏黑线、99.94% 顶边裁切、高频漏掉发饰/戒指、背视左右镜像翻转及超 4MP 正交尺度坍缩（`IoU` 暴跌至 `36.2%`）等严重质量缺陷；`cIDEO` 仅支持单图编辑（描黑折面线、丢宝石色）或参考模式无视正交布局（`IoU 13.9%–36.1%`）。**只要本机存在 `cQI`（Qwen-Image-2.1 + Fun ControlNet），无论用户工具列表是否同时列出了 `cH3I / cIDEO`，全流程 Gate 0（标准 A/T-Pose 转正、2D 立体空壳拆件）与 Gate 3（复杂主服装正交底色初稿）必须 100% 默认使用 `cQI`，并将 `cH3I` 明确登记为“封存停用”！**
>    - **硬件故障即刻熔断、严禁在线偷懒弃用工具、严禁跨目录抄袭旧工程 & 必有部件防删锁**：
     - **严禁跨出当前工作区偷抄历史/相邻测试工程（Workspace Isolation）**：当用户要求“从 0 制作 / 不得依赖之前建好的模型”时，**绝对禁止通过 `ls / cat / cp / Read` 窥探、复制或引用父目录与相邻兄弟目录（如 `..\星月-*`）里的任何 `.blend`、`src/*.py`、`*.npy`、`*.json` 或 `.venv`**，更严禁把旧工程顶点/发片坐标套一个 `hf()` 线性缩放凑合到新素体上并谎称“全程未引用旧模型”！
     - **严禁跳过 5 道 Hard Stop 在单轮（Turn 0）一镜到底闭门造车 & 严禁伪造自写假验收脚本**：Gate 00（立项访谈）、Gate 1.5（脸/线框/手/踝）、Gate 2（白模线框/棋盘格）、Gate 4（五向发型叠图）、Gate 5（材质 A/B/C）**五道关卡必须真实停止输出并等待用户回复**（除非用户在提示词中用明确文字下达“全程自主免确认”指令）；**准出必须真跑本技能 `scripts/` 下的官方审计脚本（`update_progress_site.py` 会核对审计报告类型、通过状态与工程指纹，严禁自写几十行无造型断言的假 `audit_final.py` 蒙混过关！）**。
     - 已登记的 GPU / `cQI` / `Starry3D` 离线报错时**立即停工报障**；正常在线时**严禁跳过烘焙写 `cv.circle` 画圆点冒充主裙贴图**；Gate 0 冻结 `part_inventory.json` 后**严禁调用 `remove()` 偷偷删件**。

### 原画细节准出

建模前先读 [08 原画局部还原](references/08_reference_details.md)。必须从原画逐区反查实例、左右、折返、遮挡和内色区，按独立可遗漏特征冻结清单。原画中能改变剪影、间隙和视差的结构做真实几何。规则原设允许精确基元，软布、有机饰件等须按参考重建受力截面、曲率与层次。禁止把缩放、细分、磨圆、贴图或重复模板当作塑形完成的证明。

所有还原档位均须逐项对照原图、白模、斜视及展示姿着色局部。免确认只免等待，须主动读图、记录差异、返修和复验。自动测量与视觉结论缺一不可。未通过、未读图或证据过期不得封版。

## 一、 全局七条铁律（任何阶段不可违背）

1. **开工开放式深度访谈（不限题量穷尽盲区 + 无时长上限永久等待）并冻结《终版总验收契约》**：拿到立绘新建角色（或启动大改）时，**允许并鼓励 Agent 向用户提出全面、详尽的多模块问题清单（不限问题数量，除体型比例、着色档位、首版高模面数预算【默认放宽至 `≤ 100 万求值三角面`】、还原精度档位、交付引擎、工具链路径外，必须针对单图看不见的后背/鞋底/内层剪裁、五官妆感气质、可拆换装边界、逐件停点偏好等所有盲区主动发问，支持多轮追问）**。**提问发出后立即彻底停止（Hard Stop），绝不设置任何超时计时器，绝不在等待用户思考期间按默认假设提前偷跑建模**！用户完整回复后再用 [update_progress_site.py](scripts/update_progress_site.py) 冻结 `FINAL_ACCEPTANCE.md` 与 `progress_hub/index.html`。
2. **“体型比例”×“着色档位”正交 + 【二游面衣分离铁律】（防美漫/盲盒公仔脸）**：
   - 头身比（4 头身萝莉 vs 8 头身成女）与着色档位（`Tier-Cel` 平涂 vs `Tier-Micro` 商业二游微表面）独立正交；
   - **面衣分离铁律**：即便选了 `Tier-Micro` 二游精细化，**微表面凹凸与 PBR 光影分化也严禁上脸！日系二游的面部与眼白在正面顺光下必须保持 2D 立绘级的平净清透（95%+ 均匀亮肤色，零眼窝灰影、零鼻梁侧柱影、零球形黑腮边、零立体厚唇黑洞）**；严禁脱离成熟日系二游拓扑从零用球体/放样硬捏欧美鼓腮盲盒脸，严禁把日系微垂圆杏眼画成 `#000000` 浓黑上挑欧美猫眼线或外凸玻璃球三白眼！
3. **证据主次分级**：角色原设立绘决定造型与细节；标准正背姿态图（`01`）约束全身比例；衍生拆图（`03`）仅补遮挡区，**严禁覆盖原设可见的星角数、露背/开口、正背朝向与裙层露边高度**。缺原设侧面时，分开报告“转面自洽”与“造型还原度”。其他角色参考模型仅借建模布线与着色工艺，不移植其比例或配色。
4. **返修先复现 + 固定第 0 轮起点 + 四通道同框剥离**：动手前用一行写清 **`要改的可见差异 / 不能跟着动的对照部位 / 哪一机位或动作能揭错`**；**连续多轮微调必须始终保留“第 0 轮动工前基准（Baseline）”同框对照**（防每轮只比上一版温水煮青蛙越改越偏）。遇到漏白/黑斑/刮痕时，固定相机做**`白模 → 无光纯底色 → 法线数据图 → 单灯旋转`四通道剥离**或跑 [pixel_ray_probe.py](scripts/pixel_ray_probe.py) 穿透定位，先找最早出错的一层再动手。若用户提出**“做一束/改一件停下来看”**，立即切换为**逐件硬停点模式**（说“下一个”仅推进一件，绝不擅自整批改完）。
5. **归属层修复与换装素体硬锁（禁跨层打假补丁、卸装零残影）**：服装遮挡不足修衣片，穿衣/改衣时**锁死已定素体与手脚顶点/UV 哈希不变**（严禁为塞进紧袖筒削窄手臂或删身体面）；衣裙、吊带、袜口投在皮肤上的阴影必须做成**随衣装独立开关的遮罩/投影层**，严禁烘死在共用皮肤贴图里（卸装后皮肤必须干净复原）。
6. **主观审美调参走【非破坏性 + A/B/C 三档梯度 + 强制停顿】**：凡涉及发丝柔化、法线混合、黑丝透肉度、色阶冷暖等无唯一数学解的美术调优，**必须锁定几何/UV（SHA-256 位移为 0）、原贴图经 `Mix` 非破坏性接入，输出 A（保守）/ B（标准）/ C（偏强）同机位三列拼图并做渲染像素阶梯自检，出图后立即停止（Hard Stop）等待用户选档**，严禁擅自删除/合并网格或往下推进。
7. **硬断言准出与异构并行**：所有红线指标（三维面法线外向性、原生分辨率精确 UV 重叠 `== 0`、实测最小岛距 $\ge 2 \times \text{dilation} + 4$、白色暗部 HSV 饱和度 $S \le 0.12$、全帧 BVH 新增相交 `== 0` 及父面对换面追踪）必须写入失败退出断言；单卡重负载推理（`cQI` 主力 / `Starry3D`，注意关闭 `cQI resident` 常驻释放显存后再切下一波次）分波次串行，Blender 统一走 `CUDA_VISIBLE_DEVICES=-1` 后台 CPU 模式并行。

---

## 二、 两套体系冲突时的裁决总则（Conflict Arbitration）

当“本地 AI 快速生产 / 赛璐璐技巧”与“商业级分层造型 / 严谨验证标准”出现路线冲突时，严格按以下优先级裁决：

> **总纲：一切技术取舍首先服从已冻结的 `FINAL_ACCEPTANCE.md`（交付载体与着色工艺档位）；审美上限、分层结构与微观验收判据以《商业分层工艺（案例库）》为主；算力调度、阶段排期与主观调参交互以《实战修正流水线》为主；“体型比例”与“着色工艺档位”严格正交解耦。**

| 冲突焦点 | 强制裁决规则 |
| :--- | :--- |
| **1. 几何厚度与层次**<br/>*(后期挂 `Solidify` vs 起稿真实裁片截面)* | **以分层结构为主（与头身比无关）**。无论 4 头身还是 8 头身，起稿即明确“单面布片+Solidify”还是“双面闭合壳”，**已有内外壁的闭合网格严禁再挂 `Solidify` 充当厚度**；翻领、盖片、皮带穿扣必须建真实几何开口与离布间隙（`4–6 mm`），禁止靠贴图画黑线冒充；薄面头发永久禁用 `Solidify`。 |
| **2. 法线策略**<br/>*(平滑代理笼洗法线 vs 真实主折+双法线 `HN`/`N`)* | **衣装按档位分流，面部永久执行 2.5D 日系清透受光**。绝不允许用法线代理掩盖错误侧脸或烂拓扑（必先过裸头关卡）。<br/>- **面部（`Tier-Cel` 与 `Tier-Micro` 共通红线）**：正面顺光下**严禁出现 PBR 眼窝凹陷灰影、鼻翼括号影与腮帮球面渐变暗边**！`Tier-Micro` 用 `SDF Lightmap + FaceMask` **仅做侧光下干净利落的脸颊大三角切换**（正面全亮平净，鼻子仅留单点微高光/1–2px 极淡点影）；`Tier-Cel` 用垂直圆柱代理 + 水平光驱动。<br/>- **衣装与头发**：`Tier-Cel` 可用裙钟形笼与发椭球（`0.45`）平滑代理；`Tier-Micro` 衣裙保留真实受力主折与切线法线 `N` + `P` 分区反射，头发用 `HN` 双法线（`RG` 细起伏 + `BA` 宽束平滑高光）。 |
| **3. 视角专用 Trick vs 跨场/跨引擎契约**<br/>*(固定投影刘海/相机透眉/`Shader to RGB`)* | **以 `FINAL_ACCEPTANCE.md` 的交付载体与跨场自洽为准**。若终版契约要求导出 VRM/PMX/FBX 跨引擎或 Cycles 渲染，**严禁依赖无法导出的纯 EEVEE `Shader to RGB` 或固定烘入底图的死发影作主效果**；仅在纯 Blender EEVEE 短片交付下才允许启用，且相机透眉等镜头依赖层必须独立放入可一键关闭的辅助集合，交付前过“新进程 `Append` 换场重开”测试。 |
| **4. 贴图生产路线**<br/>*(`cQI` 多视角烘焙 vs 商业手绘净边+真多通道)* | **彻底告别“单张 AI 烘焙糊图唱独角戏”（对标原神/异环/鸣潮商业标准）**。<br/>- **硬饰与规则件禁过自动重拓扑与 AI 抽卡**：银铃、月冠、魔杖金属箍、宝石切面必须用**解析曲线/回转+硬边倒角+加权法线**建模（光滑如镜、棱线笔直，严禁 `Instant Meshes` 嚼成迪斯科方格球或揉皱锡纸！），配合原生节点确定性烘焙；<br/>- **`cQI` 烘焙图仅作底色初稿，印花/缝线必须做矢量级净边提纯（Crisp Pattern Redraw）**：复杂服饰经 `cQI + Ito3D bake` 得到色块草稿后，星月印花、撞色包边、虚线压线必须在 UV/三维空间做**刀锋级锐利净边提纯**（消除 AI 涂抹毛边与伪高光脏斑）；<br/>- **`Tier-Micro` 真多通道硬指标**：主服装严禁只挂单张 `D` 图冒充微表面！必须配齐 **`D`（高锐度净边底色）+ `N`（高模褶边/压线烘焙法线）+ `ID / P`（精确像素级金属·丝缎·哑光棉粗糙度反射掩码）+ `MatCap/SPA` 分类球面高光**。 |
| **5. 阶段排期、双态物理与碰撞判据**<br/>*(建模期飞发 vs 末期重力归位物理 & 父面对追踪)* | **排期先静帧达标、最后阶段统一做双态解耦与物理模拟**：Gate 1–Gate 5 专注几何、贴图与 NPR 着色（Gate 2 仅做轻量静态套壳，不提前深陷复杂物理）；**在材质封版后的最后阶段（Gate 6）统一执行【立绘飘散展示姿 `Showcase Pose` ↔ 重力自然垂落物理静置母版 `Gravity Rest` 双态解耦】与三档分层物理模拟（`Tier-Realtime` 弹簧骨 / `Tier-ProxyCloth` 单层流形代理笼 / `Tier-Neural` 如 `NeDO` 神经迭代求解器）**，严禁把立绘反重力飞发焊死在 `REST` 静置网格里或留一半外层长发焊死在 `Head` 骨上！<br/>**碰撞微观判据以案例库为主**：不仅查新增相交对象对 `== 0`，还须追踪已知连接对的**父面集合（Polygon Pairs）是否换面/加深**，并验证 `0.5–1.0 mm` 真实接触间隙。 |
| **6. 调试交互模式**<br/>*(单变量排错 vs A/B/C 三档展板停顿)* | **客观结构/穿模/通道故障** → 走案例库“复现旧病 + 单变量 A/B + 不动对照”；<br/>**主观审美浓度/色阶/透肉度/柔化比例** → 走实战修正版“锁网格 SHA-256 + A/B/C 三档并排拼图 + 像素阶梯自检 + **Hard Stop 等用户拍板** + 骨架驱动滑块封版”。 |

---

## 三、 按任务选入口（渐进加载路由表）

| 当前任务类型 | 必读参考页 | 配套核心探针 / 审计脚本 |
| :--- | :--- | :--- |
| **立项访谈（含工具链/底模库与可选像素对齐档位）、终版契约、HTML进度站与拆件** | [01_evidence_and_pose.md](references/01_evidence_and_pose.md) | [update_progress_site.py](scripts/update_progress_site.py) · [check_pixel_alignment.py](scripts/check_pixel_alignment.py) · [image_sets.py](scripts/image_sets.py) · [fit_views.py](scripts/fit_views.py) |
| **素体/CC0日系底模兜底、眼裂五项精量与反美漫约束、手足指甲/脚踝硬标准、Gate 1.5 特写停顿** | [02_head_body_hands.md](references/02_head_body_hands.md) | [audit_anatomy_aesthetics.py](scripts/audit_anatomy_aesthetics.py) · [check_face_likeness.py](scripts/check_face_likeness.py) · [check_pixel_alignment.py](scripts/check_pixel_alignment.py) · [outline_probe.py](scripts/outline_probe.py) · [eye_section.py](scripts/eye_section.py) · [hand_views.py](scripts/hand_views.py) |
| **部件三路分流、AI初模无损去污修毛刺、换装素体保护、防镜像重叠 UV 与静态套壳** | [03_geometry_and_uv.md](references/03_geometry_and_uv.md) | [audit_obj_uv.py](scripts/audit_obj_uv.py) · [flow_probe.py](scripts/flow_probe.py) · [uv_probe.py](scripts/uv_probe.py) · [garment_section.py](scripts/garment_section.py) |
| **审美分层制造、四通道剥离与像素射线探针、双轨烘焙、Hybrid NPR-PBR 多通道与场景/水体** | [04_ai_tex_and_npr_shaders.md](references/04_ai_tex_and_npr_shaders.md) | [pixel_ray_probe.py](scripts/pixel_ray_probe.py) · [check_render_grades.py](scripts/check_render_grades.py) · [scene_probe.py](scripts/scene_probe.py) |
| **Gate 0 原画特征冻结，Gate 2、4、5、6 局部还原与展示姿验收** | [08_reference_details.md](references/08_reference_details.md) | [audit_details.py](scripts/audit_details.py) · [update_progress_site.py](scripts/update_progress_site.py) |
| **Gate 1.5–6 贴图制作、通道打包、着色器实接与七阶段展板** | [07_texture_production.md](references/07_texture_production.md) | [audit_texture_channels.py](scripts/audit_texture_channels.py) · [render_texture_breakdown.py](scripts/render_texture_breakdown.py) · [check_render_grades.py](scripts/check_render_grades.py) |
| **薄面头发自包含六大铁律、末期“展示飞发↔重力垂落母版”双态解耦与三档物理（含 `NeDO` 规范）** | [05_hair_and_dynamics.md](references/05_hair_and_dynamics.md)（可选联动 `.agents/skills/tressform` 或 `skills/tressform`） | [audit_physics_readiness.py](scripts/audit_physics_readiness.py) · [audit_anatomy_aesthetics.py](scripts/audit_anatomy_aesthetics.py) · [scan_bvh_motion.py](scripts/scan_bvh_motion.py) |
| **跨会话接手体检、固定第0轮起点、A/B/C 封版驱动、末期物理完备性终验与 MMD/短片** | [06_qa_handoff_and_film.md](references/06_qa_handoff_and_film.md) | [audit_physics_readiness.py](scripts/audit_physics_readiness.py) · [scan_bvh_motion.py](scripts/scan_bvh_motion.py) · [pixel_ray_probe.py](scripts/pixel_ray_probe.py) · [rig_profile.py](scripts/rig_profile.py) · [inspect_vmd.py](scripts/inspect_vmd.py) · [check_clip.py](scripts/check_clip.py) |

---

## 四、 端到端新建角色的九道关卡（Gate 00 – Gate 6，含 Gate 1.5 面部神态硬停顿）

从零制作完整角色时，严格按以下关卡推进；**每完成一关必须调用 `update_progress_site.py` 追加日志并刷新 `progress_hub/index.html`**，前一关未过硬断言禁止进入下一关：

**准出总则**：本文及各参考页的停点均沿用用户明确授权的全程自主免确认例外，免确认仍须实测与留证。Gate 00 在契约中注明 [07](references/07_texture_production.md) 的适用贴图职责、近景预算、表情与目标端能力。Gate 1–3 解剖审计显式传 `--gate` 及 `--require-parts` 当关应有部件，Gate 4 起恢复全清单；各关传冻结的 `--shader-tier Tier-Cel` 或 `Tier-Micro`。依次完成各关。Gate 2、4、5、6 按 [08](references/08_reference_details.md) 在同一次 log 中提交 `--details` 与 `--review`。Gate 3–6 标记 `done` 必须按 [07 第七节](references/07_texture_production.md) 传当关实接报告及指定证据。活动链路、实渲差分、美术自审缺一不可。

0. **Gate 00（开放式深度访谈【不限题量·零超时等待】、工具链登记、终版契约冻结与进度站初始化）**：详尽审阅原画盲区，向用户提出涵盖**核心规格（体型比例、着色档位、首版高模 `≤100万面` 细分预算、可选像素对齐、交付载体、本地工具链）+ 角色专属盲区（遮挡背部/下装/鞋履推定、五官气质妆感、换装拆分与逐件停点偏好）**的完整问题集，**无时长上限静默等待用户思考与回复** → 运行 `update_progress_site.py init` 冻结 `FINAL_ACCEPTANCE.md` 与 `progress_hub/index.html`（见 [01](references/01_evidence_and_pose.md)）。
1. **Gate 0（`cQI` 标准正背姿态、立体空壳拆件与【必有部件清单防删锁】）**：原图备份 Alpha 并垫纯白底 → **强制优先使用 `cQI`（`1248×1664` / `1440×1440`，严禁在有 `cQI` 时调用 `cH3I`！）** 生成标准正背 A/T-Pose 与单件拆图（核实左右不对称件未翻转、发饰戒指零遗漏） → 跑《结构拓扑核对表》确认星角数、露背开口、前后摆高差与原设 100% 一致 → 运行 `update_progress_site.py lock-parts --parts … --details details.json` **冻结必有部件清单 `00_Acceptance/part_inventory.json`**（见 [01](references/01_evidence_and_pose.md)）。
2. **Gate 1（成熟素体基线、五官/关节闭合环线与连续手足解剖）**：优先调用 `VRoid Studio` 或 CC0 授权日系素体（**严禁经纬柱高斯假脸与球管断肢橡皮人**）并洗净内搭残留黑底 → 过无发裸头正/90°正侧/45°灰模与**真实四边面网格线框（验证眼眶/口轮匝肌闭合环线）** → 套蓬裙粗壳校核下肢曲线 → 塑出**连续手掌指蹼+五指指甲**、**连续内外踝骨+跟腱+足背足弓+五趾趾甲**、落脚贴地与**旋腕掌心朝杆的生理阶梯斜握姿**（运行 `audit_anatomy_aesthetics.py --strict --gate Gate1 --max-tris 1000000` 硬检验）（见 [02](references/02_head_body_hands.md)）。
3. **Gate 1.5（【强制停顿 Hard Stop #2】面部叠图 + 白模真线框 + 含甲握姿手 + 连续脚踝 四图门控）**：按 [07](references/07_texture_production.md) 先完成五官底色、目影与眼神光预览，在制作全身复杂服装贴图与物理之前，**必须渲染并交付**：① `check_face_likeness.py` 的 `原画｜50%红青叠图｜3D正面` 神态板；② **头脸多视角白模+真实四边面线框图**；③ 含甲阶梯握杖手特写；④ 连续踝骨跟腱与小比例配饰脚踝特写。**附自审说明后立即停止（Hard Stop，无时长上限）交用户确认美感**（见 [02](references/02_head_body_hands.md)）。
4. **Gate 2（【强制停顿 Hard Stop #3】原画归一化定标、尖角/圆弧阶次保真、零缺陷 UV 与白模线框/棋盘格确认）**：建模前先依据 `landmarks_2d.json` 锁死硬饰宽高比/落位、正面肩带外八斜率与带宽、腰封裁片拐点阶次（**尖角折叶必加中脊与 `Crease` 防细分磨成圆荷花瓣，严禁漏内圈双色嵌线；透明流纱禁套不透明粗白圆管滚边变成船桨**）；复杂有机大块走 `Starry3D`（严禁静默退化车飞碟裙）；保留未坍缩 `Subdivision Surface` 可调修改器栈（`≤ 100 万三角面`，禁顶点色冒充 UV）；通过 `audit_obj_uv.py --strict` 与 `audit_anatomy_aesthetics.py --strict --gate Gate2 --commercial-audit`，输出**全身白模线框图 + 正面与原画 50% 轮廓叠图 + UV 棋盘格多视渲染图**，**立即 Hard Stop 交用户确认全身着装版型后再进贴图烘焙**（见 [03](references/03_geometry_and_uv.md)）。
5. **Gate 3（双轨烘焙、反 `cv.circle` 简笔画偷懒、刀锋净边与颈缝校色）**：原生规则细长配件用 **Blender 节点 + Cycles `Emit` 确定性烘焙**；主服饰强制走 `Ito3D guide` → `cQI (1440²) + Fun ControlNet` → Alpha 腐蚀交集 → `Ito3D bake` + 矢量级净边提纯（**严禁在 `cQI` 可用时跳过烘焙用 `PIL/OpenCV` 画随机圆点多边形冒充主裙贴图！**）、74 视角零漏色及适用多色区的独立暗图 `shade.png`（见 [04](references/04_ai_tex_and_npr_shaders.md)）。**按 [07](references/07_texture_production.md) 逐项完成衣装、脸眼图集与初步实接**，分开手绘暗部、Ramp、投影与 AO，核对法线、ID、分区反射、织纹、镂空和面部 SDF，严禁以底稿或空节点准出。
6. **Gate 4（【强制停顿 Hard Stop #4】自包含六大铁律薄面头发、三层压盖刘海与防方头盔五向确认）**：严格遵守自包含薄面头发六大铁律（可选联动 `/tref`：**① 主后发从发旋共根连续滑落禁半脑勺平切；② 纵向三次样条光滑垂坠禁折纸直角；③ 前刘海严禁单层排排坐或钝五边形大白板、严禁为露眉毛剪短成大光额头，必须按原画眉眼锚点做出【底衬←中主叠←表跨挑】三层前后 `ΔY` 一层盖一层结构，且头顶外包络上窄圆拱 $W_{\text{upper}}/W_{\text{mid}} \le 0.88$ 搭配内收包脸弧严防“方头盔/国字方脑门”；④ 全员必配 `Data Transfer` 法线平滑或 `Subdivision`；⑤ 禁 `Add Shader` 死白过曝埋额冠**） → 按 [07](references/07_texture_production.md) 补齐本档发图（微表面含 HN 双法线、HM 高光带与发束遮罩）并重验全角色 → 跑 `audit_anatomy_aesthetics.py --gate Gate4 --strict --commercial-audit` → 输出**正面头部与原画 50% 叠图（专查刘海发尖高度、三层压盖与头顶圆拱度！）+ 正/45°/90°正侧/后斜/背五向整装与头饰特写，立即 Hard Stop 等用户确认发型与比例**（见 [05](references/05_hair_and_dynamics.md)）。
7. **Gate 5（【强制停顿 Hard Stop #5】NPR / 多通道精修与 A/B/C 梯度封版）**：按锁定着色档位部署能量守恒材质与法线；输出 [七阶段同机位累加展板](references/07_texture_production.md) 与 A/B/C 单变量梯度展板，运行 `check_render_grades.py` 核验选档梯度，按角色实际部件复核白发暗阶与黑丝透肉渐变，**Hard Stop 等用户选档**后封装骨架驱动滑块并验证 `Pixel Parity == 0`（见 [04](references/04_ai_tex_and_npr_shaders.md)、[06](references/06_qa_handoff_and_film.md)）。
8. **Gate 6（末期双态解耦物理模拟、全帧动态碰撞、真实持握终版出图与终版契约逐条核销）**：在静态造型与材质全部锁定后，**最后统一处理头发与衣服物理**：① 执行**“重力自然下垂物理静置母版（`REST`）↔ 立绘风吹散开展示姿（`01_Splash_Showcase` Action / 形态键）”双态解耦**（严禁把 `>40°` 反重力飞发焊死在 `REST` 静置网格里，严禁一半长发绑骨链另一半外层飞发 100% 焊死在 `Head` 上，严禁漏绑头饰飘带/杖带/长纱！）；② 按交付载体部署 **`Tier-Realtime`（全覆盖弹簧骨+碰撞体+`Head→Spine`防扫臂）**、**`Tier-ProxyCloth`（单层流形低模代理笼+`Surface Deform`）** 或 **`Tier-Neural`（如 `NeDO` 离线零穿模代理缓存）**；③ 运行 [audit_physics_readiness.py](scripts/audit_physics_readiness.py) `--strict`、`scan_bvh_motion.py` 与 `audit_anatomy_aesthetics.py --gate Gate6 --strict --commercial-audit` 完成物理完备性、全帧 BVH 零新增穿模、转眼防穿模、零删件与零悬浮终审；④ **静帧六视图切回鲜活持握与立绘展示姿，动态演示/VRM 导出使用重力静置母版+真实物理**，同一终版重跑贴图实接、核对目标端重导入效果，逐条核销 `00_Acceptance/FINAL_ACCEPTANCE.md` 并刷新终版 `progress_hub/index.html`（见 [05](references/05_hair_and_dynamics.md)、[06](references/06_qa_handoff_and_film.md)）。
