(() => {
  // Never mount inside meta-refresh redirect stubs or duplicate mounts
  if (document.querySelector('meta[http-equiv="refresh"]')) return;
  if (window.__afcRagWidgetMounted) return;
  window.__afcRagWidgetMounted = true;

  const STORAGE_KEY = "afc_rag_chat_v1";
  const OPEN_KEY = "afc_rag_open_v1";
  const MAX_CHARS = 800;

  const isLocal =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1";
  const API_URL =
    window.AFC_RAG_API_URL ||
    (isLocal ? "http://127.0.0.1:8001/api/rag/chat" : "/api/rag/chat");

  const STARTER_PROMPTS = [
    "What is this study about?",
    "Explain this page concisely",
    "Where can I find the sex-stratified model results?",
    "How does the R pipeline compute days_absent_total?",
  ];

  function escapeHtml(str) {
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderMarkdown(md) {
    if (!md) return "";
    // Extract fenced code blocks first so their internals aren't mangled
    const codeBlocks = [];
    let text = md.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(
        `<pre class="code-block"><code>${escapeHtml(code.trimEnd())}</code></pre>`
      );
      return `@@CODEBLOCK_${idx}@@`;
    });

    text = escapeHtml(text);

    // Inline code
    text = text.replace(/`([^`\n]+)`/g, '<code class="inline-code">$1</code>');

    // Links: [label](url) — allow only safe relative or http(s) URLs
    text = text.replace(
      /\[([^\]]+)\]\(([^)\s]+)\)/g,
      (_, label, rawUrl) => {
        const url = rawUrl.replace(/&amp;/g, "&");
        if (!/^(\/|https?:\/\/)/i.test(url)) return label;
        const ext = /^https?:\/\//i.test(url)
          ? ' target="_blank" rel="noopener noreferrer"'
          : "";
        return `<a href="${escapeHtml(url)}"${ext}>${label}</a>`;
      }
    );

    // Bold & italic
    text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    text = text.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");

    // Process block structures line-by-line
    const lines = text.split("\n");
    const out = [];
    let inList = false;

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const trimmed = line.trim();

      if (/^@@CODEBLOCK_\d+@@$/.test(trimmed)) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(trimmed);
        continue;
      }

      const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
      if (hMatch) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(`<div class="md-h">${hMatch[2]}</div>`);
        continue;
      }

      const liMatch = trimmed.match(/^[-*•]\s+(.+)$/) || trimmed.match(/^\d+\.\s+(.+)$/);
      if (liMatch) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${liMatch[1]}</li>`);
        continue;
      }

      if (inList) {
        out.push("</ul>");
        inList = false;
      }

      if (!trimmed) {
        out.push('<div class="md-gap"></div>');
      } else {
        out.push(`<p>${trimmed}</p>`);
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
    return raw.length > 38 ? raw.slice(0, 37) + "…" : raw || "Website";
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
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages.slice(-24)));
    } catch {
      // ignore storage quota errors
    }
  }

  function mount() {
    const host = document.createElement("div");
    host.id = "afc-rag-widget-host";
    host.style.position = "fixed";
    host.style.bottom = "20px";
    host.style.right = "20px";
    host.style.zIndex = "2147483000";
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

        .fab {
          display: inline-flex;
          align-items: center;
          gap: 8px;
          background: #2c3e50;
          color: #ffffff;
          border: none;
          border-radius: 999px;
          padding: 12px 18px;
          font-size: 14px;
          font-weight: 600;
          cursor: pointer;
          box-shadow: 0 8px 24px rgba(15, 23, 42, 0.28);
          transition: transform 0.15s ease, background 0.15s ease;
        }
        .fab:hover { background: #1f2d3b; transform: translateY(-1px); }
        .fab .dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: #18bc9c;
          box-shadow: 0 0 0 3px rgba(24, 188, 156, 0.25);
        }

        .panel {
          position: fixed;
          bottom: 76px;
          right: 20px;
          width: 400px;
          max-width: calc(100vw - 24px);
          height: 580px;
          max-height: calc(100vh - 104px);
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 16px;
          box-shadow: 0 20px 50px rgba(15, 23, 42, 0.24);
          display: none;
          flex-direction: column;
          overflow: hidden;
        }
        .panel.open { display: flex; }

        .header {
          background: #2c3e50;
          color: #ffffff;
          padding: 14px 16px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
        }
        .header-title {
          font-size: 14px;
          font-weight: 700;
          line-height: 1.25;
        }
        .header-sub {
          font-size: 11px;
          color: #cbd5e1;
          margin-top: 2px;
        }
        .header-actions {
          display: flex;
          gap: 6px;
        }
        .icon-btn {
          background: rgba(255, 255, 255, 0.12);
          color: #ffffff;
          border: none;
          border-radius: 8px;
          padding: 5px 8px;
          font-size: 12px;
          cursor: pointer;
        }
        .icon-btn:hover { background: rgba(255, 255, 255, 0.22); }

        .messages {
          flex: 1;
          overflow-y: auto;
          padding: 14px;
          display: flex;
          flex-direction: column;
          gap: 12px;
          background: #f8fafc;
        }

        .welcome {
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 12px;
          padding: 12px 14px;
          font-size: 13px;
          line-height: 1.5;
          color: #334155;
        }
        .welcome strong { color: #0f172a; }

        .starters {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
          margin-top: 10px;
        }
        .starter-btn {
          background: #f1f5f9;
          color: #1e293b;
          border: 1px solid #cbd5e1;
          border-radius: 999px;
          padding: 6px 11px;
          font-size: 12px;
          cursor: pointer;
          text-align: left;
          transition: background 0.12s ease, border-color 0.12s ease;
        }
        .starter-btn:hover {
          background: #e2e8f0;
          border-color: #94a3b8;
        }

        .msg {
          max-width: 92%;
          padding: 10px 13px;
          border-radius: 12px;
          font-size: 13px;
          line-height: 1.5;
          word-wrap: break-word;
        }
        .msg.user {
          align-self: flex-end;
          background: #2c3e50;
          color: #ffffff;
          border-bottom-right-radius: 4px;
        }
        .msg.assistant {
          align-self: flex-start;
          background: #ffffff;
          color: #1e293b;
          border: 1px solid #e2e8f0;
          border-bottom-left-radius: 4px;
        }
        .msg.error {
          align-self: flex-start;
          background: #fef2f2;
          color: #991b1b;
          border: 1px solid #fecaca;
        }

        .msg p { margin: 0 0 6px 0; }
        .msg p:last-child { margin-bottom: 0; }
        .msg .md-gap { height: 6px; }
        .msg .md-h { font-weight: 700; margin: 8px 0 4px 0; color: #0f172a; }
        .msg ul { margin: 4px 0 6px 18px; padding: 0; }
        .msg li { margin-bottom: 3px; }
        .msg a { color: #0d9488; text-decoration: underline; font-weight: 500; }
        .msg a:hover { color: #0f766e; }
        .msg .inline-code {
          background: #f1f5f9;
          color: #0f172a;
          padding: 1px 5px;
          border-radius: 4px;
          font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
          font-size: 12px;
        }
        .msg .code-block {
          background: #0f172a;
          color: #e2e8f0;
          padding: 8px 10px;
          border-radius: 8px;
          overflow-x: auto;
          font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
          font-size: 11.5px;
          line-height: 1.4;
          margin: 6px 0;
        }

        .sources {
          margin-top: 8px;
          padding-top: 8px;
          border-top: 1px dashed #e2e8f0;
          display: flex;
          flex-wrap: wrap;
          gap: 5px;
        }
        .source-chip {
          display: inline-block;
          background: #f0fdfa;
          color: #115e59;
          border: 1px solid #99f6e4;
          border-radius: 6px;
          padding: 2px 7px;
          font-size: 11px;
          text-decoration: none !important;
          max-width: 100%;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .source-chip:hover { background: #ccfbf1; }

        .typing {
          display: inline-flex;
          gap: 4px;
          padding: 4px 2px;
        }
        .typing span {
          width: 6px;
          height: 6px;
          border-radius: 50%;
          background: #94a3b8;
          animation: bounce 1.2s infinite ease-in-out;
        }
        .typing span:nth-child(2) { animation-delay: 0.15s; }
        .typing span:nth-child(3) { animation-delay: 0.3s; }
        @keyframes bounce {
          0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; }
          40% { transform: scale(1); opacity: 1; }
        }

        .composer {
          border-top: 1px solid #e2e8f0;
          background: #ffffff;
          padding: 10px 12px;
          display: flex;
          gap: 8px;
          align-items: flex-end;
        }
        .composer textarea {
          flex: 1;
          resize: none;
          border: 1px solid #cbd5e1;
          border-radius: 10px;
          padding: 8px 10px;
          font-family: inherit;
          font-size: 13px;
          line-height: 1.4;
          max-height: 96px;
          outline: none;
        }
        .composer textarea:focus { border-color: #18bc9c; }
        .send-btn {
          background: #18bc9c;
          color: #ffffff;
          border: none;
          border-radius: 10px;
          padding: 9px 14px;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
          white-space: nowrap;
        }
        .send-btn:hover { background: #149c82; }
        .send-btn:disabled { background: #94a3b8; cursor: not-allowed; }
      </style>

      <div class="panel" id="panel" role="dialog" aria-label="Absent from Chronic AI Guide">
        <div class="header">
          <div>
            <div class="header-title">Absent from Chronic · AI Guide</div>
            <div class="header-sub" id="pageBadge"></div>
          </div>
          <div class="header-actions">
            <button class="icon-btn" id="clearBtn" title="Clear conversation">Clear</button>
            <button class="icon-btn" id="closeBtn" title="Close">✕</button>
          </div>
        </div>
        <div class="messages" id="messages"></div>
        <form class="composer" id="form">
          <textarea
            id="input"
            rows="1"
            maxlength="${MAX_CHARS}"
            placeholder="Ask about reports, variables, models, or R code…"
          ></textarea>
          <button type="submit" class="send-btn" id="sendBtn">Send</button>
        </form>
      </div>

      <button class="fab" id="fab" aria-label="Open AI Guide">
        <span class="dot"></span>
        <span>Ask AI</span>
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

    pageBadge.textContent = `Viewing: ${getPageLabel()}`;

    let messages = loadHistory();
    let streaming = false;
    let abortController = null;

    function scrollBottom() {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function renderAll() {
      messagesEl.innerHTML = "";
      if (messages.length === 0) {
        const welcome = document.createElement("div");
        welcome.className = "welcome";
        welcome.innerHTML = `
          <strong>Hi! I'm the research guide for Absent from Chronic.</strong><br>
          Ask me to explain findings, locate tables or reports, compare models, or walk through the R pipeline.
          <div class="starters"></div>
        `;
        const startersEl = welcome.querySelector(".starters");
        STARTER_PROMPTS.forEach((prompt) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "starter-btn";
          btn.textContent = prompt;
          btn.addEventListener("click", () => sendMessage(prompt));
          startersEl.appendChild(btn);
        });
        messagesEl.appendChild(welcome);
        return;
      }

      messages.forEach((m) => {
        const el = createMessageNode(m);
        messagesEl.appendChild(el);
      });
      scrollBottom();
    }

    function createMessageNode(m) {
      const div = document.createElement("div");
      div.className = `msg ${m.role}`;
      if (m.role === "user") {
        div.textContent = m.content;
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
        a.textContent = prefix + s.title;
        a.title = s.title;
        wrap.appendChild(a);
      });
      return wrap;
    }

    function setOpen(open) {
      panel.classList.toggle("open", open);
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

      const historyPayload = messages
        .filter((m) => m.role === "user" || m.role === "assistant")
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content }));

      messages.push({ role: "user", content: trimmed });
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

      try {
        const resp = await fetch(API_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: trimmed,
            current_url: window.location.pathname,
            current_title: document.title,
            history: historyPayload,
          }),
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
          messages.pop(); // remove empty/broken assistant placeholder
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

    fab.addEventListener("click", () => setOpen(!panel.classList.contains("open")));
    closeBtn.addEventListener("click", () => setOpen(false));
    clearBtn.addEventListener("click", () => {
      if (abortController) abortController.abort();
      messages = [];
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
