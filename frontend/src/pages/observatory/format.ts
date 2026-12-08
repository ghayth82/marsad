// تنسيق نص النشرة البسيط (نظير backend/marsad/observatory/bulletin.py: blocks):
// سطر يبدأ بـ «- » بند قائمة، والسطر المزاح بمسافتين تحت البند يُلحق به، و**نص** عريض.

export type Block = { kind: "p"; text: string } | { kind: "list"; items: string[] };

export function blocks(body: string): Block[] {
  const out: Block[] = [];
  let items: string[] = [];
  const flush = () => { if (items.length) { out.push({ kind: "list", items }); items = []; } };
  for (const raw of (body ?? "").split("\n")) {
    const line = raw.trimEnd();
    if (!line.trim()) { flush(); continue; }
    const t = line.trimStart();
    if ((t.startsWith("- ") || t.startsWith("• ")) && !raw.startsWith("  ")) items.push(t.slice(2).trim());
    else if (raw.startsWith("  ") && items.length) items[items.length - 1] += " — " + line.trim();
    else { flush(); out.push({ kind: "p", text: line.trim() }); }
  }
  flush();
  return out;
}

/** «**عريض**» ← أجزاء: [{text, bold}] */
export function boldParts(s: string): { text: string; bold: boolean }[] {
  const out: { text: string; bold: boolean }[] = [];
  const re = /\*\*(.+?)\*\*/g;
  let last = 0;
  for (let m = re.exec(s); m; m = re.exec(s)) {
    if (m.index > last) out.push({ text: s.slice(last, m.index), bold: false });
    out.push({ text: m[1], bold: true });
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push({ text: s.slice(last), bold: false });
  return out;
}

/** يلف النص المحدد بعلامتي العريض، أو يضع «- » أول السطر الحالي. يعيد النص الجديد وموضع المؤشر. */
export function applyFormat(text: string, start: number, end: number, kind: "bold" | "bullet"): { text: string; caret: number } {
  if (kind === "bold") {
    const sel = text.slice(start, end) || "نص";
    const next = `${text.slice(0, start)}**${sel}**${text.slice(end)}`;
    return { text: next, caret: start + sel.length + 4 };
  }
  const lineStart = text.lastIndexOf("\n", Math.max(0, start - 1)) + 1;
  if (text.slice(lineStart, lineStart + 2) === "- ") return { text, caret: end };
  return { text: `${text.slice(0, lineStart)}- ${text.slice(lineStart)}`, caret: end + 2 };
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const inlineHtml = (s: string) => boldParts(s).map((p) => (p.bold ? `<b>${esc(p.text)}</b>` : esc(p.text))).join("");

/** نص القسم ← HTML بسيط لمحرر «ما تراه هو ما يُنشر»: فقرات وقوائم وعريض فقط. */
export function mdToHtml(body: string): string {
  const out = blocks(body).map((b) => (b.kind === "list"
    ? `<ul>${b.items.map((x) => `<li>${inlineHtml(x)}</li>`).join("")}</ul>`
    : `<p>${inlineHtml(b.text)}</p>`));
  return out.join("") || "<p><br></p>";
}

type NodeLike = { nodeType: number; nodeName: string; textContent: string | null; childNodes: ArrayLike<NodeLike> };

function inlineMd(n: NodeLike): string {
  if (n.nodeType === 3) return (n.textContent ?? "").replace(/\s+/g, " ");
  const name = n.nodeName.toUpperCase();
  if (name === "BR") return " ";
  const inner = Array.from(n.childNodes).map(inlineMd).join("");
  if ((name === "B" || name === "STRONG") && inner.trim()) {
    const lead = inner.match(/^\s*/)![0], tail = inner.match(/\s*$/)![0];
    return `${lead}**${inner.trim()}**${tail}`;
  }
  return inner;
}

/** HTML المحرر ← نص القسم المخزّن («- » للبند و**عريض**). كل ما عدا الفقرات والقوائم والعريض يُتجاهل تنسيقه ويبقى نصه. */
export function htmlToMd(root: NodeLike): string {
  const lines: string[] = [];
  let para = "";
  const flush = () => { const t = para.trim(); if (t) lines.push(t); para = ""; };
  for (const n of Array.from(root.childNodes)) {
    const name = n.nodeType === 1 ? n.nodeName.toUpperCase() : "";
    if (name === "UL" || name === "OL") {
      flush();
      for (const li of Array.from(n.childNodes)) {
        const t = inlineMd(li).trim();
        if (t) lines.push(`- ${t}`);
      }
    } else if (name === "P" || name === "DIV" || /^H[1-6]$/.test(name) || name === "LI") {
      flush();
      const nested = Array.from(n.childNodes).some((c) => ["UL", "OL", "P", "DIV"].includes(c.nodeName.toUpperCase()));
      if (nested) { const sub = htmlToMd(n); if (sub) lines.push(sub); }
      else { const t = inlineMd(n).trim(); if (t) lines.push(t); }
    } else if (name === "BR") {
      flush();
    } else {
      para += inlineMd(n);
    }
  }
  flush();
  return lines.join("\n");
}
