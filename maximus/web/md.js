// Small Markdown renderer. It builds elements directly and never uses innerHTML, so nothing in a reply can run as code.

const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };

const INLINE = /(`+)([\s\S]+?)\1|\*\*([\s\S]+?)\*\*|__([\s\S]+?)__|~~([\s\S]+?)~~|\*(?!\s)([^*\n]+?)\*|\b_(?!\s)([^_\n]+?)_\b|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;

function link(href, text) { const a = el("a", text); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; a.title = href; return a; }

function inline(parent, text) {
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) parent.append(text.slice(last, m.index));
    last = m.index + m[0].length;
    if (m[2] != null) parent.append(el("code", m[2].trim()));
    else if (m[3] ?? m[4]) parent.append(inline(el("strong"), m[3] ?? m[4]));
    else if (m[5]) parent.append(inline(el("s"), m[5]));
    else if (m[6] ?? m[7]) parent.append(inline(el("em"), m[6] ?? m[7]));
    else if (m[9]) parent.append(link(m[9], m[8]));
    else parent.append(link(m[10], m[10]));
  }
  if (last < text.length) parent.append(text.slice(last));
  return parent;
}

const WORDS = /\b(?:function|const|let|var|return|if|else|for|while|class|import|from|export|def|async|await|try|except|catch|finally|raise|throw|new|in|of|is|not|and|or|None|null|True|False|true|false|self|this|public|private|static|void|int|string|bool|fn|match|with|as|lambda|yield|elif|pass|break|continue|switch|case|do|then|fi|echo|foreach|param|begin|process|end)\b/;
const TOKEN = new RegExp(`("(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*'|\`(?:\\\\.|[^\`\\\\])*\`)|(#[^\\n]*|\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/)|\\b(\\d[\\w.]*)\\b|(${WORDS.source})`, "g");

function code(text, lang) {
  const box = el("div", null, "code"), head = el("div", null, "code-head"), copy = el("button", "Copy"), pre = el("pre"), c = el("code");
  copy.type = "button";
  copy.onclick = async () => { await navigator.clipboard.writeText(text); copy.textContent = "Copied"; setTimeout(() => copy.textContent = "Copy", 1200); };
  head.append(el("span", lang || "code"), copy);
  if (text.length < 20000) {
    let last = 0;
    for (const m of text.matchAll(TOKEN)) {
      c.append(text.slice(last, m.index));
      c.append(el("span", m[0], m[1] ? "s" : m[2] ? "c" : m[3] ? "n" : "k"));
      last = m.index + m[0].length;
    }
    c.append(text.slice(last));
  } else c.textContent = text;
  pre.append(c); box.append(head, pre);
  return box;
}

const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

function list(lines, start) {
  const first = lines[start].match(ITEM), indent = first[1].length, root = el(/\d/.test(first[2]) ? "ol" : "ul");
  if (/\d/.test(first[2])) root.start = parseInt(first[2]);
  let i = start, li = null;
  while (i < lines.length) {
    const m = lines[i].match(ITEM);
    if (m && m[1].length > indent + 1 && li) { const [sub, next] = list(lines, i); li.append(sub); i = next; continue; }
    if (m && m[1].length < indent) break;
    if (m) {
      li = el("li");
      const task = m[3].match(/^\[([ xX])\]\s+(.*)$/);
      if (task) { const box = el("input"); box.type = "checkbox"; box.checked = task[1] !== " "; box.disabled = true; li.className = "task"; li.append(box); inline(li, task[2]); }
      else inline(li, m[3]);
      root.append(li); i++; continue;
    }
    if (li && /^\s{2,}\S/.test(lines[i])) { li.append(" "); inline(li, lines[i].trim()); i++; continue; }
    break;
  }
  return [root, i];
}

const cells = row => row.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());

export function render(text) {
  const out = document.createDocumentFragment(), lines = text.replace(/\r/g, "").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = line.match(/^\s*(```+|~~~+)\s*([\w+#.-]*)/);
    if (fence) {
      const body = []; i++;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i++]);
      i++; out.append(code(body.join("\n"), fence[2])); continue;
    }
    const head = line.match(/^(#{1,6})\s+(.*)$/);
    if (head) { out.append(inline(el("h" + Math.min(head[1].length + 2, 6)), head[2])); i++; continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { out.append(el("hr")); i++; continue; }
    if (/^\s*>/.test(line)) {
      const body = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) body.push(lines[i++].replace(/^\s*>\s?/, ""));
      const q = el("blockquote"); q.append(render(body.join("\n"))); out.append(q); continue;
    }
    if (line.includes("|") && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[i + 1] || "")) {
      const wrap = el("div", null, "table"), table = el("table"), tr = el("tr");
      for (const c of cells(line)) tr.append(inline(el("th"), c));
      table.append(tr); i += 2;
      while (i < lines.length && lines[i].includes("|")) { const r = el("tr"); for (const c of cells(lines[i++])) r.append(inline(el("td"), c)); table.append(r); }
      wrap.append(table); out.append(wrap); continue;
    }
    if (ITEM.test(line)) { const [node, next] = list(lines, i); out.append(node); i = next; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^\s*(```|~~~|#{1,6}\s|>)/.test(lines[i]) && !(para.length && ITEM.test(lines[i]))) para.push(lines[i++]);
    const p = el("p");
    para.forEach((l, n) => { if (n) p.append(el("br")); inline(p, l.trim()); });
    out.append(p);
  }
  return out;
}

export const plain = text => text.replace(/```[\s\S]*?```/g, " (code) ").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/https?:\/\/\S+/g, "a link").replace(/([^\s.,:;!?])[ \t]*\n[ \t]*\n/g, "$1. ").replace(/([^\s.,:;!?])[ \t]*\n(?=[ \t]*[-+*] )/g, "$1,\n").replace(/^[ \t]*[-+*] +/gm, "").replace(/[*_`#>|~]/g, "").replace(/\s+/g, " ").trim();
