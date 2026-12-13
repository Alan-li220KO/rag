/* 轻量 Markdown 渲染器（无外部依赖，离线可用）
 * 支持：标题、段落、粗体/斜体/删除线、行内代码、代码块、有序/无序列表（可嵌套）、
 *       引用、表格、分隔线、链接、图片（images/xxx.png 自动映射到 /images/xxx.png）
 * 所有原文先做 HTML 转义，再生成标签，避免模型输出注入脚本。
 */
(function () {
  "use strict";

  const esc = (s) =>
    s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
     .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

  const unesc = (s) =>
    s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"')
     .replace(/&#39;/g, "'").replace(/&amp;/g, "&");

  // 知识库图片统一走 /images/<文件名>，与旧版按文件名查找的逻辑一致；
  // 文件名做 URL 编码，空格、中文、# 等字符都能正确请求
  function mapSrc(src) {
    src = src.trim();
    if (/^(https?:|data:image\/)/i.test(src)) return src;
    let name = src.split("/").pop();
    try { name = decodeURIComponent(name); } catch { /* 原本就没编码 */ }
    return "/images/" + encodeURIComponent(name);
  }

  function safeHref(href) {
    if (/^(https?:|mailto:|#|\/)/i.test(href)) return href;
    if (/^[a-z][a-z0-9+.-]*:/i.test(href)) return "#"; // 拦截 javascript: 等
    return href;
  }

  // LaTeX 公式：有 KaTeX 就渲染，没有就原样显示为等宽文本
  function tex(src, display) {
    src = src.trim();
    if (window.katex) {
      try {
        return window.katex.renderToString(src, {
          displayMode: display, throwOnError: false, strict: "ignore", output: "html",
        });
      } catch { /* 落到下面的原文显示 */ }
    }
    return display
      ? `<pre class="math-raw">${esc(src)}</pre>`
      : `<code class="math-raw">${esc(src)}</code>`;
  }

  // ---- 内嵌 HTML 白名单（MinerU 会把复杂表格输出成 <table>…）----
  // 只放行排版类标签，属性只保留 rowspan/colspan/align，其余一律按文字转义，杜绝脚本注入
  const ALLOWED_TAGS = new Set([
    "table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption", "colgroup", "col",
    "sub", "sup", "br", "b", "strong", "i", "em", "u", "s", "del", "mark", "small", "span",
  ]);
  const VOID_TAGS = new Set(["br", "col"]);
  const TAG_RE = /<(\/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s+[^<>]*?)?)\s*(\/?)>/g;

  function cleanTag(closing, name, attrs) {
    name = name.toLowerCase();
    if (!ALLOWED_TAGS.has(name)) return null;
    if (closing) return VOID_TAGS.has(name) ? "" : `</${name}>`;
    let out = "";
    const re = /([a-zA-Z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/g;
    let m;
    while ((m = re.exec(attrs || ""))) {
      const key = m[1].toLowerCase();
      const val = m[2] ?? m[3] ?? m[4] ?? "";
      if ((key === "rowspan" || key === "colspan") && /^\d{1,3}$/.test(val)) out += ` ${key}="${val}"`;
      else if (key === "align" && /^(left|right|center)$/i.test(val)) out += ` style="text-align:${val.toLowerCase()}"`;
    }
    return `<${name}${out}>`;
  }

  function inline(raw) {
    // 代码、公式、HTML 标签、图片、链接先存入占位符，避免后续规则误伤公式符号、文件名或 URL
    const stash = [];
    const keep = (html) => { stash.push(html); return "\u0000" + (stash.length - 1) + "\u0000"; };
    let s = String(raw);
    s = s.replace(/`([^`\n]+)`/g, (_, c) => keep("<code>" + esc(c) + "</code>"));
    s = s.replace(/\$\$([^$]+?)\$\$/g, (_, m) => keep(tex(m, true)));
    s = s.replace(/\\\(([\s\S]+?)\\\)/g, (_, m) => keep(tex(m, false)));
    s = s.replace(/\$(?!\s*\$)((?:\\\$|[^$\n])+?)\$/g, (_, m) => keep(tex(m, false)));
    s = s.replace(TAG_RE, (m, closing, name, attrs) => {
      const t = cleanTag(closing, name, attrs);
      return t === null ? m : keep(t);
    });
    s = esc(s);
    // 路径允许含空格（MinerU 生成的文件名如 "chapter3-5 _0a78.jpeg"），可带可选标题 "..."
    s = s.replace(/!\[([^\]]*)\]\(\s*([^)]+?)(?:\s+&quot;[^)]*&quot;)?\s*\)/g, (_, alt, src) => {
      src = unesc(src).replace(/^<|>$/g, "");
      const name = src.split("/").pop();
      return keep(`<img src="${esc(mapSrc(src))}" alt="${alt || esc(name)}" loading="lazy" data-name="${esc(name)}">`);
    });
    s = s.replace(/\[([^\]]+)\]\(\s*([^)\s]+)\s*\)/g, (_, text, href) =>
      keep(`<a href="${safeHref(href)}" target="_blank" rel="noopener noreferrer">${text}</a>`));
    s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/__(.+?)__/g, "<strong>$1</strong>");
    s = s.replace(/(^|[^*\w])\*(?!\s)([^*\n]+?)\*(?!\*)/g, "$1<em>$2</em>");
    s = s.replace(/~~(.+?)~~/g, "<del>$1</del>");
    // 占位符可能嵌套（如链接文字里有行内代码/公式），循环还原
    for (let n = 0; n < 4 && s.includes("\u0000"); n++) {
      s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => stash[+i]);
    }
    return s;
  }

  const RE = {
    fence: /^\s*(```|~~~)\s*([\w+-]*)\s*$/,
    mathOpen: /^\s*(\$\$|\\\[)/,
    htmlTable: /^\s*<table[\s>]/i,
    heading: /^(#{1,6})\s+(.*?)\s*#*\s*$/,
    hr: /^\s*([-*_])(\s*\1){2,}\s*$/,
    quote: /^\s*>\s?/,
    list: /^(\s*)([-*+]|\d+[.)])\s+(.*)$/,
    tableSep: /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/,
  };

  const indentOf = (l) => l.match(/^\s*/)[0].replace(/\t/g, "    ").length;
  const isBlank = (l) => !l || !l.trim();

  function isBlockStart(lines, i) {
    const l = lines[i];
    return RE.fence.test(l) || RE.mathOpen.test(l) || RE.htmlTable.test(l) || RE.heading.test(l) || RE.hr.test(l) || RE.quote.test(l) ||
      RE.list.test(l) || (l.includes("|") && i + 1 < lines.length && RE.tableSep.test(lines[i + 1]));
  }

  function splitRow(l) {
    let t = l.trim();
    if (t.startsWith("|")) t = t.slice(1);
    if (t.endsWith("|")) t = t.slice(0, -1);
    return t.split("|").map((c) => c.trim());
  }

  function renderList(block) {
    const base = indentOf(block[0]);
    const first = block[0].match(RE.list);
    const ordered = /\d/.test(first[2]);
    const items = [];
    for (const line of block) {
      const m = line.match(RE.list);
      if (m && indentOf(line) <= base + 1) {
        items.push({ text: m[3], rest: [] });
      } else if (items.length) {
        items[items.length - 1].rest.push(line);
      }
    }
    const tag = ordered ? "ol" : "ul";
    const start = ordered && parseInt(first[2], 10) !== 1 ? ` start="${parseInt(first[2], 10)}"` : "";
    const lis = items.map((it) => {
      const rest = it.rest.filter((l) => !isBlank(l));
      if (!rest.length) return `<li>${inline(it.text)}</li>`;
      const min = Math.min(...rest.map(indentOf));
      const dedented = it.rest.map((l) => l.replace(/\t/g, "    ").slice(Math.min(min, indentOf(l))));
      // 非列表的续行直接接在条目文字后
      const lead = [];
      while (dedented.length && !isBlank(dedented[0]) && !isBlockStart(dedented, 0)) lead.push(dedented.shift());
      const head = inline([it.text, ...lead].join("\n")).replace(/\n/g, "<br>");
      return `<li>${head}${dedented.length ? renderBlocks(dedented) : ""}</li>`;
    });
    return `<${tag}${start}>${lis.join("")}</${tag}>`;
  }

  function renderBlocks(lines) {
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (isBlank(line)) { i++; continue; }

      let m;
      // HTML 表格：收集到 </table> 为止（可能跨多行，也可能整张表在一行里）
      if (RE.htmlTable.test(line)) {
        const buf = [];
        let depth = 0;
        do {
          const l = lines[i++];
          buf.push(l);
          depth += (l.match(/<table[\s>]/gi) || []).length - (l.match(/<\/table>/gi) || []).length;
        } while (i < lines.length && depth > 0);
        // 表格内部的换行不能转成 <br>，否则会被浏览器挤到表格外面
        out.push(`<div class="table-wrap">${inline(buf.join(" "))}</div>`);
        continue;
      }
      // 独立公式块：$$ ... $$ 或 \[ ... \]，可单行也可跨行
      if ((m = line.match(RE.mathOpen))) {
        const close = m[1] === "$$" ? "$$" : "\\]";
        const t = line.trim();
        const rest = t.slice(2);
        if (rest.length >= close.length && rest.endsWith(close) && !rest.slice(0, -close.length).includes(close)) {
          out.push(`<div class="math-block">${tex(rest.slice(0, -close.length), true)}</div>`);
          i++; continue;
        }
        if (!rest.includes(close)) {
          const buf = rest ? [rest] : [];
          i++;
          while (i < lines.length && !lines[i].trim().endsWith(close)) buf.push(lines[i++]);
          if (i < lines.length) { // 结束行可能带着公式尾巴，例如 "x + y $$"
            const last = lines[i].trim().slice(0, -close.length);
            if (last) buf.push(last);
            i++;
          }
          out.push(`<div class="math-block">${tex(buf.join("\n"), true)}</div>`);
          continue;
        }
        // 形如 "$$x$$ 文字" 的情况交给段落按行内处理
      }
      if ((m = line.match(RE.fence))) {
        const marker = m[1];
        const lang = m[2];
        const buf = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith(marker)) buf.push(lines[i++]);
        i++; // 跳过结束标记（流式时可能还没出现）
        out.push(`<pre><code${lang ? ` data-lang="${esc(lang)}"` : ""}>${esc(buf.join("\n"))}</code></pre>`);
        continue;
      }
      if ((m = line.match(RE.heading))) {
        const lvl = Math.min(m[1].length + 1, 6); // 回答内标题整体降一级
        out.push(`<h${lvl}>${inline(m[2])}</h${lvl}>`);
        i++; continue;
      }
      if (RE.hr.test(line)) { out.push("<hr>"); i++; continue; }
      if (RE.quote.test(line)) {
        const buf = [];
        while (i < lines.length && !isBlank(lines[i]) ) buf.push(lines[i++].replace(RE.quote, ""));
        out.push(`<blockquote>${renderBlocks(buf)}</blockquote>`);
        continue;
      }
      if (line.includes("|") && i + 1 < lines.length && RE.tableSep.test(lines[i + 1])) {
        const head = splitRow(line);
        const aligns = splitRow(lines[i + 1]).map((c) =>
          c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : "");
        i += 2;
        const rows = [];
        while (i < lines.length && !isBlank(lines[i]) && lines[i].includes("|")) rows.push(splitRow(lines[i++]));
        const al = (k) => (aligns[k] ? ` style="text-align:${aligns[k]}"` : "");
        out.push(
          `<div class="table-wrap"><table><thead><tr>${head.map((c, k) => `<th${al(k)}>${inline(c)}</th>`).join("")}</tr></thead>` +
          `<tbody>${rows.map((r) => `<tr>${head.map((_, k) => `<td${al(k)}>${inline(r[k] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
        continue;
      }
      if (RE.list.test(line)) {
        const base = indentOf(line);
        const buf = [];
        while (i < lines.length) {
          const l = lines[i];
          if (isBlank(l)) {
            // 空行后如果还是列表项或缩进内容，视为同一个列表
            let j = i + 1;
            while (j < lines.length && isBlank(lines[j])) j++;
            if (j < lines.length && (indentOf(lines[j]) > base || (RE.list.test(lines[j]) && indentOf(lines[j]) >= base))) {
              buf.push(...lines.slice(i, j)); i = j; continue;
            }
            break;
          }
          if (indentOf(l) < base && RE.list.test(l)) break;
          if (buf.length && indentOf(l) <= base && !RE.list.test(l) && isBlockStart(lines, i)) break;
          buf.push(l); i++;
        }
        out.push(renderList(buf));
        continue;
      }
      const buf = [];
      while (i < lines.length && !isBlank(lines[i]) && !(buf.length && isBlockStart(lines, i))) buf.push(lines[i++]);
      out.push(`<p>${inline(buf.join("\n")).replace(/\n/g, "<br>")}</p>`);
    }
    return out.join("");
  }

  window.renderMarkdown = function (text) {
    return renderBlocks(String(text || "").replace(/\r\n?/g, "\n").split("\n"));
  };
})();
