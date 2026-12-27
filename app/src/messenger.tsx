import { Broadcast as ChannelIcon, ChatsCircle, Checks, Folder, GearSix, Megaphone, Pause, Phone, PencilSimple, Play, SidebarSimple, UsersThree, WarningCircle } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { AddAccount, castLine, castToggle, ChatRow, Thread } from "./panels";
import { Hint, type RailItem, Shell } from "./shell";
import { type Broadcast, clock, count, groups, needs, num, people, useStore } from "./store";
import { AccountsPage } from "./accounts";
import { ProxiesPage } from "./proxies";
import { ChatsPage } from "./chat";
import { openAccount } from "./chat/data";
import { ChannelRow, Feed } from "./channels";
import { phones } from "./tasks";
import { Avatar, Bar, Button, CastIcon, IconButton, Logo, RoundIcon, Tag } from "./ui";

/** Stands in for Telegram's own search. */
const PUBLIC = [["Berlin Ceramics", "berlin_ceramics", 8120], ["Pottery Europe", "pottery_europe", 21400], ["Clay Swap Berlin", "clayswap_berlin", 960], ["Glaze Recipes", "glaze_recipes", 5230]] as const;

/** Omnigram is a messenger: broadcasts are messages, and the app itself writes to you like a contact. */
export function Messenger() {
  const s = useStore();
  const [open, setOpen] = useState<string>("omnigram");
  const [q, setQ] = useState("");
  const chat = s.panel?.type === "chat" ? s.panel.id : null;
  const cast0 = s.panel?.type === "broadcast" ? s.panel.id : null;
  useEffect(() => { if (chat) { setOpen(chat); if (s.page === "accounts" || s.page === "proxies") s.go("all"); else s.close(); } }, [chat]);
  useEffect(() => { if (cast0) setOpen(cast0); }, [cast0]);
  const chan = s.panel?.type === "channel" ? s.channels.find((c) => c.id === (s.panel as { id: string }).id) : undefined;
  useEffect(() => { if (chan) setOpen(chan.chatId ?? chan.id); }, [chan?.id]);
  const real = s.sample === "real"; // only what the engine does so far
  const talking = s.page.startsWith("chats:") ? s.accounts.find((a) => a.id === s.page.slice(6)) : undefined;
  const last = real ? talking ?? s.accounts.find((a) => a.id === localStorage.getItem("omnigram-chats")) : undefined;
  useEffect(() => { if (real && s.engine === "ready" && (s.page === "all" || (s.page.startsWith("chats:") && !talking))) { if (last) openAccount(last.id); else s.go("accounts"); } }, [real, s.engine, s.page, talking, last]);
  const list = needs(s);
  const folder = s.page === "proxies" ? "accounts" : s.page;
  const waiting = s.chats.filter((c) => c.why).length;
  const items: RailItem[] = [
    { id: "all", label: "All chats", icon: ChatsCircle, badge: s.chats.reduce((n, c) => n + c.unread, 0) }, { id: "waiting", label: "Waiting", icon: WarningCircle, badge: waiting }, { id: "casts", label: "Broadcasts", icon: Megaphone }, { id: "channels", label: "Channels", icon: ChannelIcon, badge: s.channels.reduce((n, c) => n + c.asks.length, 0) },
    ...groups(s.accounts).map((g) => ({ id: `g:${g}`, label: g, icon: Folder, badge: s.chats.filter((c) => c.unread && s.accounts.find((a) => a.id === c.accountId)?.group === g).length, quiet: true })),
    { id: "accounts", label: "Accounts", icon: UsersThree, foot: true, badge: s.accounts.filter((a) => a.state !== "ok" && a.state !== "rest").length }, { id: "settings", label: "Settings", icon: GearSix, foot: true, run: () => s.open({ type: "settings" }) },
  ];
  if (s.sample === "real" && s.engine !== "ready") return <Shell items={[]} current=""><main className="page"><div className="page-scroll"><div className="page-in narrow">{s.engine !== "loading" && <><h1>Omnigram can't open your accounts</h1><p className="lead">{s.engine}</p></>}</div></div></main></Shell>;
  if (!s.accounts.length) return <Shell items={items.slice(-1)} current=""><Welcome /></Shell>;
  if (real && talking) return <ChatsPage account={talking.id} foot={items.slice(-2)} />;
  if (folder === "accounts" || real) return <Shell items={real ? [...(last ? [{ id: "chats", label: "Chats", icon: ChatsCircle, run: () => openAccount(last.id) }] : []), ...items.slice(-2)] : items} current="accounts">{s.page === "proxies" ? <ProxiesPage /> : <AccountsPage />}</Shell>;
  const inFolder = (accountId: string) => !folder.startsWith("g:") || s.accounts.find((a) => a.id === accountId)?.group === folder.slice(2);
  const match = (text: string) => text.toLowerCase().includes(q.toLowerCase());
  const by = (id: string) => s.accounts.find((a) => a.id === id)!;
  const chats = s.chats.filter((c) => (folder === "waiting" ? c.why : folder !== "casts" && folder !== "channels") && inFolder(c.accountId) && match(`${c.name} ${by(c.accountId).name}`)).sort((a, b) => b.at - a.at);
  const casts = s.broadcasts.filter((b) => folder !== "waiting" && folder !== "channels" && inFolder(b.accountId) && match(b.title) && (folder === "casts" || b.state !== "done"));
  const channels = folder === "channels" ? s.channels.filter((c) => match(`${c.name} ${by(c.accountId).name}`)) : [];
  const found = folder === "all" && q.trim().length > 2 ? PUBLIC.filter(([name, handle]) => match(`${name} ${handle}`)) : [];
  const numbers = phones(q);
  const cast = s.broadcasts.find((b) => b.id === open);
  const pick = (id: string) => { setOpen(id); s.close(); };
  return (
    <Shell items={items} current={folder}>
      <section className="listcol" aria-label="Chats">
        <div className="search"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" aria-label="Search" /><IconButton label={folder === "channels" ? "New channel or group" : "New broadcast"} onClick={() => s.open(folder === "channels" ? { type: "newchannel" } : { type: "compose" })}><PencilSimple size={22} /></IconButton></div>
        <div className="items">
          {folder === "all" && match("Omnigram") && <button type="button" className="item" aria-current={open === "omnigram" || undefined} onClick={() => pick("omnigram")}><span className="avatar own"><Logo size={30} /></span><span className="item-main"><span className="item-top"><b>Omnigram</b><time>19:24</time></span><span className="item-sub"><span>{list.length ? list[list.length - 1].title : "Nothing needs you"}</span>{!!list.length && <i className="badge">{list.length}</i>}</span></span></button>}
          {casts.map((b) => <button type="button" key={b.id} className="item tagged" aria-current={open === b.id || undefined} onClick={() => pick(b.id)}><CastIcon /><span className="item-main"><span className="item-top"><b>{b.title}</b><time>{clock(b.start)}</time></span><span className="item-sub"><span>{castLine(b)}</span></span><Tag account={by(b.accountId)} /></span></button>)}
          {chats.map((c) => <ChatRow key={c.id} chat={c} active={open === c.id} onOpen={() => { s.open({ type: "chat", id: c.id }); }} />)}
          {channels.map((c) => <ChannelRow key={c.id} c={c} active={open === c.id || open === c.chatId} onOpen={() => s.open({ type: "channel", id: c.id })} />)}
          {!!numbers.length && <button type="button" className="item" onClick={() => s.open({ type: "numbers", text: q })}><RoundIcon icon={Phone} /><span className="item-main"><span className="item-top"><b>Who uses Telegram?</b></span><span className="item-sub"><span>Check {count(numbers.length, "number")}</span></span></span></button>}
          {!!found.length && <h3 className="group">Found on Telegram</h3>}
          {found.map(([name, handle, n], i) => <button type="button" className="item" key={handle} onClick={() => s.open({ type: "join", link: `@${handle}` })}><Avatar name={name} hue={i + 2} /><span className="item-main"><span className="item-top"><b>{name}</b></span><span className="item-sub"><span>@{handle}, {num(n)} subscribers</span></span></span></button>)}
          {q && !chats.length && !casts.length && !channels.length && !found.length && !numbers.length && !match("Omnigram") && <p className="none">Nothing found</p>}
          {!q && folder === "channels" && !channels.length && <p className="none">None of your accounts runs a channel or group yet</p>}
          {!q && !chats.length && !casts.length && folder !== "all" && folder !== "channels" && <p className="none">{folder === "waiting" ? "Nobody is waiting for you" : "No chats here yet"}</p>}
        </div>
      </section>
      {open === "omnigram" ? <Own /> : cast ? <Cast b={cast} /> : s.channels.some((c) => c.id === open) ? <Feed id={open} /> : s.chats.some((c) => c.id === open) ? <Thread id={open} /> : <Hint>Select a chat to start messaging</Hint>}
    </Shell>
  );
}

function Welcome() {
  return <main className="page"><div className="page-scroll"><div className="page-in narrow"><h1>Welcome to Omnigram</h1><p className="lead">Run all your Telegram accounts from one window. Start with one account. You can add the others later.</p><div className="card"><AddAccount bare /></div></div></div></main>;
}

/** The app as a contact: what happened, and what it needs, with the answer as a button under the message. */
function Own() {
  const s = useStore();
  const list = needs(s);
  const running = s.broadcasts.filter((b) => b.state === "running").length + s.jobs.filter((j) => !j.paused).length;
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [s.log.length, list.length]);
  return (
    <section className="thread" aria-label="Omnigram">
      <header className="topbar"><div className="topbar-name"><b>Omnigram</b><small>{list.length ? `${count(list.length, "thing needs", "things need")} you` : "everything runs by itself"}</small></div><Button onClick={() => (s.panel?.type === "running" ? s.close() : s.open({ type: "running" }))}>{running ? `${running} running` : "What's running"}</Button></header>
      <div className="messages"><div className="messages-in"><span className="service">Today</span>
        {s.log.map((l) => <div className="bubble in" key={l.id}><p>{l.text}<small>{l.t}</small></p></div>)}
        {list.map((n) => <div className="ask" key={n.id}><div className="bubble in"><p><b>{n.title}</b><br />{n.why}<small>19:2{Math.min(n.id.length, 4)}</small></p></div><button type="button" onClick={n.run}>{n.action}</button></div>)}
        {!list.length && <div className="bubble in last"><p>Nothing needs you right now. I'll write here when something does.<small>19:24</small></p></div>}
        <div ref={end} /></div></div>
      <footer className="write own-foot"><button type="button" onClick={() => s.open({ type: "compose" })}>New broadcast</button><button type="button" onClick={() => s.open({ type: "add" })}>Add an account</button></footer>
    </section>
  );
}

function Cast({ b }: { b: Broadcast }) {
  const s = useStore();
  const a = s.accounts.find((x) => x.id === b.accountId)!;
  const about = () => (s.panel?.type === "broadcast" ? s.close() : s.open({ type: "broadcast", id: b.id }));
  return (
    <section className="thread" aria-label={b.title}>
      <header className="topbar"><button type="button" className="topbar-name" onClick={about}><b>{b.title}</b><small>{people(b.total)}, from {a.name}</small></button><IconButton label="Details" onClick={about}><SidebarSimple size={22} mirrored /></IconButton></header>
      <div className="messages"><div className="messages-in">
        <span className="service">{b.state === "planned" ? `Starts ${b.tomorrow ? "tomorrow" : "today"} at ${clock(b.start)}` : `Started at ${clock(b.start)}`}</span>
        <div className="bubble out last"><p>{b.text.replace("{first name}", "Sofia")}<small>{clock(b.start)}{b.state !== "planned" && <Checks size={15} weight="bold" />}</small></p>
          {b.state !== "planned" && !b.newOnly && <div className="bubble-progress"><Bar value={b.sent} max={b.total} label="Sent" /><span>{num(b.sent)} of {num(b.total)}</span></div>}</div>
        {b.then?.map((x, i) => <div className="later" key={i}><span className="service">{count(x.days, "day")} later</span><div className="bubble out last"><p>{x.text.replace("{first name}", "Sofia")}</p></div></div>)}
        {b.state === "paused" && <span className="service">Paused. Nobody gets it twice when you continue</span>}{b.state === "done" && <span className="service">Finished. {people(b.left)} left out</span>}
      </div></div>
      <footer className="write own-foot">{b.state === "done" ? <button type="button" onClick={() => s.open({ type: "compose", accountId: a.id })}>Write another</button> : <button type="button" onClick={() => castToggle(b)}>{b.state === "running" ? <><Pause size={16} weight="fill" /> Pause</> : <><Play size={16} weight="fill" /> {b.state === "paused" ? "Continue" : "Send now"}</>}</button>}</footer>
    </section>
  );
}
