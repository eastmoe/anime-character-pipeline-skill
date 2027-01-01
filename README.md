# Anime Character Pipeline Skill

用 Blender 从立绘建立、精修和验收可编辑的二次元角色。入口是 [SKILL.md](SKILL.md)。局部修形可以直接从[造型指引](references/09_shaping.md)开始。完整项目保留九道关卡、五个确认点和全程自主模式。

## 安装

```powershell
git clone https://github.com/eastmoe/anime-character-pipeline-skill.git .agents/skills/anime-character-pipeline
```

也可克隆到全局技能目录 `$HOME/.agents/skills/anime-character-pipeline`。需要已登记的 Blender 和宿主 Python。完整制作所用的生成、烘焙、物理与目标端工具按项目登记。可选配同级 tressform。

## 按任务查阅

| 任务 | 入口 |
|---|---|
| 立项、工具链、定标与进度站 | [01](references/01_evidence_and_pose.md) · [update_progress_site.py](scripts/update_progress_site.py) |
| 表情、手足与连续底模 | [02](references/02_head_body_hands.md) · [解剖](scripts/audit_anatomy_aesthetics.py) · [面部](scripts/check_face_likeness.py) |
| 裁片、重拓扑与原生分辨率 UV | [03](references/03_geometry_and_uv.md) · [UV 检查](scripts/audit_obj_uv.py) |
| 正交与原生烘焙、NPR、场景 | [04](references/04_ai_tex_and_npr_shaders.md) |
| 薄发、REST 与展示姿、三档物理 | [05](references/05_hair_and_dynamics.md) · [物理检查](scripts/audit_physics_readiness.py) |
| 接手、选档、全帧碰撞与短片 | [06](references/06_qa_handoff_and_film.md) · [BVH](scripts/scan_bvh_motion.py) |
| Tier-Cel 与 Tier-Micro、逐通道实接、分层渲染 | [07](references/07_texture_production.md) · [通道](scripts/audit_texture_channels.py) · [展板](scripts/render_texture_breakdown.py) |
| 原画特征、面部区域、留出视角、证据与旧清单迁移 | [08](references/08_reference_details.md) · [可见性与遮挡定位](scripts/audit_details.py) |
| 局部变形、正交标志点求解、受力衣片、变截面发束 | [09](references/09_shaping.md) · [候选生成器](scripts/shape_candidate.py) |
| 独立子 agent 送审、退回、造型复测 | [10](references/10_independent_review.md) · [送审表](scripts/review_packet.py) |
| 分区接触、展示姿与逐帧相交复核 | [11](references/11_motion.md) · [BVH](scripts/scan_bvh_motion.py) |

升级旧项目时先留存父版和历史报告。完整交付需要可独立审查的子 agent 或真实的人工审阅记录。按 08 页补全 `face` 区域、语义和甲床绑定，带理由重锁并重跑证据。新流程不接受旧版解剖签名或缺图的完成记录。文件指纹关联版本，实际读图负责判断造型、神态与原设是否相符。

## 本地回归

宿主 Python 需安装 NumPy、Pillow ≥ 10.1、SciPy 和 Shapely 2。设置 `$Blender` 为 Blender 可执行文件路径。在仓库根目录运行以下测试。使用独立后台进程和临时工程，无需打开用户场景。

```powershell
python -m unittest discover -s tests
& $Blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/detail_fixture.py
& $Blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/shaping_fixture.py
& $Blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/motion_fixture.py
python tests/test_texture_pipeline.py $Blender
```

## 方法参考

[Blender Anime Reconstruction](https://github.com/cclodty/blender-anime-reconstruction) 的局部候选比较、转面和表情复测，以及 [Blender Game Skills](https://github.com/majidmanzarpour/blender-game-skills) 的固定视角、目标尺寸检查和交付记录，为本技能的返修流程提供了参考。仓库的造型工具独立实现，无需安装这两个项目。
