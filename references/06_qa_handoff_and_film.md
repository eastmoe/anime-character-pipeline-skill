# 06 · 跨会话接手体检、A/B/C 梯度封版、全帧动态验收与短片/MMD 交付

本页沉淀了多 Agent 接力排错经验、v13 打磨成熟的**非破坏性梯度调参协议**、全帧 BVH 碰撞门控，以及公开 MMD VMD 动作适配与多场景演示成片的最终核验流程。

---

## 一、 跨会话 / 跨 Agent 接手首检清单（Handoff Audit）

当接手前序会话、其他 Agent（如额度中断、阶段交接）或外部陌生 `.blend` 工程时，**严禁盲信上一轮的文字总结或时间轴命名**，动工前必须独立核实以下 6 项真值：

1. **核实实际加载文件与哈希**：确认脚本打开的 `.blend` / `.obj` 路径与磁盘最新正式版 SHA-256 一致（防止日志名写 `v26b` 实际读入 `v26`）。
2. **核实材质总开关与打包态**：运行 [scene_probe.py](../scripts/scene_probe.py) 或材质回读脚本，检查全部在用材质的主开关（例如 VRM `MToon` 总开关是否漏开、贴图色彩空间是否为 `sRGB / Non-Color`、`packed_files` 是否齐全、`missing_images == 0`）。
3. **核实骨骼轴向与时间轴帧真值**：读取 `Armature.matrix_world` 与关键骨（`Head / UpperArm / Hand`）的 `matrix_local` 换算旋转轴；逐个跳转时间轴 Marker 实看姿态（实战中曾出现标名 `Bow` 鞠躬的第 73 帧实际是后仰！）。
4. **核实修改器视口/渲染一致性**：确认描边反壳、细分级别、穿出遮罩、`Decimate` 减面在 Viewport 与 Render 下开关一致，实时物理版与烘焙回放版未发生双重解算。
5. **跑基线快照并核对《终版总验收契约》与《工具链登记表》**：优先读取项目根目录 `00_Acceptance/FINAL_ACCEPTANCE.md`、`project_state.json`、`PROJECT_LOG.md` 与 `progress_hub/index.html`，直接复用其中已冻结的**本地工具链/MCP/替代工具路径**（避免盲目扫盘或调用错版本），确认体型比例、着色工艺档位（`Tier-Cel` vs `Tier-Micro`）、还原精度模式（`Standard-Proportion` vs `Strict-PixelAlign`）与交付运行时约束；在未做任何修改前先跑一遍当前帧渲染与全帧碰撞基线，区分“既有结构连接重叠”与“待修穿模”。
6. **严分“接着哪版做（Working Parent）”与“跟哪版比（Fixed Baseline）” + 按部件颗粒度回退**：
   - **固定第 0 轮起点防温水煮青蛙**：无论连续微调五官多少轮（如 `Base -> Face01 -> Eyes01 -> Eyes02`）还是整头重建发型，**必须锁定第一次动这项修改前的实存工程作为固定比较起点（Fixed Baseline）**！同机位同裁框出图默认排 **`指定原画 ｜ 第0轮固定起点（写明实际版名） ｜ 当前候选版`**，严禁每轮把比较起点偷偷向后挪成上一轮（导致越改越偏却误以为每步都有微弱改善）；
   - **按部件独立合并与回退**：“那你试试”只产候选版，绝不覆盖已认可基准；用户说“眼形保留，嘴型/发饰换回原来的”时，按部件依赖精确取回原嘴部形态键或原挂件对象与材质，合入后从磁盘重开复核闭合态与共享材质槽，不把已否决的改动顺带捎回。

---

## 二、 【非破坏性 + A/B/C 三档梯度展板 + 强制停顿】标准协议

凡进入材质质感、发丝软化、法线融合、透肉丝袜、阴影冷暖等主观精修阶段，必须严格执行以下 5 步闭环：

1. **Step 1 · 备份与锁几何红线**：
   - 从上一封版工程另存副本；将原对象/原材质复制存入隐藏集合 `ZZ_Backups`（关闭视口与渲染可见性）。
   - 记录全部受保护网格的顶点坐标与 UV SHA-256 指纹（精修全程 `max_delta_m == 0.0`，**严禁擅自删改、合并网格或直接覆写磁盘原贴图**；所有贴图调整通过 Shader `Mix` 节点非破坏性接入）。
2. **Step 2 · 构造 A / B / C 三档单变量梯度**：
   - 完整角色封版按 [07](07_texture_production.md) 先做逐通道实接和候选七阶段累加展板。锁定机位、帧号、灯光与曝光，单轮只放开 1–2 个强耦合参数，按 **档位 A（保守） / 档位 B（标准均衡） / 档位 C（偏强）** 分别渲染相同视角并拼成 3 列对照大图。
3. **Step 3 · 出图前渲染像素阶梯自检（防三档死黑无差别）**：
   - 交付前必须运行 [check_render_grades.py](../scripts/check_render_grades.py) 采样实际渲染 PNG 的目标 ROI 像素，确认 A/B/C 三档中心亮度确实拉开了肉眼清晰可辨的阶梯差（如相邻档 sRGB 亮度差 $\ge 15\sim25$ 级），且白色暗部未超饱和度红线（$S \le 0.12$）：
     ```powershell
     & .venv-step5\Scripts\python.exe .agents/skills/anime-character-pipeline/scripts/check_render_grades.py `
       --grades 13_Test/renders/A_front.png 13_Test/renders/B_front.png 13_Test/renders/C_front.png `
       --roi 0.0,0.0,1.0,1.0 --auto-changed --min-step 15 --strict --out 13_Test/work/grade_check.json
     ```
4. **Step 4 · 出图即停（Hard Stop）**：
   - 向用户展示 3 列对比图与像素实测读数后**立即停止一切后续修改**，等待用户拍板选档。
5. **Step 5 · 参数化驱动封装与 `Pixel Parity` 封版**：
   - 用户选定档位（如 B 档）后，将该逻辑打包为独立节点组（如 `NG_*_Control`），暴露带安全上下限的接口，并在主骨架 `Armature` 上创建同名 Custom Properties 通过 Drivers 驱动。
   - 临时将滑块切至 `0.0 / 0.5 / 1.0` 复渲，运行 `check_render_grades.py --parity` 校验与确认图**逐像素最大 RGBA 误差 `== 0`**，再恢复默认档位并复核受保护网格 SHA-256 无变化后正式封版。

---

## 三、 末期物理完备性门控与全帧动态碰撞安全门控（Gate 6 · 禁仅抽关键帧）

在最后阶段（Gate 6）进入动作测试与导出前，必须先跑物理完备性审计（拦截“半头飞发焊死在 `Head` 骨劈叉”、“`REST` 静置态反重力横飞 60° 铁丝发”、“漏绑长丝带”及“高模直接裸开 Cloth 炸面”），再跑全帧 BVH 碰撞门控：

0. **物理双态与三档求解完备性硬审计（`audit_physics_readiness.py`）**：
   - 对终版工程运行 [audit_physics_readiness.py](../scripts/audit_physics_readiness.py)（若交付含 VRM 1.0 / Unity / UE 实机运行，额外加 `--strict-game` 强制检验重力静置包络 `rest_splay_deg ≤ 40°`、长飘带全覆盖与单顶点 `≤ 4` 骨骼权重）：
     ```powershell
     $env:CUDA_VISIBLE_DEVICES='-1'
     & $Blender -b --factory-startup --disable-autoexec $Blend --python-exit-code 1 `
       -P .agents/skills/anime-character-pipeline/scripts/audit_physics_readiness.py -- `
       --strict --strict-game --out checks/physics_readiness.json
     ```
   - 确认 `hard_failures == []`：零同层长发“半动半僵”分裂绑定（`split_rigged_vs_rigid_long_hair`）、零反重力硬化静置飞发（展示飞散姿态已解耦存入 `01_Splash_Showcase` Action 或形态键）、零退化零长骨、零高模直接裸跑 Cloth 与双重驱动冲突。
1. **全帧 BVH 相交 + 附着物离面悬空双检**：
   - 使用 [scan_bvh_motion.py](../scripts/scan_bvh_motion.py) 在 Blender 后台遍历**完整动作帧区间（如 1–253 帧）**的求值网格（自动跳过隐藏代理笼与描边反壳）：
     ```powershell
     $env:CUDA_VISIBLE_DEVICES='-1'
     & $Blender -b --factory-startup --disable-autoexec $Blend --python-exit-code 1 `
       -P .agents/skills/anime-character-pipeline/scripts/scan_bvh_motion.py -- `
       --start 1 --end 253 --exclude-same-collection Hair `
       --baseline-frame 1 --clearance A01:Head=5.0 A05.Anklet:Body=2.0 `
       --strict --out checks/motion_bvh.json
     ```
   - 以首帧固有的结构连接重叠（如脸颈接口、飘带缝入腰头第一排、胸针星坠连接环）为对照，**动作全程新增相交对象组合数必须为 `0`**；同时核查报告输出的 **`baseline_pair_polygon_shifts`（已知连接对象对内部的相交父面集合变化）**，防止“相交总面数同为 102 对、实际换了 12 对位置或穿插加深”的假通过陷阱；贴身刚性/半刚性附着物（额环、腰饰、脚绳、握杖拇指）最近采样距离不得超出悬空阈值。
2. **必测专项极限组合动作**：
   - ① 双臂平举 + 手腕 `−25° ~ +25°` 挥杖旋转（防杖尾扫裙、杖带擦腕）；
   - ② 单腿高抬 `75°` + 深蹲（髋屈 `85°`、膝屈 `90°–125°` 每 5° 采样，查内裙、系带下装与连脚袜膝后折叠）；
   - ③ 脚踝与脚趾 `−15° ~ +20°` 弯曲（查连脚袜与脚踝红绳间隙 `0.6–1.0 mm`）；
   - ④ 双臂展开下左右转头 `±45°` 叠加低头 `15°` 实时模拟（查侧发扫臂与发冠滑移）；
   - ⑤ **眼球上下左右大角度注视转动（`Eye Gaze Yaw ±18° / Pitch ±14°`）+ 双眼/单眼闭合（眨眼）+ `A/I/U/E/O` 五口型动态核对**（**专门揭露“假眼眶/曲率不合导致眼球一转就穿破上下眼睑或眼角漏肉”**，确认转动全程虹膜与眼白严密收在睑缘内零穿模）。

---

## 四、 公开 MMD / VMD 动作适配与多场景成片交付

1. **套用公开 VMD 动作（吸收 `anime-mmd-motion` 规范）**：
   - 核实动作来源、帧率、音频前奏延迟与使用条款，不拿自编转台冒充套用 VMD。
   - 先运行 [rig_profile.py](../scripts/rig_profile.py) 导出骨架静止矩阵、`ik_ancestry`（检查足 IK 是否脱离 `全ての親`）与候选映射，再运行 [inspect_vmd.py](../scripts/inspect_vmd.py) 预检重复键、IK 开关切换与轨迹活动度（区分 `varying`、`constant_offset` 与 `near_identity`）：
     ```powershell
     $env:CUDA_VISIBLE_DEVICES='-1'
     & $Blender -b --factory-startup --disable-autoexec character.blend --python-exit-code 2 -P .agents/skills/anime-character-pipeline/scripts/rig_profile.py -- shot/profile
     & .venv-step5\Scripts\python.exe -X utf8 .agents/skills/anime-character-pipeline/scripts/inspect_vmd.py motion.vmd shot/profile/candidates.json
     ```
   - 正式套动作前先过**三组试姿**：① 移全亲/中心/足 IK 验落脚锁地；② 转肩 P/肩 C/上臂/捩骨验手腕朝向与双手接触；③ 转腰/胸/头验发际、领口与裙腰复位。同一变形自由度只接收一次最终驱动（骨驱动与 Cloth 勿重复拉扯）。
2. **多场景演示短片隔离与解码验收**：
   - **封版模型零污染原则**：外景短片（如白昼草地、落日沙丘、月夜雪岭及同机位三栏着色对照）必须**在独立视频目录（如 `Production/`）建立场景工程引用/副本**；为特定奔跑镜头做的裙骨或摆臂避让只留在镜头工程内，渲染完复核封版角色 `.blend` 的 SHA-256 分毫不差。
   - 编码输出（含字幕展示版与无字幕纯净版，注意音轨审美如仅留低音量自然风声、去除突兀机械脚步声）后，必须运行 [check_clip.py](../scripts/check_clip.py) 逐帧解码校验总帧数、恒定帧率 PTS 误差、音轨起止时长与异常跳变帧，全部合格方可归档交付。

---

## 五、 终版总验收核销、真实持握姿态铁律与 HTML 进度站封版（禁止拿阶段门控或 T-Pose 悬浮武器冒充终验！）

在宣布整个角色或返修项目最终完成前，必须执行终验闭环：
1. **终版工程再次通过 `audit_anatomy_aesthetics.py --strict --commercial-audit`、`audit_physics_readiness.py --strict` 与 [Gate 6 贴图实接](07_texture_production.md) 三项同版终审（防后期炸绑定/删件/半头僵发，并对标商业二游品质！）**：
   - 封版前必须对**最终交付给用户的那一份主 `.blend` 文件**重跑 `audit_anatomy_aesthetics.py --strict --commercial-audit` 与 `audit_physics_readiness.py --strict`，100% 确认：① **必有部件清单（`part_inventory.json`）零删减**；② **子件零离群半空悬浮**（连额冠旁附属小星也必须有细金属桥或发卡底座真实连接，严禁孤立浮在发外）；③ **双态切换完备且展示姿具备【世界空间真实三维重心韵律】（严防局部骨轴写反与 `0.0°` 僵尸军姿！）**：
     - **血泪排错警示（第四次测试源码级事故）**：在第四次测试工程（`src/pose.py`）中，Agent 只单独转了一节头骨 `Head`，却把 **`Neck / UpperChest / Chest / Spine / Hips / UpperLeg_L / UpperLeg_R` 全部留成了 `[0.0°, 0.0°, 0.0°]`（实测躯干与下肢最大重心摆角 `== 0.0°`）**，且不同骨架（VRoid / VRM / MMD）局部欧拉轴与世界轴定义迥异，极易出现“局部轴写反”或“脖子与肩膀死板不动、双腿像圆规一样笔直并拢立正”的木偶感！
     - **展示姿硬性世界坐标验证**：设置 `01_Splash_Showcase` 展示姿态后，必须在**世界坐标系（World Space）**回读验证：**骨盆 `Hips` 具备 `2°–4.5°` 重心侧倾 + `Spine/Chest` 反向微倾形成柔美 S 曲线 + 承重腿与放松腿不对称微屈内聚 + `Neck (35%) + Head (65%)` 联动侧倾使世界正面侧倾角 `world_head_roll_deg` 精确匹配原立绘歪头角度（如 `8°–11°`）**！而切回 `REST` 静置母版时全套长发、飘带与多层蓬裙均自然顺重力垂坠且 100% 物理全覆盖零劈叉；④ 查看 `--commercial-audit` 输出的商业级进阶体检项（包含额冠/前刘海高度与方头盔比、肩带平行背带裤检测、流纱实心粗滚边管检测、硬饰未平滑折面、单 `D` 图假微表面与无收尖钢丝描边）。
2. **亲自逐张目检最终交付大图全视角（不只看正面！）**：出完终版六视图与特写拼图后，必须亲自读取图像核查**左侧（+X）、右侧（-X）、后斜 45° 与背面**是否出现正面被裁掉的悬浮残片、额冠被白发吞没、后发平切悬崖或袖环浮空。
3. **逐条核销 `00_Acceptance/FINAL_ACCEPTANCE.md` 并刷新终版 `progress_hub/index.html`**：每一条在 Gate 00 冻结的终版目标都必须附上对应的终版实测图像或 JSON 报告路径，运行 `update_progress_site.py check-item` 与 `log` 归档完整证据链。
