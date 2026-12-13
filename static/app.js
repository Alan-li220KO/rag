(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const thread = $("#thread");
  const empty = $("#empty");
  const form = $("#composer");
  const input = $("#input");
  const sendBtn = $("#send");
  const statusEl = $("#status");
  const tplAnswer = $("#tpl-answer");

  let busy = false;
  let controller = null;
  let lastTurn = null; // { question, el }

  // ---------------- 服务状态 ----------------
  function setStatus(state, text) {
    statusEl.dataset.state = state;
    $(".status-text", statusEl).textContent = text;
  }

  async function pollHealth() {
    try {
      const r = await fetch("/api/health");
      const h = await r.json();
      if (h.ready) return setStatus("ok", `${h.model} 已就绪`);
      if (h.error) return setStatus("err", "索引加载失败：" + h.error);
      setStatus("wait", "正在加载索引…");
    } catch {
      setStatus("err", "连不上服务，请确认 app.py 正在运行");
    }
    setTimeout(pollHealth, 2000);
  }

  async function loadSuggestions() {
    try {
      const r = await fetch("/api/suggestions?n=4");
      const { questions } = await r.json();
      const box = $("#suggest");
      questions.forEach((q) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "suggest-item";
        b.textContent = q;
        b.addEventListener("click", () => ask(q));
        box.appendChild(b);
      });
    } catch { /* 没有示例问题也不影响使用 */ }
  }

  // ---------------- SSE 解析 ----------------
  async function streamChat(question, on, signal) {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal,
    });
    if (!res.ok) {
      let msg = `服务返回 ${res.status}`;
      try { const j = await res.json(); if (j.detail) msg = typeof j.detail === "string" ? j.detail : msg; } catch {}
      throw new Error(msg);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) !== -1) {
        const frame = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        let event = "message", data = "";
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) event = line.slice(6).trim();
          else if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        if (on[event]) on[event](data ? JSON.parse(data) : null);
      }
    }
  }

  // ---------------- 渲染 ----------------
  const nearBottom = () => window.innerHeight + window.scrollY >= document.body.scrollHeight - 120;
  const scrollDown = () => window.scrollTo({ top: document.body.scrollHeight });

  function addQuestion(text) {
    const el = document.createElement("div");
    el.className = "msg question";
    el.textContent = text;
    thread.appendChild(el);
    return el;
  }

  // 流式过程中隐藏还没写完的图片语法，避免闪出半截文字
  const hidePartialImage = (t) => t.replace(/!\[[^\]\n]*(\](\([^)\n]*)?)?$/, "");

  function renderSources(el, payload) {
    // 兼容旧格式（直接是数组）
    const sources = Array.isArray(payload) ? payload : payload.items;
    const relevant = Array.isArray(payload) ? true : payload.relevant;
    const box = $(".sources", el);
    const list = $(".sources-list", el);
    const toggle = $(".sources-toggle", el);
    list.innerHTML = "";
    // 路由判断不需要查知识库（寒暄、无关问题）：像普通聊天一样，不显示引用区
    if (!relevant) {
      box.hidden = true;
      return;
    }
    if (!sources.length) {
      box.hidden = false;
      toggle.textContent = "没有检索到相关原文，回答来自模型自身知识";
      toggle.disabled = true;
      return;
    }
    sources.forEach((s, k) => {
      const li = document.createElement("li");
      li.className = "src";
      const where = s.chunk_index != null ? `第 ${s.chunk_index + 1} 段` : "";
      li.innerHTML = `
        <span class="src-n">${k + 1}</span>
        <div class="src-main">
          <div class="src-head"><span class="src-file"></span><span class="src-where">${where}</span></div>
          <div class="src-body md"></div>
          <button type="button" class="src-more">展开全文</button>
        </div>`;
      $(".src-file", li).textContent = s.source;
      $(".src-body", li).innerHTML = window.renderMarkdown(s.content);
      $(".src-more", li).addEventListener("click", (e) => {
        const open = li.classList.toggle("open");
        e.currentTarget.textContent = open ? "收起" : "展开全文";
      });
      list.appendChild(li);
    });
    toggle.textContent = `引用了 ${sources.length} 段原文`;
    toggle.disabled = false;
    box.hidden = false;
  }

  // 列表可见后才能测量高度：内容不长的段落不需要“展开”按钮
  function markShort(list) {
    list.querySelectorAll(".src:not(.measured)").forEach((li) => {
      const body = $(".src-body", li);
      if (body.scrollHeight <= body.clientHeight + 4) li.classList.add("short");
      li.classList.add("measured");
    });
  }

  function setBusy(v) {
    busy = v;
    sendBtn.textContent = v ? "停止" : "发送";
    sendBtn.classList.toggle("stop", v);
    sendBtn.setAttribute("aria-label", v ? "停止生成" : "发送问题");
    form.classList.toggle("busy", v);
  }

  async function ask(question, reuseEl) {
    question = question.trim();
    if (!question || busy) return;
    empty.hidden = true;

    if (lastTurn) $("[data-act=regen]", lastTurn.el).hidden = true;

    let el = reuseEl;
    if (!el) {
      addQuestion(question);
      el = tplAnswer.content.firstElementChild.cloneNode(true);
      thread.appendChild(el);
    }
    const md = $(".md", el);
    const actions = $(".actions", el);
    $(".sources", el).hidden = true;
    $(".sources-list", el).hidden = true;
    $(".sources-toggle", el).setAttribute("aria-expanded", "false");
    el.querySelectorAll(".note").forEach((n) => n.remove());
    actions.hidden = true;
    el.dataset.raw = "";
    md.innerHTML = `<p class="pending">正在思考…</p>`;
    md.classList.add("streaming");
    lastTurn = { question, el };
    scrollDown();

    controller = new AbortController();
    setBusy(true);
    let raw = "";
    let frame = 0;
    const paint = () => {
      frame = 0;
      const stick = nearBottom();
      md.innerHTML = window.renderMarkdown(hidePartialImage(raw)) || `<p class="pending">正在生成回答…</p>`;
      if (stick) scrollDown();
    };

    let failed = null;
    let truncated = false;
    try {
      await streamChat(question, {
        sources: (s) => {
          renderSources(el, s);
          if (!raw) md.innerHTML = `<p class="pending">正在生成回答…</p>`;
        },
        token: (d) => {
          raw += d.t;
          if (!frame) frame = requestAnimationFrame(paint);
        },
        error: (d) => { failed = d.message; },
        done: (d) => { if (d && d.truncated) truncated = true; },
      }, controller.signal);
    } catch (e) {
      if (e.name !== "AbortError") failed = e.message || "网络错误";
    }

    if (frame) cancelAnimationFrame(frame);
    const stopped = controller.signal.aborted;
    controller = null;
    md.classList.remove("streaming");
    md.innerHTML = window.renderMarkdown(raw);
    el.dataset.raw = raw;

    if (failed) addNote(el, "error", failed);
    else if (stopped) addNote(el, "", raw ? "已停止生成" : "已停止，未生成内容");
    else if (truncated) addNote(el, "", "回答达到长度上限被截断，可在 config.py 调大 LLM_MAX_TOKENS");

    actions.hidden = false;
    $("[data-act=copy]", el).hidden = !raw;
    $("[data-act=regen]", el).hidden = false;
    setBusy(false);
    input.focus();
  }

  function addNote(el, kind, text) {
    const n = document.createElement("p");
    n.className = "note" + (kind ? " " + kind : "");
    n.textContent = text;
    $(".md", el).after(n);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
  }

  // ---------------- 事件 ----------------
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (busy) { controller && controller.abort(); return; }
    const q = input.value;
    if (!q.trim()) return;
    input.value = "";
    autosize();
    ask(q);
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!busy) form.requestSubmit(); // 生成中按 Enter 不应触发“停止”
    }
  });

  function autosize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 200) + "px";
  }
  input.addEventListener("input", autosize);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && busy && controller) controller.abort();
  });

  thread.addEventListener("click", async (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    const answer = btn.closest(".answer");
    if (btn.classList.contains("sources-toggle")) {
      const list = $(".sources-list", answer);
      list.hidden = !list.hidden;
      btn.setAttribute("aria-expanded", String(!list.hidden));
      if (!list.hidden) markShort(list);
      return;
    }
    if (btn.dataset.act === "copy") {
      await copyText(answer.dataset.raw || "");
      btn.textContent = "已复制";
      setTimeout(() => (btn.textContent = "复制"), 1500);
    } else if (btn.dataset.act === "regen" && lastTurn && lastTurn.el === answer) {
      ask(lastTurn.question, answer);
    }
  });

  // 点击回答中的图片：新标签页查看原图
  thread.addEventListener("click", (e) => {
    if (e.target.tagName === "IMG" && e.target.closest(".md")) window.open(e.target.src, "_blank");
  });

  // 图片不存在时给出明确提示
  thread.addEventListener("error", (e) => {
    const img = e.target;
    if (img.tagName !== "IMG") return;
    const s = document.createElement("span");
    s.className = "img-missing";
    s.textContent = `图片缺失：${img.dataset.name || img.alt}`;
    img.replaceWith(s);
  }, true);

  pollHealth();
  loadSuggestions();
  input.focus();
})();
