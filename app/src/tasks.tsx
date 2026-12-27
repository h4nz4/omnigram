import { Flame, Handshake, Heart, Pause, Play, Sparkle, X } from "@phosphor-icons/react";
import { useState } from "react";
import { castLine, castToggle } from "./panels";
import { count, num, useStore } from "./store";
import { Bar, Button, IconButton, PageRow, PanelHead, Pick, Row } from "./ui";

/** Everything that runs right now, in one place, with its pause and stop. */
export function Running({ onClose }: { onClose(): void }) {
  const s = useStore();
  const casts = s.broadcasts.filter((b) => b.state !== "done");
  const on = (n: number) => count(n, "account");
  const warm = s.accounts.filter((a) => a.warm).length, auto = s.accounts.filter((a) => a.ai === "auto").length, greet = s.accounts.filter((a) => a.greet || a.words).length, react = s.channels.filter((c) => c.react || c.comments || c.words).length;
  return <section className="panel" aria-label="Running now"><PanelHead title="Running now" onClose={onClose} /><div className="panel-body">
    {casts.map((b) => <div className="need slim" key={b.id}><button type="button" className="need-text" onClick={() => s.open({ type: "broadcast", id: b.id })}><b>{b.title}</b><span>{castLine(b)}</span>{b.state !== "planned" && <Bar value={b.sent} max={b.total} label="Sent" />}</button>
      {b.state !== "planned" && <IconButton label={b.state === "running" ? "Pause" : "Continue"} onClick={() => castToggle(b)}>{b.state === "running" ? <Pause size={20} weight="fill" /> : <Play size={20} weight="fill" />}</IconButton>}</div>)}
    {s.jobs.map((j) => <div className="need slim" key={j.id}><span className="need-text"><b>{j.title}</b><span>{j.paused ? "Paused at " : ""}{num(j.done)} of {num(j.total)}, {s.accounts.find((a) => a.id === j.accountId)?.name}</span><Bar value={j.done} max={j.total} label={j.title} /></span>
      <IconButton label={j.paused ? "Continue" : "Pause"} onClick={() => s.act(j.paused ? "Continuing" : "Paused", (x) => ({ jobs: x.jobs.map((y) => (y.id === j.id ? { ...y, paused: !j.paused } : y)) }))}>{j.paused ? <Play size={20} weight="fill" /> : <Pause size={20} weight="fill" />}</IconButton>
      <IconButton label="Stop for good" onClick={() => s.act(`Stopped after ${num(j.done)}`, (x) => ({ jobs: x.jobs.filter((y) => y.id !== j.id) }))}><X size={20} /></IconButton></div>)}
    {!casts.length && !s.jobs.length && <p className="none">No broadcast or other task is running</p>}
    <div className="rows"><h3 className="group">On all the time</h3><div className="choices">
      <PageRow icon={Sparkle} label="AI answers chats" value={on(auto)} onClick={() => s.go("accounts")} /><PageRow icon={Flame} label="Warm-up" value={on(warm)} onClick={() => s.go("accounts")} />
      <PageRow icon={Handshake} label="Greetings and word alerts" value={on(greet)} onClick={() => s.go("accounts")} /><PageRow icon={Heart} label="Reactions and blocked words" value={count(react, "channel")} onClick={() => s.go("channels")} /></div></div>
  </div></section>;
}

/** Joining, from the search result or from several chosen accounts. */
export function Join({ link = "", onClose }: { link?: string; onClose(): void }) {
  const s = useStore();
  const able = s.accounts.filter((a) => a.state === "ok");
  const picked = able.filter((a) => s.picked.includes(a.id));
  const [text, setText] = useState(link);
  const [one, setOne] = useState(able[0]?.id ?? "");
  const links = [...new Set(text.split(/[\s,]+/).filter((x) => /^(@|https?:\/\/t\.me\/|t\.me\/)[\w+/-]{3,}$/.test(x)))];
  const who = picked.length ? picked.length : one ? 1 : 0;
  return <section className="panel" aria-label="Join"><PanelHead title="Join a channel or group" onClose={onClose} /><div className="panel-body">
    <label className="field first">Links or usernames<textarea rows={4} autoFocus placeholder={"@clay_and_co\nt.me/+invite"} value={text} onChange={(e) => setText(e.target.value)} /><small>{text.trim() ? `${count(links.length, "link")} found` : "One per line"}</small></label>
    <div className="rows flat"><Row label="Who joins" note={picked.length ? picked.slice(0, 3).map((a) => a.name).join(", ") + (picked.length > 3 ? ` and ${picked.length - 3} more` : "") : undefined} wide={!picked.length}>{picked.length ? count(picked.length, "account") : <Pick label="Who joins" value={one} empty="No working account" options={able.map((a) => ({ value: a.id, label: a.name }))} onChange={setOne} />}</Row></div>
    <p className="hint">They join one after another, with pauses. Joining many at once gets accounts limited. Use several accounts only for your own channels.</p>
  </div><footer className="panel-foot"><Button kind="primary" disabled={!links.length || !who} onClick={() => { const n = links.length * who; s.start({ title: `Joining ${count(links.length, "chat")}`, accountId: picked[0]?.id ?? one, total: n, end: `Joined ${count(links.length, "chat")} with ${count(who, "account")}` }, "Joining"); s.open({ type: "running" }); }}>Join</Button></footer></section>;
}

export const phones = (text: string) => [...new Set(text.split(/[\n,;]+/).map((x) => x.replace(/[^\d+]/g, "")).filter((x) => /^\+\d{8,15}$/.test(x)))];
export function Numbers({ text = "", onClose }: { text?: string; onClose(): void }) {
  const s = useStore();
  const [value, setValue] = useState(text);
  const [done, setDone] = useState<string[] | null>(null);
  const able = s.accounts.filter((a) => a.state === "ok");
  const [from, setFrom] = useState(able[0]?.id ?? "");
  const list = phones(value);
  return <section className="panel" aria-label="Who uses Telegram"><PanelHead title="Who uses Telegram?" onClose={onClose} /><div className="panel-body">
    <label className="field first">Phone numbers<textarea rows={5} autoFocus placeholder={"+1 202 555 0148\n+1 202 555 0123"} value={value} onChange={(e) => { setValue(e.target.value); setDone(null); }} /><small>{value.trim() ? `${count(list.length, "number")} found. Each needs its country code.` : "One per line, with the country code"}</small></label>
    <div className="rows flat"><Row label="Ask with" wide><Pick label="Ask with" value={from} empty="No working account" options={able.map((a) => ({ value: a.id, label: a.name }))} onChange={setFrom} /></Row></div>
    {done ? <>{done.map((n, i) => <div className="need slim" key={n}><span className="need-text"><b>{n}</b><span>{i % 3 === 2 ? "Not found, or hides the number" : "Uses Telegram"}</span></span></div>)}<div className="actions top"><Button onClick={() => s.act("Result saved as a table", () => ({}), false)}>Save as a table</Button></div></>
      : <p className="hint">It only checks. Nobody gets a message, and nobody is added to a broadcast.</p>}
  </div>{!done && <footer className="panel-foot"><Button kind="primary" disabled={!list.length || !from} onClick={() => setDone(list)}>Check {list.length ? count(list.length, "number") : "numbers"}</Button></footer>}</section>;
}

/** New names for several chosen accounts, from the user's own list. */
export function Names({ onClose }: { onClose(): void }) {
  const s = useStore();
  const [text, setText] = useState("");
  const names = text.split("\n").map((x) => x.trim()).filter(Boolean);
  const list = s.accounts.filter((a) => s.picked.includes(a.id));
  return <section className="panel" aria-label="Change names"><PanelHead title="Change names" onClose={onClose} /><div className="panel-body">
    <label className="field first">New names<textarea rows={6} autoFocus placeholder={"Shop Berlin\nShop Hamburg"} value={text} onChange={(e) => setText(e.target.value)} /><small>One per line. {names.length && names.length < list.length ? `The other ${count(list.length - names.length, "account")} keep their names.` : "The first name goes to the first account."}</small></label>
    {list.map((a, i) => <div className="need slim" key={a.id}><span className="need-text"><b>{names[i] ?? a.name}</b><span>{names[i] ? `was ${a.name}` : "stays the same"}</span></span></div>)}
    {!list.length && <p className="none">Tick the accounts first</p>}
  </div><footer className="panel-foot"><Button kind="primary" disabled={!names.length || !list.length} onClick={() => { const next = new Map(list.map((a, i) => [a.id, names[i]])); s.act(`${count(Math.min(names.length, list.length), "name")} changed`, (x) => ({ accounts: x.accounts.map((a) => ({ ...a, name: next.get(a.id) ?? a.name })) })); s.pick([]); onClose(); }}>Change names</Button></footer></section>;
}

const REASONS = ["Spam", "Violence", "Child abuse", "Illegal goods", "Personal data", "Something else"];
export function Report({ id, onClose }: { id: string; onClose(): void }) {
  const s = useStore();
  const chat = s.chats.find((c) => c.id === id);
  const [why, setWhy] = useState("");
  const [note, setNote] = useState("");
  if (!chat) return null;
  return <section className="panel" aria-label="Report"><PanelHead title={`Report ${chat.name}`} onClose={onClose} /><div className="panel-body">
    <p className="hint top">Telegram's moderators read it. {chat.name} isn't told.</p>
    <div className="choices" role="radiogroup" aria-label="Reason">{REASONS.map((r) => <button type="button" role="radio" aria-checked={why === r} key={r} className="choice slim" onClick={() => setWhy(r)}><i className="radio" /><span>{r}</span></button>)}</div>
    <label className="field">Anything they should know<textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></label>
  </div><footer className="panel-foot"><Button kind="primary" disabled={!why} onClick={() => { s.act(`${chat.name} reported`, () => ({}), false); onClose(); }}>Send report</Button></footer></section>;
}
