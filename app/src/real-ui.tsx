import { ArrowsClockwise, ChatsCircle, Key, Phone, User, UsersThree } from "@phosphor-icons/react";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { openAccount } from "./chat/data";
import { Flag, ProxyChooser, ProxyField, useLoads } from "./proxies";
import * as real from "./real";
import { type Account, count, country, freeProxy, OWN_IP, readProxies, useStore } from "./store";
import { Avatar, Button, MoreMenu, PanelHead, Row, State, SubPage } from "./ui";

/** Runs one step of a form: the button waits, and a refusal is shown where the user is looking. */
function useStep() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (job: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await job(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
  };
  return { busy, run, clear: () => setError(""), problem: error && <p className="problem" role="alert">{error}</p> };
}

/** An app ID of the user's own instead of the built-in one. */
export function ApiForm() {
  const own = useStore((s) => s.api);
  const [id, setId] = useState("");
  const [hash, setHash] = useState("");
  const { busy, run, problem } = useStep();
  const save = (a: string, b: string, done: string) => run(async () => { await real.setApi(a, b); setId(""); setHash(""); real.say(done); });
  return <form onSubmit={(e) => { e.preventDefault(); void save(id, hash, "Your API ID is saved"); }}>
    <p className="hint top">{own ? "Omnigram uses your own ID. To replace it," : "Omnigram uses Telegram Desktop's ID, so there is nothing to set up. You can use one of your own instead:"} open <b className="copyable">my.telegram.org</b> in your browser, log in, choose “API development tools” and make an app with any name.</p>
    <label className="field">API ID<input inputMode="numeric" placeholder="A number" value={id} onChange={(e) => setId(e.target.value)} /></label>
    <label className="field">API hash<input type="password" autoComplete="off" placeholder="32 letters and digits" value={hash} onChange={(e) => setHash(e.target.value)} /><small>Stays on this computer.</small></label>
    {problem}
    <div className="actions"><Button kind="primary" type="submit" disabled={busy || !id.trim() || !hash.trim()}>Save</Button>{own && <Button disabled={busy} onClick={() => save("", "", "Omnigram uses the built-in ID again")}>Use the built-in one</Button>}</div>
  </form>;
}

const WAYS = [["phone", Phone, "Phone number", "Telegram sends you a code"], ["string", Key, "Session string", "From GramJS, Telethon, Pyrogram or the older Omnigram"]] as const;

/** Adding a real account, one question at a time. */
export function RealAdd({ onClose, bare, added }: { onClose?(): void; bare?: boolean; added?: string }) {
  const s = useStore();
  const spare = freeProxy(s.accounts, s.proxies);
  const [way, setWay] = useState<"" | "phone" | "string">("");
  const [step, setStep] = useState<"way" | "route" | "pick" | "login" | "code" | "password">("way");
  const [mine, setMine] = useState(spare);
  const [choice, setChoice] = useState(spare?.name ?? "new");
  const [paste, setPaste] = useState("");
  const [known, setKnown] = useState(false);
  const [route, setRoute] = useState<real.Route>({ proxy: null, own: false });
  const [value, setValue] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [hint, setHint] = useState("");
  const { busy, run, clear, problem } = useStep();
  const started = useRef(false);
  useEffect(() => () => { if (started.current) real.loginCancel(); }, []); // closing the panel closes the connection
  const own = choice === OWN_IP;
  const pasted = readProxies(paste, []).added.length;
  const to = (next: typeof step) => { clear(); setStep(next); };
  const submit = (job: () => Promise<void>) => (e: FormEvent) => { e.preventDefault(); void run(job); };

  const connect = () => run(async () => {
    if (own) setRoute({ proxy: null, own: true });
    else if (choice === "new") {
      const { added: fresh, known: old } = await real.addProxies(paste);
      const name = fresh[0] ?? old[0];
      if (!useStore.getState().proxies.find((p) => p.name === name)?.ok) {
        if (fresh.length) await real.dropProxies([name]); // a mistyped line shouldn't stay in the list
        throw "This proxy doesn't answer. Check the line, or choose another one.";
      }
      setChoice(name); setPaste(""); setRoute({ proxy: name, own: false });
    } else setRoute({ proxy: choice, own: false });
    setStep("login");
  });
  /** The account is in. The welcome page goes away with the first one, so the side panel takes over. */
  const finish = async (id: string) => { started.current = false; await real.load(); s.go("accounts"); s.open({ type: "add", added: id }); };
  const sent = async (answer: { id: string | null; hint: string }) => { setPassword(""); if (answer.id) return finish(answer.id); setHint(answer.hint); setStep("password"); };
  const strings = async () => {
    const { added: ids, left_out: out } = await real.addStrings(value, route);
    if (!ids.length) throw out.length === 1 ? out[0][1] : `None of the ${out.length} strings could be added. The first one: ${out[0]?.[1] ?? "nothing found"}`;
    setValue("");
    await real.firstCheck(ids);
    if (ids.length === 1 && !out.length) return finish(ids[0]);
    await real.load(); s.go("accounts");
    real.say(`${count(ids.length, "account")} added${out.length ? `, ${count(out.length, "string")} left out. Number ${out[0][0]}: ${out[0][1]}` : ""}`);
  };

  const frame = (title: string, children: ReactNode) => (
    <section className={`panel add ${bare ? "bare" : ""}`} aria-label="Add an account">{!bare && <PanelHead title="Add an account" onClose={onClose!} />}<div className="panel-body"><h3 className="question">{title}</h3>{children}</div></section>);
  const back = (where: typeof step) => <Button disabled={busy} onClick={() => to(where)}>Back</Button>;

  const a = s.accounts.find((x) => x.id === added);
  if (a) return frame(a.state === "ok" ? `${a.name} is in` : "It's added, but it isn't working yet", <>
    <div className="welcome-account"><Avatar name={a.name} hue={a.hue} size={56} state={a.state} /><div><strong>{a.name}</strong><p className="muted">{a.why || (a.proxy ? `Connects through ${a.proxy}` : "Connects from your own address")}</p></div></div>
    <div className="choices">{a.state === "ok" && <button type="button" className="choice" onClick={() => openAccount(a.id)}><ChatsCircle size={22} /><span>Open its chats<small>Read, write and search, like in Telegram</small></span></button>}<button type="button" className="choice" onClick={() => s.open({ type: "account", id: a.id })}><User size={22} /><span>Open the account<small>Its proxy and its state</small></span></button>
      <button type="button" className="choice" onClick={() => s.open({ type: "add" })}><UsersThree size={22} /><span>Add another account</span></button></div></>);
  if (step === "way") return frame("How do you want to add it?", <div className="choices">{WAYS.map(([key, Icon, title, note]) => <button type="button" key={key} className="choice" onClick={() => { setWay(key); to("route"); }}><Icon size={22} /><span>{title}<small>{note}</small></span></button>)}</div>);
  if (step === "pick") return <SubPage title="Choose a proxy" onBack={() => to("route")} onClose={onClose ?? (() => to("route"))}><ProxyChooser value={mine?.name ?? null} onChoose={(name) => { setMine(s.proxies.find((p) => p.name === name)); setChoice(name); to("route"); }} /></SubPage>;
  if (step === "route") return frame("How should it connect?", <>
    <p className="muted">A proxy is another internet address. Telegram sees that address instead of yours, and each account can have its own.</p>
    <div className="choices" role="radiogroup" aria-label="Connection">{[...(mine ? [mine.name] : []), "new", OWN_IP].map((name) => (
      <button type="button" role="radio" aria-checked={choice === name} key={name} className="choice" disabled={busy} onClick={() => { setChoice(name); setKnown(false); clear(); }}><i className="radio" /><span>{name === OWN_IP ? name : name === "new" ? (mine ? "A new proxy" : "Through a proxy") : <b className="flagged"><Flag code={mine!.country} />Through {name}</b>}<small>{name === OWN_IP ? "Telegram sees where you are" : name === "new" ? "Paste the line your proxy seller gave you" : `${country(mine!.country)}, answers in ${mine!.ms} ms${mine!.name === spare?.name ? ", the least used of your proxies" : ""}`}</small></span></button>))}</div>
    {s.proxies.length > 1 && <Button className="under" disabled={busy} onClick={() => to("pick")}>Choose from your {count(s.proxies.length, "proxy", "proxies")}</Button>}
    {choice === "new" && <label className="field">Proxy<input autoFocus autoComplete="off" placeholder="host:port:user:password" value={paste} onChange={(e) => { setPaste(e.target.value); clear(); }} /><small>{paste.trim() && !pasted ? "It needs at least an address and a port, like 192.0.2.10:1080." : "It is tested before anything else happens. Its password stays hidden from now on."}</small></label>}
    {own && <label className="understand"><input type="checkbox" checked={known} onChange={(e) => setKnown(e.target.checked)} />I understand that Telegram will see my real internet address for this account</label>}
    {problem}
    <div className="actions"><Button kind="primary" disabled={busy || (own && !known) || (choice === "new" && !pasted)} onClick={connect}>{busy ? "Testing the proxy…" : own ? "Connect from my address" : "Continue"}</Button>{back("way")}</div></>);
  if (step === "login" && way === "phone") return frame("Your number", <form onSubmit={submit(async () => { started.current = true; await real.loginStart(value, route); setCode(""); setStep("code"); })}>
    <label className="field">Phone number, with the country code<input autoFocus inputMode="tel" placeholder="+1 202 555 0148" value={value} onChange={(e) => setValue(e.target.value)} /></label>{problem}
    <div className="actions"><Button kind="primary" type="submit" disabled={busy || value.replace(/\D/g, "").length < 7}>{busy ? "Asking Telegram…" : "Send me a code"}</Button>{back("route")}</div></form>);
  if (step === "login") return frame("Paste the session strings", <form onSubmit={submit(strings)}>
    <label className="field">One or more, separated by spaces or lines<textarea autoFocus rows={5} spellCheck={false} value={value} onChange={(e) => { setValue(e.target.value); clear(); }} /><small>A string is a full login: keep it as safe as a password. Stop using it anywhere else first, because Telegram ends a login that is used from two places.</small></label>{problem}
    <div className="actions"><Button kind="primary" type="submit" disabled={busy || !value.trim()}>{busy ? "Asking Telegram…" : "Add"}</Button>{back("route")}</div></form>);
  if (step === "code") return frame("The code from Telegram", <form onSubmit={submit(async () => sent(await real.loginCode(code)))}>
    <label className="field">Code<input autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => { setCode(e.target.value.replace(/\D/g, "")); clear(); }} /><small>Telegram sent it to {value.trim()}: look in your Telegram app first, then in your text messages.</small></label>{problem}
    <div className="actions"><Button kind="primary" type="submit" disabled={busy || code.length < 4}>{busy ? "Asking Telegram…" : "Log in"}</Button>{back("login")}</div></form>);
  return frame("Its password", <form onSubmit={submit(async () => sent(await real.loginPassword(password)))}>
    <label className="field">Two-step verification password<input autoFocus type="password" autoComplete="off" value={password} onChange={(e) => { setPassword(e.target.value); clear(); }} /><small>{hint ? `Your hint: ${hint}. ` : ""}Omnigram doesn't keep it.</small></label>{problem}
    <div className="actions"><Button kind="primary" type="submit" disabled={busy || !password}>{busy ? "Asking Telegram…" : "Log in"}</Button>{back("login")}</div></form>);
}

/** Everything Omnigram can already do with a real account. */
export function RealAccount({ a, onClose }: { a: Account; onClose(): void }) {
  const s = useStore();
  const [choosing, setChoosing] = useState(false);
  const spare = freeProxy(s.accounts, s.proxies, a.proxy);
  if (choosing) return <SubPage title="Choose a proxy" sub={a.name} onBack={() => setChoosing(false)} onClose={onClose}><ProxyChooser value={a.proxy} onChoose={(name) => { setChoosing(false); if (name !== a.proxy) void real.useProxies([a.id], [name]); }} /></SubPage>;
  return <section className="panel" aria-label={a.name}><PanelHead title="Account" onClose={onClose} /><div className="panel-body">
    <div className="cover"><Avatar name={a.name} hue={a.hue} size={72} state={a.state} /><div><h3>{a.name}</h3>{a.handle && <p className="muted">@{a.handle}</p>}<p className="muted">{a.phone}</p></div></div>
    {a.why && <div className="callout"><p>{a.why}</p>{a.state === "out" ? <Button kind="primary" onClick={() => s.open({ type: "add" })}>Log in again</Button> : a.state === "proxy" && a.proxy && spare && <Button kind="primary" onClick={() => real.useProxies([a.id], [spare.name])}>Use {spare.name}</Button>}</div>}
    <div className="actions">{a.state !== "out" && <Button kind="primary" icon={<ChatsCircle size={16} />} onClick={() => openAccount(a.id)}>Open chats</Button>}<Button icon={<ArrowsClockwise size={16} />} disabled={a.state === "busy"} onClick={() => real.check([a.id])}>Check now</Button></div>
    <div className="rows"><Row label="Status"><State state={a.state} /></Row>
      <Row label="Connects through" note={a.own ? "Telegram sees where you are" : "Telegram sees this address instead of yours"} wide><ProxyField name={a.proxy} onClick={() => setChoosing(true)} /></Row></div>
    <p className="hint">Broadcasts, AI answers and the other tools come next. Until then, Settings has sample data to look at them.</p>
    <Button kind="danger" className="remove" onClick={() => { onClose(); void real.remove([a.id]); }}>Remove from Omnigram</Button>
  </div></section>;
}

export function RealBulk({ chosen }: { chosen: Account[] }) {
  const s = useStore();
  const ids = chosen.map((a) => a.id);
  const load = useLoads();
  const good = new Map<string, string[]>([["", []]]); // "" = everywhere
  let free = 0;
  for (const p of s.proxies) if (p.ok) { good.get("")!.push(p.name); if (!load.get(p.name)) free++; if (p.country) { if (!good.has(p.country)) good.set(p.country, []); good.get(p.country)!.push(p.name); } }
  const then = (job: () => void) => () => { s.pick([]); job(); };
  return <div className="bulk" role="toolbar" aria-label="Chosen accounts"><strong>{count(ids.length, "account")}</strong>
    <Button onClick={then(() => real.check(ids))}>Check now</Button>{good.get("")!.length ? <MoreMenu label="Spread over proxies" className="button plain" trigger="Spread over proxies" items={[...good].sort(([a, x], [b, y]) => Number(!!a) - Number(!!b) || y.length - x.length).map(([code, names]) => ({
      icon: <Flag code={code} />, label: code ? country(code) : "Any country", note: code ? count(names.length, "working proxy", "working proxies") : `${count(names.length, "working proxy", "working proxies")}, ${free} free`, run: then(() => real.useProxies(ids, names)) }))} /> : <Button disabled>Spread over proxies</Button>}
    <MoreMenu label="More for these accounts" className="button plain" trigger="More" items={[{ label: "Remove from Omnigram", danger: true, run: then(() => real.remove(ids)) }]} /><Button onClick={() => s.pick([])}>Cancel</Button></div>;
}
