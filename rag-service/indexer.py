"""Build/update the hybrid SQLite RAG index (FTS5 BM25 + dense embeddings).

Sources indexed:
  1. Rendered HTML pages in _frontend-1/_site/content/ (24 real pages; redirect stubs
     and RevealJS speaker-view.html are automatically skipped).
     - Narrative prose + Markdown-formatted tables -> chunk_type = "content"
     - Collapsed R code blocks (div.sourceCode)    -> chunk_type = "code"
  2. Curated Markdown files in rag-service/knowledge/*.md -> chunk_type = "content"
  3. Core R pipeline scripts (manipulation/1-ferry.R, manipulation/2-ellis.R, flow.R)
     -> chunk_type = "code"

Usage:
  uv run python indexer.py            # Incremental build with embeddings
  uv run python indexer.py --dry-run  # Parse & chunk only (no API calls)
  uv run python indexer.py --rebuild  # Drop existing index and rebuild from scratch
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml
from bs4 import BeautifulSoup, NavigableString, Tag
from dotenv import load_dotenv

REPO_GITHUB_BLOB = "https://github.com/RG-FIDES/absent-from-chronic/blob/main"

# Core pipeline scripts indexed as chunk_type="code" so the assistant can explain
# data engineering and orchestration details in addition to per-report R chunks.
CORE_R_SCRIPTS = [
    ("manipulation/1-ferry.R", "Pipeline Code: 1-ferry.R (Raw SPSS Import)"),
    ("manipulation/2-ellis.R", "Pipeline Code: 2-ellis.R (Harmonization & Recoding)"),
    ("flow.R", "Pipeline Code: flow.R (Workflow Orchestrator)"),
]

MAX_CHUNK_CHARS = 2800
OVERLAP_CHARS = 350
MIN_CHUNK_CHARS = 80


@dataclass
class RawChunk:
    chunk_type: str  # "content" or "code"
    url: str
    anchor: str
    page_title: str
    section_title: str
    report_id: str
    text: str

    @property
    def sha256(self) -> str:
        payload = f"{self.chunk_type}|{self.url}|{self.anchor}|{self.section_title}|{self.text}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class PageRecord:
    url: str
    title: str
    report_id: str  # canonical page_id (stored in report_id column for backward compatibility)
    summary: str    # description / role
    stage: str = "other"          # group id
    stage_label: str = "Other"    # group label
    reading_order: int = 999
    priority: str = "normal"      # high | normal | low
    keywords: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    assistant_notes: str = ""     # notes / caveats


def load_file_map(file_map_path: Path | None) -> tuple[dict[str, str], dict[str, dict], dict[str, str]]:
    """Load optional YAML or JSON frontend file-map manifest (v1 or v2 schema).

    Returns (group_labels, entries_by_url, map_meta). Falls back to empty dicts if missing.
    """
    if file_map_path is None or not file_map_path.exists():
        return {}, {}, {}

    raw_text = file_map_path.read_text(encoding="utf-8")
    suffix = file_map_path.suffix.lower()
    if suffix == ".json":
        data = json.loads(raw_text)
    else:
        data = yaml.safe_load(raw_text) or {}

    if not isinstance(data, dict):
        raise ValueError(f"Invalid file-map root in {file_map_path}: expected a mapping.")

    map_meta = {
        "site": str(data.get("site") or data.get("project") or "").strip(),
        "audience": str(data.get("audience") or "").strip(),
    }

    group_labels: dict[str, str] = {}
    for grp in (data.get("groups") or data.get("stages") or []):
        if isinstance(grp, dict) and grp.get("id"):
            gid = str(grp["id"]).strip()
            group_labels[gid] = str(grp.get("label") or gid).strip()

    entries_by_url: dict[str, dict] = {}
    for item in data.get("pages") or []:
        if not isinstance(item, dict):
            continue
        raw_url = str(item.get("url") or "").strip()
        if not raw_url:
            continue
        norm_url = raw_url if raw_url.startswith("/") else f"/{raw_url}"
        entries_by_url[norm_url] = item

    return group_labels, entries_by_url, map_meta


def clean_ws(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def derive_report_id(rel_path: str) -> str:
    stem = Path(rel_path).stem
    if stem == "slides":
        return "minding-the-agents"
    return stem


def table_to_markdown(table: Tag) -> str:
    """Convert an HTML table into compact Markdown preserving headers and values."""
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [
            clean_ws(cell.get_text(" ", strip=True)).replace("|", "/")
            for cell in tr.find_all(["th", "td"])
        ]
        if any(cells):
            rows.append(cells)

    if not rows:
        return ""

    # Cap pathological giant tables to keep chunk sizes bounded
    max_rows = 80
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    col_count = max(len(r) for r in rows)
    norm_rows = [r + [""] * (col_count - len(r)) for r in rows]

    header = norm_rows[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * col_count) + " |",
    ]
    for row in norm_rows[1:]:
        lines.append("| " + " | ".join(row) + " |")
    if truncated:
        lines.append("*(table truncated for index compactness)*")

    caption = table.find("caption")
    prefix = f"**Table: {clean_ws(caption.get_text(' ', strip=True))}**\n" if caption else ""
    return prefix + "\n".join(lines)


def split_long_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    text = clean_ws(text)
    if len(text) <= max_chars:
        return [text] if len(text) >= MIN_CHUNK_CHARS else []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            start = 0
            while start < len(para):
                piece = para[start : start + max_chars].strip()
                if len(piece) >= MIN_CHUNK_CHARS:
                    chunks.append(piece)
                if start + max_chars >= len(para):
                    break
                start += max_chars - overlap
            continue

        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if len(current) >= MIN_CHUNK_CHARS:
                chunks.append(current.strip())
            tail = current[-overlap:].strip() if overlap and len(current) > overlap else ""
            current = f"{tail}\n\n{para}".strip() if tail else para

    if len(current) >= MIN_CHUNK_CHARS:
        chunks.append(current.strip())
    return chunks


def extract_revealjs_slides(soup: BeautifulSoup, url: str, page_title: str, report_id: str) -> tuple[PageRecord, list[RawChunk]]:
    chunks: list[RawChunk] = []
    slides_root = soup.select_one("div.slides") or soup.body
    if slides_root is None:
        return PageRecord(url, page_title, report_id, page_title), []

    sections = slides_root.find_all("section")
    summary_parts: list[str] = []
    for sec in sections:
        # Skip outer wrapper sections that only contain nested slide sections
        if sec.find("section"):
            continue
        sec_id = sec.get("id") or ""
        heading_tag = sec.find(["h1", "h2", "h3"])
        sec_title = clean_ws(heading_tag.get_text(" ", strip=True)) if heading_tag else page_title
        for bad in sec.find_all(["script", "style", "svg", "noscript"]):
            bad.decompose()
        txt = clean_ws(sec.get_text("\n", strip=True))
        if len(txt) < MIN_CHUNK_CHARS:
            continue
        if len(summary_parts) < 2:
            summary_parts.append(sec_title)
        for piece in split_long_text(txt):
            chunks.append(
                RawChunk(
                    chunk_type="content",
                    url=url,
                    anchor=sec_id,
                    page_title=page_title,
                    section_title=sec_title,
                    report_id=report_id,
                    text=piece,
                )
            )
    summary = f"RevealJS talk deck: {page_title}. Topics: {', '.join(summary_parts)}"
    return PageRecord(url, page_title, report_id, summary[:280]), chunks


def parse_html_page(html_path: Path, site_content_dir: Path) -> tuple[PageRecord | None, list[RawChunk]]:
    rel = html_path.relative_to(site_content_dir).as_posix()
    if "slides_files/" in rel or rel.endswith("speaker-view.html"):
        return None, []

    raw = html_path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(raw, "lxml")

    # Skip true meta-refresh redirect stubs (check real <meta> tag, not prose mentions)
    if soup.find("meta", attrs={"http-equiv": re.compile(r"^refresh$", re.I)}) is not None:
        return None, []

    url = f"/content/{rel}"
    report_id = derive_report_id(rel)

    title_el = soup.select_one("h1.title") or soup.find("title")
    page_title = clean_ws(title_el.get_text(" ", strip=True)) if title_el else report_id
    page_title = re.sub(r"^Absent from Chronic\s*[-–|]\s*", "", page_title).strip() or report_id

    if soup.select_one("div.reveal div.slides"):
        return extract_revealjs_slides(soup, url, page_title, report_id)

    main = soup.select_one("main#quarto-document-content") or soup.find("main") or soup.body
    if main is None:
        return None, []

    # Strip non-content elements and giant embedded images
    for bad in main.find_all(["script", "style", "noscript", "svg", "img", "nav"]):
        bad.decompose()

    # Extract code blocks separately before extracting narrative content
    code_chunks: list[RawChunk] = []
    for code_div in list(main.select("div.sourceCode, pre.sourceCode")):
        # Find nearest parent section heading/anchor for attribution
        parent_sec = code_div.find_parent("section")
        anchor = (parent_sec.get("id") or "") if parent_sec else ""
        sec_heading = parent_sec.find(["h1", "h2", "h3", "h4"]) if parent_sec else None
        sec_title = (
            clean_ws(sec_heading.get_text(" ", strip=True))
            if sec_heading
            else page_title
        )
        code_text = code_div.get_text("\n", strip=False).strip()
        if len(code_text) >= 60:
            for piece in split_long_text(code_text, max_chars=2400, overlap=250):
                code_chunks.append(
                    RawChunk(
                        chunk_type="code",
                        url=url,
                        anchor=anchor,
                        page_title=page_title,
                        section_title=f"{sec_title} [R code]",
                        report_id=report_id,
                        text=piece,
                    )
                )
        code_div.decompose()

    # Walk content elements in reading order, grouping by h1/h2/h3 sections
    content_chunks: list[RawChunk] = []
    current_sec_title = page_title
    current_anchor = ""
    buf: list[str] = []
    first_para = ""

    def flush_section() -> None:
        nonlocal buf, first_para
        joined = clean_ws("\n\n".join(buf))
        buf = []
        if len(joined) < MIN_CHUNK_CHARS:
            return
        # Skip boilerplate R sessionInfo() sections so sources stay substantive
        if (
            current_sec_title.strip().lower() in ("session", "session info", "session information")
            or current_anchor.strip().lower() in ("session", "session-info")
        ):
            return
        if not first_para:
            first_para = joined.replace("\n", " ")[:240]
        for piece in split_long_text(joined):
            content_chunks.append(
                RawChunk(
                    chunk_type="content",
                    url=url,
                    anchor=current_anchor,
                    page_title=page_title,
                    section_title=current_sec_title,
                    report_id=report_id,
                    text=piece,
                )
            )

    def walk(node: Tag) -> None:
        nonlocal current_sec_title, current_anchor
        for child in node.children:
            if isinstance(child, NavigableString):
                continue
            if not isinstance(child, Tag):
                continue

            name = child.name.lower()
            classes = set(child.get("class") or [])
            if "cell-code" in classes or "code-copy-button" in classes:
                continue

            if name in ("h1", "h2", "h3"):
                flush_section()
                heading_txt = clean_ws(child.get_text(" ", strip=True))
                if heading_txt:
                    current_sec_title = heading_txt
                parent_sec = child.find_parent("section")
                current_anchor = (
                    child.get("id")
                    or (parent_sec.get("id") if parent_sec else "")
                    or ""
                )
                buf.append(f"## {current_sec_title}")
            elif name == "table":
                md_tbl = table_to_markdown(child)
                if md_tbl:
                    buf.append(md_tbl)
            elif name in ("p", "li", "pre", "blockquote", "h4", "h5"):
                txt = clean_ws(child.get_text(" ", strip=True))
                if txt:
                    buf.append(txt)
            elif name in ("ul", "ol"):
                items = [
                    "- " + clean_ws(li.get_text(" ", strip=True))
                    for li in child.find_all("li", recursive=False)
                ]
                items = [it for it in items if len(it) > 2]
                if items:
                    buf.append("\n".join(items))
            else:
                walk(child)

    walk(main)
    flush_section()

    subtitle_el = soup.select_one("p.subtitle")
    subtitle = clean_ws(subtitle_el.get_text(" ", strip=True)) if subtitle_el else ""
    summary = subtitle or first_para or page_title
    page_rec = PageRecord(url=url, title=page_title, report_id=report_id, summary=summary[:280])
    return page_rec, content_chunks + code_chunks


def parse_knowledge_md(knowledge_dir: Path) -> list[RawChunk]:
    chunks: list[RawChunk] = []
    if not knowledge_dir.exists():
        return chunks

    for md_path in sorted(knowledge_dir.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8", errors="ignore").strip()
        if not raw:
            continue
        sections = re.split(r"(?m)^(?=##\s+)", raw)
        for sec in sections:
            sec = sec.strip()
            if len(sec) < MIN_CHUNK_CHARS:
                continue
            first_line = sec.splitlines()[0].lstrip("#").strip()
            for piece in split_long_text(sec):
                chunks.append(
                    RawChunk(
                        chunk_type="content",
                        url="https://github.com/RG-FIDES/absent-from-chronic",
                        anchor="",
                        page_title=f"Project Knowledge: {md_path.stem}",
                        section_title=first_line,
                        report_id="project-knowledge",
                        text=piece,
                    )
                )
    return chunks


def parse_core_r_scripts(repo_root: Path) -> list[RawChunk]:
    chunks: list[RawChunk] = []
    for rel_path, title in CORE_R_SCRIPTS:
        full_path = repo_root / rel_path
        if not full_path.exists():
            continue
        raw = full_path.read_text(encoding="utf-8", errors="ignore")
        # Split along `# ---- section-name ----` chunk headers common in this repo
        sections = re.split(r"(?m)^(?=#\s*-{3,}\s+)", raw)
        for sec in sections:
            sec = sec.strip()
            if len(sec) < MIN_CHUNK_CHARS:
                continue
            header_line = sec.splitlines()[0].lstrip("#- ").rstrip("- ").strip()
            sec_title = header_line[:80] if header_line else rel_path
            for piece in split_long_text(sec, max_chars=2400, overlap=250):
                chunks.append(
                    RawChunk(
                        chunk_type="code",
                        url=f"{REPO_GITHUB_BLOB}/{rel_path}",
                        anchor="",
                        page_title=title,
                        section_title=sec_title,
                        report_id=Path(rel_path).stem,
                        text=piece,
                    )
                )
    return chunks


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS embedding_cache (
            sha256 TEXT NOT NULL,
            embed_model TEXT NOT NULL,
            embedding BLOB NOT NULL,
            PRIMARY KEY (sha256, embed_model)
        );

        CREATE TABLE IF NOT EXISTS pages (
            url TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            report_id TEXT NOT NULL,
            summary TEXT NOT NULL,
            stage TEXT NOT NULL DEFAULT 'other',
            stage_label TEXT NOT NULL DEFAULT 'Other',
            reading_order INTEGER NOT NULL DEFAULT 999,
            priority TEXT NOT NULL DEFAULT 'normal',
            keywords_json TEXT NOT NULL DEFAULT '[]',
            related_json TEXT NOT NULL DEFAULT '[]',
            assistant_notes TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sha256 TEXT NOT NULL UNIQUE,
            chunk_type TEXT NOT NULL,
            url TEXT NOT NULL,
            anchor TEXT NOT NULL,
            page_title TEXT NOT NULL,
            section_title TEXT NOT NULL,
            report_id TEXT NOT NULL,
            text TEXT NOT NULL,
            embedding BLOB NOT NULL
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            page_title,
            section_title,
            report_id,
            text,
            content='chunks',
            content_rowid='id',
            tokenize='unicode61'
        );
        """
    )
    # Migrate older SQLite databases in-place without losing embedding_cache
    existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(pages)")}
    migrations = [
        ("stage", "TEXT NOT NULL DEFAULT 'other'"),
        ("stage_label", "TEXT NOT NULL DEFAULT 'Other'"),
        ("reading_order", "INTEGER NOT NULL DEFAULT 999"),
        ("priority", "TEXT NOT NULL DEFAULT 'normal'"),
        ("keywords_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("related_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("assistant_notes", "TEXT NOT NULL DEFAULT ''"),
    ]
    for col_name, col_def in migrations:
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE pages ADD COLUMN {col_name} {col_def}")
    conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build hybrid RAG SQLite index.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and chunk without calling embedding API.")
    parser.add_argument("--rebuild", action="store_true", help="Drop cached embeddings and rebuild from scratch.")
    parser.add_argument(
        "--content-only",
        action="store_true",
        help="Index narrative, tables, and project-profile only (skip R code chunks for faster Free Tier indexing).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=16,
        help="Chunks per embedding API request (default: 16, friendly to 30k TPM Free Tier).",
    )
    args = parser.parse_args()

    service_dir = Path(__file__).resolve().parent
    load_dotenv(service_dir / ".env")

    repo_root = service_dir.parent
    site_content_dir = (service_dir / os.getenv("SITE_CONTENT_DIR", "../_frontend-1/_site/content")).resolve()
    knowledge_dir = (service_dir / os.getenv("KNOWLEDGE_DIR", "./knowledge")).resolve()
    index_path = (service_dir / os.getenv("RAG_INDEX_PATH", "./data/rag-index.sqlite")).resolve()

    raw_file_map = os.getenv("FRONTEND_FILE_MAP", "../_frontend-1/file-map.yml").strip()
    file_map_path = (service_dir / raw_file_map).resolve() if raw_file_map else None
    group_labels, file_map_entries, map_meta = load_file_map(file_map_path)
    file_map_active = bool(file_map_entries)

    if not site_content_dir.exists():
        raise SystemExit(
            f"Site content directory not found: {site_content_dir}\n"
            "Run `quarto render` inside _frontend-1/ first."
        )

    t0 = time.time()
    pages: list[PageRecord] = []
    all_chunks: list[RawChunk] = []
    mapped_count = 0
    unmapped_urls: list[str] = []
    excluded_urls: list[str] = []

    for html_path in sorted(site_content_dir.rglob("*.html")):
        rel_posix = html_path.relative_to(site_content_dir).as_posix()
        candidate_url = f"/content/{rel_posix}"
        fm_entry = file_map_entries.get(candidate_url)
        if fm_entry is not None and fm_entry.get("include_in_rag", True) is False:
            excluded_urls.append(candidate_url)
            continue

        page_rec, page_chunks = parse_html_page(html_path, site_content_dir)
        if page_rec is not None:
            # Auto-derive fallback group from parent directory name
            rel_parts = rel_posix.split("/")
            auto_group = rel_parts[0] if len(rel_parts) >= 2 else "other"

            if fm_entry is not None:
                mapped_count += 1
                if fm_entry.get("title"):
                    page_rec.title = str(fm_entry["title"]).strip()
                pid = fm_entry.get("page_id") or fm_entry.get("id") or fm_entry.get("report_id")
                if pid:
                    page_rec.report_id = str(pid).strip()
                desc_text = fm_entry.get("description") or fm_entry.get("role") or fm_entry.get("summary")
                if desc_text:
                    page_rec.summary = clean_ws(str(desc_text))
                group_id = str(fm_entry.get("group") or fm_entry.get("stage") or auto_group).strip() or "other"
                page_rec.stage = group_id
                page_rec.stage_label = group_labels.get(
                    group_id, group_id.replace("-", " ").title()
                )
                if fm_entry.get("order") is not None:
                    page_rec.reading_order = int(fm_entry["order"])
                pri = str(fm_entry.get("priority") or "normal").strip().lower()
                page_rec.priority = pri if pri in ("high", "normal", "low") else "normal"
                raw_kw = fm_entry.get("keywords") or []
                if isinstance(raw_kw, list):
                    page_rec.keywords = [str(k).strip() for k in raw_kw if str(k).strip()]
                raw_rel = fm_entry.get("related") or []
                if isinstance(raw_rel, list):
                    page_rec.related = [str(r).strip() for r in raw_rel if str(r).strip()]
                notes_text = fm_entry.get("notes") or fm_entry.get("assistant_notes")
                if notes_text:
                    page_rec.assistant_notes = clean_ws(str(notes_text))
            else:
                page_rec.stage = auto_group
                page_rec.stage_label = group_labels.get(
                    auto_group, auto_group.replace("-", " ").title()
                )
                if file_map_active:
                    unmapped_urls.append(page_rec.url)

            pages.append(page_rec)
            all_chunks.extend(page_chunks)

    pages.sort(key=lambda p: (p.reading_order, p.url))

    # Auto-generate Mermaid + interactive HTML graphs inside <file-map dir>/graphs/
    if file_map_active and file_map_path is not None:
        from render_map import generate_graphs

        md_graph, html_graph, map_issues = generate_graphs(file_map_path)
        print(f"Graphs updated: {md_graph.name}, {html_graph.name} -> {md_graph.parent}")
        if map_issues["duplicates"]:
            print(f"  [Warn] Duplicate page_ids in file-map: {', '.join(map_issues['duplicates'])}")
        if map_issues["broken_links"]:
            print(f"  [Warn] Broken related links in file-map: {', '.join(map_issues['broken_links'])}")
        if map_issues["orphans"]:
            print(f"  [Info] Orphan pages (0 links): {', '.join(map_issues['orphans'])}")

    knowledge_chunks = parse_knowledge_md(knowledge_dir)
    all_chunks.extend(knowledge_chunks)

    r_script_chunks: list[RawChunk] = []
    if not args.content_only:
        r_script_chunks = parse_core_r_scripts(repo_root)
        all_chunks.extend(r_script_chunks)
    else:
        all_chunks = [c for c in all_chunks if c.chunk_type != "code"]

    # Deduplicate identical chunks by sha256 while preserving order
    deduped: list[RawChunk] = []
    seen_hashes: set[str] = set()
    for ch in all_chunks:
        h = ch.sha256
        if h not in seen_hashes:
            seen_hashes.add(h)
            deduped.append(ch)

    content_count = sum(1 for c in deduped if c.chunk_type == "content")
    code_count = sum(1 for c in deduped if c.chunk_type == "code")
    total_chars = sum(len(c.text) for c in deduped)

    mode_label = "content-only" if args.content_only else "full (content + R code)"
    print(f"Mode: {mode_label}")
    if file_map_active:
        print(
            f"File-map: {file_map_path} "
            f"(mapped={mapped_count}, auto-discovered={len(unmapped_urls)}, excluded={len(excluded_urls)})"
        )
        for u in unmapped_urls:
            print(f"  [Info] Unmapped page auto-discovered: {u}")
        for u in excluded_urls:
            print(f"  [Skip] Excluded by file-map: {u}")
    else:
        print("File-map: not found (using HTML auto-discovery fallback)")
    print(f"Parsed {len(pages)} website pages + {len(knowledge_chunks)} knowledge chunks + {len(r_script_chunks)} core R chunks")
    print(f"Total unique chunks: {len(deduped)} (content={content_count}, code={code_count}, ~{total_chars // 4:,} tokens)")

    if args.dry_run:
        print("\n[DryRun] Structured pages catalog:")
        for p in pages:
            rel_str = f" | related={','.join(p.related)}" if p.related else ""
            print(
                f"  [{p.reading_order:02d}] ({p.stage}/{p.priority}) "
                f"{p.url} ({p.report_id}): {p.title}{rel_str}"
            )
        print(f"[DryRun] Completed in {time.time() - t0:.2f}s (no API calls made).")
        return

    from llm_client import LLMClient

    llm = LLMClient()
    index_path.parent.mkdir(parents=True, exist_ok=True)
    if args.rebuild and index_path.exists():
        index_path.unlink()

    conn = sqlite3.connect(index_path)
    init_db(conn)

    # Load any previously checkpointed embeddings for the active embed_model
    existing_embeddings: dict[str, bytes] = {}
    for sha, blob in conn.execute(
        "SELECT sha256, embedding FROM embedding_cache WHERE embed_model = ?",
        (llm.embed_model,),
    ):
        existing_embeddings[sha] = blob

    # Also import from legacy chunks table if migrating an earlier index
    prev_model_row = conn.execute("SELECT value FROM meta WHERE key = 'embed_model'").fetchone()
    if prev_model_row and prev_model_row[0] == llm.embed_model:
        for sha, blob in conn.execute("SELECT sha256, embedding FROM chunks"):
            existing_embeddings.setdefault(sha, blob)

    to_embed = [c for c in deduped if c.sha256 not in existing_embeddings]
    cached_hits = len(deduped) - len(to_embed)
    print(
        f"Embeddings for {llm.embed_model}: {cached_hits} cached, "
        f"{len(to_embed)} to compute (batch_size={args.batch_size})",
        flush=True,
    )

    # Embed and checkpoint to SQLite after EVERY batch so progress is never lost
    batch_size = max(1, args.batch_size)
    done_count = cached_hits
    for i in range(0, len(to_embed), batch_size):
        batch_chunks = to_embed[i : i + batch_size]
        embed_inputs = [
            f"{c.page_title} — {c.section_title}\n{c.text}" for c in batch_chunks
        ]
        vectors = llm.embed_texts(embed_inputs, batch_size=batch_size)
        rows_to_cache: list[tuple[str, str, bytes]] = []
        for ch, vec in zip(batch_chunks, vectors):
            arr = np.asarray(vec, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            if norm > 0:
                arr = arr / norm
            blob = arr.tobytes()
            existing_embeddings[ch.sha256] = blob
            rows_to_cache.append((ch.sha256, llm.embed_model, blob))

        with conn:
            conn.executemany(
                "INSERT OR REPLACE INTO embedding_cache (sha256, embed_model, embedding) VALUES (?, ?, ?)",
                rows_to_cache,
            )

        done_count += len(batch_chunks)
        batch_tokens = sum(len(t) for t in embed_inputs) // 4
        print(
            f"  [{done_count:4d}/{len(deduped)}] checkpointed (+{len(batch_chunks)} chunks, ~{batch_tokens:,} tok)",
            flush=True,
        )

    # Atomically refresh tables and rebuild FTS5 index
    with conn:
        conn.execute("DELETE FROM pages")
        conn.executemany(
            """
            INSERT INTO pages (
                url, title, report_id, summary,
                stage, stage_label, reading_order, priority,
                keywords_json, related_json, assistant_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    p.url,
                    p.title,
                    p.report_id,
                    p.summary,
                    p.stage,
                    p.stage_label,
                    p.reading_order,
                    p.priority,
                    json.dumps(p.keywords, ensure_ascii=False),
                    json.dumps(p.related, ensure_ascii=False),
                    p.assistant_notes,
                )
                for p in pages
            ],
        )

        conn.execute("DELETE FROM chunks")
        conn.executemany(
            """
            INSERT INTO chunks (
                sha256, chunk_type, url, anchor, page_title,
                section_title, report_id, text, embedding
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    c.sha256,
                    c.chunk_type,
                    c.url,
                    c.anchor,
                    c.page_title,
                    c.section_title,
                    c.report_id,
                    c.text,
                    existing_embeddings[c.sha256],
                )
                for c in deduped
            ],
        )

        conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('provider', ?)",
            (llm.provider,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('embed_model', ?)",
            (llm.embed_model,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('indexed_at', ?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('file_map_used', ?)",
            ("true" if file_map_active else "false",),
        )
        if map_meta.get("audience"):
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('site_audience', ?)",
                (map_meta["audience"],),
            )

    conn.close()
    size_mb = index_path.stat().st_size / (1024 * 1024)
    print(f"Index written to {index_path} ({size_mb:.2f} MB) in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
