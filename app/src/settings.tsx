import { Archive, DeviceMobile, Flask, Gauge, HardDrives, type Icon, Key, NotePencil, PaintBrush, Prohibit, Sparkle } from "@phosphor-icons/react";
import { isTauri } from "@tauri-apps/api/core";
import { useState } from "react";
import { ApiForm } from "./real-ui";
import { count, type Pace, PACES, type Sample, type SettingsPage, type Theme, useStore } from "./store";
import { Button, OnOff, PageRow, PanelHead, Pick, Row, Segments, SubPage } from "./ui";

const SAMPLES: [Sample, string, string][] = [...(isTauri() ? [["real", "Your accounts", "Nothing made up"] as [Sample, string, string]] : []), ["demo", "20 accounts", "An ordinary evening"], ["200", "200 accounts", "With 3,000 proxies"], ["empty", "No accounts yet", "What a new user sees first"], ["one", "One account", "Just started"], ["worst", "Difficult names and numbers", "Long names, other alphabets, big numbers"]];
const PAGES: Record<SettingsPage, [string, Icon]> = { api: ["Telegram API ID", Key], ai: ["AI answers", Sparkle], pace: ["Sending pace", Gauge], texts: ["Saved texts", NotePencil], out: ["Opt-out list", Prohibit], server: ["Your server", HardDrives], phone: ["Status on your phone", DeviceMobile], backup: ["Backup", Archive], look: ["Look", PaintBrush], sample: ["Sample data", Flask] };

/** What works with real accounts so far. */
const REAL: SettingsPage[] = ["api", "look", "sample"];

/** Telegram's settings: a short list, and one level below it. */
export function SettingsPanel({ at, onClose }: { at?: SettingsPage; onClose(): void }) {
  const s = useStore();
  const [page, setPage] = useState<SettingsPage | null>(at ?? null);
  const now: Record<SettingsPage, string> = {
    api: s.api ? "Your own" : "Built in", ai: count(s.accounts.filter((a) => a.ai !== "off").length, "account"), pace: `${PACES[s.pace][0]}, ${PACES[s.pace][2]} a day`, out: count(s.out.length, "person", "people"), texts: String(s.texts.length), server: s.server ? "Connected" : "None", phone: s.bot ? "On" : "Off", backup: "", look: { system: "System", dark: "Night", light: "Day" }[s.theme], sample: SAMPLES.find((x) => x[0] === s.sample)![1],
  };
  if (!page) return (
    <section className="panel" aria-label="Settings"><PanelHead title="Settings" onClose={onClose} /><div className="panel-body"><div className="choices menu-list">
      {(Object.entries(PAGES) as [SettingsPage, [string, Icon]][]).filter(([id]) => (s.sample === "real" ? REAL.includes(id) : id !== "api")).map(([id, [label, Mark]]) => <PageRow key={id} icon={Mark} label={label} value={now[id]} onClick={() => setPage(id)} />)}</div>
      <p className="hint">Proxies are next to your accounts. Everything about one account is in its own panel.</p></div></section>);
  return <SubPage title={PAGES[page][0]} onBack={() => setPage(null)} onClose={onClose}>{{ api: <ApiForm />, ai: <AiPage />, pace: <PacePage />, out: <OutPage />, texts: <TextsPage />, server: <ServerPage />, phone: <PhonePage />, backup: <BackupPage />, look: <LookPage />, sample: <SamplePage /> }[page]}</SubPage>;
}

function AiPage() {
  const s = useStore();
  const [text, setText] = useState(s.about);
  return <>
    <label className="field first">About you<textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text !== s.about && useStore.setState({ about: text })} /><small>The AI writes as you. Tell it who you are, how you write and what it must never say.</small></label>
    <p className="hint">You choose for each account whether the AI is off, suggests answers or answers by itself. It leaves refunds, promises and anything unsure to you, and those chats show up under Waiting.</p>
    <div className="actions"><Button onClick={() => s.go("accounts")}>Choose accounts</Button></div>
  </>;
}

function PacePage() {
  const s = useStore();
  return <>
    <p className="hint top">How fast broadcasts go out, for every account. Your own messages and AI answers don't count. An account Telegram limited stays on the slowest pace.</p>
    <div className="choices" role="radiogroup" aria-label="Sending pace">{(Object.entries(PACES) as [Pace, (typeof PACES)[Pace]][]).map(([id, [name, hour, day, note]]) => (
      <button type="button" role="radio" aria-checked={s.pace === id} key={id} className="choice" onClick={() => s.pace !== id && s.act(`Pace: ${name.toLowerCase()}`, (x) => ({ pace: id, accounts: x.accounts.map((a) => ({ ...a, limit: a.state === "limited" ? PACES.slowest[2] : day })) }))}><i className="radio" /><span>{name}<small>{hour} an hour, {day} a day. {note}.</small></span></button>))}</div>
    <p className="hint">Telegram publishes no safe numbers. No pace guarantees that an account won't be limited. Who you write to matters more than how fast.</p>
  </>;
}

function OutPage() {
  const s = useStore();
  const [name, setName] = useState("");
  const clean = `@${name.trim().replace(/^@/, "")}`;
  const ok = /^@\w{4,}$/.test(clean) && !s.out.some((o) => o.name === clean);
  return <>
    <p className="hint top">No account sends broadcasts to these people. Anyone who answers with just “stop” is added by itself.</p>
    <form className="add-one" onSubmit={(e) => { e.preventDefault(); if (ok) { s.act(`${clean} won't get broadcasts`, (x) => ({ out: [{ name: clean, at: "Today", how: "Added by you" }, ...x.out] })); setName(""); } }}><input value={name} onChange={(e) => setName(e.target.value)} placeholder="@username" aria-label="Username" /><Button type="submit" disabled={!ok}>Add</Button></form>
    {s.out.map((o) => <div className="need slim" key={o.name}><span className="need-text"><b>{o.name}</b><span>{o.how}, {o.at.toLowerCase() === "today" ? "today" : o.at}</span></span><Button onClick={() => s.act(`${o.name} can get broadcasts again`, (x) => ({ out: x.out.filter((y) => y !== o) }))}>Remove</Button></div>)}
    {!s.out.length && <p className="none">Nobody has opted out</p>}
  </>;
}

const LookPage = () => { const s = useStore(); return <div className="rows flat"><Row label="Theme" wide><Segments label="Theme" value={s.theme} options={[["system", "System"], ["dark", "Night"], ["light", "Day"]] as [Theme, string][]} onChange={s.setTheme} /></Row>
  <Row label="Interface scale" wide><Segments label="Interface scale" value={s.scale} options={[["1", "100%"], ["1.25", "125%"], ["1.5", "150%"]]} onChange={s.setScale} /></Row></div>; };
const SamplePage = () => { const s = useStore(); return <div className="rows flat"><Row label="See it with other accounts" note="Made-up accounts, to see what the finished app does" wide><Pick label="Sample data" value={s.sample} onChange={(v) => s.load(v as Sample)} options={SAMPLES.map(([value, label, note]) => ({ value, label, note }))} /></Row></div>; };

function TextsPage() {
  const s = useStore();
  const [open, setOpen] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const edit = (i: number) => { setOpen(i); setName(s.texts[i]?.name ?? ""); setText(s.texts[i]?.text ?? ""); };
  if (open !== null) return <>
    <label className="field first">Name<input autoFocus value={name} onChange={(e) => setName(e.target.value)} /></label>
    <label className="field">Text<textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} /><small>{"{first name}"} becomes the person's name. {"{rand: hello | good day}"} picks one of the words.</small></label>
    <div className="actions"><Button kind="primary" disabled={!name.trim() || !text.trim()} onClick={() => { s.act("Text saved", (x) => ({ texts: open < x.texts.length ? x.texts.map((t, i) => (i === open ? { name: name.trim(), text } : t)) : [...x.texts, { name: name.trim(), text }] })); setOpen(null); }}>Save</Button><Button onClick={() => setOpen(null)}>Cancel</Button></div></>;
  return <>
    <p className="hint top">Texts you send often. New broadcast offers them under the message.</p>
    {s.texts.map((t, i) => <div className="need slim" key={t.name + i}><button type="button" className="need-text" onClick={() => edit(i)}><b>{t.name}</b><span className="one-line">{t.text}</span></button><Button onClick={() => s.act(`“${t.name}” removed`, (x) => ({ texts: x.texts.filter((y) => y !== t) }))}>Remove</Button></div>)}
    <div className="actions top"><Button onClick={() => edit(s.texts.length)}>New text</Button></div></>;
}

function ServerPage() {
  const s = useStore();
  const [address, setAddress] = useState("");
  const [asked, setAsked] = useState(false);
  const there = s.accounts.filter((a) => a.server).length;
  if (s.server) return <>
    <p className="hint top">Connected to {s.server}. {there ? `${count(there, "account")} ${there === 1 ? "works" : "work"} there, also when this computer is off.` : "No account works there yet."}</p>
    <div className="actions"><Button kind="primary" onClick={() => s.go("accounts")}>Choose accounts to move</Button><Button disabled={!!there} onClick={() => s.act("Server disconnected", () => ({ server: null }))}>Disconnect</Button></div>
    <p className="hint">{there ? "Move the accounts back first to disconnect. " : ""}Each account works in one place only, here or there. Telegram ends a login that is used from two places.</p></>;
  return <>
    <p className="hint top">Accounts work while Omnigram is open. On a small Linux server of your own they keep working when this computer is off.</p>
    <label className="field">Address<input placeholder="me@server.example" value={address} onChange={(e) => { setAddress(e.target.value); setAsked(false); }} /><small>Omnigram signs in with the SSH key on this computer, never with a password.</small></label>
    {asked ? <><div className="callout"><p>First time here. Does the server show the same code?<br /><code>SHA256:9f2c·41ab·77de·0c35</code></p><div className="pair"><Button kind="primary" onClick={() => s.act("Server connected", () => ({ server: address.trim() }))}>Yes, connect</Button><Button onClick={() => setAsked(false)}>No</Button></div></div></>
      : <div className="actions"><Button kind="primary" disabled={!/^\S+@\S+$/.test(address.trim())} onClick={() => setAsked(true)}>Connect</Button></div>}</>;
}

function PhonePage() {
  const s = useStore();
  const [token, setToken] = useState("");
  const [me, setMe] = useState("");
  const [proxy, setProxy] = useState("");
  return <>
    <p className="hint top">A bot that answers only you. Ask it how your accounts are doing, or have it check them, from your phone.</p>
    {s.bot ? <div className="rows flat"><Row label="Bot" note="Send it /stats or /check"><OnOff label="Bot" on onChange={() => s.act("Bot turned off", () => ({ bot: false }))} /></Row></div> : <>
      <label className="field">Bot token<input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} /><small>From @BotFather in Telegram. Nothing is connected yet, so don't paste a real one.</small></label>
      <label className="field">Your own user number<input inputMode="numeric" value={me} onChange={(e) => setMe(e.target.value.replace(/\D/g, ""))} /><small>Nobody else gets an answer.</small></label>
      <div className="rows flat"><Row label="Connects through" wide><Pick label="Connects through" value={proxy} options={s.proxies.filter((p) => p.ok).map((p) => ({ value: p.name, label: p.name }))} onChange={setProxy} /></Row></div>
      <div className="actions"><Button kind="primary" disabled={!token || !me || !proxy} onClick={() => { setToken(""); s.act("Bot turned on", () => ({ bot: true })); }}>Turn on</Button></div></>}</>;
}

function BackupPage() {
  const s = useStore();
  return <>
    <p className="hint top">One file with all accounts, settings, texts and lists. It holds your logins: whoever has the file can use your accounts.</p>
    <div className="actions"><Button kind="primary" disabled={!s.accounts.length} onClick={() => s.act("Backup saved", () => ({}), false)}>Save a backup</Button><Button onClick={() => s.act("Nothing restored: backups aren't connected yet", () => ({}), false)}>Restore from a file</Button></div>
    <p className="hint">Restoring never replaces an account that is already here.</p></>;
}
