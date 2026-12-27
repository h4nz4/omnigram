import type { Mark } from "./data";

/** Telegram Desktop's way of typing formatting, both ways: `**bold**` in the field, marks at Telegram. */
const SIGNS: [string, string][] = [["bold", "**"], ["italic", "__"], ["strike", "~~"], ["spoiler", "||"]];

export function parse(source: string): { text: string; marks: Mark[] } {
  const marks: Mark[] = [];
  let text = "";
  const open: Record<string, number | undefined> = {};
  for (let i = 0; i < source.length; ) {
    const rest = source.slice(i);
    const block = rest.match(/^```(?:(\w+)\n)?\n?([\s\S]+?)\n?```/);
    const code = !block && rest.match(/^`([^`\n]+)`/);
    const link = !block && !code && rest.match(/^\[([^\]\n]+)\]\(((?:https?:\/\/|tg:\/\/|mailto:)[^\s)]+|u\d+)\)/);
    if (block) { marks.push({ t: "pre", o: text.length, l: block[2].length, v: block[1] ?? "" }); text += block[2]; i += block[0].length; continue; }
    if (code) { marks.push({ t: "code", o: text.length, l: code[1].length }); text += code[1]; i += code[0].length; continue; }
    if (link) { const inner = parse(link[1]); marks.push({ t: /^u\d+$/.test(link[2]) ? "person" : "link", o: text.length, l: inner.text.length, v: link[2] }, ...inner.marks.map((m) => ({ ...m, o: m.o + text.length }))); text += inner.text; i += link[0].length; continue; }
    const sign = SIGNS.find(([, s]) => rest.startsWith(s));
    if (sign) {
      const [t, s] = sign; const from = open[t];
      if (from !== undefined) { if (text.length > from) marks.push({ t, o: from, l: text.length - from }); else text += s + s; open[t] = undefined; i += s.length; continue; }
      // Only a pair is formatting; a lone ** stays as it was typed.
      const close = source.indexOf(s, i + s.length);
      if (close > i + s.length && !/\s/.test(source[i + s.length])) { open[t] = text.length; i += s.length; continue; }
      text += s; i += s.length; continue;
    }
    text += source[i++];
  }
  return trim(text, marks);
}
function trim(text: string, marks: Mark[]) {
  const start = text.length - text.trimStart().length; const end = text.trimEnd().length;
  return { text: text.trim(), marks: marks.map((m) => { const o = Math.max(m.o, start); return { ...m, o: o - start, l: Math.min(m.o + m.l, end) - o }; }).filter((m) => m.l > 0).sort((a, b) => a.o - b.o || b.l - a.l) };
}

/** Back to what can be typed, for editing and drafts. */
export function unparse(text: string, marks: Mark[] = []): string {
  const starts: [number, string][] = []; const ends: [number, string][] = [];
  // The outer one opens first and closes last.
  for (const m of [...marks].sort((x, y) => x.o - y.o || y.l - x.l)) {
    const sign = SIGNS.find(([t]) => t === m.t)?.[1];
    const [a, b] = sign ? [sign, sign] : m.t === "code" ? ["`", "`"] : m.t === "pre" ? [`\`\`\`${m.v ? `${m.v}\n` : "\n"}`, "\n```"] : m.t === "link" || m.t === "person" ? ["[", `](${m.v})`] : ["", ""];
    if (a) { starts.push([m.o, a]); ends.unshift([m.o + m.l, b]); }
  }
  const put = [...ends.sort((x, y) => x[0] - y[0]).map((e) => [...e, 0] as const), ...starts.map((e) => [...e, 1] as const)].sort((x, y) => x[0] - y[0] || x[2] - y[2]);
  let out = ""; let at = 0;
  for (const [pos, s] of put) { out += text.slice(at, pos) + s; at = pos; }
  return out + text.slice(at);
}

/** Telegram takes 4096 letters a message. A longer text goes in several, cut at a line or a space. */
export function split(text: string, marks: Mark[], most = 4096): { text: string; marks: Mark[] }[] {
  const parts: { text: string; marks: Mark[] }[] = [];
  for (let from = 0; from < text.length; ) {
    let to = Math.min(from + most, text.length);
    if (to < text.length) { const piece = text.slice(from, to); const cut = Math.max(piece.lastIndexOf("\n"), piece.lastIndexOf(" ")); if (cut > most / 2) to = from + cut + 1; else if (/[\ud800-\udbff]/.test(text[to - 1])) to--; }
    const inside = marks.map((m) => { const o = Math.max(m.o, from); return { ...m, o: o - from, l: Math.min(m.o + m.l, to) - o }; }).filter((m) => m.l > 0);
    parts.push(trim(text.slice(from, to), inside)); from = to;
  }
  return parts.filter((p) => p.text);
}
