"""Generate visual RAG navigation graphs (Mermaid .md + interactive .html) from file-map.yml.

Run standalone:
  cd rag-service
  uv run python render_map.py

Also invoked automatically by indexer.py whenever a frontend file-map is present.
Outputs into `<file-map directory>/graphs/`:
  - rag-map.md   (Mermaid diagram + inventory table + validation status)
  - rag-map.html (Self-contained interactive SVG graph explorer)
"""

from __future__ import annotations

import html
import json
import math
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv


def _safe_mermaid_id(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw.strip())
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"p_{cleaned}"
    return cleaned


def _safe_mermaid_label(text: str) -> str:
    return text.replace('"', "'").replace("[", "(").replace("]", ")").replace("\n", " ").strip()


def load_normalized_map(file_map_path: Path) -> dict:
    raw_text = file_map_path.read_text(encoding="utf-8")
    data = json.loads(raw_text) if file_map_path.suffix.lower() == ".json" else (yaml.safe_load(raw_text) or {})
    if not isinstance(data, dict):
        raise ValueError(f"Invalid file-map root in {file_map_path}")

    site = str(data.get("site") or data.get("project") or "Website").strip()
    audience = str(data.get("audience") or "").strip()

    raw_groups = data.get("groups") or data.get("stages") or []
    groups: list[dict[str, str]] = []
    group_labels: dict[str, str] = {}
    for g in raw_groups:
        if isinstance(g, dict) and g.get("id"):
            gid = str(g["id"]).strip()
            glabel = str(g.get("label") or gid).strip()
            groups.append({"id": gid, "label": glabel})
            group_labels[gid] = glabel

    pages: list[dict] = []
    for item in data.get("pages") or []:
        if not isinstance(item, dict):
            continue
        raw_url = str(item.get("url") or "").strip()
        if not raw_url:
            continue
        url = raw_url if raw_url.startswith("/") else f"/{raw_url}"
        stem = Path(url).stem
        if stem == "slides":
            stem = Path(url).parent.name or "slides"
        page_id = str(item.get("page_id") or item.get("id") or item.get("report_id") or stem).strip()
        title = str(item.get("title") or page_id).strip()

        raw_group = str(item.get("group") or item.get("stage") or "").strip()
        if not raw_group:
            parts = [p for p in url.split("/") if p]
            raw_group = parts[1] if len(parts) >= 3 and parts[0] == "content" else "other"
        if raw_group not in group_labels:
            glabel = raw_group.replace("-", " ").title()
            groups.append({"id": raw_group, "label": glabel})
            group_labels[raw_group] = glabel

        priority = str(item.get("priority") or "normal").strip().lower()
        if priority not in ("high", "normal", "low"):
            priority = "normal"

        order = int(item["order"]) if item.get("order") is not None else 999
        description = str(item.get("description") or item.get("role") or item.get("summary") or "").strip()
        notes = str(item.get("notes") or item.get("assistant_notes") or "").strip()
        raw_kw = item.get("keywords") or []
        keywords = [str(k).strip() for k in raw_kw if str(k).strip()] if isinstance(raw_kw, list) else []
        raw_rel = item.get("related") or []
        related = [str(r).strip() for r in raw_rel if str(r).strip()] if isinstance(raw_rel, list) else []
        include_in_rag = item.get("include_in_rag", True) is not False

        pages.append(
            {
                "page_id": page_id,
                "url": url,
                "title": title,
                "group": raw_group,
                "group_label": group_labels[raw_group],
                "order": order,
                "priority": priority,
                "description": description,
                "keywords": keywords,
                "related": related,
                "notes": notes,
                "include_in_rag": include_in_rag,
            }
        )

    pages.sort(key=lambda p: (p["order"], p["url"]))
    # Keep only groups that contain at least one page
    used_groups = {p["group"] for p in pages}
    groups = [g for g in groups if g["id"] in used_groups]

    return {
        "site": site,
        "audience": audience,
        "groups": groups,
        "pages": pages,
    }


def validate_map(parsed: dict) -> dict[str, list[str]]:
    pages = parsed["pages"]
    ids = [p["page_id"] for p in pages]
    id_set = set(ids)

    duplicates: list[str] = []
    seen: set[str] = set()
    for pid in ids:
        if pid in seen and pid not in duplicates:
            duplicates.append(pid)
        seen.add(pid)

    broken_links: list[str] = []
    incoming: dict[str, int] = {pid: 0 for pid in ids}
    for p in pages:
        for target in p["related"]:
            if target not in id_set:
                broken_links.append(f"{p['page_id']} -> {target}")
            else:
                incoming[target] = incoming.get(target, 0) + 1

    orphans = [
        p["page_id"]
        for p in pages
        if not p["related"] and incoming.get(p["page_id"], 0) == 0
    ]
    return {
        "duplicates": duplicates,
        "broken_links": broken_links,
        "orphans": orphans,
    }


def build_mermaid_markdown(parsed: dict, issues: dict[str, list[str]]) -> str:
    site = parsed["site"]
    groups = parsed["groups"]
    pages = parsed["pages"]
    by_id = {p["page_id"]: p for p in pages}

    lines: list[str] = [
        f"# {site} — RAG File-Map Graph",
        "",
        "> Auto-generated from `file-map.yml` by `rag-service/render_map.py`. Do not edit manually.",
        ">",
        "> **Legend:** Dark bold box = `priority: high` · Light box = `priority: normal` · Muted box = `priority: low` · Dashed box = `include_in_rag: false` · Arrows = `related` (1-hop RAG graph).",
        "",
        "```mermaid",
        "flowchart LR",
    ]

    for idx, g in enumerate(groups, start=1):
        gid = _safe_mermaid_id(f"G_{idx}_{g['id']}")
        glabel = _safe_mermaid_label(f"{idx}. {g['label']}")
        lines.append(f'  subgraph {gid}["{glabel}"]')
        lines.append("    direction TB")
        for p in [x for x in pages if x["group"] == g["id"]]:
            nid = _safe_mermaid_id(p["page_id"])
            tag = "excluded" if not p["include_in_rag"] else p["priority"]
            order_prefix = f"{p['order']:02d}. " if p["order"] < 999 else ""
            label = _safe_mermaid_label(f"{order_prefix}{p['page_id']} ({tag})")
            cls = "excluded" if not p["include_in_rag"] else p["priority"]
            lines.append(f'    {nid}["{label}"]:::{cls}')
        lines.append("  end")

    lines.append("")
    seen_edges: set[tuple[str, str]] = set()
    for p in pages:
        src = _safe_mermaid_id(p["page_id"])
        for target in p["related"]:
            if target not in by_id or target == p["page_id"]:
                continue
            key = (p["page_id"], target)
            if key in seen_edges:
                continue
            seen_edges.add(key)
            dst = _safe_mermaid_id(target)
            arrow = "-.->" if (not p["include_in_rag"] or not by_id[target]["include_in_rag"]) else "-->"
            lines.append(f"  {src} {arrow} {dst}")

    lines.extend(
        [
            "",
            "  classDef high fill:#2c3e50,stroke:#1a252f,stroke-width:3px,color:#ffffff,font-weight:bold;",
            "  classDef normal fill:#f8f9fa,stroke:#2c3e50,stroke-width:1.5px,color:#212529;",
            "  classDef low fill:#f1f3f5,stroke:#adb5bd,stroke-width:1px,color:#6c757d;",
            "  classDef excluded fill:#ffffff,stroke:#adb5bd,stroke-width:1.5px,stroke-dasharray:5 5,color:#868e96;",
            "```",
            "",
            "## Validation Summary",
            "",
            f"- **Pages:** {len(pages)} ({sum(1 for p in pages if p['include_in_rag'])} included in RAG, {sum(1 for p in pages if not p['include_in_rag'])} excluded)",
            f"- **Groups:** {len(groups)} | **Directed `related` links:** {len(seen_edges)}",
            f"- **Duplicate IDs:** {', '.join(issues['duplicates']) if issues['duplicates'] else 'None'}",
            f"- **Broken `related` links:** {', '.join(issues['broken_links']) if issues['broken_links'] else 'None'}",
            f"- **Orphan pages (0 links):** {', '.join(issues['orphans']) if issues['orphans'] else 'None'}",
            "",
            "## Page Inventory (Reading Order)",
            "",
            "| # | Page ID | Group | Priority | Related | Description |",
            "|---:|---|---|---|---|---|",
        ]
    )

    for p in pages:
        order_str = str(p["order"]) if p["order"] < 999 else "—"
        rel_str = ", ".join(f"`{r}`" for r in p["related"]) if p["related"] else "—"
        desc = p["description"].replace("|", "\\|")
        pri = "excluded" if not p["include_in_rag"] else p["priority"]
        lines.append(
            f"| {order_str} | [`{p['page_id']}`]({p['url']}) | {p['group_label']} | {pri} | {rel_str} | {desc} |"
        )

    lines.append("")
    return "\n".join(lines)


def build_interactive_html(parsed: dict, issues: dict[str, list[str]]) -> str:
    site = html.escape(parsed["site"])
    audience = html.escape(parsed["audience"])
    payload_json = json.dumps(
        {
            "site": parsed["site"],
            "audience": parsed["audience"],
            "groups": parsed["groups"],
            "pages": parsed["pages"],
            "issues": issues,
        },
        ensure_ascii=False,
    ).replace("</script>", "<\\/script>")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{site} — RAG File-Map Explorer</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      color: #212529;
      background: #f8f9fa;
      display: flex;
      flex-direction: column;
      height: 100vh;
    }}
    header {{
      background: #2c3e50;
      color: #ffffff;
      padding: 12px 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      flex-wrap: wrap;
    }}
    header h1 {{ margin: 0; font-size: 16px; font-weight: 600; }}
    header .sub {{ font-size: 12px; color: #ced4da; margin-top: 2px; }}
    .controls {{
      display: flex;
      gap: 8px;
      align-items: center;
      flex-wrap: wrap;
    }}
    input[type="search"], select, button {{
      font-family: inherit;
      font-size: 12.5px;
      padding: 5px 10px;
      border-radius: 5px;
      border: 1px solid rgba(255,255,255,0.28);
      background: rgba(255,255,255,0.12);
      color: #ffffff;
    }}
    input[type="search"]::placeholder {{ color: #ced4da; }}
    input[type="search"] {{ width: 190px; outline: none; }}
    select, button {{ cursor: pointer; }}
    select option {{ color: #212529; background: #ffffff; }}
    button:hover, select:hover {{ background: rgba(255,255,255,0.22); }}
    .toggle-lbl {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-size: 12px;
      color: #e9ecef;
      cursor: pointer;
    }}

    .workspace {{
      flex: 1;
      display: grid;
      grid-template-columns: 1fr 350px;
      min-height: 0;
    }}
    @media (max-width: 920px) {{
      .workspace {{ grid-template-columns: 1fr; grid-template-rows: 1fr auto; }}
      .sidebar {{ border-top: 1px solid #dee2e6; max-height: 40vh; }}
    }}
    .main-col {{
      display: flex;
      flex-direction: column;
      min-height: 0;
      border-right: 1px solid #dee2e6;
    }}
    .canvas-wrap {{
      flex: 1;
      overflow: auto;
      background: #ffffff;
      padding: 14px;
    }}
    svg {{ display: block; }}

    .group-bg {{ fill: #f8f9fa; stroke: #dee2e6; stroke-width: 1; rx: 8; }}
    .group-title {{
      font-size: 10.5px;
      font-weight: 700;
      fill: #6c757d;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    .edge {{
      fill: none;
      stroke: #adb5bd;
      stroke-width: 1.4;
      opacity: 0.16;
      transition: opacity 0.15s ease, stroke 0.15s ease, stroke-width 0.15s ease;
    }}
    .edge.show-all {{ opacity: 0.45; }}
    .edge.dashed {{ stroke-dasharray: 5 4; }}
    .edge.dim {{ opacity: 0.05; }}
    .edge.active {{ stroke: #2c3e50; stroke-width: 2.4; opacity: 0.95; }}

    .node {{ cursor: pointer; transition: opacity 0.15s ease; }}
    .node.dim {{ opacity: 0.22; }}
    .node rect {{ rx: 7; transition: stroke-width 0.12s ease; }}
    .node.priority-high rect {{ fill: #2c3e50; stroke: #1a252f; stroke-width: 2.2; }}
    .node.priority-high text {{ fill: #ffffff; }}
    .node.priority-high .node-meta {{ fill: #ced4da; }}

    .node.priority-normal rect {{ fill: #ffffff; stroke: #2c3e50; stroke-width: 1.4; }}
    .node.priority-normal text {{ fill: #212529; }}
    .node.priority-normal .node-meta {{ fill: #6c757d; }}

    .node.priority-low rect {{ fill: #f8f9fa; stroke: #adb5bd; stroke-width: 1.2; }}
    .node.priority-low text {{ fill: #495057; }}
    .node.priority-low .node-meta {{ fill: #868e96; }}

    .node.excluded rect {{
      fill: #ffffff;
      stroke: #adb5bd;
      stroke-width: 1.5;
      stroke-dasharray: 5 4;
    }}
    .node.excluded text {{ fill: #868e96; }}

    .node.selected rect {{
      stroke: #0d6efd;
      stroke-width: 3;
      filter: drop-shadow(0 3px 8px rgba(44, 62, 80, 0.22));
    }}
    .node-title {{ font-size: 12px; font-weight: 600; }}
    .node-meta {{ font-size: 10.5px; }}

    .legend {{
      display: flex;
      gap: 14px;
      flex-wrap: wrap;
      padding: 9px 16px;
      border-top: 1px solid #dee2e6;
      background: #f8f9fa;
      font-size: 11.5px;
      color: #495057;
    }}
    .legend-item {{ display: inline-flex; align-items: center; gap: 6px; }}
    .swatch {{ width: 13px; height: 13px; border-radius: 3px; display: inline-block; }}

    .sidebar {{
      background: #ffffff;
      padding: 18px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .empty-hint {{ color: #6c757d; font-size: 13px; line-height: 1.55; margin-top: 12px; }}
    .stats-box {{
      background: #f8f9fa;
      border: 1px solid #e9ecef;
      border-radius: 6px;
      padding: 10px 12px;
      font-size: 12px;
      color: #495057;
      line-height: 1.55;
    }}
    .badge-row {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .badge {{
      font-size: 11px;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 4px;
      background: #e9ecef;
      color: #212529;
    }}
    .badge.high {{ background: #2c3e50; color: #ffffff; }}
    .badge.excluded {{ background: #fff5f5; color: #842029; border: 1px dashed #f5c2c7; }}
    .card-title {{ margin: 0; font-size: 15.5px; color: #212529; line-height: 1.3; }}
    .card-url {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11px;
      color: #495057;
      background: #f8f9fa;
      padding: 5px 8px;
      border-radius: 4px;
      border: 1px solid #e9ecef;
      word-break: break-all;
    }}
    .open-link {{
      color: #2c3e50;
      font-family: inherit;
      font-weight: 600;
      white-space: nowrap;
      text-decoration: underline;
    }}
    .field-label {{
      font-size: 10.5px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: #6c757d;
      margin-bottom: 4px;
    }}
    .field-val {{ font-size: 13px; line-height: 1.5; color: #212529; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 5px; }}
    .chip {{
      font-size: 11.5px;
      padding: 2px 8px;
      border-radius: 4px;
      background: #f8f9fa;
      border: 1px solid #dee2e6;
      color: #2c3e50;
    }}
    .chip.clickable {{ cursor: pointer; }}
    .chip.clickable:hover {{ background: #e9ecef; }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>{site} — RAG File-Map Explorer</h1>
      <div class="sub">{audience + " · " if audience else ""}Auto-generated from <code>file-map.yml</code> · Click any node to isolate its 1-hop related links</div>
    </div>
    <div class="controls">
      <input type="search" id="searchBox" placeholder="Search id, keyword, title..." />
      <select id="groupFilter"><option value="all">All groups</option></select>
      <select id="priorityFilter">
        <option value="all">All priorities</option>
        <option value="high">High priority</option>
        <option value="normal">Normal priority</option>
        <option value="low">Low priority</option>
      </select>
      <label class="toggle-lbl">
        <input type="checkbox" id="showAllEdges" />
        <span>All arrows</span>
      </label>
      <button id="resetBtn" type="button">Reset</button>
    </div>
  </header>

  <div class="workspace">
    <div class="main-col">
      <div class="canvas-wrap">
        <svg id="graph" aria-label="Interactive RAG file-map graph">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#adb5bd" />
            </marker>
            <marker id="arrow-active" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#2c3e50" />
            </marker>
          </defs>
          <g id="groupsLayer"></g>
          <g id="edgesLayer"></g>
          <g id="nodesLayer"></g>
        </svg>
      </div>
      <div class="legend">
        <span class="legend-item"><span class="swatch" style="background:#2c3e50;border:2px solid #1a252f;"></span> Priority: High</span>
        <span class="legend-item"><span class="swatch" style="background:#fff;border:1.4px solid #2c3e50;"></span> Priority: Normal</span>
        <span class="legend-item"><span class="swatch" style="background:#f8f9fa;border:1.2px solid #adb5bd;"></span> Priority: Low</span>
        <span class="legend-item"><span class="swatch" style="background:#fff;border:1.5px dashed #adb5bd;"></span> Excluded</span>
        <span class="legend-item">→ Arrows = <code>related</code> (1-hop RAG graph)</span>
      </div>
    </div>

    <aside class="sidebar" id="sidebar"></aside>
  </div>

  <script>
    const DATA = {payload_json};
    const GROUPS = DATA.groups;
    const PAGES = DATA.pages;
    const byId = Object.fromEntries(PAGES.map(p => [p.page_id, p]));
    const NS = "http://www.w3.org/2000/svg";

    // Dynamic grid layout: up to 4 group columns per row so any site size stays readable
    const COLS = Math.min(4, Math.max(1, GROUPS.length));
    const NODE_W = 210;
    const NODE_H = 54;
    const NODE_GAP = 12;
    const PAD_X = 16;
    const PAD_TOP = 38;
    const PAD_BOT = 16;
    const COL_W = NODE_W + PAD_X * 2;
    const COL_GAP = 28;
    const ROW_GAP = 28;
    const MARGIN = 16;

    const groupPages = Object.fromEntries(GROUPS.map(g => [g.id, []]));
    PAGES.forEach(p => {{ if (groupPages[p.group]) groupPages[p.group].push(p); }});

    const numRows = Math.ceil(GROUPS.length / COLS);
    const rowHeights = [];
    for (let r = 0; r < numRows; r++) {{
      let maxCount = 1;
      for (let c = 0; c < COLS; c++) {{
        const gi = r * COLS + c;
        if (gi < GROUPS.length) {{
          maxCount = Math.max(maxCount, groupPages[GROUPS[gi].id].length);
        }}
      }}
      rowHeights.push(PAD_TOP + maxCount * NODE_H + Math.max(0, maxCount - 1) * NODE_GAP + PAD_BOT);
    }}

    const groupBoxes = [];
    const nodePos = {{}};
    let yCursor = MARGIN;
    for (let r = 0; r < numRows; r++) {{
      const rh = rowHeights[r];
      for (let c = 0; c < COLS; c++) {{
        const gi = r * COLS + c;
        if (gi >= GROUPS.length) break;
        const g = GROUPS[gi];
        const gx = MARGIN + c * (COL_W + COL_GAP);
        groupBoxes.push({{ ...g, idx: gi + 1, x: gx, y: yCursor, w: COL_W, h: rh }});
        groupPages[g.id].forEach((p, pi) => {{
          nodePos[p.page_id] = {{
            x: gx + PAD_X,
            y: yCursor + PAD_TOP + pi * (NODE_H + NODE_GAP)
          }};
        }});
      }}
      yCursor += rh + ROW_GAP;
    }}

    const svgW = MARGIN * 2 + COLS * COL_W + Math.max(0, COLS - 1) * COL_GAP;
    const svgH = yCursor - ROW_GAP + MARGIN;

    const svg = document.getElementById("graph");
    svg.setAttribute("width", svgW);
    svg.setAttribute("height", svgH);
    svg.setAttribute("viewBox", `0 0 ${{svgW}} ${{svgH}}`);

    const groupsLayer = document.getElementById("groupsLayer");
    const edgesLayer = document.getElementById("edgesLayer");
    const nodesLayer = document.getElementById("nodesLayer");
    const sidebar = document.getElementById("sidebar");
    const searchBox = document.getElementById("searchBox");
    const groupFilter = document.getElementById("groupFilter");
    const priorityFilter = document.getElementById("priorityFilter");
    const showAllEdges = document.getElementById("showAllEdges");

    GROUPS.forEach((g, i) => {{
      const opt = document.createElement("option");
      opt.value = g.id;
      opt.textContent = `${{i + 1}}. ${{g.label}}`;
      groupFilter.appendChild(opt);
    }});

    let selectedId = null;

    function el(tag, attrs = {{}}) {{
      const n = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
      return n;
    }}

    function esc(s) {{
      return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }}

    function trunc(s, max) {{
      return s.length > max ? s.slice(0, max - 1) + "…" : s;
    }}

    function getNeighbors(id) {{
      const set = new Set([id]);
      const src = byId[id];
      if (src) src.related.forEach(r => {{ if (byId[r]) set.add(r); }});
      PAGES.forEach(p => {{ if (p.related.includes(id)) set.add(p.page_id); }});
      return set;
    }}

    function matchesSearch(p, q) {{
      if (!q) return true;
      const hay = [p.page_id, p.title, p.description, p.notes, ...(p.keywords || [])].join(" ").toLowerCase();
      return hay.includes(q);
    }}

    function render() {{
      groupsLayer.innerHTML = "";
      edgesLayer.innerHTML = "";
      nodesLayer.innerHTML = "";

      const q = searchBox.value.trim().toLowerCase();
      const gf = groupFilter.value;
      const pf = priorityFilter.value;
      const activeSet = selectedId ? getNeighbors(selectedId) : null;
      const showAll = showAllEdges.checked;

      groupBoxes.forEach(g => {{
        groupsLayer.appendChild(el("rect", {{ class: "group-bg", x: g.x, y: g.y, width: g.w, height: g.h }}));
        const t = el("text", {{ class: "group-title", x: g.x + 12, y: g.y + 22 }});
        t.textContent = trunc(`${{g.idx}}. ${{g.label}}`, 32);
        groupsLayer.appendChild(t);
      }});

      PAGES.forEach(src => {{
        const p1 = nodePos[src.page_id];
        if (!p1) return;
        src.related.forEach(tid => {{
          const dst = byId[tid];
          const p2 = nodePos[tid];
          if (!dst || !p2 || tid === src.page_id) return;

          const isActive = selectedId && (src.page_id === selectedId || dst.page_id === selectedId);
          const isDim = selectedId && !isActive;

          const cx1 = p1.x + NODE_W / 2;
          const cy1 = p1.y + NODE_H / 2;
          const cx2 = p2.x + NODE_W / 2;
          const cy2 = p2.y + NODE_H / 2;
          const dx = cx2 - cx1;
          const dy = cy2 - cy1;

          let x1, y1, x2, y2, mx, my;
          if (Math.abs(dx) >= Math.abs(dy)) {{
            x1 = dx >= 0 ? p1.x + NODE_W : p1.x;
            y1 = cy1;
            x2 = dx >= 0 ? p2.x : p2.x + NODE_W;
            y2 = cy2;
            mx = (x1 + x2) / 2;
            my = (y1 + y2) / 2 - (Math.abs(dy) < 20 ? 18 : 0);
          }} else {{
            x1 = cx1;
            y1 = dy >= 0 ? p1.y + NODE_H : p1.y;
            x2 = cx2;
            y2 = dy >= 0 ? p2.y : p2.y + NODE_H;
            mx = (x1 + x2) / 2 + (Math.abs(dx) < 20 ? 22 : 0);
            my = (y1 + y2) / 2;
          }}

          const d = `M ${{x1}} ${{y1}} Q ${{mx}} ${{my}}, ${{x2}} ${{y2}}`;
          const cls = ["edge"];
          if (showAll && !selectedId) cls.push("show-all");
          if (!src.include_in_rag || !dst.include_in_rag) cls.push("dashed");
          if (isActive) cls.push("active");
          if (isDim) cls.push("dim");

          edgesLayer.appendChild(el("path", {{
            d,
            class: cls.join(" "),
            "marker-end": isActive ? "url(#arrow-active)" : "url(#arrow)"
          }}));
        }});
      }});

      PAGES.forEach(p => {{
        const pos = nodePos[p.page_id];
        if (!pos) return;
        const ok =
          (gf === "all" || p.group === gf) &&
          (pf === "all" || p.priority === pf) &&
          matchesSearch(p, q);
        const isDim = !ok || (activeSet && !activeSet.has(p.page_id));

        const cls = ["node", `priority-${{p.priority}}`];
        if (!p.include_in_rag) cls.push("excluded");
        if (p.page_id === selectedId) cls.push("selected");
        if (isDim) cls.push("dim");

        const g = el("g", {{ class: cls.join(" "), transform: `translate(${{pos.x}}, ${{pos.y}})` }});
        g.appendChild(el("rect", {{ width: NODE_W, height: NODE_H }}));

        const title = el("text", {{ class: "node-title", x: 10, y: 22 }});
        const ord = p.order < 999 ? `${{String(p.order).padStart(2, "0")}}. ` : "";
        title.textContent = trunc(`${{ord}}${{p.title}}`, 28);
        g.appendChild(title);

        const meta = el("text", {{ class: "node-meta", x: 10, y: 40 }});
        meta.textContent = p.include_in_rag
          ? `${{p.page_id}} · ${{p.priority}} · ${{p.related.length}} links`
          : `${{p.page_id}} · excluded`;
        g.appendChild(meta);

        g.addEventListener("click", () => {{
          selectedId = selectedId === p.page_id ? null : p.page_id;
          render();
          renderSidebar();
        }});
        nodesLayer.appendChild(g);
      }});
    }}

    function renderSidebar() {{
      if (!selectedId) {{
        const incCount = PAGES.filter(p => p.include_in_rag).length;
        const linkCount = PAGES.reduce((a, p) => a + p.related.length, 0);
        const issues = DATA.issues || {{}};
        const warnCount = (issues.broken_links || []).length + (issues.duplicates || []).length;
        sidebar.innerHTML = `
          <div class="empty-hint">
            <strong>Click any page node</strong> to isolate its 1-hop <code>related</code> links and inspect the metadata read by the RAG assistant.
          </div>
          <div class="stats-box">
            <strong>Map Summary</strong><br/>
            Pages: ${{PAGES.length}} (${{incCount}} indexed)<br/>
            Groups: ${{GROUPS.length}}<br/>
            Directed links: ${{linkCount}}<br/>
            Validation issues: ${{warnCount === 0 ? "0 (clean)" : warnCount}}
          </div>`;
        return;
      }}
      const p = byId[selectedId];
      const incoming = PAGES.filter(x => x.related.includes(p.page_id)).map(x => x.page_id);
      sidebar.innerHTML = `
        <div class="badge-row">
          <span class="badge ${{p.priority === "high" ? "high" : ""}}">priority: ${{esc(p.priority)}}</span>
          <span class="badge">order: #${{p.order}}</span>
          <span class="badge">${{esc(p.group_label)}}</span>
          ${{!p.include_in_rag ? '<span class="badge excluded">excluded from RAG</span>' : ""}}
        </div>
        <h2 class="card-title">${{esc(p.title)}}</h2>
        <div class="card-url">
          <span>${{esc(p.url)}}</span>
          <a class="open-link" href="${{esc(p.url)}}" target="_blank" rel="noopener">Open ↗</a>
        </div>
        <div>
          <div class="field-label">Description</div>
          <div class="field-val">${{esc(p.description || "—")}}</div>
        </div>
        ${{p.keywords && p.keywords.length ? `
          <div>
            <div class="field-label">Keywords (Search Boost)</div>
            <div class="chips">${{p.keywords.map(k => `<span class="chip">${{esc(k)}}</span>`).join("")}}</div>
          </div>` : ""}}
        <div>
          <div class="field-label">Related Outgoing (→)</div>
          <div class="chips">${{
            p.related.length
              ? p.related.map(r => `<span class="chip clickable" data-jump="${{esc(r)}}">${{esc(r)}}</span>`).join("")
              : '<span class="field-val" style="color:#6c757d;">None</span>'
          }}</div>
        </div>
        <div>
          <div class="field-label">Referenced By (←)</div>
          <div class="chips">${{
            incoming.length
              ? incoming.map(r => `<span class="chip clickable" data-jump="${{esc(r)}}">${{esc(r)}}</span>`).join("")
              : '<span class="field-val" style="color:#6c757d;">None</span>'
          }}</div>
        </div>
        ${{p.notes ? `<div><div class="field-label">Notes &amp; Caveats for AI</div><div class="field-val">${{esc(p.notes)}}</div></div>` : ""}}
      `;
      sidebar.querySelectorAll("[data-jump]").forEach(chip => {{
        chip.addEventListener("click", () => {{
          const target = chip.getAttribute("data-jump");
          if (byId[target]) {{
            selectedId = target;
            render();
            renderSidebar();
          }}
        }});
      }});
    }}

    searchBox.addEventListener("input", render);
    groupFilter.addEventListener("change", render);
    priorityFilter.addEventListener("change", render);
    showAllEdges.addEventListener("change", render);
    document.getElementById("resetBtn").addEventListener("click", () => {{
      selectedId = null;
      searchBox.value = "";
      groupFilter.value = "all";
      priorityFilter.value = "all";
      showAllEdges.checked = false;
      render();
      renderSidebar();
    }});

    render();
    renderSidebar();
  </script>
</body>
</html>
"""


def generate_graphs(file_map_path: Path, out_dir: Path | None = None) -> tuple[Path, Path, dict[str, list[str]]]:
    parsed = load_normalized_map(file_map_path)
    issues = validate_map(parsed)

    target_dir = out_dir if out_dir is not None else (file_map_path.parent / "graphs")
    target_dir.mkdir(parents=True, exist_ok=True)

    md_path = target_dir / "rag-map.md"
    html_path = target_dir / "rag-map.html"

    md_path.write_text(build_mermaid_markdown(parsed, issues), encoding="utf-8")
    html_path.write_text(build_interactive_html(parsed, issues), encoding="utf-8")
    return md_path, html_path, issues


def main() -> None:
    service_dir = Path(__file__).resolve().parent
    load_dotenv(service_dir / ".env")
    raw_file_map = os.getenv("FRONTEND_FILE_MAP", "../_frontend-1/file-map.yml").strip()
    file_map_path = (service_dir / raw_file_map).resolve()
    if not file_map_path.exists():
        raise SystemExit(f"File map not found: {file_map_path}")

    md_path, html_path, issues = generate_graphs(file_map_path)
    print(f"Generated Mermaid graph:     {md_path}")
    print(f"Generated interactive graph: {html_path}")
    if issues["duplicates"]:
        print(f"  [Warn] Duplicate page_ids: {', '.join(issues['duplicates'])}")
    if issues["broken_links"]:
        print(f"  [Warn] Broken related links: {', '.join(issues['broken_links'])}")
    if issues["orphans"]:
        print(f"  [Info] Orphan pages (0 links): {', '.join(issues['orphans'])}")


if __name__ == "__main__":
    main()
