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
