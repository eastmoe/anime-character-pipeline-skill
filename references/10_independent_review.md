# 独立审查与返修

完整角色由主 agent 负责制作、送审与返修。进入下列关卡时，**实际调用宿主的子 agent 工具**，优先新上下文（支持时用 `spawn_agent` 的 `fork_turns="none"`）。审查者不参与制作、不得再委派。只给用户要求、原始设计、冻结清单、只读工程、对应报告和图片路径，不给制作总结、预期答案或上次通过意见。每次交代唯一允许写入的输出文件。交代实际 producer 和 reviewer 身份，source 填可追查的审查任务路径。审查者发现问题时仍填写能观察到的项目，待审内容不猜测。不得改模型、动 GPU 任务、写进度站或提交 Git。主 agent 回收结果，抽查最差点，对证据冲突回到原图重新测量。

| 关卡 | 谁看什么 | 关卡入口 |
|---|---|---|
| 0 | 设计审查者先从原画列辨识点，再反查清单、左右与层次、接触关系、留出角和条款类型，漏登即退回 | `--peer` |
| 1.5 | 造型审查者看脸部叠图、转面、眼神、表情中途、线框、手和脚踝 | `--peer` |
| 2、4、5 | 美术审查者分别看白模受力、合体压盖与发根、最终着色和选档。仅本关到期特征，无到期项时按 08 页处理 | `--review` |
| 6 | 两名不同的审查者。美术按整装图与原画核对特征，技术重开终版抽验接触、动作与实际交付 | `--review` 和 `--peer` |

**权限与中断**　依当前宿主权限执行，多 agent 不可用或用户不允许时，保留未审状态，说明具体缺项。可用用户实际独立审阅的逐项反馈（`mode=human`，注明来源），不能由制作人改名代签。免等待只免五个用户停点。单独咨询、只读诊断和局部试作不要求全套交付。审查超时或中断只补未完成范围，保留已有证据。报告校验文件、角色分离和回执，无法从字符串证明真实身份或读图行为，主 agent 必须核对实际委派记录。

## 送审

在工程根目录运行。`$Producer` 填真实制作会话标识。每轮新路径。以下命令只生成待审表。将表交给子 agent，等待其返回文件及结论。发给审查者的任务可以直接用下段，替换括号里的内容。

> 你是本次独立【美术或技术】审查者。阅读【SKILL 路径】的 10 页及相关指引、【用户要求】与【待审表】。只能写这份待审表。先独立观察原图与证据，主动寻找漏登、错位、遮挡与反例。逐项按 ID 查图，不使用列表顺序、不沿用旧结论。写出可定位的最差问题、影响和复测方法。证据不足或存在缺陷时退回，不能补造通过。返回审查范围、回执位置和未测项。

```powershell
# Gate0，lock-parts 之后
& $Py "$S/review_packet.py" --gate Gate0 --producer $Producer --out checks/plan-peer.json
# Gate1.5，四图齐备后
& $Py "$S/review_packet.py" --gate Gate1.5 --producer $Producer --out checks/head-peer.json --anatomy checks/Gate1.5-anatomy.json --face checks/Gate1.5-face.json --wire checks/wire.png --hand checks/hand.png --ankle checks/ankle.png
# Gate2/4/5/6，按 08 页生成草稿，主 agent 只填图像路径。按特征 ID 绑定，严禁 zip 或按数组下标分发文字
$Images = @()
if ($Gate -in @("Gate5", "Gate6")) {
  # 替换为该关全部实测视图名及未裁切原尺寸渲染，按需附加特写
  $Images = @("--full", "front=checks/$Gate-front.png", "turn=checks/$Gate-turn.png", "--support", "checks/$Gate-close.png")
}
& $Py "$S/review_packet.py" --gate $Gate --producer $Producer --draft "checks/$Gate-draft.json" --out "checks/$Gate-review.json" @Images
# Gate6 技术审查。同一技术审查者先核查 11 页的变更。做完 check-item 后生成技术表
& $Py "$S/review_packet.py" --gate Gate6 --producer $Producer --out checks/final-peer.json --anatomy checks/Gate6-anatomy.json --face checks/Gate6-face.json --motion checks/motion.json --texture checks/Gate6-texture.json --physics checks/physics_audit.json --details checks/Gate6-details.json
```

子 agent 填自己的 `reviewer`（唯一会话或任务 ID）、`source`（可核对的审查会话、任务路径或用户反馈定位）、`verdict`（pass 或 fail）。技术/设计表按 `findings` 各主题填依据、数值或具体图像位置与结论。另给技术审查者实际交付目录和帧序列，核对 UV 用途、动作范围与缺失的压力测试。对照审查会话与逐项表，发现主 agent 代写、空白、来源不符或疑似批量套话即退回。

Gate5、6 必须看 `full` 全幅图。对照 `probe` 的同帧相机，按每行 `bbox`（左上原点的像素边界）定位并往外看相邻区域，另用 `box` 定位原图。特写裁掉了要验的末端、遮挡无法判断或机位不匹配，都要退回补拍。额外证据用 `--support` 登记。脚本核对图片摘要、全幅尺寸与测量框，机位和内容是否正确由审查者核实。

美术表中 `reviews` 是按 ID 索引的对象。逐项看 `reference` 指向的原图和 `images` 里的实际图片，核对原画框、角色侧别、物体、视图、帧与预期。每个 `observation` 子键对应一个冻结属性，文字以 `[完整ID]` 开头并自然包含属性名，如 `[pin.leaf#turn] 翻边在根部向内折回，末端仍有一线透空`。独立描述实际观察，严禁复述预期。填 `section_result` 记录指定截面、折脊走向和厚薄变化。`compare` 中每对相似形体都须说明重用的原画依据或不同受力差异，缺乏依据的模板退回。每行另填 `status`。脚本能发现整条观察串位、属性漏答和图片替换，不能判断一段话是否符合图中事实。

## 退回与复审

失败时审查者填 `verdict=fail`，并在 `issues` 中逐项记录。造型问题用 `shape`，贴图或遮挡用 `visual`，测量、资料与绑定用 `technical`。不能用改类别来免做候选。造型审查以原图目标、局部图和保护区为准。

```json
{"kind":"shape","target":"pin.leaf","problem":"斜视近根部压成一条直边，缺少翻折","before":"checks/r1/leaf-side.png","retest":"同帧复拍侧面和留出角，保护相邻珠心"}
```

主 agent 立即执行 `update_progress_site.py return-review --gate Gate4 --review checks/r1/review.json`（替换为实际关卡、文件）。该命令退回关卡，保留原意见，后续重签不会自动清除。清单漏项时先登记退回，再按 08 页带理由重锁。重新生成送审表时 `resolutions` 自动列出该关同一职责的历次问题。保留每个 `finding` 的原文和目标，禁止换题。审查者核对每个问题，分别填写 `status=pass` 和 `observed` 实测变化。未解决仍需退回。

遇到明确造型缺陷，使用 [09](09_shaping.md) 在独立副本生成最小候选，保留父版、参数和自动生成的 `*.candidate.json`。暂时无法完整表达时，用可控截面试作，记录限制，再扩展控制网或手工重建。候选参数中的 `feature` 必须与退回项的 `target` 完全相同。制作人将以下字段填进对应 `resolutions` 条目后再送审，提供 `receipt`（候选回执路径）、`trial`（工具候选同机位图）、`after`（实际采用方案同机位图）、`decision`（keep 或 replace）和 `reason`。审查者核实与原问题是同一区域，拒绝不相关的候选。若保留候选，trial 和 after 可以相同。不能用失败报告改字后重新递交。
