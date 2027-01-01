"""Maintain the frozen Final Acceptance Contract, chronological Project Log, and offline HTML Progress Hub.

Subcommands:
  init       Initialize 00_Acceptance/{project_state.json, FINAL_ACCEPTANCE.md, PROJECT_LOG.md} and progress_hub/index.html
  set-tools  Add or update registered local toolchain / MCP / alternative tool paths, then rebuild docs & HTML
  log        Record a stage update / iteration log with metrics, renders/videos, and deliverables, then rebuild docs & HTML
  return-review  Register a rejection and reopen affected work for independent retesting
  check-item Update verification status and evidence of a Final Acceptance criterion, then rebuild docs & HTML
  build      Re-render FINAL_ACCEPTANCE.md, PROJECT_LOG.md, and progress_hub/index.html from project_state.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from production_contract import validate_production
from review_packet import TOPICS, register_return, validate_peer
from texture_evidence import validate
from face_evidence import EARLY, profile, validate_portrait
from detail_contract import (INVENTORY, STAGES, check_criterion, image_info, load_lock, local, read_unique,
                             require, validate_detail, validate_plan)
from texture_contract import digest, verify

DEFAULT_GATES: list[dict[str, str]] = [
    {"id": "Gate00", "name": "Gate 00 · 深度访谈与契约【Hard Stop】", "desc": "不限题量零超时访谈、比例×着色×精度轴、工具链与终版契约冻结"},
    {"id": "Gate0", "name": "Gate 0 · 拆件与防删清单锁", "desc": "正背姿态对齐、结构拓扑核对表、lock-parts 冻结必有部件清单"},
    {"id": "Gate1", "name": "Gate 1 · 素体与连续手足解剖", "desc": "成熟素体洗黑底、五官关节闭合环线、连续掌指+指甲与踝足+趾甲"},
    {"id": "Gate1.5", "name": "Gate 1.5 · 脸/线框/手/踝停顿【Hard Stop】", "desc": "红青叠图+白模真线框+掌指与甲床+连续踝骨特写，用户拍板"},
    {"id": "Gate2", "name": "Gate 2 · 衣装白模与棋盘格【Hard Stop】", "desc": "百万面修改器解耦、禁飞碟裙、UV八项断言+白模线框/棋盘格确认"},
    {"id": "Gate3", "name": "Gate 3 · 双轨贴图烘焙", "desc": "GPU离线即停工、原生Emit/cQI正交烘焙、接缝校色、衣装与脸眼逐通道实接"},
    {"id": "Gate4", "name": "Gate 4 · 薄发五向合入【Hard Stop】", "desc": "自包含六铁律防平切/防折纸/防过曝埋头饰、HN/HM 与发束遮罩、五向确认"},
    {"id": "Gate5", "name": "Gate 5 · 材质A/B/C选档【Hard Stop】", "desc": "逐通道复核与七阶段展板、A/B/C梯度选档与Pixel Parity封版"},
    {"id": "Gate6", "name": "Gate 6 · 末期双态物理与全帧终验", "desc": "重力静置↔立绘飞发双态解耦、三档头发/衣裙物理(SpringBone/代理Cloth/NeDO)、全帧BVH与核销"},
]

VIDEO_EXTS = {".mp4", ".webm", ".mov"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}


def now_iso() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def rel_url(from_dir: Path, project_dir: Path, target_rel: str) -> str:
    if not target_rel:
        return ""
    if target_rel.startswith(("http://", "https://", "file://")):
        return target_rel
    abs_target = (project_dir / target_rel).resolve()
    rel = os.path.relpath(abs_target, start=from_dir.resolve())
    return rel.replace("\\", "/")


def parse_kv_list(items: list[str], kind: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in items:
        if "=" in raw:
            k, v = raw.split("=", 1)
            out.append({"label": k.strip(), "value": v.strip()})
        elif kind == "media":
            p = raw.strip()
            out.append({"label": Path(p).name, "value": p})
        else:
            raise ValueError(f"Expected KEY=VALUE for {kind}, got {raw!r}")
    return out


def render_final_acceptance_md(state: dict[str, Any]) -> str:
    meta = state["meta"]
    lines = [
        f"# 终版模型总验收契约 · {meta['title']}",
        "",
        "> **契约性质**：本文件在立项阶段（Gate 00）经用户确认冻结，作为**全项目唯一终版总验收标准**（独立于各阶段中间工序门控）。",
        "> 后续任何阶段的技术路线裁决均须服从本契约；最终封版（Gate 6）必须逐条挂载实测证据核销。",
        "",
        "## 一、 核心正交规格基线（比例轴 × 着色工艺轴 × 运行时载体）",
        "",
        "| 正交维度 | 锁定规格 |",
        "| :--- | :--- |",
        f"| **体型比例与骨相基线** | `{meta['proportion']}` |",
        f"| **着色与微表面工艺档位** *(独立于头身比)* | `{meta['shader_tier']}` |",
        f"| **还原精度核验模式** *(默认比例神态 / 可选像素对齐)* | `{meta.get('alignment_mode', 'Standard-Proportion (默认比例与神态还原)')}` |",
        f"| **末期头发/衣服物理与双态方案** *(Gate 6 统一处理)* | `{meta.get('physics_tier', 'Tier-Realtime (弹簧骨+碰撞体+Head→Spine防扫臂) + 重力静置/立绘飞发双态解耦')}` |",
        f"| **最终交付载体与运行环境** | `{meta['target_runtime']}` |",
        f"| **必有部件防删清单锁 (`part_inventory.json`)** | `{', '.join(state.get('required_parts') or []) or '待 Gate 0 冻结 (lock-parts)'}` |",
        f"| **原画细节清单** | [逐项要求]({INVENTORY.split('/')[-1]}) · {state.get('feature_count', 0)} 项 |",
        f"| **核心参考立绘** | `{meta.get('master_ref') or '待登记'}` |",
        f"| **契约冻结时间** | `{meta['created_at']}` |",
        f"| **最近同步时间** | `{meta['updated_at']}` |",
        "",
        "## 二、 本地工具链与替代方案登记表（Toolchain & Alternatives）",
        "",
        "| 工具类别 | 确认路径 / MCP 状态 / 替代方案 |",
        "| :--- | :--- |",
    ]
    tools = state.get("tools") or []
    if tools:
        for t in tools:
            lines.append(f"| **{t['label']}** | `{t['value']}` |")
    else:
        lines.append("| *(未登记)* | 请在 Gate 00 访谈确认后运行 `set-tools` 补录 |")
    lines.extend(
        [
            "",
            "## 三、 终版总验收逐条核销清单（Final Acceptance Checklist）",
            "",
            "| # | 终版验收条款 | 状态 | 实测核销证据 | 备注 |",
            "|---:|:---|:---:|:---|:---|",
        ]
    )
    badge_map = {
        "pending": "⏳ 待核销",
        "pass": "✅ 通过",
        "fail": "❌ 未通过",
        "unverified": "⚠️ 未验/受限",
    }
    for idx, item in enumerate(state["criteria"], start=1):
        st = badge_map.get(item["status"], item["status"])
        ev = f"[`{Path(item['evidence']).name}`](../{item['evidence'].replace(chr(92), '/')})" if item.get("evidence") else "—"
        note = item.get("note") or "—"
        lines.append(f"| {idx} | {item['text']} | {st} | {ev} | {note} |")
    lines.append("")
    return "\n".join(lines)


def render_project_log_md(state: dict[str, Any]) -> str:
    lines = [
        f"# 全周期工程日志 · {state['meta']['title']}",
        "",
        f"- **当前可视化进度站**：[progress_hub/index.html](../progress_hub/index.html)",
        f"- **终版总验收契约**：[FINAL_ACCEPTANCE.md](./FINAL_ACCEPTANCE.md)",
        "",
        "---",
        "",
    ]
    for entry in reversed(state["logs"]):
        lines.append(f"## [{entry['timestamp']}] `{entry['gate']}` · {entry['title']}")
        lines.append("")
        if entry.get("summary"):
            lines.append(entry["summary"])
            lines.append("")
        if entry.get("metrics"):
            m_str = " · ".join(f"**{m['label']}**: `{m['value']}`" for m in entry["metrics"])
            lines.append(f"- 量化指标：{m_str}")
        if entry.get("files"):
            f_str = " · ".join(f"[{d['label']}](../{d['value'].replace(chr(92), '/')})" for d in entry["files"])
            lines.append(f"- 交付产物：{f_str}")
        if entry.get("media"):
            im_str = " · ".join(f"[{m['label']}](../{m['value'].replace(chr(92), '/')})" for m in entry["media"])
            lines.append(f"- 视觉证据：{im_str}")
        lines.append("")
    return "\n".join(lines)


def render_html_hub(state: dict[str, Any], project_dir: Path, hub_dir: Path) -> str:
    meta = state["meta"]
    gates = state["gates"]
    criteria = state["criteria"]
    logs = state["logs"]

    done_gates = sum(1 for g in gates if g["status"] == "done")
    pct_gates = round(100 * done_gates / max(1, len(gates)))
    pass_crit = sum(1 for c in criteria if c["status"] == "pass")

    master_ref_html = ""
    if meta.get("master_ref") and (project_dir / meta["master_ref"]).exists():
        ref_src = escape(rel_url(hub_dir, project_dir, meta["master_ref"]))
        master_ref_html = (
            f'<div class="ref-thumb"><img src="{ref_src}" alt="Master Reference" onclick="openLightbox(this.src, \'核心参考立绘\')">'
            f'<span>主参考立绘</span></div>'
        )

    gate_cards: list[str] = []
    for g in gates:
        st = escape(g["status"])
        label_map = {"pending": "待开始", "in_progress": "进行中", "done": "已准出", "blocked": "阻塞/返修"}
        gate_cards.append(
            f'<div class="gate-step st-{st}">'
            f'<div class="gate-top"><span class="gate-name">{escape(g["name"])}</span>'
            f'<span class="pill pill-{st}">{label_map.get(g["status"], st)}</span></div>'
            f'<div class="gate-desc">{escape(g["desc"])}</div>'
            f'</div>'
        )

    crit_rows: list[str] = []
    st_label = {"pending": "待核销", "pass": "已通过", "fail": "未通过", "unverified": "未验/受限"}
    for idx, c in enumerate(criteria, start=1):
        st = escape(c["status"])
        ev_html = "—"
        if c.get("evidence"):
            ev_href = escape(rel_url(hub_dir, project_dir, c["evidence"]))
            ev_name = escape(Path(c["evidence"]).name)
            ev_html = f'<a href="{ev_href}" target="_blank">{ev_name}</a>'
        crit_rows.append(
            f"<tr><td>{idx}</td><td>{escape(c['text'])}</td>"
            f'<td><span class="pill pill-{st}">{st_label.get(c["status"], st)}</span></td>'
            f"<td>{ev_html}</td><td>{escape(c.get('note') or '—')}</td></tr>"
        )

    tool_rows: list[str] = []
    for t in state.get("tools") or []:
        tool_rows.append(f"<tr><td><b>{escape(t['label'])}</b></td><td><code>{escape(t['value'])}</code></td></tr>")
    if not tool_rows:
        tool_rows.append("<tr><td colspan='2' style='color:var(--muted)'>尚未登记本地工具链路径，请通过 set-tools 补录。</td></tr>")

    log_cards: list[str] = []
    for entry in reversed(logs):
        metrics_html = ""
        if entry.get("metrics"):
            chips = "".join(
                f'<span class="metric-chip"><b>{escape(m["label"])}:</b> {escape(m["value"])}</span>'
                for m in entry["metrics"]
            )
            metrics_html = f'<div class="metrics-row">{chips}</div>'

        files_html = ""
        if entry.get("files"):
            links = "".join(
                f'<a class="file-link" href="{escape(rel_url(hub_dir, project_dir, f["value"]))}" target="_blank">📄 {escape(f["label"])}</a>'
                for f in entry["files"]
            )
            files_html = f'<div class="files-row">{links}</div>'

        media_html = ""
        if entry.get("media"):
            cards: list[str] = []
            for m in entry["media"]:
                m_url = escape(rel_url(hub_dir, project_dir, m["value"]))
                m_lbl = escape(m["label"])
                ext = Path(m["value"]).suffix.lower()
                if ext in VIDEO_EXTS:
                    cards.append(
                        f'<figure class="media-card"><video controls preload="metadata" src="{m_url}"></video>'
                        f"<figcaption>🎬 {m_lbl}</figcaption></figure>"
                    )
                elif ext in IMAGE_EXTS:
                    cards.append(
                        f'<figure class="media-card"><img loading="lazy" src="{m_url}" alt="{m_lbl}" '
                        f'onclick="openLightbox(this.src, \'{m_lbl}\')"><figcaption>🖼️ {m_lbl}</figcaption></figure>'
                    )
                else:
                    cards.append(
                        f'<figure class="media-card"><a href="{m_url}" target="_blank">{m_lbl}</a></figure>'
                    )
            media_html = f'<div class="media-grid">{"".join(cards)}</div>'

        log_cards.append(
            f'<article class="log-card">'
            f'<header class="log-hdr"><div><span class="gate-tag">{escape(entry["gate"])}</span>'
            f'<h3>{escape(entry["title"])}</h3></div><time>{escape(entry["timestamp"])}</time></header>'
            f'<p class="log-sum">{escape(entry.get("summary") or "")}</p>'
            f"{metrics_html}{media_html}{files_html}</article>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(meta['title'])} · 进度与终版验收看板</title>
<style>
:root {{
  --bg: #11141b; --panel: #191e29; --panel2: #212838; --border: #2e374d;
  --text: #e7ecf5; --muted: #9aa6be; --accent: #6aa9ff;
  --ok: #3ccf91; --warn: #f5b942; --bad: #ff6b7b; --run: #58a6ff;
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }}
.wrap {{ max-width: 1360px; margin: 0 auto; padding: 28px 24px 64px; }}
.hero {{ display: flex; gap: 24px; justify-content: space-between; align-items: center; background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 22px 26px; margin-bottom: 22px; flex-wrap: wrap; }}
.hero h1 {{ margin: 0 0 10px; font-size: 24px; }}
.axes {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }}
.axis-badge {{ background: var(--panel2); border: 1px solid var(--border); border-radius: 8px; padding: 5px 11px; font-size: 13px; }}
.axis-badge b {{ color: var(--accent); }}
.stats {{ font-size: 13px; color: var(--muted); }}
.bar-bg {{ width: 100%; height: 8px; background: #0c0f15; border-radius: 99px; overflow: hidden; margin-top: 10px; }}
.bar-fg {{ height: 100%; background: linear-gradient(90deg, var(--run), var(--ok)); width: {pct_gates}%; }}
.ref-thumb {{ text-align: center; }}
.ref-thumb img {{ max-height: 128px; border-radius: 8px; border: 1px solid var(--border); cursor: zoom-in; display: block; }}
.ref-thumb span {{ font-size: 12px; color: var(--muted); }}
h2 {{ font-size: 18px; margin: 28px 0 12px; border-left: 4px solid var(--accent); padding-left: 10px; }}
.gates-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 12px; }}
.gate-step {{ background: var(--panel); border: 1px solid var(--border); border-radius: 11px; padding: 13px 15px; }}
.gate-step.st-done {{ border-color: rgba(60,207,145,0.45); }}
.gate-step.st-in_progress {{ border-color: var(--run); box-shadow: 0 0 0 1px rgba(88,166,255,0.25); }}
.gate-step.st-blocked {{ border-color: var(--bad); }}
.gate-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 5px; }}
.gate-name {{ font-weight: 600; font-size: 14px; }}
.gate-desc {{ font-size: 12.5px; color: var(--muted); }}
.pill {{ font-size: 11.5px; padding: 2px 9px; border-radius: 99px; font-weight: 600; white-space: nowrap; }}
.pill-pending {{ background: #283044; color: #aab6cf; }}
.pill-in_progress {{ background: rgba(88,166,255,0.18); color: #79b8ff; }}
.pill-done, .pill-pass {{ background: rgba(60,207,145,0.18); color: #56e3a6; }}
.pill-blocked, .pill-fail {{ background: rgba(255,107,123,0.18); color: #ff8593; }}
.pill-unverified {{ background: rgba(245,185,66,0.18); color: #f8ca69; }}
table {{ width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; font-size: 13.5px; }}
th, td {{ padding: 11px 14px; border-bottom: 1px solid var(--border); text-align: left; }}
th {{ background: var(--panel2); color: var(--muted); font-weight: 600; }}
tr:last-child td {{ border-bottom: none; }}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
.log-card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-bottom: 16px; }}
.log-hdr {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }}
.log-hdr h3 {{ display: inline; margin: 0 0 0 8px; font-size: 16px; }}
.log-hdr time {{ font-size: 12.5px; color: var(--muted); }}
.gate-tag {{ background: var(--panel2); border: 1px solid var(--border); padding: 2px 8px; border-radius: 6px; font-size: 12px; color: var(--accent); font-weight: 600; }}
.log-sum {{ margin: 6px 0 12px; color: #d5dceb; white-space: pre-line; font-size: 14px; }}
.metrics-row, .files-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }}
.metric-chip {{ background: #131822; border: 1px solid var(--border); padding: 3px 10px; border-radius: 6px; font-size: 12.5px; }}
.file-link {{ background: var(--panel2); border: 1px solid var(--border); padding: 4px 11px; border-radius: 7px; font-size: 12.5px; }}
.media-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; margin-top: 12px; }}
.media-card {{ margin: 0; background: #121620; border: 1px solid var(--border); border-radius: 9px; overflow: hidden; }}
.media-card img, .media-card video {{ width: 100%; max-height: 280px; object-fit: contain; background: #0d1017; display: block; cursor: zoom-in; }}
.media-card video {{ cursor: default; }}
.media-card figcaption {{ padding: 6px 10px; font-size: 12px; color: var(--muted); border-top: 1px solid var(--border); }}
#lightbox {{ display: none; position: fixed; inset: 0; background: rgba(6,8,12,0.92); z-index: 999; align-items: center; justify-content: center; flex-direction: column; padding: 24px; }}
#lightbox.open {{ display: flex; }}
#lightbox img {{ max-width: 95vw; max-height: 86vh; border-radius: 8px; box-shadow: 0 12px 48px rgba(0,0,0,0.7); }}
#lightbox p {{ color: var(--text); margin-top: 10px; font-size: 14px; }}
</style>
</head>
<body>
<div class="wrap">
  <section class="hero">
    <div style="flex:1; min-width: 280px;">
      <h1>{escape(meta['title'])}</h1>
      <div class="axes">
        <span class="axis-badge"><b>体型比例轴:</b> {escape(meta['proportion'])}</span>
        <span class="axis-badge"><b>着色工艺档位:</b> {escape(meta['shader_tier'])}</span>
        <span class="axis-badge"><b>还原精度模式:</b> {escape(meta.get('alignment_mode', 'Standard-Proportion'))}</span>
        <span class="axis-badge"><b>交付运行载体:</b> {escape(meta['target_runtime'])}</span>
      </div>
      <div class="stats">
        阶段门控准出：{done_gates} / {len(gates)} ({pct_gates}%)　｜　终版总验收契约核销：{pass_crit} / {len(criteria)}　｜　最近同步：{escape(meta['updated_at'])}
      </div>
      <div class="bar-bg"><div class="bar-fg"></div></div>
    </div>
    {master_ref_html}
  </section>

  <h2>终版模型总验收契约（Final Acceptance Contract · 非阶段门控）</h2>
  <table>
    <thead><tr><th style="width:44px">#</th><th>终版验收条款（Gate 00 冻结）</th><th style="width:105px">核销状态</th><th style="width:180px">实测证据</th><th>备注说明</th></tr></thead>
    <tbody>{"".join(crit_rows)}</tbody>
  </table>

  <h2>本地工具链与替代方案登记表（Toolchain &amp; Alternatives）</h2>
  <table>
    <thead><tr><th style="width:200px">工具类别</th><th>确认路径 / MCP 状态 / 替代方案</th></tr></thead>
    <tbody>{"".join(tool_rows)}</tbody>
  </table>

  <h2>全链路八道关卡进度（Gate 00 – Gate 6）</h2>
  <div class="gates-grid">{"".join(gate_cards)}</div>

  <h2>阶段成果展板与工程日志（最新置顶）</h2>
  {"".join(log_cards)}
</div>

<div id="lightbox" onclick="this.classList.remove('open')">
  <img id="lb-img" src="" alt="">
  <p id="lb-cap"></p>
</div>
<script>
function openLightbox(src, cap) {{
  document.getElementById('lb-img').src = src;
  document.getElementById('lb-cap').textContent = cap || '';
  document.getElementById('lightbox').classList.add('open');
}}
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') document.getElementById('lightbox').classList.remove('open'); }});
</script>
</body>
</html>
"""


def warn_if_ch3i_active_alongside_cqi(tools_list: list[dict[str, str]]) -> None:
    """Emit an unmistakable CLI guard warning whenever cH3I is registered alongside cQI."""
    has_cqi = any("cqi" in (t["label"] + " " + t["value"]).lower() for t in tools_list)
    if not has_cqi:
        return
    for t in tools_list:
        combined = (t["label"] + " " + t["value"]).lower()
        if "ch3i" in combined and not any(
            tag in combined for tag in ("封存", "停用", "禁用", "不用", "disabled", "archived", "standby")
        ):
            print(
                "[WARN: ENGINE QUALITY GUARD] Detected both 'cQI' and 'cH3I' in registered tools! "
                "Per S1-S3 & Step-8 benchmarks, cH3I produces dirty sketch noise, 99.94% edge-clipping, "
                "dropped accessories, and 36.2% orthographic IoU collapse. "
                "DO NOT invoke cH3I (h3.exe) in Gate 0 or Gate 3 — use cQI (+ Fun ControlNet) exclusively!",
                flush=True,
            )
            break


def sync_outputs(project_dir: Path, state: dict[str, Any]) -> None:
    acc_dir = project_dir / "00_Acceptance"
    hub_dir = project_dir / "progress_hub"
    state["meta"]["updated_at"] = now_iso()
    atomic_write(acc_dir / "project_state.json", json.dumps(state, indent=2, ensure_ascii=False))
    atomic_write(acc_dir / "FINAL_ACCEPTANCE.md", render_final_acceptance_md(state))
    atomic_write(acc_dir / "PROJECT_LOG.md", render_project_log_md(state))
    atomic_write(hub_dir / "index.html", render_html_hub(state, project_dir, hub_dir))


def load_state(project_dir: Path) -> dict[str, Any]:
    state_path = project_dir / "00_Acceptance" / "project_state.json"
    if not state_path.exists():
        raise FileNotFoundError(f"Missing {state_path}; run 'init' first.")
    return json.loads(state_path.read_text(encoding="utf-8"))


def reopen(state, gate, include=True):
    gates = state["gates"]
    start = next(i for i, g in enumerate(gates) if g["id"] == gate)
    for g in gates[start + (0 if include else 1):]:
        for key in ("texture_approvals", "detail_approvals", "portrait_approvals", "peer_approvals"):
            state.get(key, {}).pop(g["id"], None)
        if g["status"] == "done":
            g["status"] = "pending"
    if gate != "Gate6" or include:
        for item in state["criteria"]:
            if item["status"] == "pass" and (item.get("detail_verified") or gate != "Gate6"):
                item.update(status="pending", detail_verified=False)


def complete(project, state, args):
    gate = args.gate
    if gate == "Gate00":
        return
    ids = [g["id"] for g in state["gates"]]
    prior = state["gates"][ids.index(gate)-1]
    require(prior["status"] == "done", prior["id"] + " must be done first")
    plan = load_lock(project, state)
    for earlier in ids[1:ids.index(gate)]:
        verify_approval(state, earlier, plan)
    if gate in {"Gate3", "Gate4", "Gate5", "Gate6"}:
        files, media = validate(project, state, args)
        args.file.extend(files)
        args.media.extend(media)
    if gate in (*EARLY, "Gate6"):
        validate_portrait(project, state, args, plan)
    if gate in STAGES:
        args.file.extend(validate_detail(project, state, args, plan))
    if gate in TOPICS:
        require(getattr(args, "peer", None), f"{gate} requires --peer")
        validate_peer(project, state, args)
    if gate == "Gate6":
        for item in plan["items"]:
            state["criteria"][item["criterion"]-1]["detail_verified"] = True


def verify_peer(state, gate):
    entries = state.get("peer_approvals", {}).get(gate)
    require(entries, f"Revalidate {gate} independent review")
    for entry in entries:
        verify(entry)


def verify_portrait(state, gate):
    entries = state.get("portrait_approvals", {}).get(gate, {}).get("files")
    require(entries, f"Revalidate {gate} portrait evidence")
    for entry in entries:
        verify(entry)


def verify_approval(state, gate, plan):
    if gate in TOPICS:
        verify_peer(state, gate)
    if gate in (*EARLY, "Gate6"):
        verify_portrait(state, gate)
    if gate in STAGES and (gate != "Gate2" or any(i["due"] == gate for i in plan["items"])):
        entries = state.get("detail_approvals", {}).get(gate)
        require(entries, f"Revalidate {gate} detail evidence")
        for entry in entries:
            verify(entry)
    if gate in ("Gate3", "Gate4", "Gate5", "Gate6"):
        texture = state.get("texture_approvals", {}).get(gate, {})
        require(texture.get("reports") and texture.get("artifacts"), f"Revalidate {gate} texture evidence")
        for entry in texture["reports"] + texture["artifacts"]:
            verify(entry)


def recheck_on_build(project, state):
    """Reopen stale approvals before displaying a previously successful delivery."""
    for g in state["gates"]:
        gate = g["id"]
        if gate == "Gate00" or g["status"] != "done":
            continue
        try:
            verify_approval(state, gate, load_lock(project, state))
        except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
            reopen(state, gate)
            sync_outputs(project, state)
            raise SystemExit(f"[BLOCKED: {gate}] stale evidence, reopened: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Freeze Final Acceptance Contract and initialize HTML Progress Hub")
    p_init.add_argument("--project-dir", type=Path, default=Path("."), help="Project workspace root")
    p_init.add_argument("--title", required=True, help="Project display title")
    p_init.add_argument("--proportion", required=True, help="Body proportion baseline (e.g. 'reference head-to-height ratio')")
    p_init.add_argument("--shader-tier", required=True, help="Orthogonal shading tier ('Tier-Cel' or 'Tier-Micro')")
    p_init.add_argument(
        "--alignment-mode",
        default="Standard-Proportion (默认比例与神态还原)",
        help="Alignment fidelity mode: default 'Standard-Proportion' or opt-in 'Strict-PixelAlign'",
    )
    p_init.add_argument(
        "--physics-tier",
        default="Tier-Realtime (弹簧骨+碰撞体+Head→Spine防扫臂) + 重力静置/立绘飞发双态解耦",
        help="Late-stage physics architecture: Tier-Realtime, Tier-ProxyCloth, and/or Tier-Neural (NeDO) with dual-state rest/showcase decoupling",
    )
    p_init.add_argument("--target-runtime", required=True, help="Target delivery runtime/engine")
    p_init.add_argument("--master-ref", default="", help="Relative path to master reference image")
    p_init.add_argument("--tool", nargs="*", default=[], help="Local tool / MCP / alternative registry entries: CATEGORY=PATH_OR_ALT")
    p_init.add_argument("--criteria", nargs="+", required=True, help="List of frozen final acceptance criteria")
    p_init.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing project_state.json")

    p_tools = sub.add_parser("set-tools", help="Add or update local toolchain / MCP / alternative tool paths")
    p_tools.add_argument("--project-dir", type=Path, default=Path("."), help="Project workspace root")
    p_tools.add_argument("--tool", nargs="+", required=True, help="CATEGORY=PATH_OR_ALT entries to add or update")

    p_parts = sub.add_parser("lock-parts", help="Freeze canonical part tokens into 00_Acceptance/part_inventory.json to prevent silent part deletion")
    p_parts.add_argument("--project-dir", type=Path, default=Path("."), help="Project workspace root")
    p_parts.add_argument("--parts", nargs="+", required=True, help="Unique part families in the detail plan")
    p_parts.add_argument("--details", required=True, help="Reference detail plan JSON relative to project")
    p_parts.add_argument("--reason", help="Required for changing a frozen inventory. Reopens Gate0 onward")
    p_parts.add_argument("--master-ref", help="Register the original or a design baseline for a legacy project")

    p_log = sub.add_parser("log", help="Append stage milestone/iteration log and refresh HTML site")
    p_log.add_argument("--project-dir", type=Path, default=Path("."), help="Project workspace root")
    p_log.add_argument("--gate", required=True, help="Gate ID (e.g. Gate00, Gate0..Gate6)")
    p_log.add_argument("--gate-status", choices=["pending", "in_progress", "done", "blocked"], help="Optional new status for this gate")
    p_log.add_argument("--title", required=True, help="Short milestone or iteration title")
    p_log.add_argument("--summary", default="", help="Concise engineering summary and unverified boundaries")
    p_log.add_argument("--metric", nargs="*", default=[], help="Key=Value metrics (e.g. UV重叠=0 帧相交=0)")
    p_log.add_argument("--media", nargs="*", default=[], help="Label=RelPath or RelPath images/videos to showcase")
    p_log.add_argument("--file", nargs="*", default=[], help="Label=RelPath deliverable files/reports")
    for name in ("peer", "motion", "texture", "breakdown", "grades", "parity", "anatomy", "physics", "details", "review", "face", "wire", "hand", "ankle"):
        p_log.add_argument("--" + name, help=f"Project-relative {name} report JSON for stage completion")

    reject = sub.add_parser("return-review", help="Record an independent rejection and reopen the gate")
    reject.add_argument("--project-dir", type=Path, default=Path("."))
    reject.add_argument("--gate", required=True, choices=sorted(set(TOPICS) | set(STAGES)))
    reject.add_argument("--review", required=True)

    p_chk = sub.add_parser("check-item", help="Update a Final Acceptance Contract item status and evidence")
    p_chk.add_argument("--project-dir", type=Path, default=Path("."), help="Project workspace root")
    p_chk.add_argument("--index", type=int, help="1-based criterion index")
    p_chk.add_argument("--match", type=str, help="Substring match if --index is not provided")
    p_chk.add_argument("--status", required=True, choices=["pending", "pass", "fail", "unverified"])
    p_chk.add_argument("--evidence", default="", help="Relative path to verification render or JSON")
    p_chk.add_argument("--note", default="", help="Verification note")

    p_bld = sub.add_parser("build", help="Rebuild markdown & HTML site from project_state.json")
    p_bld.add_argument("--project-dir", type=Path, default=Path("."), help="Project workspace root")

    args = parser.parse_args()
    project_dir = args.project_dir.resolve()

    if args.cmd == "init":
        state_file = project_dir / "00_Acceptance" / "project_state.json"
        if state_file.exists() and not args.overwrite:
            raise SystemExit(f"{state_file} already exists; pass --overwrite to re-initialize.")
        ts = now_iso()
        gates = [dict(g, status="done" if g["id"] == "Gate00" else "pending") for g in DEFAULT_GATES]
        init_media = [{"label": "主参考立绘", "value": args.master_ref}] if args.master_ref else []
        tools_list = parse_kv_list(args.tool, "tool")
        state: dict[str, Any] = {
            "meta": {
                "title": args.title,
                "proportion": args.proportion,
                "shader_tier": args.shader_tier,
                "alignment_mode": args.alignment_mode,
                "physics_tier": args.physics_tier,
                "target_runtime": args.target_runtime,
                "master_ref": args.master_ref,
                "created_at": ts,
                "updated_at": ts,
            },
            "tools": tools_list,
            "gates": gates,
            "criteria": [
                {"text": c.strip(), "status": "pending", "evidence": "", "note": ""}
                for c in args.criteria
                if c.strip()
            ],
            "logs": [
                {
                    "timestamp": ts,
                    "gate": "Gate00",
                    "title": "立项访谈完成，冻结《终版模型总验收契约》与工具链清单",
                    "summary": f"锁定体型比例【{args.proportion}】× 着色工艺档位【{args.shader_tier}】× 还原精度【{args.alignment_mode}】× 交付载体【{args.target_runtime}】，登记 {len(tools_list)} 项工具链路径，共冻结 {len(args.criteria)} 项终版验收条款。",
                    "metrics": [
                        {"label": "体型比例", "value": args.proportion},
                        {"label": "着色档位", "value": args.shader_tier},
                        {"label": "还原精度", "value": args.alignment_mode},
                        {"label": "已登记工具", "value": str(len(tools_list))},
                        {"label": "终验条款数", "value": str(len(args.criteria))},
                    ],
                    "media": init_media,
                    "files": [{"label": "终版总验收契约", "value": "00_Acceptance/FINAL_ACCEPTANCE.md"}],
                }
            ],
        }
        sync_outputs(project_dir, state)
        warn_if_ch3i_active_alongside_cqi(tools_list)
        print(f"[OK] Initialized Final Acceptance Contract & Progress Hub at {project_dir / 'progress_hub' / 'index.html'}")
        return 0

    state = load_state(project_dir)

    if args.cmd == "return-review":
        try:
            register_return(project_dir, state, args.gate, local(project_dir, args.review))
        except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
            raise SystemExit(f"[BLOCKED: review] {exc}")
        reopen(state, args.gate)
        next(g for g in state["gates"] if g["id"] == args.gate)["status"] = "blocked"
        state["logs"].append(dict(gate=args.gate, timestamp=now_iso(), title="独立审查退回",
                                  summary="保留原始意见，逐项复测后重新提交", metrics=[], media=[],
                                  files=[dict(label="审查记录", value=args.review)]))
        sync_outputs(project_dir, state)
        return 0

    if args.cmd == "set-tools":
        incoming = parse_kv_list(args.tool, "tool")
        existing = {t["label"]: t for t in (state.get("tools") or [])}
        order = [t["label"] for t in (state.get("tools") or [])]
        for item in incoming:
            if item["label"] not in existing:
                order.append(item["label"])
            existing[item["label"]] = item
        state["tools"] = [existing[k] for k in order]
        sync_outputs(project_dir, state)
        warn_if_ch3i_active_alongside_cqi(state["tools"])
        print(f"[OK] Updated {len(incoming)} toolchain entries (total={len(state['tools'])}) and refreshed progress_hub/index.html")
        return 0

    if args.cmd == "lock-parts":
        tokens = sorted({p.strip() for p in args.parts if p.strip()})
        try:
            require(len(tokens) == len(args.parts), "Empty/duplicate part family")
            if args.master_ref:
                state["meta"]["master_ref"] = args.master_ref
            ref = local(project_dir, state["meta"]["master_ref"])
            image_info(ref)
            plan = read_unique(local(project_dir, args.details))
            items = validate_plan(plan, tokens, len(state["criteria"]))
            validate_production(plan, len(state["criteria"]))
            portrait, _ = profile(project_dir, plan)
            inv_path = project_dir / INVENTORY
            if inv_path.exists():
                require(args.reason and args.reason.strip(), "Changing a lock requires --reason")
                backup = inv_path.with_name(f"part_inventory.{digest(inv_path)}.json")
                if not backup.exists():
                    backup.write_bytes(inv_path.read_bytes())
            frozen = dict(locked_at=now_iso(), required_parts=tokens, plan=plan,
                          reference_sha256=digest(ref), face_sha256=digest(portrait), reason=args.reason)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise SystemExit(f"[BLOCKED: lock-parts] {exc}")
        reopen(state, "Gate0")
        for item in state["criteria"]:
            item.update(status="pending", evidence="", note="")
        state["required_parts"] = tokens
        atomic_write(inv_path, json.dumps(frozen, indent=2, ensure_ascii=False))
        state.update(inventory_sha256=digest(inv_path), feature_count=len(items))
        sync_outputs(project_dir, state)
        print(f"[OK] Locked {len(tokens)} canonical parts in {inv_path}")
        return 0

    if args.cmd == "log":
        known = {g["id"].lower(): g["id"] for g in state["gates"]}
        if args.gate.lower() not in known:
            raise SystemExit(f"Unknown gate: {args.gate}")
        args.gate = known[args.gate.lower()]
        if args.gate_status == "done":
            try:
                complete(project_dir, state, args)
            except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
                raise SystemExit(f"[BLOCKED: {args.gate}] {exc}")
        if args.gate_status:
            reopen(state, args.gate, include=args.gate_status != "done")
            for g in state["gates"]:
                if g["id"].lower() == args.gate.lower():
                    g["status"] = args.gate_status
                    break
        state["logs"].append(
            {
                "timestamp": now_iso(),
                "gate": args.gate,
                "title": args.title,
                "summary": args.summary,
                "metrics": parse_kv_list(args.metric, "metric"),
                "media": parse_kv_list(args.media, "media"),
                "files": parse_kv_list(args.file, "file"),
            }
        )
        sync_outputs(project_dir, state)
        print(f"[OK] Appended log [{args.gate}] {args.title} and refreshed progress_hub/index.html")
        return 0

    if args.cmd == "check-item":
        target = None
        if args.index is not None:
            if not (1 <= args.index <= len(state["criteria"])):
                raise SystemExit(f"--index {args.index} out of range 1..{len(state['criteria'])}")
            target = state["criteria"][args.index - 1]
        elif args.match:
            hits = [c for c in state["criteria"] if args.match in c["text"]]
            if len(hits) != 1:
                raise SystemExit(f"--match {args.match!r} matched {len(hits)} items; use --index instead.")
            target = hits[0]
        else:
            raise SystemExit("Provide --index or --match")
        if args.status == "pass":
            try:
                check_criterion(project_dir, state, next(i for i, c in enumerate(state["criteria"], 1) if c is target),
                                args.evidence or target["evidence"])
            except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
                raise SystemExit(f"[BLOCKED: check-item] {exc}")
        if any(g["id"] == "Gate6" and g["status"] == "done" for g in state["gates"]):
            reopen(state, "Gate6")
        target["status"] = args.status
        if args.evidence:
            target["evidence"] = args.evidence
        if args.note:
            target["note"] = args.note
        sync_outputs(project_dir, state)
        print(f"[OK] Updated Final Acceptance item -> {args.status}: {target['text']}")
        return 0

    if args.cmd == "build":
        recheck_on_build(project_dir, state)
        sync_outputs(project_dir, state)
        print(f"[OK] Rebuilt FINAL_ACCEPTANCE.md, PROJECT_LOG.md, and progress_hub/index.html")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
