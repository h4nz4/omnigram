import { Fragment, memo, type ReactNode, useState } from "react";
import { CustomEmoji } from "./media";
import { browse, follow, type Mark, openChat, openName, say } from "./data";

function Spoiler({ children }: { children: ReactNode }) {
  const [on, setOn] = useState(false);
  return <span className={`spoiler ${on ? "on" : ""}`} onClick={on ? undefined : (e) => { e.preventDefault(); e.stopPropagation(); setOn(true); }}>{children}</span>;
}
/** A message's text with its formatting. Links lead to chats here or to the browser. */
export const Rich = memo(function Rich({ account, text, marks = [], onCommand, onTag }: { account: string; text: string; marks?: Mark[]; onCommand?(c: string): void; onTag?(t: string): void }) {
  const wrap = (m: Mark, inner: ReactNode, key: number, all: string): ReactNode => {
    const link = (run: () => void, title?: string) => <a key={key} href="#" title={title} onClick={(e) => { e.preventDefault(); e.stopPropagation(); run(); }}>{inner}</a>;
    switch (m.t) {
      case "bold": return <b key={key}>{inner}</b>; case "italic": return <i key={key}>{inner}</i>; case "under": return <u key={key}>{inner}</u>; case "strike": return <s key={key}>{inner}</s>;
      case "code": return <code key={key} title="Copy" onClick={() => { void navigator.clipboard.writeText(all); say("Copied"); }}>{inner}</code>;
      case "pre": return <pre key={key}><button type="button" onClick={() => { void navigator.clipboard.writeText(all); say("Copied"); }}>{m.v || "Copy"}</button>{inner}</pre>;
      case "quote": return <blockquote key={key}>{inner}</blockquote>;
      case "spoiler": return <Spoiler key={key}>{inner}</Spoiler>;
      case "url": return link(() => follow(account, all)); case "link": return link(() => follow(account, m.v!, true), m.v);
      case "email": return link(() => browse(`mailto:${all}`)); case "phone": return link(() => { void navigator.clipboard.writeText(all); say("Number copied"); });
      case "mention": return link(() => void openName(account, all.slice(1))); case "person": return link(() => openChat(account, m.v!));
      case "command": return onCommand ? link(() => onCommand(all)) : <Fragment key={key}>{inner}</Fragment>; case "tag": return onTag ? link(() => onTag(all)) : <Fragment key={key}>{inner}</Fragment>;
      case "emoji": return <CustomEmoji key={key} account={account} id={m.v!} alt={all} />;
      default: return <Fragment key={key}>{inner}</Fragment>;
    }
  };
  // Marks can lie inside each other; one that overlaps another is cut where that one ends.
  const build = (from: number, to: number, list: Mark[]): ReactNode[] => {
    const out: ReactNode[] = []; let at = from;
    for (let i = 0; i < list.length; ) {
      const m = list[i]; const [a, b] = [Math.max(m.o, at), Math.min(m.o + m.l, to)];
      if (b <= a) { i++; continue; }
      if (a > at) out.push(text.slice(at, a));
      const inside: Mark[] = []; const after: Mark[] = []; let j = i + 1;
      for (; j < list.length && list[j].o < b; j++) { inside.push(list[j]); const end = list[j].o + list[j].l; if (end > b) after.push({ ...list[j], o: b, l: end - b }); }
      out.push(wrap(m, build(a, b, inside), a * 100 + i, text.slice(a, b)));
      at = b; list = [...after, ...list.slice(j)]; i = 0;
    }
    if (at < to) out.push(text.slice(at, to));
    return out;
  };
  return <>{build(0, text.length, [...marks].sort((a, b) => a.o - b.o || b.l - a.l))}</>;
});
