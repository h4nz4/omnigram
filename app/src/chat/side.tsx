import { At, Bell, BellSlash, CalendarBlank, ChatCircle, File, Info as InfoIcon, LinkSimple, MagnifyingGlass, Phone, UsersThree } from "@phosphor-icons/react";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Button, OnOff, PanelHead } from "../ui";
import { ask, chatsOf, follow, forward, jump, listed, type Media, type Msg, mute, muted, openChat, removeChat, say, short, sortChats, status, tryTo, update, useAccount, useChats, when } from "./data";
import { Name } from "./list";
import { Face, FileRow, Picture, Sound } from "./media";
import { Rich } from "./rich";

const copy = (text: string, done: string) => { void navigator.clipboard.writeText(text); say(done); };
const TABS: [string, string][] = [["media", "Media"], ["files", "Files"], ["links", "Links"], ["music", "Music"], ["voice", "Voice"]];

/** Telegram's info column: who it is, what was shared, who is in it. */
export function PeerPanel({ account, id, onClose }: { account: string; id: string; onClose(): void }) {
  const p = useAccount(account, (c) => c.peers[id]); const d = useAccount(account, (c) => c.dialogs[id]); const info = useAccount(account, (c) => c.infos[id]);
  const [tab, setTab] = useState("media"); const group = id[0] !== "u"; const open = useChats((s) => s.open[account] === id);
  useEffect(() => { setTab("media"); if (!info?.about && info?.members === undefined) void ask(account, { do: "info", peer: id }).then((i) => update(account, id, i as object)).catch(() => {}); }, [id]);
  if (!p) return null;
  const fact = (icon: ReactNode, text: ReactNode, label: string, run?: () => void) => <button type="button" className="about-row" disabled={!run} onClick={run}>{icon}<span><span>{text}</span><small>{label}</small></span></button>;
  const tabs = group && info?.seeMembers ? [...TABS, ["members", "Members"] as [string, string]] : TABS;
  return <section className="panel peer-panel" aria-label="About this chat"><PanelHead title={p.kind === "channel" ? "Channel" : p.kind === "group" ? "Group" : p.kind === "bot" ? "Bot" : p.me ? "Saved Messages" : "Person"} onClose={onClose} /><div className="panel-body">
    <div className="cover"><button type="button" disabled={!p.photo || p.me} aria-label="Open the picture" onClick={() => useChats.setState({ view: { account, peer: id, id: 0 } })}><Face account={account} id={id} size={72} notes={p.me} /></button><div><h3><Name p={p} /></h3><p className="muted">{status(p, info)}</p></div></div>
    {!open && <div className="actions"><Button kind="primary" icon={<ChatCircle size={16} />} onClick={() => openChat(account, id)}>Open the chat</Button></div>}
    <div className="facts">{p.phone && fact(<Phone size={22} />, `+${p.phone}`, "Phone number", () => copy(`+${p.phone}`, "Number copied"))}{info?.about && fact(<InfoIcon size={22} />, <Rich account={account} text={info.about} />, group ? "About" : "Bio", () => copy(info.about!, "Copied"))}{p.username && fact(<At size={22} />, `@${p.username}`, "Username", () => copy(`https://t.me/${p.username}`, "Link copied"))}{info?.link && !p.username && fact(<LinkSimple size={22} />, info.link.replace("https://", ""), "Invite link", () => copy(info.link!, "Link copied"))}
      {info?.linked && fact(<UsersThree size={22} />, chatsOf(account).peers[info.linked]?.name ?? "Open it", p.kind === "channel" ? "Its discussion group" : "Its channel", () => openChat(account, info.linked!))}
      {!p.me && d && <div className="about-row"><span className="about-icon">{muted(d) ? <BellSlash size={22} /> : <Bell size={22} />}</span><span>Notifications</span><OnOff on={!muted(d)} label="Notifications" onChange={(on) => mute(account, id, on ? 0 : Infinity)} /></div>}</div>
    <div className="tabs" role="tablist">{tabs.map(([key, name]) => <button type="button" role="tab" key={key} aria-selected={tab === key} onClick={() => setTab(key)}>{name}</button>)}</div>
    {tab === "members" ? <Members account={account} id={id} /> : <Shared key={`${id}${tab}`} account={account} id={id} only={tab} />}
    {!p.me && <div className="panel-end">{p.kind === "bot" || p.kind === "user" ? <Button kind="danger" onClick={() => tryTo(async () => { await ask(account, { do: "block", peer: id, on: !info?.blocked }); update(account, id, { blocked: !info?.blocked }); say(info?.blocked ? `${p.name} is unblocked` : `${p.name} is blocked`); })}>{info?.blocked ? "Unblock" : "Block"}</Button> : !p.left && <Button kind="danger" onClick={() => removeChat(account, id, "leave")}>Leave the {p.kind}</Button>}</div>}
  </div></section>;
}

function useList(account: string, id: string, only: string) {
  const [list, setList] = useState<Msg[]>([]); const [done, setDone] = useState(false); const [why, setWhy] = useState("");
  const load = async (from: number) => { try { const { messages = [] } = await ask(account, { do: "search", peer: id, q: "", only, id: from }); setList((l) => [...l, ...messages.filter((m) => !l.some((x) => x.id === m.id))]); if (messages.length < 50) setDone(true); } catch (e) { setWhy(String(e)); setDone(true); } };
  useEffect(() => { void load(0); }, []);
  return { list, done, why, more: () => load(list.at(-1)?.id ?? 0) };
}
function Shared({ account, id, only }: { account: string; id: string; only: string }) {
  const { list, done, why, more } = useList(account, id, only);
  const go = (m: Msg) => void jump(account, id, m.id);
  const links = (m: Msg) => [...new Set([...(m.marks ?? []).filter((x) => x.t === "url" || x.t === "link").map((x) => (x.t === "url" ? m.text.slice(x.o, x.o + x.l) : x.v!)), ...(m.media?.type === "page" ? [m.media.url!] : [])])].slice(0, 3);
  return <div className={`shared ${only}`}>{only === "media" ? <div className="shared-grid">{list.filter((m) => m.media).map((m) => <Picture key={m.id} account={account} m={m} x={m.media!} cell={{ width: "100%", aspectRatio: "1" }} />)}</div>
    : list.map((m) => { const x: Media | null | undefined = m.media; return only === "links" ? <div key={m.id} className="shared-link">{m.media?.type === "page" && <b className="cut">{m.media.title ?? m.media.site}</b>}{links(m).map((u) => <a key={u} href="#" className="cut" onClick={(e) => { e.preventDefault(); follow(account, u); }}>{u}</a>)}<button type="button" className="muted" onClick={() => go(m)}>{short(m.date)}</button></div>
      : x && <div key={m.id} className="shared-row">{x.type === "voice" || x.type === "audio" ? <Sound account={account} m={m} x={x} /> : <FileRow account={account} m={m} x={x} />}<button type="button" className="muted" onClick={() => go(m)}>{short(m.date)}</button></div>; })}
    {done && !list.length && <p className="none"><File size={22} /><br />{why || "Nothing here yet"}</p>}{!done && (list.length ? <Button onClick={more}>Show more</Button> : <p className="none">Loading…</p>)}</div>;
}
function Members({ account, id }: { account: string; id: string }) {
  const peers = useAccount(account, (c) => c.peers); const [q, setQ] = useState(""); const [list, setList] = useState<{ id: string; role?: string }[] | null>(null); const [count, setCount] = useState(0);
  const load = (skip: number) => tryTo(async () => { const a = await ask<{ members?: { id: string; role?: string }[]; count?: number }>(account, { do: "members", peer: id, q, skip }); setCount(a.count ?? 0); setList((l) => (skip ? [...(l ?? []), ...(a.members ?? []).filter((m) => !l?.some((x) => x.id === m.id))] : a.members ?? [])); });
  useEffect(() => { const t = setTimeout(() => void load(0), q ? 350 : 0); return () => clearTimeout(t); }, [q, id]);
  const shown = id[0] === "g" && q ? list?.filter((m) => peers[m.id]?.name.toLowerCase().includes(q.toLowerCase())) : list;
  return <div className="shared"><label className="search-line"><MagnifyingGlass size={18} /><input placeholder="Find a member" value={q} onChange={(e) => setQ(e.target.value)} /></label>
    {shown?.map((m) => <button type="button" key={m.id} className="choice" onClick={() => openChat(account, m.id)}><Face account={account} id={m.id} size={38} /><span><b className="named"><Name p={peers[m.id]} /></b><small>{status(peers[m.id])}</small></span>{m.role && <em>{m.role}</em>}</button>)}
    {!list ? <p className="none">Loading…</p> : list.length >= 100 && list.length < count && <Button onClick={() => load(list.length)}>Show more</Button>}</div>;
}

/** Where to send messages on to. */
export function ForwardPanel({ account, peer, ids, onClose }: { account: string; peer: string; ids: number[]; onClose(): void }) {
  const c = useAccount(account, (x) => x); const [q, setQ] = useState(""); const [hide, setHide] = useState(false);
  const list = useMemo(() => sortChats(listed(c).filter((d) => c.peers[d.peer]?.post && !c.peers[d.peer].left && `${c.peers[d.peer].me ? "Saved Messages" : c.peers[d.peer].name} ${c.peers[d.peer].username ?? ""}`.toLowerCase().includes(q.toLowerCase()))).slice(0, 200), [c.dialogs, c.peers, q]);
  const go = async (to: string) => { onClose(); useChats.setState({ picked: [] }); const p = c.peers[to]; if (await forward(account, peer, ids, to, hide)) say(`Forwarded to ${p.me ? "Saved Messages" : p.name}`, { label: "Open", onClick: () => openChat(account, to) }); };
  return <section className="panel" aria-label="Forward"><PanelHead title={ids.length === 1 ? "Forward the message to" : `Forward ${ids.length} messages to`} onClose={onClose} /><div className="panel-body"><label className="search-line"><MagnifyingGlass size={18} /><input autoFocus placeholder="Find a chat" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && list[0]) void go(list[0].peer); }} /></label>
    <label className="tick-line"><input type="checkbox" checked={hide} onChange={(e) => setHide(e.target.checked)} />Without the name of who wrote it</label>
    <div className="choices">{[...list.filter((d) => c.peers[d.peer].me), ...list.filter((d) => !c.peers[d.peer].me)].map((d) => <button type="button" key={d.peer} className="choice" onClick={() => go(d.peer)}><Face account={account} id={d.peer} size={38} notes={c.peers[d.peer].me} /><span><b className="named"><Name p={c.peers[d.peer]} /></b><small>{status(c.peers[d.peer])}</small></span></button>)}{!list.length && <p className="none">Nothing found</p>}</div></div></section>;
}

export function ScheduledPanel({ account, peer, onClose }: { account: string; peer: string; onClose(): void }) {
  const [list, setList] = useState<Msg[] | null>(null); const news = useAccount(account, (c) => c.infos[peer]);
  const load = () => ask(account, { do: "scheduled", peer }).then(({ messages = [] }) => { const all = [...messages].sort((a, b) => a.date - b.date); setList(all); if (!all.length && news?.scheduled) update(account, peer, { scheduled: false }); }).catch((e) => say(String(e)));
  useEffect(() => { void load(); }, [peer, news?.scheduled]);
  const act = (what: string, m: Msg) => tryTo(async () => { await ask(account, { do: what, peer, ids: [m.id] }); await load(); });
  return <section className="panel" aria-label="Scheduled messages"><PanelHead title="Scheduled messages" onClose={onClose} /><div className="panel-body">{list?.map((m) => <div key={m.id} className="planned"><p className="muted"><CalendarBlank size={16} /> {m.date > 2147483000 ? "When they come online" : when(m.date)}</p><p>{m.text || m.media?.name || m.media?.type}</p><div className="actions"><Button onClick={() => act("scheduledNow", m)}>Send now</Button><Button kind="danger" onClick={() => act("scheduledDrop", m)}>Delete</Button></div></div>)}{list && !list.length && <p className="none">Nothing is scheduled in this chat</p>}</div></section>;
}
