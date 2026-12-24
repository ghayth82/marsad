// عارض Markdown صغير لدليل التدريب: عناوين، فقرات، قوائم مرقّمة ونقطية، جداول، اقتباس، **عريض** و`رمز`.
// يبني عناصر React (لا HTML خام)، فلا يُنفَّذ شيء من النص.
import type { ReactNode } from "react";

export type MdBlock =
  | { t: "h"; level: number; text: string; id: string }
  | { t: "p"; text: string }
  | { t: "ol" | "ul"; items: string[] }
  | { t: "table"; head: string[]; rows: string[][] }
  | { t: "quote"; text: string }
  | { t: "hr" };

/** معرّف ثابت للعنوان (للروابط داخل الصفحة وفهرسها). */
export function slug(text: string): string {
  return "m-" + text.replace(/[«»"'`*()\[\]:،,.؟?!]/g, "").trim().replace(/\s+/g, "-").slice(0, 60);
}

export function parseMd(src: string): MdBlock[] {
  const lines = src.replace(/^---\n[\s\S]*?\n---\n/, "").split(/\r?\n/);
  const out: MdBlock[] = [];
  let i = 0;
  const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    const h = l.match(/^(#{1,4})\s+(.*)$/);
    if (h) { out.push({ t: "h", level: h[1].length, text: h[2].trim(), id: slug(h[2]) }); i++; continue; }
    if (/^---+\s*$/.test(l)) { out.push({ t: "hr" }); i++; continue; }
    if (/^\s*\|/.test(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = cells(l); const rows: string[][] = [];
      i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) { rows.push(cells(lines[i])); i++; }
      out.push({ t: "table", head, rows }); continue;
    }
    if (/^\s*\d+[.)]\s+/.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*\d+[.)]\s+/, "")); i++;
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*\d+[.)]\s+/.test(lines[i])) { items[items.length - 1] += " " + lines[i].trim(); i++; } }
      out.push({ t: "ol", items }); continue;
    }
    if (/^\s*[-*]\s+/.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*[-*]\s+/, "")); i++; }
      out.push({ t: "ul", items }); continue;
    }
    if (/^>\s?/.test(l)) {
      const q: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) { q.push(lines[i].replace(/^>\s?/, "")); i++; }
      out.push({ t: "quote", text: q.join(" ") }); continue;
    }
    const p: string[] = [l.trim()];
    i++;
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|\s*\d+[.)]\s|\s*[-*]\s|>|\s*\|)/.test(lines[i])) { p.push(lines[i].trim()); i++; }
    out.push({ t: "p", text: p.join(" ") });
  }
  return out;
}

/** **عريض** و`رمز` داخل السطر. */
export function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const rx = /(\*\*([^*]+)\*\*|`([^`]+)`)/g;
  let last = 0; let m: RegExpExecArray | null; let k = 0;
  while ((m = rx.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    parts.push(m[2] !== undefined ? <b key={k++}>{m[2]}</b> : <code key={k++}>{m[3]}</code>);
    last = m.index + m[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function MdView({ blocks }: { blocks: MdBlock[] }) {
  return (
    <>
      {blocks.map((b, i) => {
        switch (b.t) {
          case "h": {
            const H = (`h${Math.min(6, b.level + 0)}`) as "h2";
            return <H key={i} id={b.id}>{inline(b.text)}</H>;
          }
          case "p": return <p key={i}>{inline(b.text)}</p>;
          case "ol": return <ol key={i}>{b.items.map((x, j) => <li key={j}>{inline(x)}</li>)}</ol>;
          case "ul": return <ul key={i}>{b.items.map((x, j) => <li key={j}>{inline(x)}</li>)}</ul>;
          case "quote": return <blockquote key={i}>{inline(b.text)}</blockquote>;
          case "hr": return <hr key={i} />;
          case "table": return (
            <div key={i} className="tw"><table>
              <thead><tr>{b.head.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
              <tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k}>{inline(c)}</td>)}</tr>)}</tbody>
            </table></div>);
        }
        return null;
      })}
    </>
  );
}
