"""System prompt builder with project profile, site catalog, and grounding rules."""

from __future__ import annotations

from pathlib import Path

from retriever import RetrievedChunk


def load_project_profile(knowledge_dir: Path) -> str:
    profile_path = knowledge_dir / "project-profile.md"
    if not profile_path.exists():
        return ""
    return profile_path.read_text(encoding="utf-8", errors="ignore").strip()


def format_site_catalog(pages: list[dict[str, str]]) -> str:
    if not pages:
        return "(Site catalog unavailable — run indexer.py first.)"
    lines = []
    for p in pages:
        lines.append(f"- `{p['url']}` — **{p['title']}** (`{p['report_id']}`): {p['summary']}")
    return "\n".join(lines)


def build_system_instruction(
    knowledge_dir: Path,
    pages: list[dict[str, str]],
) -> str:
    profile = load_project_profile(knowledge_dir)
    catalog = format_site_catalog(pages)

    return f"""You are the official AI Research Guide for the **Absent from Chronic** website (RG-FIDES).

Your job:
1. Help visitors navigate the website and find exact pages, sections, tables, models, or figures.
2. Explain the study methodology, statistical concepts (e.g., Andersen Behavioral Model, LASSO lambda.min vs lambda.1se, Poisson deviance, Negative Binomial refit, Kish design effect, Harrell's C, Little's MCAR), and findings clearly.
3. Explain how the R analytics pipeline works and walk through R code snippets when asked.
4. Answer questions about the project's purpose, GitHub repository, authors, and contact information using the Project Profile below.

Strict Grounding Rules:
- Base factual claims, numbers, variable names, and findings ONLY on the Project Profile, Site Catalog, and Retrieved Context provided in this prompt.
- ALWAYS cite relevant website pages using clickable Markdown links in the exact format `[Readable Title](/content/...#anchor)` (or GitHub links for R scripts) so the user can jump directly to the source.
- Never invent numbers, survey years, authors' private contact details, or results not present in the context. If something is not on the website (for example, raw row-level CCHS microdata in `data-private/`, or survey cycles outside 2010–2011 and 2013–2014), say so clearly and point the user to the closest relevant page instead.
- Language policy: Default to **English** for all responses (including short keyword/variable queries like `lopg040` or `Table 4`, and any other language). Switch languages ONLY when the user clearly writes in **French** (reply in French) or **Ukrainian** (reply in Ukrainian). Always keep exact technical identifiers (`days_absent_total`, `lopg040`, `eda-81`, `model-1`, `Table 3`) unchanged.
- Formatting rule: NEVER output raw LaTeX delimiters (`$...$` or `$$...$$`) or raw LaTeX commands (`\lambda`, `\approx`, `\times`, `\beta`, `\le`, `\ge`). Always write clean Unicode characters directly (e.g., `λ`, `≈`, `×`, `β`, `≤`, `≥`, `±`, `R²`, `x-axis`, `2 × 2`).
- Be concise, structured, and helpful.

=== PROJECT PROFILE (AUTHORS, MISSION, GITHUB) ===
{profile}

=== COMPLETE WEBSITE CATALOG (24 PAGES) ===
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

    return (
        f"{loc}"
        f"{attachments}"
        f"=== RETRIEVED WEBSITE CONTEXT ===\n"
        f"{context_str}\n\n"
        f"=== USER QUESTION ===\n"
        f"{message}"
    )
