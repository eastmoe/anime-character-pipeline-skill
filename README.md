# Anime Character Pipeline Skill

二次元 / 动画风格三维角色、服装、配饰、场景与短片的端到端制作、精修与证据化验收 Agent Skill。

融合了两条实战经验线：
- **本地 AI 生成与正交烘焙管线（含实测引擎质量分级）**：以 **`cQI (Qwen-Image-2.1) + Fun ControlNet` 为全阶段唯一 2D 生图与正交贴图主力**（多工具并存时自动封存劣质 `cH3I`），联动 `VRoid Studio` / `Starry3D` / `Ito3D`，含单卡显存分波次调度、后台 CPU 并行及 A/B/C 三档梯度选档与封版驱动协议。
- **商业级 Blender 分层造型与诊断体系**：裸头/手掌/眼型四层递进关卡、安静大面与屏幕像素频率预算、`Tier-Cel` / `Tier-Micro` 正交工艺档位、只读探针与父面对（Polygon Pairs）碰撞追踪。

> 本仓库为私有技能包。薄面头发造型部分可与同级 `tressform`（`/tref`）技能联动使用。

## 目录结构

```text
anime-character-pipeline/
├── SKILL.md                          # 主控路由、七条全局铁律、面衣分离裁决总则与九道关卡 (含 Gate 1.5 面部神态停顿)
├── references/
│   ├── 01_evidence_and_pose.md       # 立项六维访谈(含工具链/替代方案登记)、终版契约、HTML进度站与拆件
│   ├── 02_head_body_hands.md         # 素体洗黑底、反美漫/反浓妆八项面部硬约束、Gate 1.5 原画叠图门控与手掌握持
│   ├── 03_geometry_and_uv.md         # 三路几何分流、四边面边流算术、防镜像重叠 UV 八项硬断言
│   ├── 04_ai_tex_and_npr_shaders.md  # 审美分层制造、双轨烘焙 (Emit/cQI)、Tier-Cel/Micro 着色与场景/水体
│   ├── 05_hair_and_dynamics.md       # 自包含六铁律薄发、末期“重力静置↔立绘飞发”双态解耦与三档物理 (SpringBone/代理笼/NeDO)
│   ├── 06_qa_handoff_and_film.md     # 跨会话接手首检、A/B/C 梯度停顿封版、物理完备性+全帧 BVH、MMD/VMD 与成片解码
│   ├── 07_texture_production.md      # 多通道分层制作、角色实接与七阶段渲染验收
│   └── 08_reference_details.md       # 原画逐项冻结、局部曲面与可见性、读图复验
└── scripts/                          # 只读探针、双态物理审计、像素对齐/射线穿透诊断、硬门控与进度站同步脚本
```

## 核心脚本

| 脚本 | 用途 |
| :--- | :--- |
| `scripts/audit_details.py` | [原画细节验收](references/08_reference_details.md)。按实例和面区检查绑定、规则基元、遮挡与排列，输出读图复核草稿。旧清单需要迁移 |
| `scripts/update_progress_site.py` | 冻结 `FINAL_ACCEPTANCE.md`（开放式不限题量零超时访谈、`lock-parts` 必有部件防删清单锁、可选 `Strict-PixelAlign` 档位）、`PROJECT_LOG.md` 与离线 HTML 进度站 |
| `scripts/audit_anatomy_aesthetics.py` | 全阶段解剖/拓扑/发型/装配硬门控 + `--commercial-audit` 商业二游对标体检：一票否决高斯假脸、球管断肢、无指甲、半脑勺平切悬崖发、无平滑法线折纸发、`Add Shader` 死白过曝发、`>42°` 飞碟裙、`>45mm` 半空悬浮子件与删件作弊；并可诊断对标《纳西妲/伊洛伊/尤诺/夜希》的迪斯科未平滑硬饰、单张 `D` 图假微表面与无混染无收尖钢丝描边 |
| `scripts/check_face_likeness.py` | Gate 1.5 面部神态核验：生成“原画｜50%红青边缘叠图｜3D渲染”三联展板，定量拦截正面脏灰 3D 阴影、高饱和浓腮红与死黑浓妆眼线 |
| `scripts/check_pixel_alignment.py` | 可选高阶 `Strict-PixelAlign` 像素对齐核验器：提取 Blender 纯几何可见结构线（外轮廓+遮挡深度跳变+法线折痕），执行独立锚点相似配准、轮廓蒙版 IoU 与多高度扫描线左右边界 `Δpx` 审计 |
| `scripts/pixel_ray_probe.py` | 屏幕问题像素双面射线穿透探针：对渲染图指定像素 `(x, y)` 发射相机射线，按近→远输出命中的全部对象、三角面、材质槽、UV 坐标与贴图纹素采样值 |
| `scripts/audit_obj_uv.py` | 零 Blender 依赖 OBJ 几何与原生分辨率 UV 八项硬断言审计 |
| `scripts/audit_physics_readiness.py` | Gate 6 末期双态解耦与三档物理完备性审计：精准拦截“同层外飘长发半动半僵分裂绑定（`split_rigged_vs_rigid_long_hair`）”、“`REST` 静置态反重力 `>40°` 横飞硬化铁丝发”、漏绑飘带/长纱、裙骨节数不足、高模直接裸开 Cloth 炸面、动态骨+Cloth 双重拉扯，以及 `Cloth Proxy / NeDO` 代理网格非流形零面积碎面与未绑定 `Surface Deform` |
| `scripts/scan_bvh_motion.py` | 全时间轴 BVH 相交扫描、已知连接父面对换面追踪、配饰间隙与网格/UV 哈希锁定 |
| `scripts/audit_texture_channels.py` / `scripts/render_texture_breakdown.py` | [逐通道实接、七阶段展板与 Gate 3–6 准出证据](references/07_texture_production.md) |
| `scripts/check_render_grades.py` | 渲染 PNG 像素级核验（A/B/C 阶梯亮度差、白色暗部 HSV 饱和度、驱动 `Pixel Parity`） |
| `scripts/outline_probe.py` / `eye_section.py` / `hand_views.py` | 裸头轮廓极值、眼部剖面与单手掌弓截面探针 |
| `scripts/garment_section.py` / `flow_probe.py` / `uv_probe.py` | 衣物多层射线间隙、四边面边流/Scaled Jacobian 与材质槽 UV 探针 |
| `scripts/scene_probe.py` / `rig_profile.py` / `inspect_vmd.py` / `check_clip.py` | 材质节点连线审计、骨架与 IK 父链检查、VMD 预检与成片解码核验 |

## 安装方式

将本仓库克隆至工作区或全局 Agent 技能目录：

```powershell
# 工作区级
git clone https://github.com/eastmoe/anime-character-pipeline-skill.git .agents/skills/anime-character-pipeline

# 或全局级
git clone https://github.com/eastmoe/anime-character-pipeline-skill.git "$HOME\.agents\skills\anime-character-pipeline"
```
