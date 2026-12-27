import { useState } from "react";
import { type Account, type AccountPage, count, useStore } from "./store";
import { Button, OnOff, Pick, Row, SubPage, Tick } from "./ui";

export const ACCOUNT_PAGES: Record<AccountPage, string> = { profile: "Profile", safety: "Login and safety", auto: "Greeting and word alerts", warm: "What warm-up does", tidy: "Old chats" };
export const DEVICES = [["iPhone 15", "Berlin, now"], ["Telegram Desktop, Windows", "Berlin, yesterday"], ["Unknown Android", "Hamburg, 3 November"]] as const;
export const devicesLeft = (a: Account) => DEVICES.filter(([name]) => !a.signedOut?.includes(name));
const OLD = [["Flea market 2023", "Last message in March"], ["Studio move", "Last message in May"], ["Parcel shop bot", "Last message in June"], ["Glaze swap Hamburg", "Last message in August"]] as const;

export function AccountSubPage({ a, page, onBack, onClose }: { a: Account; page: AccountPage; onBack(): void; onClose(): void }) {
  const props = { a, title: ACCOUNT_PAGES[page], sub: a.name, onBack, onClose };
  return { profile: <Profile {...props} />, safety: <Safety {...props} />, auto: <Auto {...props} />, warm: <Warm {...props} />, tidy: <Tidy {...props} /> }[page];
}
type Props = { a: Account; title: string; sub: string; onBack(): void; onClose(): void };

function Profile({ a, ...page }: Props) {
  const s = useStore();
  const [name, setName] = useState(a.name);
  const [handle, setHandle] = useState(a.handle);
  const [bio, setBio] = useState(a.bio ?? "");
  const good = name.trim() && /^\w{5,32}$/.test(handle);
  const same = name === a.name && handle === a.handle && bio === (a.bio ?? "");
  return <SubPage {...page} foot={<Button kind="primary" disabled={!good || same} onClick={() => s.account(a.id, { name: name.trim(), handle, bio }, `Profile of ${name.trim()} saved`)}>Save</Button>}>
    <label className="field first">Name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
    <label className="field">Username<input value={handle} onChange={(e) => setHandle(e.target.value.replace(/^@/, ""))} /><small>{/^\w{5,32}$/.test(handle) ? `People find this account as @${handle}` : "5 to 32 letters, numbers or underscores"}</small></label>
    <label className="field">About<textarea rows={3} maxLength={70} value={bio} onChange={(e) => setBio(e.target.value)} /><small>{70 - bio.length} left</small></label>
  </SubPage>;
}

function Safety({ a, ...page }: Props) {
  const s = useStore();
  const [setting, setSetting] = useState(false);
  const [pass, setPass] = useState("");
  const [known, setKnown] = useState(false);
  const left = devicesLeft(a);
  return <SubPage {...page}>
    <div className="rows flat"><Row label="Is it working?" note="Omnigram checks by itself. This asks Telegram again, limits included."><Button onClick={() => s.act(a.state === "ok" ? `${a.name} works, and Telegram has no limits on it` : `${a.name}: checked again, nothing changed`, () => ({}), false)}>Check now</Button></Row>
      <Row label="Second password" note={a.twofa ? "On. Telegram asks for it at every new login." : "Off. Anyone with the login code gets in."}><Button onClick={() => setSetting(!setting)}>{a.twofa ? "Change" : "Turn on"}</Button></Row></div>
    {setting && <form onSubmit={(e) => { e.preventDefault(); s.account(a.id, { twofa: true }, `Second password set for ${a.name}`); setPass(""); setSetting(false); }}><label className="field">New password<input type="password" autoComplete="off" autoFocus value={pass} onChange={(e) => setPass(e.target.value)} /><small>Omnigram doesn't keep it. Nothing is connected yet, so don't type a real one.</small></label><div className="actions"><Button kind="primary" type="submit" disabled={pass.length < 4}>Set password</Button><Button onClick={() => { setPass(""); setSetting(false); }}>Cancel</Button></div></form>}
    <div className="rows"><h3 className="group">Where it's logged in</h3>
      <div className="need slim"><span className="need-text"><b>Omnigram</b><span>This login</span></span></div>
      {left.map(([name, when]) => <div className="need slim" key={name}><span className="need-text"><b>{name}</b><span>{when}</span></span><Button onClick={() => s.account(a.id, { signedOut: [...(a.signedOut ?? []), name] }, `${name} signed out`)}>Sign out</Button></div>)}
      {left.length > 1 && <Button kind="danger" className="remove" onClick={() => s.account(a.id, { signedOut: DEVICES.map((d) => d[0]) }, `${count(left.length, "device")} signed out`)}>Sign out all others</Button>}</div>
    <div className="rows"><h3 className="group">Take this login elsewhere</h3>
      <label className="understand"><input type="checkbox" checked={known} onChange={(e) => setKnown(e.target.checked)} /><span>I understand that anyone who has it can use this account</span></label>
      <div className="actions"><Button disabled={!known} onClick={() => s.act(`Session string of ${a.name} copied`, () => ({}), false)}>Copy session string</Button><Button disabled={!known} onClick={() => s.act(`Session file of ${a.name} saved`, () => ({}), false)}>Save session file</Button></div></div>
  </SubPage>;
}

function Auto({ a, ...page }: Props) {
  const s = useStore();
  const [greet, setGreet] = useState(a.greet ?? "");
  const [words, setWords] = useState(a.words ?? "");
  const same = greet === (a.greet ?? "") && words === (a.words ?? "");
  return <SubPage {...page} foot={<Button kind="primary" disabled={same} onClick={() => s.account(a.id, { greet: greet.trim(), words: words.trim() }, `Saved for ${a.name}`)}>Save</Button>}>
    <label className="field first">When someone writes for the first time<textarea rows={4} placeholder="Hi {first name}, thanks for writing! Our catalogue: example.com" value={greet} onChange={(e) => setGreet(e.target.value)} /><small>Sent once to each person, right after their first message. Links work too. Empty means off.</small></label>
    <label className="field">Tell me when someone says<input placeholder="kiln, refund, workshop" value={words} onChange={(e) => setWords(e.target.value)} /><small>In any chat this account is in. Omnigram writes to you about it. Empty means off.</small></label>
  </SubPage>;
}

function Warm({ a, ...page }: Props) {
  const s = useStore();
  const others = s.accounts.filter((x) => x.id !== a.id && x.state === "ok");
  const set = (patch: Partial<Account>, done: string) => s.account(a.id, patch, done);
  return <SubPage {...page}>
    <p className="hint top">{a.warm ? `Running, day ${a.warm.day} of ${a.warm.of}.` : "Warm-up is off for this account."} It opens chats and reads posts a few times a day, at ordinary hours where its proxy is.</p>
    <div className="rows flat"><Row label="Warm-up"><OnOff label="Warm-up" on={!!a.warm} onChange={(on) => set({ warm: on ? { day: 1, of: 14 } : null }, on ? `Warm-up started for ${a.name}` : `Warm-up stopped for ${a.name}`)} /></Row></div>
    <div className="rows"><h3 className="group">It can also</h3>
      <Row label="Show as online in the daytime"><OnOff label="Show as online" on={!!a.online} onChange={(online) => set({ online }, online ? `${a.name} shows as online` : `${a.name} no longer shows as online`)} /></Row>
      <Row label="Look at stories" note="Only of your other accounts"><OnOff label="Look at stories" on={!!a.stories} onChange={(stories) => set({ stories }, stories ? "It looks at your accounts' stories" : "It leaves stories alone")} /></Row>
      <Row label="Chat with another account of yours" note="Short messages back and forth" wide><Pick label="Chats with" value={a.partner ?? ""} options={[{ value: "", label: "Nobody" }, ...others.slice(0, 30).map((x) => ({ value: x.id, label: x.name }))]} onChange={(partner) => set({ partner }, partner ? `It chats with ${s.accounts.find((x) => x.id === partner)?.name}` : "It chats with nobody")} /></Row></div>
  </SubPage>;
}

function Tidy({ a, ...page }: Props) {
  const s = useStore();
  const [gone, setGone] = useState<string[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [sure, setSure] = useState(false);
  const list = OLD.filter(([name]) => !gone.includes(name));
  return <SubPage {...page} foot={!!list.length && (sure
    ? <><Button kind="danger" onClick={() => { s.act(`${a.name} left ${count(picked.length, "chat")}`, () => ({}), false); setGone([...gone, ...picked]); setPicked([]); setSure(false); }}>Leave for good</Button><Button onClick={() => setSure(false)}>Cancel</Button></>
    : <Button kind="primary" disabled={!picked.length} onClick={() => setSure(true)}>Leave {picked.length ? count(picked.length, "chat") : "chats"}</Button>)}>
    <p className="hint top">Nobody wrote here for months. Leaving can't be undone, so nothing is chosen for you.</p>
    {list.map(([name, when]) => <div className="need slim" key={name}><Tick label={name} on={picked.includes(name)} onChange={(on) => { setPicked(on ? [...picked, name] : picked.filter((x) => x !== name)); setSure(false); }} /><span className="need-text"><b>{name}</b><span>{when}</span></span></div>)}
    {!list.length && <p className="none">No old chats left</p>}
  </SubPage>;
}
