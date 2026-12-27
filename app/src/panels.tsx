import { CalendarBlank, Checks, ClockCounterClockwise, Desktop, DotsThreeVertical, Flame, Handshake, IdentificationCard, Key, LockKey, Paperclip, PaperPlaneRight, Pause, PencilSimple, Phone, Play, Plus, SidebarSimple, Smiley, Sparkle, Stop, User } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import {
  type Account, type AccountPage, type Ai, AI, type Broadcast, type Chat, clock, count, freeProxy, needs, NOW, num, OWN_IP, PACES, type Panel, people, readProxies, useStore,
} from "./store";
import { ACCOUNT_PAGES, AccountSubPage, devicesLeft } from "./account-pages";
import { ChannelPanel, LATER, NewChannel } from "./channels";
import { ForwardPanel, PeerPanel, ScheduledPanel } from "./chat/side";
import { ProxyChooser, ProxyField } from "./proxies";
import { RealAccount, RealAdd, RealBulk } from "./real-ui";
import { SettingsPanel } from "./settings";
import { Join, Names, Numbers, Report, Running } from "./tasks";
import { Avatar, Bar, Button, CastIcon, IconButton, MoreMenu, OnOff, PageRow, PanelHead, Pick, Row, Segments, State, SubPage, Tag } from "./ui";

const AI_OPTIONS = Object.entries(AI) as [Ai, string][];
const AI_NOTE: Record<Ai, string> = {
  off: "You write every answer yourself.",
  suggest: "It writes a draft. Nothing goes out until you send it.",
  auto: "It answers by itself, and leaves refunds, promises and anything unsure to you.",
};

/** The one place for everything about an account. */
export function AccountPanel({ id, at, onClose }: { id: string; at?: AccountPage; onClose(): void }) {
  const s = useStore();
  const [page, setPage] = useState<AccountPage | null>(at ?? null);
  const [choosing, setChoosing] = useState(false);
  const a = s.accounts.find((x) => x.id === id);
  if (!a) return null;
  if (s.sample === "real") return <RealAccount a={a} onClose={onClose} />;
  if (page) return <AccountSubPage a={a} page={page} onBack={() => setPage(null)} onClose={onClose} />;
  const runs = s.channels.filter((c) => c.accountId === id);
  const extras = [a.online, a.stories, a.partner].filter(Boolean).length;
  const need = needs(s).find((n) => n.id === id);
  const waiting = s.chats.filter((c) => c.accountId === id);
  if (choosing) return <SubPage title="Choose a proxy" sub={a.name} onBack={() => setChoosing(false)} onClose={onClose}><ProxyChooser value={a.proxy} onChoose={(proxy) => { setChoosing(false); s.account(id, { proxy, state: a.state === "proxy" ? "ok" : a.state }, `${a.name} now connects through ${proxy}`); }} /></SubPage>;
  return (
    <section className="panel" aria-label={a.name}>
      <PanelHead title="Account" onClose={onClose} />
      <div className="panel-body">
        <div className="cover"><Avatar name={a.name} hue={a.hue} size={72} state={a.state} /><div><h3>{a.name}</h3><p className="muted">@{a.handle}</p><p className="muted">{a.phone}</p></div></div>
        {need && <div className="callout"><p>{need.why}</p><Button kind="primary" onClick={need.run}>{need.action}</Button></div>}
        <div className="actions">
          <Button disabled={!waiting.length} onClick={() => s.open({ type: "chat", id: waiting[0].id })}>{waiting.length ? "Open chats" : "No chats yet"}</Button>
          <Button disabled={a.state !== "ok"} onClick={() => s.open({ type: "compose", accountId: id })}>New broadcast</Button>
        </div>
        <div className="rows">
          <Row label="Status"><State state={a.state} /></Row>
          <Row label="Broadcast messages today" note={`${a.used} of ${a.limit}`} wide><Bar value={a.used} max={a.limit} label="Messages used today" tone="idle" /></Row>
          <Row label="Connects through" note="Telegram sees this address instead of yours" wide>
            <ProxyField name={a.proxy} onClick={() => setChoosing(true)} />
          </Row>
        </div>
        <div className="rows">
          <Row label="AI in its chats" note={AI_NOTE[a.ai]} wide>
            <Segments label="AI answers" value={a.ai} options={AI_OPTIONS} onChange={(ai) => s.account(id, { ai }, `AI for ${a.name}: ${AI[ai].toLowerCase()}`)} />
          </Row>
          <Row label="Runs on" note={a.server ? "Keeps working when this computer is off" : "Works while Omnigram is open"} wide>
            <Pick label="Runs on" value={a.server ? "server" : "here"} options={[{ value: "here", label: "This computer" }, { value: "server", label: "Your server", note: s.server ?? "Connect one in Settings first", disabled: !s.server }]} onChange={(v) => s.account(id, { server: v === "server" }, v === "server" ? `${a.name} moved to your server` : `${a.name} moved to this computer`)} />
          </Row>
          <Row label="Warm-up" note={a.warm ? `Day ${a.warm.day} of ${a.warm.of}. A few ordinary actions a day, so the account stays in use.` : "A few ordinary actions a day, so the account stays in use."}>
            <OnOff label="Warm-up" on={!!a.warm} onChange={(on) => s.account(id, { warm: on ? { day: 1, of: 14 } : null }, on ? `Warm-up started for ${a.name}` : `Warm-up stopped for ${a.name}`)} />
          </Row>
          <Row label="Rest" note="Everything on this account pauses until you wake it">
            <OnOff label="Rest" on={a.state === "rest"} onChange={(on) => s.account(id, { state: on ? "rest" : "ok" }, on ? `${a.name} is resting` : `${a.name} is working again`)} />
          </Row>
        </div>
        <div className="choices menu-list ruled">
          <PageRow icon={IdentificationCard} label={ACCOUNT_PAGES.profile} value={`@${a.handle}`} onClick={() => setPage("profile")} />
          <PageRow icon={LockKey} label={ACCOUNT_PAGES.safety} value={count(devicesLeft(a).length + 1, "device")} onClick={() => setPage("safety")} />
          <PageRow icon={Handshake} label={ACCOUNT_PAGES.auto} value={a.greet || a.words ? "On" : "Off"} onClick={() => setPage("auto")} />
          <PageRow icon={Flame} label={ACCOUNT_PAGES.warm} value={extras ? count(extras, "extra") : "The basics"} onClick={() => setPage("warm")} />
          <PageRow icon={ClockCounterClockwise} label={ACCOUNT_PAGES.tidy} onClick={() => setPage("tidy")} />
        </div>
        <dl className="facts ruled"><div><dt>Wrote to it</dt><dd>{people(a.wrote)}</dd></div><div><dt>Contacts</dt><dd>{people(a.mutual)}</dd></div><div><dt>Runs</dt><dd>{runs.length ? runs.map((c) => c.name).join(", ") : "No channel or group"}</dd></div><div><dt>Stars</dt><dd>{num(a.stars ?? 0)}</dd></div></dl>
        <Button kind="danger" className="remove" onClick={() => {
          s.act(`${a.name} removed from Omnigram`, (x) => ({ accounts: x.accounts.filter((y) => y.id !== id), chats: x.chats.filter((c) => c.accountId !== id), broadcasts: x.broadcasts.filter((b) => b.accountId !== id), channels: x.channels.filter((c) => c.accountId !== id), jobs: x.jobs.filter((j) => j.accountId !== id) }));
          onClose();
        }}>Remove from Omnigram</Button>
      </div>
    </section>
  );
}

/** One conversation: messages, the AI's draft, and the field to write in. */
export function Thread({ id }: { id: string }) {
  const s = useStore();
  const chat = s.chats.find((c) => c.id === id);
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const size = chat?.msgs.length;
  useEffect(() => { setText(""); field.current?.focus(); }, [id]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [id, size]);
  if (!chat) return null;
  const a = s.accounts.find((x) => x.id === chat.accountId)!;
  const send = (what: string, ai = false, later?: string) => { if (what.trim()) { s.send(id, what.trim(), ai, later); setText(""); field.current?.focus(); } };
  const group = s.channels.find((c) => c.chatId === id);
  const about = () => (s.panel?.type === "account" && s.panel.id === a.id ? s.close() : s.open({ type: "account", id: a.id }));
  return (
    <section className="thread" aria-label={`Chat with ${chat.name}`}>
      <header className="topbar">
        <button type="button" className="topbar-name" onClick={about}><b>{chat.name}</b><small>you are {a.name}</small></button>
        <Pick className="ai-pick" label="AI in this account's chats" value={a.ai} options={AI_OPTIONS.map(([value, label]) => ({ value, label: value === "off" ? "AI is off" : `AI ${label.toLowerCase()}`, note: AI_NOTE[value] }))}
          onChange={(ai) => s.account(a.id, { ai: ai as Ai }, `AI for ${a.name}: ${AI[ai as Ai].toLowerCase()}`)} />
        <IconButton label={`About ${a.name}`} onClick={about}><SidebarSimple size={22} mirrored /></IconButton>
        <MoreMenu label="More" trigger={<DotsThreeVertical size={24} weight="bold" />} items={[
          !!group && { label: "Manage this group", run: () => s.open({ type: "channel", id: group.id }) },
          { label: "Save chat as a file", run: () => s.act(`Chat with ${chat.name} saved as a file`, () => ({}), false) },
          { label: "Report", run: () => s.open({ type: "report", id }) },
          { label: "Delete chat", danger: true, run: () => s.act(`Chat with ${chat.name} deleted`, (x) => ({ chats: x.chats.filter((c) => c.id !== id) })) }]} />
      </header>
      {chat.why && <div className="strip"><b>Waiting for you</b><span>{chat.name.split(" ")[0]} {chat.why}</span></div>}
      <div className="messages"><div className="messages-in">
        <span className="service">Today</span>
        {chat.msgs.map((msg, i) => (
          <div key={msg.id} className={`bubble ${msg.out ? "out" : "in"} ${chat.msgs[i + 1]?.out === msg.out ? "" : "last"} ${chat.msgs[i - 1]?.out === msg.out ? "next" : ""}`}>
            <p>{msg.text}<small>{msg.ai && <Sparkle size={12} weight="fill" aria-label="Written by AI" />}{msg.later && <CalendarBlank size={13} aria-label="Planned" />}{msg.t}{msg.out && !msg.later && <Checks size={15} weight="bold" aria-label="Read" />}</small></p>
          </div>
        ))}
        <div ref={end} />
      </div></div>
      {chat.draft && !text && a.ai !== "off" && (
        <div className="draft"><Sparkle size={22} weight="fill" /><div><b>AI suggests</b><p>{chat.draft}</p></div>
          <Button onClick={() => { setText(chat.draft!); field.current?.focus(); }}>Edit</Button><Button kind="primary" onClick={() => send(chat.draft!, true)}>Send</Button></div>
      )}
      <footer className="write">
        <IconButton label="Attach a file" onClick={() => file.current?.click()}><Paperclip size={24} /></IconButton>
        <input ref={file} type="file" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) send(`📎 ${f.name}`); e.target.value = ""; }} />
        <textarea ref={field} rows={1} value={text} placeholder="Write a message..." aria-label="Message" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }} />
        {text.trim() && <MoreMenu label="Send later" trigger={<CalendarBlank size={24} />} items={LATER.map((t) => ({ label: t, run: () => send(text, false, t) }))} />}
        <IconButton label="Add a smile" onClick={() => { setText(`${text}🙂`); field.current?.focus(); }}><Smiley size={24} /></IconButton>
        <IconButton label="Send" disabled={!text.trim()} onClick={() => send(text)}><PaperPlaneRight size={24} weight="fill" className={text.trim() ? "send-on" : ""} /></IconButton>
      </footer>
    </section>
  );
}

const AUDIENCES = [
  ["wrote", "everyone who wrote to it", "They contacted this account first"],
  ["mutual", "its mutual contacts", "You are in each other's contacts"],
  ["members", "members of its own groups", "Groups and channels this account runs"],
  ["new", "everyone who writes from now on", "Each new person, right after their first message"],
] as const;
const TIMES = [NOW, 20.5, 21.5, 33];

/** A broadcast is one sentence with blanks, not a form: who sends, who gets it, when. */
export function Compose({ accountId, to, series, onClose }: { accountId?: string; to?: (typeof AUDIENCES)[number][0]; series?: boolean; onClose(): void }) {
  const s = useStore();
  const able = s.accounts.filter((a) => a.state === "ok");
  const [from, setFrom] = useState(accountId ?? able[0]?.id ?? "");
  const [who, setWho] = useState<(typeof AUDIENCES)[number][0]>(to ?? "wrote");
  const [then, setThen] = useState<{ days: number; text: string }[]>(series || to === "new" ? [{ days: 2, text: "" }] : []);
  const [at, setAt] = useState(NOW);
  const [text, setText] = useState("Hi {first name}, ");
  const a = s.accounts.find((x) => x.id === from);
  if (!a) return <section className="panel"><PanelHead title="New broadcast" onClose={onClose} /><div className="panel-body"><p className="muted">Add an account first. A broadcast is sent from one of your accounts.</p><Button kind="primary" onClick={() => s.open({ type: "add" })}>Add an account</Button></div></section>;
  const fresh = who === "new";
  const reach = { wrote: a.wrote, mutual: a.mutual, members: a.members, new: 0 }[who];
  const out = Math.round(reach * 0.06);
  const total = reach - out;
  const today = Math.max(a.limit - a.used, 0);
  const steps = then.filter((x) => x.text.trim());
  const messages = total * (steps.length + 1);
  const days = Math.max(messages <= today ? 0 : Math.ceil((messages - today) / a.limit), steps.reduce((n, x) => n + x.days, 0));
  const written = text.replace("{first name}", "").replace(/Hi\s*,?\s*/, "").trim();
  const when = at === NOW ? "now" : at >= 24 ? `tomorrow at ${clock(at)}` : `today at ${clock(at)}`;
  const submit = () => {
    const id = `b${Date.now()}`;
    const head = written.length > 34 ? `${written.slice(0, 34).trimEnd()}…` : written;
    const title = head.charAt(0).toUpperCase() + head.slice(1);
    s.act(fresh ? `On for everyone who writes to ${a.name}` : at === NOW ? `Sending to ${people(total)}` : `Planned for ${when}`, (x) => ({
      broadcasts: [{ id, title, accountId: a.id, text, total, sent: 0, left: out, state: at === NOW ? "running" : "planned", start: at % 24, end: Math.min((at % 24) + 2.5, 24), tomorrow: at >= 24, then: steps, newOnly: fresh } as Broadcast, ...x.broadcasts],
    }));
    s.go("casts");
    s.open({ type: "broadcast", id });
  };
  return (
    <section className="panel" aria-label="New broadcast">
      <PanelHead title="New broadcast" onClose={onClose} />
      <div className="panel-body">
        <p className="sentence">
          Send from <Pick className="blank" label="From account" value={from} onChange={setFrom} options={able.map((x) => ({ value: x.id, label: x.name, note: `${x.limit - x.used} messages left today` }))} />
          {" "}to <Pick className="blank" label="To whom" value={who} onChange={(v) => setWho(v as typeof who)}
            options={AUDIENCES.map(([value, label, note]) => { const n = { wrote: a.wrote, mutual: a.mutual, members: a.members, new: 0 }[value]; return value === "new" ? { value, label, note } : { value, label, note: n ? `${note} · ${num(n)}` : "This account doesn't run a group", disabled: !n }; })} />
          {" "}{!fresh && <Pick className="blank" label="When" value={String(at)} onChange={(v) => setAt(Number(v))}
            options={TIMES.map((t) => ({ value: String(t), label: t === NOW ? "now" : t >= 24 ? `tomorrow at ${clock(t)}` : `today at ${clock(t)}` }))} />}
        </p>
        <label className="message-label">Message
          <textarea className="message" rows={5} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <div className="actions tight">{!!s.texts.length && <Pick label="Saved texts" value="" empty="Saved texts" options={s.texts.map((t) => ({ value: t.text, label: t.name, note: t.text }))} onChange={setText} />}
          {!!written && !s.texts.some((t) => t.text === text) && <Button onClick={() => s.act("Text saved", (x) => ({ texts: [{ name: written.slice(0, 28), text }, ...x.texts] }))}>Save this text</Button>}</div>
        {then.map((step, i) => <div className="step" key={i}><div className="step-head"><span>Then, after</span><Pick label="Days later" value={String(step.days)} options={[1, 2, 3, 7, 14].map((d) => ({ value: String(d), label: count(d, "day") }))} onChange={(d) => setThen(then.map((x, j) => (j === i ? { ...x, days: Number(d) } : x)))} /><span className="grow" /><Button onClick={() => setThen(then.filter((_, j) => j !== i))}>Remove</Button></div>
          <label className="message-label"><textarea aria-label={`Message ${i + 2}`} className="message" rows={3} placeholder="How do you like it so far?" value={step.text} onChange={(e) => setThen(then.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} /></label></div>)}
        <div className="actions tight"><Button icon={<Plus size={15} weight="bold" />} onClick={() => setThen([...then, { days: 2, text: "" }])}>Add a follow-up</Button></div>
        {!text.includes("{first name}") && <Button onClick={() => setText(`Hi {first name}, ${text}`)}>Add their first name</Button>}
        <div className="preview" aria-label="How it looks"><small>What Sofia will see</small><div className="bubble in last"><p>{text.replace("{first name}", "Sofia")}</p></div></div>
        <dl className="facts">
          <div><dt>Gets it</dt><dd>{fresh ? "Each new person, until you stop it" : people(total)}</dd></div>
          {!!steps.length && <div><dt>Messages</dt><dd>{steps.length + 1} to each person</dd></div>}
          {!fresh && <div><dt>Left out</dt><dd>{people(out)} who opted out or can't be written to</dd></div>}
          {!fresh && <div><dt>Finishes</dt><dd>{days === 0 ? (at >= 24 ? "Tomorrow" : "Today") : `In about ${count(days, "day")}, at most ${a.limit} messages a day`}</dd></div>}
        </dl>
      </div>
      <footer className="panel-foot"><Button kind="primary" disabled={!written || (!total && !fresh)} onClick={submit}>{fresh ? "Turn on" : at === NOW ? `Send to ${people(total)}` : `Plan for ${when}`}</Button>{!written && <span className="muted">Write the message first</span>}</footer>
    </section>
  );
}

export function castLine(b: Broadcast) {
  if (b.newOnly && b.state !== "done") return b.state === "paused" ? "Paused" : "On for everyone new";
  return { running: `${num(b.sent)} of ${num(b.total)} sent`, paused: `Paused at ${num(b.sent)} of ${num(b.total)}`, done: `Sent to ${people(b.total)}`, planned: `${b.tomorrow ? "Tomorrow" : "Today"} at ${clock(b.start)}, ${people(b.total)}` }[b.state];
}
export function castToggle(b: Broadcast) {
  const s = useStore.getState();
  const state = b.state === "running" ? "paused" : "running";
  s.act(state === "paused" ? (b.newOnly ? `“${b.title}” is paused` : `Paused. ${people(b.total - b.sent)} still to go`) : `Sending “${b.title}”`, (x) => ({ broadcasts: x.broadcasts.map((y) => (y.id === b.id ? { ...y, state, start: b.state === "planned" ? NOW : y.start } : y)) }));
}

export function CastPanel({ id, onClose }: { id: string; onClose(): void }) {
  const s = useStore();
  const b = s.broadcasts.find((x) => x.id === id);
  const a = s.accounts.find((x) => x.id === b?.accountId);
  if (!b || !a) return null;
  return (
    <section className="panel" aria-label={b.title}>
      <PanelHead title="Broadcast" onClose={onClose} />
      <div className="panel-body">
        <div className="cover"><CastIcon size={72} /><div><h3>{b.title}</h3><Tag account={a} /></div></div>
        <div className="big-progress"><strong>{b.state === "planned" || b.newOnly ? castLine(b) : `${num(b.sent)} of ${num(b.total)}`}</strong>
          {b.state !== "planned" && !b.newOnly && <Bar value={b.sent} max={b.total} label="Sent" tone={b.state === "running" ? "run" : "idle"} />}
          <p className="muted">{{ running: b.newOnly ? "Each new person gets it right after their first message." : "Sending. The next message goes out in about a minute.", paused: "Paused. Nobody gets it twice when you continue.", done: "Finished.", planned: "Omnigram starts it for you." }[b.state]}</p></div>
        {b.state !== "done" && <div className="actions">
          <Button kind="primary" icon={b.state === "running" ? <Pause size={15} weight="fill" /> : <Play size={15} weight="fill" />} onClick={() => castToggle(b)}>{{ running: "Pause", paused: "Continue", planned: "Send now", done: "" }[b.state]}</Button>
          <Button icon={<Stop size={15} weight="fill" />} onClick={() => { s.act(b.state === "planned" ? "Plan removed" : `Stopped after ${people(b.sent)}`, (x) => ({ broadcasts: b.state === "planned" ? x.broadcasts.filter((y) => y.id !== id) : x.broadcasts.map((y) => (y.id === id ? { ...y, state: "done", total: y.sent } : y)) })); if (b.state === "planned") onClose(); }}>{b.state === "planned" ? "Remove" : "Stop for good"}</Button></div>}
        <div className="preview"><small>Message</small><div className="bubble in last"><p>{b.text.replace("{first name}", "Sofia")}</p></div>{b.then?.map((x, i) => <div key={i}><small className="service">{count(x.days, "day")} later</small><div className="bubble in last"><p>{x.text.replace("{first name}", "Sofia")}</p></div></div>)}</div>
        <dl className="facts"><div><dt>Sent</dt><dd>{people(b.sent)}</dd></div><div><dt>Waiting</dt><dd>{people(b.total - b.sent)}</dd></div><div><dt>Left out</dt><dd>{people(b.left)} who opted out or can't be written to</dd></div></dl>
      </div>
    </section>
  );
}

const WAYS = [
  ["phone", Phone, "Phone number", "Telegram sends you a code"],
  ["desktop", Desktop, "Telegram Desktop on this computer", "Uses the accounts you're already logged in to"],
  ["string", Key, "Session string", "From GramJS, Telethon or Pyrogram"],
] as const;

type AddProps = { onClose?(): void; bare?: boolean; added?: string };
export function AddAccount(props: AddProps) {
  return useStore((s) => s.sample === "real") ? <RealAdd {...props} /> : <SampleAdd {...props} />;
}
/** Adding an account, one question at a time. Going back never loses an answer. */
function SampleAdd({ onClose, bare, added }: AddProps) {
  const s = useStore();
  const spare = freeProxy(s.accounts, s.proxies);
  const [paste, setPaste] = useState("");
  const pasted = readProxies(paste, s.proxies).added[0];
  const [step, setStep] = useState(added ? 3 : 0);
  const [way, setWay] = useState<string>("");
  const [proxy, setProxy] = useState(spare?.name ?? "new");
  const [known, setKnown] = useState(false);
  const [value, setValue] = useState("");
  const [code, setCode] = useState("");
  const [id, setId] = useState(added ?? "");
  const own = proxy === OWN_IP;
  const done = () => {
    const next = `a${Math.max(-1, ...s.accounts.map((a) => Number(a.id.slice(1)))) + 1}`;
    const fresh: Account = { id: next, name: "Clara Vogt", handle: "clara_vogt", phone: "+1 202 555 0148", group: "New", hue: 285, state: "ok", proxy: own ? null : proxy === "new" ? pasted!.name : proxy, warm: null, ai: "off", used: 0, limit: PACES[s.pace][2], wrote: 38, mutual: 21, members: 0 };
    toast.dismiss("done");
    useStore.setState((x) => ({ accounts: [...x.accounts, fresh], proxies: proxy === "new" && pasted ? [...x.proxies, pasted] : x.proxies }));
    if (bare) s.open({ type: "add", added: next }); // the welcome page is gone now, so the panel asks what comes first
    else { setId(next); setStep(3); }
  };
  const a = s.accounts.find((x) => x.id === id);
  const head = ["How do you want to add it?", "How should it connect?", { phone: code || step === 2 ? "Your number" : "", desktop: "Found on this computer", string: "Paste the session string" }[way] ?? "", "Clara Vogt is in"][step];
  return (
    <section className={`panel add ${bare ? "bare" : ""}`} aria-label="Add an account">
      {!bare && <PanelHead title="Add an account" onClose={onClose!} />}
      <div className="panel-body">
        <h3 className="question">{head}</h3>
        {step === 0 && <div className="choices">{WAYS.map(([key, Icon, title, note]) => (
          <button type="button" key={key} className="choice" onClick={() => { setWay(key); setStep(1); }}><Icon size={22} /><span>{title}<small>{note}</small></span></button>))}</div>}
        {step === 1 && <>
          <p className="muted">A proxy is another internet address. Telegram sees that address instead of yours, and each account can have its own.</p>
          <div className="choices" role="radiogroup" aria-label="Connection">
            {[...(spare ? [spare.name] : []), "new", OWN_IP].map((name) => (
              <button type="button" role="radio" aria-checked={proxy === name} key={name} className="choice" onClick={() => { setProxy(name); setKnown(false); }}>
                <i className="radio" /><span>{name === OWN_IP ? name : name === "new" ? (spare ? "Another proxy" : "Through a proxy") : `Through ${name}`}<small>{name === OWN_IP ? "Telegram sees where you are" : name === "new" ? "Paste the line your proxy seller gave you" : `Answers in ${spare!.ms} ms, the least used of your proxies`}</small></span></button>))}
          </div>
          {proxy === "new" && <label className="field">Proxy<input autoFocus placeholder="host:port:user:password" value={paste} onChange={(e) => setPaste(e.target.value)} /><small>{paste.trim() && !pasted ? "It needs at least an address and a port, like 192.0.2.10:1080." : pasted ? `Found ${pasted.host}. The login stays hidden from now on.` : "Nothing is checked yet. Use a made-up one."}</small></label>}
          {own && <label className="understand"><input type="checkbox" checked={known} onChange={(e) => setKnown(e.target.checked)} />I understand that Telegram will see my real internet address for this account</label>}
          <div className="actions"><Button kind="primary" disabled={(own && !known) || (proxy === "new" && !pasted)} onClick={() => setStep(2)}>{own ? "Connect from my address" : "Continue"}</Button><Button onClick={() => setStep(0)}>Back</Button></div>
        </>}
        {step === 2 && way === "phone" && <form onSubmit={(e) => { e.preventDefault(); if (code.length === 5) done(); }}>
          <label className="field">Phone number, with the country code<input autoFocus inputMode="tel" placeholder="+1 202 555 0148" value={value} onChange={(e) => setValue(e.target.value)} /></label>
          {value.replace(/\D/g, "").length >= 9 && <label className="field">Code from Telegram<input inputMode="numeric" maxLength={5} placeholder="5 digits" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /><small>Until accounts are connected, any five digits work.</small></label>}
          <div className="actions"><Button kind="primary" type="submit" disabled={code.length !== 5}>Log in</Button><Button onClick={() => setStep(1)}>Back</Button></div>
        </form>}
        {step === 2 && way === "desktop" && <><div className="choices"><button type="button" className="choice" onClick={done}><Avatar name="Clara Vogt" hue={285} size={36} /><span>Clara Vogt<small>+1 202 555 0148</small></span></button></div><div className="actions"><Button onClick={() => setStep(1)}>Back</Button></div></>}
        {step === 2 && way === "string" && <><label className="field">Session string<textarea autoFocus rows={4} value={value} onChange={(e) => setValue(e.target.value)} /><small>It's a full login: keep it as safe as a password. Until accounts are connected, any text works, so don't paste a real one.</small></label>
          <div className="actions"><Button kind="primary" disabled={!value.trim()} onClick={done}>Add account</Button><Button onClick={() => setStep(1)}>Back</Button></div></>}
        {step === 3 && a && <>
          <div className="welcome-account"><Avatar name={a.name} hue={a.hue} size={56} /><div><strong>{a.name}</strong><p className="muted">{a.proxy ? `Connects through ${a.proxy}` : "Connects from your own address"}</p></div></div>
          <p className="muted">What should it do first?</p>
          <div className="choices">
            <button type="button" className="choice" onClick={() => { s.account(a.id, { warm: { day: 1, of: 14 } }, `Warm-up started for ${a.name}`); s.open({ type: "account", id: a.id }); }}><Play size={22} /><span>Start a warm-up<small>A few ordinary actions a day for two weeks</small></span></button>
            <button type="button" className="choice" onClick={() => s.open({ type: "compose", accountId: a.id })}><PencilSimple size={22} /><span>Write to the people who know it<small>{people(a.wrote)} wrote to this account</small></span></button>
            <button type="button" className="choice" onClick={() => s.open({ type: "account", id: a.id })}><User size={22} /><span>Just look around<small>Its settings, in one place</small></span></button>
          </div></>}
      </div>
    </section>
  );
}

/** Whatever is open, in the one side panel. */
export function AnyPanel({ panel, onClose }: { panel: Panel; onClose(): void }) {
  switch (panel.type) {
    case "account": return <AccountPanel key={`${panel.id}${panel.at}`} id={panel.id} at={panel.at} onClose={onClose} />;
    case "peer": return <PeerPanel key={panel.id} account={panel.account} id={panel.id} onClose={onClose} />;
    case "forward": return <ForwardPanel account={panel.account} peer={panel.peer} ids={panel.ids} onClose={onClose} />;
    case "scheduled": return <ScheduledPanel account={panel.account} peer={panel.peer} onClose={onClose} />;
    case "channel": return <ChannelPanel key={`${panel.id}${panel.at}`} id={panel.id} at={panel.at} onClose={onClose} />;
    case "newchannel": return <NewChannel key={panel.copy} copy={panel.copy} onClose={onClose} />;
    case "join": return <Join key={panel.link} link={panel.link} onClose={onClose} />;
    case "numbers": return <Numbers key={panel.text} text={panel.text} onClose={onClose} />;
    case "names": return <Names onClose={onClose} />;
    case "running": return <Running onClose={onClose} />;
    case "report": return <Report key={panel.id} id={panel.id} onClose={onClose} />;
    case "broadcast": return <CastPanel id={panel.id} onClose={onClose} />;
    case "chat": return <Thread id={panel.id} />;
    case "compose": return <Compose key={`${panel.accountId}${panel.who}${panel.series}`} accountId={panel.accountId} to={panel.who} series={panel.series} onClose={onClose} />;
    case "add": return <AddAccount key={panel.added} added={panel.added} onClose={onClose} />;
    case "settings": return <SettingsPanel key={panel.at} at={panel.at} onClose={onClose} />;
  }
}

/** What to do with several chosen accounts at once. It says how many it touches. */
export function BulkBar() {
  const s = useStore();
  const n = s.picked.length;
  if (!n) return null;
  const chosen = s.accounts.filter((a) => s.picked.includes(a.id));
  if (s.sample === "real") return <RealBulk chosen={chosen} />;
  /** Accounts that can't do it are left alone, and the message says how many. */
  const all = (patch: (a: Account) => Partial<Account>, done: (accounts: string) => string, can: (a: Account) => boolean = () => true) => {
    const able = new Set(chosen.filter(can).map((a) => a.id));
    s.act(done(count(able.size, "account")) + (able.size < n ? `, ${n - able.size} left out because they aren't working` : ""), (x) => ({ accounts: x.accounts.map((a) => (able.has(a.id) ? { ...a, ...patch(a) } : a)) }));
    s.pick([]);
  };
  const works = (a: Account) => a.state === "ok";
  return (
    <div className="bulk" role="toolbar" aria-label="Chosen accounts">
      <strong>{count(n, "account")}</strong>
      <Button onClick={() => all(() => ({ warm: { day: 1, of: 14 } }), (k) => `Warm-up started for ${k}`, works)}>Start warm-up</Button>
      <Button disabled={!s.proxies.some((p) => p.ok)} onClick={() => { let i = 0; const good = s.proxies.filter((p) => p.ok); all((a) => ({ proxy: good[i++ % good.length].name, state: a.state === "proxy" ? "ok" : a.state }), (k) => `Proxies spread over ${k}`); }}>Spread over proxies</Button>
      <Button onClick={() => all(() => ({ ai: "suggest" }), (k) => `AI suggests answers for ${k}`)}>Let AI suggest</Button>
      <Button onClick={() => all(() => ({ state: "rest" }), (k) => `${k} resting`, works)}>Rest</Button>
      <MoreMenu label="More for these accounts" className="button plain" trigger="More" items={[
        { label: "Check now", note: "Ask Telegram about logins and limits", run: () => s.act(`${count(n, "account")} checked`, () => ({}), false) },
        { label: "Join a channel or group", run: () => s.open({ type: "join" }) }, { label: "Change names", run: () => s.open({ type: "names" }) },
        !!s.server && { label: "Move to your server", run: () => all(() => ({ server: true }), (k) => `${k} moved to your server`, works) },
        { label: "Save session files", note: "Anyone who has them can use the accounts", run: () => s.act(`${count(n, "session file")} saved`, () => ({}), false) },
        { label: "Remove from Omnigram", danger: true, run: () => { const gone = new Set(s.picked); s.act(`${count(n, "account")} removed`, (x) => ({ accounts: x.accounts.filter((a) => !gone.has(a.id)), chats: x.chats.filter((c) => !gone.has(c.accountId)), broadcasts: x.broadcasts.filter((b) => !gone.has(b.accountId)), channels: x.channels.filter((c) => !gone.has(c.accountId)), jobs: x.jobs.filter((j) => !gone.has(j.accountId)) })); s.pick([]); } }]} />
      <Button onClick={() => s.pick([])}>Cancel</Button>
    </div>
  );
}

export function ChatRow({ chat, active, onOpen }: { chat: Chat; active?: boolean; onOpen(): void }) {
  const a = useStore((s) => s.accounts.find((x) => x.id === chat.accountId))!;
  const last = chat.msgs[chat.msgs.length - 1];
  return (
    <button type="button" className="item tagged" aria-current={active || undefined} onClick={onOpen}>
      <Avatar name={chat.name} hue={chat.hue} />
      <span className="item-main"><span className="item-top"><b>{chat.name}</b><time>{last.out && <Checks size={15} weight="bold" />}{last.t}</time></span>
        <span className="item-sub"><span>{last.out && <i className="who">{last.ai ? "AI: " : "You: "}</i>}{last.text}</span>{chat.why ? <i className="badge wait">waiting</i> : !!chat.unread && <i className="badge">{chat.unread}</i>}</span>
        <Tag account={a} /></span>
    </button>
  );
}
