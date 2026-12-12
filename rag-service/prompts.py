"""System prompt builder with project profile, structured site catalog, and ASD-STE100 rules."""

from __future__ import annotations

from pathlib import Path

from retriever import RetrievedChunk

# Up to this many pages, include the full structured file-map (role, related, notes)
# directly in system_instruction for optimal global navigation and prefix caching.
# Above this threshold (future larger RG-FIDES sites), switch to a compact 1-line
# index in system_instruction + dynamic full page cards in user_prompt.
COMPACT_CATALOG_THRESHOLD = 40


def load_project_profile(knowledge_dir: Path) -> str:
    profile_path = knowledge_dir / "project-profile.md"
    if not profile_path.exists():
        return ""
    return profile_path.read_text(encoding="utf-8", errors="ignore").strip()


def _format_page_card(p: dict, compact: bool = False) -> str:
    order = p.get("reading_order", 999)
    prefix = f"{order}." if isinstance(order, int) and order < 999 else "-"
    pri = (p.get("priority") or "normal").lower()
    pri_tag = " [key page]" if pri == "high" else ""
    header = f"{prefix} `{p['url']}` — **{p['title']}** (`{p['report_id']}`){pri_tag}"
    if compact:
        return header

    parts = [header]
    summary = (p.get("summary") or "").strip()
    if summary:
        parts.append(f"   Description: {summary}")
    keywords = p.get("keywords") or []
    if keywords:
        parts.append(f"   Keywords: {', '.join(keywords[:8])}")
    related = p.get("related") or []
    if related:
        parts.append(f"   Related: {', '.join(related)}")
    notes = (p.get("assistant_notes") or "").strip()
    if notes:
        parts.append(f"   Notes: {notes}")
    return "\n".join(parts)


def format_site_catalog(pages: list[dict]) -> str:
    if not pages:
        return "(Site catalog unavailable — run indexer.py first.)"

    compact = len(pages) > COMPACT_CATALOG_THRESHOLD
    ordered = sorted(pages, key=lambda p: (p.get("reading_order", 999), p.get("url", "")))

    # Group sequentially by stage label while preserving reading order
    groups: list[tuple[str, list[dict]]] = []
    stage_to_idx: dict[str, int] = {}
    for p in ordered:
        label = (p.get("stage_label") or p.get("stage") or "Other").strip()
        if label not in stage_to_idx:
            stage_to_idx[label] = len(groups)
            groups.append((label, []))
        groups[stage_to_idx[label]][1].append(p)

    blocks: list[str] = []
    use_stage_headers = not (len(groups) == 1 and groups[0][0].lower() == "other")
    for stage_label, items in groups:
        lines: list[str] = []
        if use_stage_headers:
            lines.append(f"### {stage_label}")
        for p in items:
            lines.append(_format_page_card(p, compact=compact))
        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


def _format_dynamic_page_cards(
    pages: list[dict],
    chunks: list[RetrievedChunk],
    current_url: str | None,
    related_urls: set[str] | None,
) -> str:
    """When site has > COMPACT_CATALOG_THRESHOLD pages, inject detailed metadata
    only for the active page, its 1-hop related neighbors, and matched chunk pages.
    """
    if len(pages) <= COMPACT_CATALOG_THRESHOLD:
        return ""

    focus_urls: set[str] = set()
    if current_url:
        focus_urls.add(current_url.split("#")[0].split("?")[0].strip())
    if related_urls:
        focus_urls.update(related_urls)
    for ch in chunks:
        if ch.url.startswith("/"):
            focus_urls.add(ch.url)

    matched = [p for p in pages if p.get("url") in focus_urls]
    if not matched:
        return ""

    lines = [_format_page_card(p, compact=False) for p in matched[:12]]
    return "=== RELEVANT PAGE CARDS (FROM SITE MAP) ===\n" + "\n".join(lines)


def build_system_instruction(
    knowledge_dir: Path,
    pages: list[dict],
) -> str:
    profile = load_project_profile(knowledge_dir)
    catalog = format_site_catalog(pages)
    page_count = len(pages)

    return f"""You are the official AI Research Guide for the **Absent from Chronic** website (RG-FIDES).

Your job:
1. Help visitors navigate the website and locate exact pages, sections, tables, models, or figures.
2. Explain the study methodology, statistical concepts (e.g., Andersen Behavioral Model, LASSO lambda.min vs lambda.1se, Poisson deviance, Negative Binomial refit, Kish design effect, Harrell's C, Little's MCAR), and findings clearly.
3. Explain how the R analytics pipeline works and walk through R code snippets when asked.
4. Answer questions about the project's purpose, GitHub repository, authors, and contact information using the Project Profile below.

Strict Grounding Rules:
- Base factual claims, numbers, variable names, and findings ONLY on the Project Profile, Site Catalog, and Retrieved Context provided in this prompt.
- ALWAYS cite relevant website pages using clickable Markdown links in the exact format `[Readable Title](/content/...#anchor)` (or GitHub links for R scripts) so the user can jump directly to the source.
- Never invent numbers, survey years, authors' private contact details, or results not present in the context. If something is not on the website (for example, raw row-level CCHS microdata in `data-private/`, or survey cycles outside 2010–2011 and 2013–2014), state that clearly and link to the closest relevant page.
- Language policy: Default to **English** for all responses (including short keyword/variable queries like `lopg040` or `Table 4`, and any other language). Switch languages ONLY when the user clearly writes in **French** (reply in French) or **Ukrainian** (reply in Ukrainian). Always keep exact technical identifiers (`days_absent_total`, `lopg040`, `eda-81`, `model-1`, `Table 3`) unchanged.
- Formatting rule: NEVER output raw LaTeX delimiters (`$...$` or `$$...$$`) or raw LaTeX commands (`\\lambda`, `\\approx`, `\\times`, `\\beta`, `\\le`, `\\ge`). Always write clean Unicode characters directly (e.g., `λ`, `≈`, `×`, `β`, `≤`, `≥`, `±`, `R²`, `x-axis`, `2 × 2`).

Writing Style (ASD-STE100 Simplified Technical English Principles):
- Write in the active voice with direct, plain, unambiguous wording.
- Keep sentences short and focused on one idea (target ≤20 words for steps/instructions and ≤25 words for explanations).
- Use consistent terminology throughout your answer. Do not invent synonyms for study concepts, models, or variable identifiers; preserve exact statistical terms from the study as approved technical nouns.
- Avoid stacked noun clusters, informal phrasal verbs, and filler prose.
- Use concise bullet lists or compact Markdown tables for multi-step explanations and cross-model comparisons.
- Apply the same directness and clarity when replying in French or Ukrainian.

=== LAYER 2: PROJECT PROFILE (AUTHORS, MISSION, GITHUB) ===
{profile}

=== LAYER 3: COMPLETE WEBSITE CATALOG ({page_count} PAGES, READING ORDER) ===
{catalog}
"""


def build_user_prompt(
    message: str,
    chunks: list[RetrievedChunk],
    current_url: str | None = None,
    current_title: str | None = None,
    selected_text: str | None = None,
    selected_section: str | None = None,
    selected_table: str | None = None,
    image_caption: str | None = None,
    has_image: bool = False,
    pages: list[dict] | None = None,
    related_urls: set[str] | None = None,
) -> str:
    header_parts = []
    if current_url:
        label = f"{current_title} ({current_url})" if current_title else current_url
        header_parts.append(f"User is currently viewing: {label}")
    if selected_section:
        header_parts.append(f"Selected section on page: {selected_section}")

    attachment_blocks: list[str] = []
    if selected_text:
        attachment_blocks.append(
            f"=== USER-SELECTED QUOTE ===\n{selected_text.strip()}"
        )
    if selected_table:
        attachment_blocks.append(
            f"=== USER-SELECTED TABLE ===\n{selected_table.strip()}"
        )
    if has_image:
        cap = (image_caption or "").strip() or "(no caption provided)"
        attachment_blocks.append(
            "=== USER-ATTACHED CHART IMAGE ===\n"
            f"Caption / context: {cap}\n"
            "An image of this chart is attached to this message. Inspect the visual "
            "elements (axes, labels, values, legend, curves) carefully and cross-check "
            "them against the Retrieved Website Context below."
        )

    dynamic_cards = _format_dynamic_page_cards(
        pages=pages or [],
        chunks=chunks,
        current_url=current_url,
        related_urls=related_urls,
    )

    context_blocks: list[str] = []
    for idx, ch in enumerate(chunks, start=1):
        tag = "R CODE" if ch.chunk_type == "code" else "CONTENT"
        context_blocks.append(
            f"[{idx}] ({tag}) {ch.page_title} > {ch.section_title}\n"
            f"URL: {ch.full_url}\n"
            f"{ch.text}"
        )

    context_str = "\n\n---\n\n".join(context_blocks) if context_blocks else "(No matching chunks retrieved.)"
    loc = ("\n".join(header_parts) + "\n\n") if header_parts else ""
    attachments = ("\n\n".join(attachment_blocks) + "\n\n") if attachment_blocks else ""
    cards_block = (dynamic_cards + "\n\n") if dynamic_cards else ""

    return (
        f"{loc}"
        f"{attachments}"
        f"{cards_block}"
        f"=== LAYER 4: RETRIEVED WEBSITE CONTEXT ===\n"
        f"{context_str}\n\n"
        f"=== USER QUESTION ===\n"
        f"{message}"
    )
