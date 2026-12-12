(() => {
  // Never mount inside meta-refresh redirect stubs or duplicate mounts
  if (document.querySelector('meta[http-equiv="refresh"]')) return;
  if (window.__afcRagWidgetMounted) return;

  // Only mount on the production/staging VPS domains and local development hosts
  const ALLOWED_HOSTS = new Set([
    "absent-from-chronic.fidesaa.ca",
    "test-absent-from-chronic.fidesaa.ca",
    "localhost",
    "127.0.0.1",
  ]);
  if (!ALLOWED_HOSTS.has(window.location.hostname)) return;

  window.__afcRagWidgetMounted = true;

  const STORAGE_KEY = "afc_rag_chat_v2";
  const OPEN_KEY = "afc_rag_open_v1";
  const MAX_CHARS = 800;
  const DEFAULT_BUTTON_LABEL = "ASK";
  const BUTTON_LABEL =
    (typeof window.AFC_RAG_BUTTON_LABEL === "string" &&
      window.AFC_RAG_BUTTON_LABEL.trim()) ||
    DEFAULT_BUTTON_LABEL;

  const isLocal =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1";
  const API_URL =
    window.AFC_RAG_API_URL ||
    (isLocal ? "http://127.0.0.1:8001/api/rag/chat" : "/api/rag/chat");

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function texToUnicode(expr) {
    let m = expr.trim();
    const map = [
      [/\\lambda\b/g, "λ"],
      [/\\Lambda\b/g, "Λ"],
      [/\\alpha\b/g, "α"],
      [/\\beta\b/g, "β"],
      [/\\gamma\b/g, "γ"],
      [/\\delta\b/g, "δ"],
      [/\\Delta\b/g, "Δ"],
      [/\\epsilon\b/g, "ε"],
      [/\\varepsilon\b/g, "ε"],
      [/\\theta\b/g, "θ"],
      [/\\mu\b/g, "μ"],
      [/\\sigma\b/g, "σ"],
      [/\\Sigma\b/g, "Σ"],
      [/\\pi\b/g, "π"],
      [/\\rho\b/g, "ρ"],
      [/\\tau\b/g, "τ"],
      [/\\phi\b/g, "φ"],
      [/\\chi\b/g, "χ"],
      [/\\omega\b/g, "ω"],
      [/\\approx\b/g, "≈"],
      [/\\times\b/g, "×"],
      [/\\cdot\b/g, "·"],
      [/\\pm\b/g, "±"],
      [/\\leq\b/g, "≤"],
      [/\\le\b/g, "≤"],
      [/\\geq\b/g, "≥"],
      [/\\ge\b/g, "≥"],
      [/\\neq\b/g, "≠"],
      [/\\ne\b/g, "≠"],
      [/\\infty\b/g, "∞"],
      [/\\rightarrow\b/g, "→"],
      [/\\to\b/g, "→"],
      [/\\leftarrow\b/g, "←"],
      [/\\sim\b/g, "~"],
      [/\\equiv\b/g, "≡"],
      [/\\propto\b/g, "∝"],
      [/\\sqrt\{([^}]+)\}/g, "√($1)"],
      [/\\frac\{([^}]+)\}\{([^}]+)\}/g, "$1/$2"],
      [/\\(?:text|mathrm|mathbf|mathit|operatorname)\{([^}]+)\}/g, "$1"],
      [/\\[,;:! ]/g, " "],
      [/\\left|\\right/g, ""],
    ];
    for (const [re, rep] of map) {
      m = m.replace(re, rep);
    }
    m = m.replace(/\^\{([^}]+)\}/g, "<sup>$1</sup>");
    m = m.replace(/_\{([^}]+)\}/g, "<sub>$1</sub>");
    m = m.replace(/\^([0-9a-zA-Z+-])/g, "<sup>$1</sup>");
    m = m.replace(/_([0-9a-zA-Z]+)/g, "<sub>$1</sub>");
    return m.replace(/\s+/g, " ").trim();
  }

  function cleanLatexMath(escaped) {
    // Display math $$...$$
    let s = escaped.replace(/\$\$([^$]+?)\$\$/g, (_, inner) => texToUnicode(inner));
    // Inline math $...$ (avoid matching currency ranges like "$10 to $20")
    s = s.replace(/\$([^\s$][^$\n]*?[^\s$]|[^\s$])\$/g, (full, inner) => {
      const looksLikeMath =
        /\\[a-zA-Z]+/.test(inner) ||
        /[_^=<>+*/×≈≤≥]/.test(inner) ||
        /^[a-zA-Z]$/.test(inner) ||
        /^[a-zA-Z]\s*-\s*[a-zA-Z]$/.test(inner);
      return looksLikeMath ? texToUnicode(inner) : full;
    });
    return s;
  }

  function formatInline(escaped) {
    let s = escaped;
    s = s.replace(/`([^`\n]+)`/g, '<code class="inline-code">$1</code>');
    s = cleanLatexMath(s);
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, rawUrl) => {
      const url = rawUrl.replace(/&amp;/g, "&");
      if (!/^(\/|https?:\/\/)/i.test(url)) return label;
      const ext = /^https?:\/\//i.test(url)
        ? ' target="_blank" rel="noopener noreferrer"'
        : "";
      return `<a href="${escapeHtml(url)}"${ext}>${label}</a>`;
    });
    // Fallback for occasional LLM citations formatted as [Title (/content/...)]
    s = s.replace(/\[([^\]()]+?)\s+\((\/[^\s)]+|https?:\/\/[^\s)]+)\)\]/g, (_, label, rawUrl) => {
      const url = rawUrl.replace(/&amp;/g, "&");
      const ext = /^https?:\/\//i.test(url)
        ? ' target="_blank" rel="noopener noreferrer"'
        : "";
      return `<a href="${escapeHtml(url)}"${ext}>${label.trim()}</a>`;
    });
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    return s;
  }

  function isTableRow(line) {
    const t = line.trim();
    return t.startsWith("|") && t.endsWith("|") && t.indexOf("|", 1) > 0;
  }

  function isTableDivider(line) {
    const t = line.trim();
    return /^\|[\s:|-]+\|$/.test(t) && t.includes("-");
  }

  function splitTableCells(line) {
    return line
      .trim()
      .slice(1, -1)
      .split("|")
      .map((c) => c.trim());
  }

  function renderMarkdown(md) {
    if (!md) return "";
    const codeBlocks = [];
    let text = md.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, _lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(
        `<pre class="code-block"><code>${escapeHtml(code.trimEnd())}</code></pre>`
      );
      return `@@CODEBLOCK_${idx}@@`;
    });

    text = escapeHtml(text);
    const lines = text.split("\n");
    const out = [];
    let inList = false;

    for (let i = 0; i < lines.length; i++) {
      const trimmed = lines[i].trim();

      if (/^@@CODEBLOCK_\d+@@$/.test(trimmed)) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(trimmed);
        continue;
      }

      // Markdown table detection
      if (isTableRow(trimmed) && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        const headers = splitTableCells(trimmed);
        i += 2; // skip header + divider
        const bodyRows = [];
        while (i < lines.length && isTableRow(lines[i])) {
          bodyRows.push(splitTableCells(lines[i]));
          i++;
        }
        i--; // compensate outer loop increment

        let tbl = '<div class="md-table-wrap"><table class="md-table"><thead><tr>';
        headers.forEach((h) => {
          tbl += `<th>${formatInline(h)}</th>`;
        });
        tbl += "</tr></thead><tbody>";
        bodyRows.forEach((row) => {
          tbl += "<tr>";
          for (let c = 0; c < headers.length; c++) {
            tbl += `<td>${formatInline(row[c] || "")}</td>`;
          }
          tbl += "</tr>";
        });
        tbl += "</tbody></table></div>";
        out.push(tbl);
        continue;
      }

      if (/^([-*_])\1{2,}$/.test(trimmed)) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push('<hr class="md-hr" />');
        continue;
      }

      const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
      if (hMatch) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(`<div class="md-h">${formatInline(hMatch[2])}</div>`);
        continue;
      }

      const liMatch = trimmed.match(/^[-*•]\s+(.+)$/) || trimmed.match(/^\d+\.\s+(.+)$/);
      if (liMatch) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${formatInline(liMatch[1])}</li>`);
        continue;
      }

      if (inList) {
        out.push("</ul>");
        inList = false;
      }

      if (!trimmed) {
        out.push('<div class="md-gap"></div>');
      } else {
        out.push(`<p>${formatInline(trimmed)}</p>`);
      }
    }
    if (inList) out.push("</ul>");

    let html = out.join("");
    codeBlocks.forEach((block, idx) => {
      html = html.replace(`@@CODEBLOCK_${idx}@@`, block);
    });
    return html;
  }

  function getPageLabel() {
    const raw = (document.title || window.location.pathname)
      .replace(/^Absent from Chronic\s*[-–|]\s*/i, "")
      .trim();
    return raw.length > 36 ? raw.slice(0, 35) + "…" : raw || "Website";
  }

  function findNearestHeading(el) {
    if (!el) return "";
    const sec = el.closest ? el.closest("section") : null;
    if (sec) {
      const h = sec.querySelector("h1, h2, h3, h4");
      if (h && h.textContent) return h.textContent.trim().slice(0, 120);
    }
    let cur = el.nodeType === 1 ? el : el.parentElement;
    while (cur && cur !== document.body) {
      let prev = cur.previousElementSibling;
      while (prev) {
        if (/^H[1-4]$/.test(prev.tagName)) {
          return prev.textContent.trim().slice(0, 120);
        }
        prev = prev.previousElementSibling;
      }
      cur = cur.parentElement;
    }
    return "";
  }

  function compressImageToJpeg(imgEl, maxDim = 1152) {
    const natW = imgEl.naturalWidth || imgEl.width;
    const natH = imgEl.naturalHeight || imgEl.height;
    if (!natW || !natH) return null;

    const scale = Math.min(1, maxDim / Math.max(natW, natH));
    const w = Math.max(1, Math.round(natW * scale));
    const h = Math.max(1, Math.round(natH * scale));

    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    // White background so transparent PNG plots stay crisp in JPEG
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(imgEl, 0, 0, w, h);

    const dataUrl = canvas.toDataURL("image/jpeg", 0.85);
    const commaIdx = dataUrl.indexOf(",");
    if (commaIdx < 0) return null;
    return {
      mime_type: "image/jpeg",
      data_base64: dataUrl.slice(commaIdx + 1),
      previewUrl: dataUrl,
    };
  }

  function extractTableMarkdown(tableEl) {
    const rows = [];
    const trs = tableEl.querySelectorAll("tr");
    const maxRows = 40;
    for (let i = 0; i < trs.length && rows.length < maxRows; i++) {
      const cells = Array.from(trs[i].querySelectorAll("th, td")).map((c) =>
        (c.innerText || "").replace(/\s+/g, " ").trim().replace(/\|/g, "/")
      );
      if (cells.some(Boolean)) rows.push(cells);
    }
    if (rows.length < 2) return "";
    const colCount = Math.max(...rows.map((r) => r.length));
    const norm = rows.map((r) => r.concat(Array(colCount - r.length).fill("")));
    const lines = [
      "| " + norm[0].join(" | ") + " |",
      "| " + Array(colCount).fill("---").join(" | ") + " |",
      ...norm.slice(1).map((r) => "| " + r.join(" | ") + " |"),
    ];
    if (trs.length > maxRows) lines.push("*(table truncated)*");
    const captionEl = tableEl.querySelector("caption");
    const caption = captionEl ? captionEl.innerText.trim() : "";
    const md = (caption ? `**Table: ${caption}**\n` : "") + lines.join("\n");
    return md.slice(0, 5500);
  }

  function compactSourceTitle(title) {
    if (!title) return "";
    const parts = title.split(" — ");
    if (parts.length >= 2) {
      const left = parts[0].split(":")[0].trim();
      const right = parts.slice(1).join(" — ").trim();
      const short = left.length > 26 ? left.slice(0, 25) + "…" : left;
      const shortR = right.length > 36 ? right.slice(0, 35) + "…" : right;
      return `${short} · ${shortR}`;
    }
    return title.length > 52 ? title.slice(0, 51) + "…" : title;
  }

  function loadHistory() {
    try {
      const parsed = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]");
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function saveHistory(messages) {
    try {
      // Strip heavy base64 previews before persisting to sessionStorage
      const light = messages.slice(-24).map((m) => {
        if (!m.attachment) return m;
        const { previewUrl, data_base64, ...restAtt } = m.attachment;
        return { ...m, attachment: restAtt };
      });
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(light));
    } catch {
      // ignore storage quota errors
    }
  }

  function mount() {
    const host = document.createElement("div");
    host.id = "afc-rag-widget-host";
    host.style.position = "fixed";
    host.style.bottom = "0";
    host.style.right = "0";
    host.style.zIndex = "2147483000";
    host.style.pointerEvents = "none";
    document.body.appendChild(host);

    const shadow = host.attachShadow({ mode: "open" });

    shadow.innerHTML = `
      <style>
        :host {
          all: initial;
          font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
          color: #1e293b;
        }
        * { box-sizing: border-box; }

        /* --- Minimal Flatly-Matched ASK Launcher Button --- */
        .fab {
          pointer-events: auto;
          position: fixed;
          bottom: 20px;
          right: 20px;
          min-width: 48px;
          height: 48px;
          border-radius: 10px;
          border: 1px solid #22303e;
          background: #2c3e50;
          color: #ffffff;
          cursor: pointer;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          padding: 0 11px;
          box-shadow: 0 4px 12px rgba(44, 62, 80, 0.22);
          transition: background 0.15s ease, transform 0.15s ease, box-shadow 0.15s ease;
        }
        .fab:hover {
          background: #1f2d3b;
          transform: translateY(-1px);
          box-shadow: 0 6px 16px rgba(44, 62, 80, 0.28);
        }
        .fab:active { transform: translateY(0); }
        .fab .icon-label {
          font-size: 13px;
          font-weight: 700;
          letter-spacing: 0.06em;
          color: #ffffff;
          line-height: 1;
          white-space: nowrap;
          transition: opacity 0.15s ease, transform 0.15s ease;
        }
        .fab .icon-close {
          position: absolute;
          opacity: 0;
          transform: scale(0.8);
          font-size: 16px;
          font-weight: 500;
          color: #ffffff;
          line-height: 1;
          transition: opacity 0.15s ease, transform 0.15s ease;
        }
        .fab.is-open .icon-label {
          opacity: 0;
          transform: scale(0.8);
        }
        .fab.is-open .icon-close {
          opacity: 1;
          transform: scale(1);
        }

        /* --- Floating Selection / Element Context Pills --- */
        .float-pill {
          pointer-events: auto;
          position: fixed;
          display: none;
          align-items: center;
          gap: 6px;
          background: #ffffff;
          color: #2c3e50;
          border: 1px solid #ced4da;
          border-radius: 6px;
          padding: 5px 10px;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
          box-shadow: 0 4px 12px rgba(44, 62, 80, 0.14);
          transition: background 0.12s ease, border-color 0.12s ease;
          z-index: 2147483002;
        }
        .float-pill:hover {
          background: #f8f9fa;
          border-color: #2c3e50;
        }
        .float-pill .pill-tag {
          color: #6c757d;
          font-weight: 700;
          font-size: 11px;
          letter-spacing: 0.04em;
        }
        .float-pill.visible { display: inline-flex; }

        /* --- Chat Panel (Strict Bootstrap Flatly Style) --- */
        .panel {
          pointer-events: none;
          position: fixed;
          bottom: 78px;
          right: 20px;
          width: 400px;
          max-width: calc(100vw - 24px);
          height: 560px;
          max-height: calc(100vh - 108px);
          background: #ffffff;
          border: 1px solid #dee2e6;
          border-radius: 8px;
          box-shadow: 0 10px 28px rgba(44, 62, 80, 0.16);
          display: flex;
          flex-direction: column;
          overflow: hidden;
          opacity: 0;
          transform: translateY(10px);
          transition: opacity 0.16s ease, transform 0.16s ease;
          visibility: hidden;
        }
        .panel.open {
          pointer-events: auto;
          opacity: 1;
          transform: translateY(0);
          visibility: visible;
        }

        .header {
          background: #2c3e50;
          color: #ffffff;
          padding: 11px 14px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
        }
        .header-left {
          display: flex;
          align-items: center;
          gap: 8px;
          min-width: 0;
        }
        .header-title {
          font-size: 14px;
          font-weight: 600;
          line-height: 1.2;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .header-sub {
          font-size: 11px;
          color: #ced4da;
          margin-top: 2px;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .header-actions {
          display: flex;
          gap: 4px;
          flex-shrink: 0;
        }
        .icon-btn {
          background: transparent;
          color: #e9ecef;
          border: 1px solid rgba(255, 255, 255, 0.22);
          border-radius: 5px;
          padding: 3px 8px;
          font-size: 11.5px;
          cursor: pointer;
          transition: background 0.12s ease, color 0.12s ease;
        }
        .icon-btn:hover {
          background: rgba(255, 255, 255, 0.14);
          color: #ffffff;
        }

        .messages {
          flex: 1;
          overflow-y: auto;
          padding: 14px;
          display: flex;
          flex-direction: column;
          gap: 10px;
          background: #ffffff;
        }

        .welcome {
          margin: auto 0;
          text-align: center;
          padding: 20px 16px;
          color: #6c757d;
        }
        .welcome-title {
          font-size: 13.5px;
          font-weight: 500;
          color: #495057;
        }
        .welcome-tip {
          margin-top: 6px;
          font-size: 11.5px;
          color: #868e96;
        }

        .msg {
          max-width: 92%;
          padding: 9px 12px;
          border-radius: 8px;
          font-size: 13px;
          line-height: 1.5;
          word-wrap: break-word;
        }
        .msg.user {
          align-self: flex-end;
          background: #2c3e50;
          color: #ffffff;
          border-bottom-right-radius: 3px;
        }
        .msg.assistant {
          align-self: flex-start;
          background: #f8f9fa;
          color: #212529;
          border: 1px solid #e9ecef;
          border-bottom-left-radius: 3px;
        }
        .msg.error {
          align-self: flex-start;
          background: #fff5f5;
          color: #842029;
          border: 1px solid #f5c2c7;
        }

        .msg-att {
          margin-bottom: 6px;
          padding: 5px 8px;
          border-radius: 5px;
          background: rgba(255, 255, 255, 0.12);
          border-left: 2px solid #adb5bd;
          font-size: 11.5px;
          color: #e9ecef;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .msg-att img {
          width: 44px;
          height: 32px;
          object-fit: cover;
          border-radius: 4px;
          background: #ffffff;
          flex-shrink: 0;
        }

        .msg p { margin: 0 0 6px 0; }
        .msg p:last-child { margin-bottom: 0; }
        .msg .md-gap { height: 5px; }
        .msg .md-hr { border: none; border-top: 1px solid #dee2e6; margin: 8px 0; }
        .msg .md-h { font-weight: 700; margin: 8px 0 4px 0; color: #212529; }
        .msg ul { margin: 4px 0 6px 18px; padding: 0; }
        .msg li { margin-bottom: 3px; }
        .msg a { color: #2c3e50; text-decoration: underline; font-weight: 500; }
        .msg a:hover { color: #1a252f; }
        .msg .inline-code {
          background: #e9ecef;
          color: #212529;
          padding: 1px 4px;
          border-radius: 3px;
          font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
          font-size: 12px;
        }
        .msg .code-block {
          background: #212529;
          color: #f8f9fa;
          padding: 8px 10px;
          border-radius: 6px;
          overflow-x: auto;
          font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
          font-size: 11.5px;
          line-height: 1.4;
          margin: 6px 0;
        }
        .md-table-wrap {
          overflow-x: auto;
          margin: 6px 0;
          border: 1px solid #dee2e6;
          border-radius: 6px;
          background: #ffffff;
        }
        .md-table {
          width: 100%;
          border-collapse: collapse;
          font-size: 11.5px;
          line-height: 1.35;
        }
        .md-table th, .md-table td {
          padding: 5px 7px;
          border-bottom: 1px solid #dee2e6;
          text-align: left;
          white-space: nowrap;
        }
        .md-table th {
          background: #f1f3f5;
          font-weight: 600;
          color: #212529;
        }
        .md-table tr:last-child td { border-bottom: none; }

        .sources {
          margin-top: 8px;
          padding-top: 7px;
          border-top: 1px solid #e9ecef;
          display: flex;
          flex-wrap: wrap;
          gap: 5px;
        }
        .source-chip {
          display: inline-block;
          background: #ffffff;
          color: #495057;
          border: 1px solid #dee2e6;
          border-radius: 4px;
          padding: 2px 7px;
          font-size: 11px;
          text-decoration: none !important;
          max-width: 100%;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .source-chip:hover {
          background: #e9ecef;
          color: #212529;
        }

        .typing {
          display: inline-flex;
          gap: 4px;
          padding: 4px 2px;
        }
        .typing span {
          width: 6px;
          height: 6px;
          border-radius: 50%;
          background: #adb5bd;
          animation: bounce 1.2s infinite ease-in-out;
        }
        .typing span:nth-child(2) { animation-delay: 0.15s; }
        .typing span:nth-child(3) { animation-delay: 0.3s; }
        @keyframes bounce {
          0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; }
          40% { transform: scale(1); opacity: 1; }
        }

        /* --- Attachment Preview Bar Above Composer --- */
        .att-bar {
          display: none;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          padding: 7px 12px;
          background: #f8f9fa;
          border-top: 1px solid #dee2e6;
          font-size: 12px;
          color: #495057;
        }
        .att-bar.visible { display: flex; }
        .att-preview {
          display: flex;
          align-items: center;
          gap: 8px;
          min-width: 0;
          flex: 1;
        }
        .att-preview img {
          width: 42px;
          height: 30px;
          object-fit: cover;
          border-radius: 4px;
          border: 1px solid #ced4da;
          background: #ffffff;
          flex-shrink: 0;
        }
        .att-text {
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .att-remove {
          background: transparent;
          border: none;
          color: #6c757d;
          font-size: 13px;
          cursor: pointer;
          padding: 2px 5px;
          border-radius: 4px;
          flex-shrink: 0;
        }
        .att-remove:hover { background: #e9ecef; color: #212529; }

        .composer {
          border-top: 1px solid #dee2e6;
          background: #ffffff;
          padding: 10px 12px;
          display: flex;
          gap: 8px;
          align-items: flex-end;
        }
        .composer textarea {
          flex: 1;
          resize: none;
          border: 1px solid #ced4da;
          border-radius: 6px;
          padding: 7px 10px;
          font-family: inherit;
          font-size: 13px;
          line-height: 1.4;
          max-height: 96px;
          outline: none;
          color: #212529;
        }
        .composer textarea:focus { border-color: #2c3e50; }
        .send-btn {
          background: #2c3e50;
          color: #ffffff;
          border: none;
          border-radius: 6px;
          padding: 8px 13px;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
          white-space: nowrap;
        }
        .send-btn:hover { background: #1f2d3b; }
        .send-btn:disabled { background: #adb5bd; cursor: not-allowed; }
      </style>

      <!-- Floating selection quote pill -->
      <button class="float-pill" id="quotePill" type="button">
        <span>Ask about quote</span>
      </button>

      <!-- Floating chart / table hover pill -->
      <button class="float-pill" id="elementPill" type="button">
        <span id="elementPillLabel">Ask about chart</span>
      </button>

      <!-- Main chat panel -->
      <div class="panel" id="panel" role="dialog" aria-label="Absent from Chronic Assistant">
        <div class="header">
          <div class="header-left">
            <div style="min-width:0;">
              <div class="header-title">Absent from Chronic</div>
              <div class="header-sub" id="pageBadge"></div>
            </div>
          </div>
          <div class="header-actions">
            <button class="icon-btn" id="clearBtn" title="Clear conversation">Clear</button>
            <button class="icon-btn" id="closeBtn" title="Close">✕</button>
          </div>
        </div>
        <div class="messages" id="messages"></div>
        <div class="att-bar" id="attBar">
          <div class="att-preview" id="attPreview"></div>
          <button class="att-remove" id="attRemove" type="button" title="Remove attachment">✕</button>
        </div>
        <form class="composer" id="form">
          <textarea
            id="input"
            rows="1"
            maxlength="${MAX_CHARS}"
            placeholder="Put text here..."
          ></textarea>
          <button type="submit" class="send-btn" id="sendBtn">Send</button>
        </form>
      </div>

      <!-- Minimal Flatly ASK Launcher -->
      <button class="fab" id="fab" aria-label="Open research assistant" title="${escapeHtml(BUTTON_LABEL)}">
        <span class="icon-label" aria-hidden="true">${escapeHtml(BUTTON_LABEL)}</span>
        <span class="icon-close" aria-hidden="true">✕</span>
      </button>
    `;

    const panel = shadow.getElementById("panel");
    const fab = shadow.getElementById("fab");
    const closeBtn = shadow.getElementById("closeBtn");
    const clearBtn = shadow.getElementById("clearBtn");
    const messagesEl = shadow.getElementById("messages");
    const pageBadge = shadow.getElementById("pageBadge");
    const form = shadow.getElementById("form");
    const input = shadow.getElementById("input");
    const sendBtn = shadow.getElementById("sendBtn");
    const attBar = shadow.getElementById("attBar");
    const attPreview = shadow.getElementById("attPreview");
    const attRemove = shadow.getElementById("attRemove");
    const quotePill = shadow.getElementById("quotePill");
    const elementPill = shadow.getElementById("elementPill");
    const elementPillLabel = shadow.getElementById("elementPillLabel");

    pageBadge.textContent = `Viewing: ${getPageLabel()}`;

    let messages = loadHistory();
    let streaming = false;
    let abortController = null;
    // pendingAttachment: { kind: "quote"|"image"|"table", label, section, text?, mime_type?, data_base64?, previewUrl?, caption? }
    let pendingAttachment = null;
    let currentHoverTarget = null;
    let currentHoverKind = null;
    let hideElementPillTimer = null;
    let pendingSelection = null;

    function scrollBottom() {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function renderAttachmentBar() {
      if (!pendingAttachment) {
        attBar.classList.remove("visible");
        attPreview.innerHTML = "";
        return;
      }
      attBar.classList.add("visible");
      if (pendingAttachment.kind === "image" && pendingAttachment.previewUrl) {
        attPreview.innerHTML = `
          <img src="${pendingAttachment.previewUrl}" alt="Chart preview" />
          <span class="att-text"><strong>Chart:</strong> ${escapeHtml(pendingAttachment.label)}</span>
        `;
      } else if (pendingAttachment.kind === "table") {
        attPreview.innerHTML = `
          <span class="att-text"><strong>Table:</strong> ${escapeHtml(pendingAttachment.label)}</span>
        `;
      } else {
        attPreview.innerHTML = `
          <span class="att-text">❝ ${escapeHtml(pendingAttachment.label)}</span>
        `;
      }
    }

    function setAttachment(att) {
      pendingAttachment = att;
      renderAttachmentBar();
      setOpen(true);
      setTimeout(() => input.focus(), 60);
    }

    function renderAll() {
      messagesEl.innerHTML = "";
      if (messages.length === 0) {
        const welcome = document.createElement("div");
        welcome.className = "welcome";
        welcome.innerHTML = `
          <div class="welcome-title">Ask questions about Absent from Chronic here.</div>
          <div class="welcome-tip">Highlight text or hover a chart or table to attach it.</div>
        `;
        messagesEl.appendChild(welcome);
        return;
      }

      messages.forEach((m) => {
        messagesEl.appendChild(createMessageNode(m));
      });
      scrollBottom();
    }

    function createMessageNode(m) {
      const div = document.createElement("div");
      div.className = `msg ${m.role}`;
      if (m.role === "user") {
        if (m.attachment) {
          const attDiv = document.createElement("div");
          attDiv.className = "msg-att";
          if (m.attachment.kind === "image" && m.attachment.previewUrl) {
            attDiv.innerHTML = `<img src="${m.attachment.previewUrl}" alt="Chart" /><span>${escapeHtml(m.attachment.label)}</span>`;
          } else if (m.attachment.kind === "image") {
            attDiv.textContent = `[Chart] ${m.attachment.label}`;
          } else if (m.attachment.kind === "table") {
            attDiv.textContent = `[Table] ${m.attachment.label}`;
          } else {
            attDiv.textContent = `❝ ${m.attachment.label}`;
          }
          div.appendChild(attDiv);
        }
        const txt = document.createElement("div");
        txt.textContent = m.content;
        div.appendChild(txt);
      } else if (m.role === "error") {
        div.textContent = m.content;
      } else {
        const body = document.createElement("div");
        body.className = "msg-body";
        body.innerHTML = m.content
          ? renderMarkdown(m.content)
          : '<div class="typing"><span></span><span></span><span></span></div>';
        div.appendChild(body);
        if (m.sources && m.sources.length > 0) {
          div.appendChild(createSourcesNode(m.sources));
        }
      }
      return div;
    }

    function createSourcesNode(sources) {
      const wrap = document.createElement("div");
      wrap.className = "sources";
      sources.forEach((s) => {
        const a = document.createElement("a");
        a.className = "source-chip";
        a.href = s.url;
        if (/^https?:\/\//i.test(s.url)) {
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
        const prefix = s.type === "code" ? "[R] " : "";
        a.textContent = prefix + compactSourceTitle(s.title);
        a.title = s.title;
        wrap.appendChild(a);
      });
      return wrap;
    }

    function setOpen(open) {
      panel.classList.toggle("open", open);
      fab.classList.toggle("is-open", open);
      try {
        sessionStorage.setItem(OPEN_KEY, open ? "1" : "0");
      } catch {
        // ignore
      }
      if (open) {
        scrollBottom();
        setTimeout(() => input.focus(), 50);
      }
    }

    async function sendMessage(text) {
      const trimmed = (text || "").trim();
      if (!trimmed || streaming) return;

      const att = pendingAttachment;
      pendingAttachment = null;
      renderAttachmentBar();

      const historyPayload = messages
        .filter((m) => m.role === "user" || m.role === "assistant")
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content }));

      messages.push({ role: "user", content: trimmed, attachment: att || undefined });
      const assistantMsg = { role: "assistant", content: "", sources: [] };
      messages.push(assistantMsg);
      saveHistory(messages);
      renderAll();

      const assistantNode = messagesEl.lastElementChild;
      const bodyNode = assistantNode.querySelector(".msg-body");

      streaming = true;
      sendBtn.textContent = "Stop";
      input.value = "";
      input.style.height = "auto";
      abortController = new AbortController();

      const requestBody = {
        message: trimmed,
        current_url: window.location.pathname,
        current_title: document.title,
        history: historyPayload,
      };
      if (att) {
        if (att.section) requestBody.selected_section = att.section;
        if (att.kind === "quote" && att.text) {
          requestBody.selected_text = att.text;
        } else if (att.kind === "table" && att.text) {
          requestBody.selected_table = att.text;
        } else if (att.kind === "image" && att.data_base64) {
          requestBody.selected_image = {
            mime_type: att.mime_type,
            data_base64: att.data_base64,
            caption: att.caption || att.label,
          };
        }
      }

      try {
        const resp = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(requestBody),
          signal: abortController.signal,
        });

        if (!resp.ok) {
          let detail = `HTTP ${resp.status}`;
          try {
            const errJson = await resp.json();
            if (errJson && errJson.detail) detail = errJson.detail;
          } catch {
            // ignore
          }
          throw new Error(detail);
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });

          const parts = buffer.split("\n\n");
          buffer = parts.pop() || "";

          for (const part of parts) {
            let evName = "message";
            let dataStr = "";
            for (const line of part.split("\n")) {
              if (line.startsWith("event:")) evName = line.slice(6).trim();
              else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
            }
            if (!dataStr) continue;
            let payload;
            try {
              payload = JSON.parse(dataStr);
            } catch {
              continue;
            }

            if (evName === "sources" && Array.isArray(payload.sources)) {
              assistantMsg.sources = payload.sources;
            } else if (evName === "delta" && payload.text) {
              assistantMsg.content += payload.text;
              bodyNode.innerHTML = renderMarkdown(assistantMsg.content);
              scrollBottom();
            } else if (evName === "error") {
              throw new Error(payload.message || "Assistant error");
            }
          }
        }

        if (!assistantMsg.content.trim()) {
          assistantMsg.content = "(No response received.)";
          bodyNode.innerHTML = renderMarkdown(assistantMsg.content);
        }

        if (assistantMsg.sources.length > 0 && !assistantNode.querySelector(".sources")) {
          assistantNode.appendChild(createSourcesNode(assistantMsg.sources));
        }
        saveHistory(messages);
        scrollBottom();
      } catch (err) {
        if (err.name === "AbortError") {
          assistantMsg.content += "\n\n*(Stopped)*";
          bodyNode.innerHTML = renderMarkdown(assistantMsg.content);
          saveHistory(messages);
        } else {
          messages.pop();
          messages.push({
            role: "error",
            content:
              err.message === "Failed to fetch"
                ? `Cannot reach RAG API (${API_URL}). Make sure the local backend is running.`
                : err.message,
          });
          saveHistory(messages);
          renderAll();
        }
      } finally {
        streaming = false;
        abortController = null;
        sendBtn.textContent = "Send";
        input.focus();
      }
    }

    // --- 1. Text Selection Quote Picker ---
    function hideQuotePill() {
      quotePill.classList.remove("visible");
      pendingSelection = null;
    }

    document.addEventListener("mouseup", (e) => {
      if (host.contains(e.target)) return;
      setTimeout(() => {
        const sel = window.getSelection();
        if (!sel || sel.isCollapsed || sel.rangeCount === 0) {
          hideQuotePill();
          return;
        }
        const text = sel.toString().replace(/\s+/g, " ").trim();
        if (text.length < 8 || text.length > 1500) {
          hideQuotePill();
          return;
        }
        const range = sel.getRangeAt(0);
        const rect = range.getBoundingClientRect();
        if (!rect || (rect.width === 0 && rect.height === 0)) {
          hideQuotePill();
          return;
        }
        const section = findNearestHeading(range.commonAncestorContainer);
        pendingSelection = { text, section };

        const top = Math.max(10, rect.top - 38);
        const left = Math.min(
          window.innerWidth - 170,
          Math.max(10, rect.left + rect.width / 2 - 70)
        );
        quotePill.style.top = `${top}px`;
        quotePill.style.left = `${left}px`;
        quotePill.classList.add("visible");
      }, 10);
    });

    document.addEventListener("mousedown", (e) => {
      if (!host.contains(e.target)) {
        hideQuotePill();
      }
    });

    quotePill.addEventListener("click", () => {
      if (!pendingSelection) return;
      const { text, section } = pendingSelection;
      const label = text.length > 65 ? text.slice(0, 64) + "…" : text;
      hideQuotePill();
      window.getSelection()?.removeAllRanges();
      setAttachment({ kind: "quote", text, section, label });
    });

    // --- 2. Chart (<img>) & Table (<table>) Hover Picker ---
    function positionElementPill(el) {
      const rect = el.getBoundingClientRect();
      if (rect.bottom < 0 || rect.top > window.innerHeight) {
        elementPill.classList.remove("visible");
        return;
      }
      const top = Math.max(10, Math.min(window.innerHeight - 44, rect.top + 10));
      const left = Math.max(10, Math.min(window.innerWidth - 155, rect.right - 148));
      elementPill.style.top = `${top}px`;
      elementPill.style.left = `${left}px`;
      elementPill.classList.add("visible");
    }

    function scheduleHideElementPill() {
      clearTimeout(hideElementPillTimer);
      hideElementPillTimer = setTimeout(() => {
        elementPill.classList.remove("visible");
        currentHoverTarget = null;
        currentHoverKind = null;
      }, 220);
    }

    document.addEventListener("mouseover", (e) => {
      if (host.contains(e.target)) return;
      const img = e.target.closest ? e.target.closest("img") : null;
      if (img && !img.closest("nav, header, .navbar")) {
        const rect = img.getBoundingClientRect();
        if (rect.width >= 180 && rect.height >= 130) {
          clearTimeout(hideElementPillTimer);
          currentHoverTarget = img;
          currentHoverKind = "image";
          elementPillLabel.textContent = "Ask about chart";
          positionElementPill(img);
          return;
        }
      }

      const tbl = e.target.closest ? e.target.closest("table") : null;
      if (tbl && !tbl.closest("nav, header, .navbar")) {
        const rect = tbl.getBoundingClientRect();
        const rows = tbl.querySelectorAll("tr").length;
        const firstCols = tbl.querySelector("tr")?.querySelectorAll("th, td").length || 0;
        if (rect.width >= 180 && rows >= 3 && firstCols >= 2) {
          clearTimeout(hideElementPillTimer);
          currentHoverTarget = tbl;
          currentHoverKind = "table";
          elementPillLabel.textContent = "Ask about table";
          positionElementPill(tbl);
          return;
        }
      }

      if (currentHoverTarget && !currentHoverTarget.contains(e.target)) {
        scheduleHideElementPill();
      }
    });

    elementPill.addEventListener("mouseenter", () => {
      clearTimeout(hideElementPillTimer);
    });
    elementPill.addEventListener("mouseleave", () => {
      scheduleHideElementPill();
    });

    window.addEventListener(
      "scroll",
      () => {
        hideQuotePill();
        if (currentHoverTarget && elementPill.classList.contains("visible")) {
          positionElementPill(currentHoverTarget);
        }
      },
      { passive: true }
    );

    elementPill.addEventListener("click", () => {
      if (!currentHoverTarget) return;
      const el = currentHoverTarget;
      const kind = currentHoverKind;
      elementPill.classList.remove("visible");

      if (kind === "image") {
        try {
          const compressed = compressImageToJpeg(el);
          if (!compressed) return;
          const fig = el.closest("figure");
          const figCap = fig?.querySelector("figcaption")?.innerText?.trim() || "";
          const alt = (el.getAttribute("alt") || "").trim();
          const section = findNearestHeading(el);
          const caption = figCap || alt || section || "Chart on page";
          const label = caption.length > 52 ? caption.slice(0, 51) + "…" : caption;
          setAttachment({
            kind: "image",
            mime_type: compressed.mime_type,
            data_base64: compressed.data_base64,
            previewUrl: compressed.previewUrl,
            caption,
            section,
            label,
          });
        } catch {
          // Cross-origin canvas taint fallback — attach caption only
          const section = findNearestHeading(el);
          const caption = (el.getAttribute("alt") || section || "Chart").trim();
          setAttachment({
            kind: "quote",
            text: `Chart: ${caption}`,
            section,
            label: caption.slice(0, 60),
          });
        }
      } else if (kind === "table") {
        const md = extractTableMarkdown(el);
        if (!md) return;
        const caption = el.querySelector("caption")?.innerText?.trim() || "";
        const section = findNearestHeading(el);
        const label = (caption || section || "Selected table").slice(0, 56);
        setAttachment({
          kind: "table",
          text: md,
          section,
          label,
        });
      }
    });

    attRemove.addEventListener("click", () => {
      pendingAttachment = null;
      renderAttachmentBar();
    });

    fab.addEventListener("click", () => setOpen(!panel.classList.contains("open")));
    closeBtn.addEventListener("click", () => setOpen(false));
    clearBtn.addEventListener("click", () => {
      if (abortController) abortController.abort();
      messages = [];
      pendingAttachment = null;
      renderAttachmentBar();
      saveHistory(messages);
      renderAll();
    });

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (streaming && abortController) {
        abortController.abort();
        return;
      }
      sendMessage(input.value);
    });

    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        form.requestSubmit();
      }
    });

    input.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = Math.min(input.scrollHeight, 96) + "px";
    });

    renderAll();
    if (sessionStorage.getItem(OPEN_KEY) === "1") {
      setOpen(true);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount);
  } else {
    mount();
  }
})();
