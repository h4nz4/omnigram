import { Popover } from "@base-ui/react/popover";
import { Archive, BellSlash, CaretDown, CaretLeft, Check, Checks, Clock, MagnifyingGlass, PencilSimple, PushPin, SealCheck, UsersThree, X } from "@phosphor-icons/react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import { useStore } from "../store";
import { Avatar, IconButton } from "../ui";
import { useMenu } from "./menu";
import { archive, ask, type Chats, chatsOf, connect, type Dialog, type Folder, inFolder, jump, line, listed, loud, markRead, type Msg, mute, muted, now, openAccount, openChat, type Peer, pinChat, removeChat, short, sortChats, useAccount, useChats } from "./data";
import { Face } from "./media";

export function Name({ p }: { p?: Peer }) { return <><span className="cut">{p?.me ? "Saved Messages" : p?.name ?? "…"}</span>{p?.verified && <SealCheck size={14} weight="fill" className="seal" aria-label="Verified" />}{p?.fake && <i className="fake">FAKE</i>}</>; }
export function Ticks({ m, read }: { m: Msg; read: boolean }) { return m.state === "wait" ? <Clock size={13} aria-label="Sending" /> : m.state ? <X size={13} className="bad" aria-label="Not sent" /> : read ? <Checks size={16} weight="bold" aria-label="Read" /> : <Check size={14} weight="bold" aria-label="Sent" />; }
export function typingLine(c: Chats, peer: string) {
  const who = (c.typing[peer] ?? []).filter((t) => t.until > now());
  if (!who.length) return "";
  if (peer[0] === "u") return `${who[0].what}…`;
  return who.length === 1 ? `${c.peers[who[0].who]?.first ?? c.peers[who[0].who]?.name ?? "Somebody"} is ${who[0].what}…` : `${who.length} people are typing…`;
}

const Row = memo(function Row({ account, d, active, onOpen }: { account: string; d: Dialog; active: boolean; onOpen(id: string): void }) {
  const p = useAccount(account, (c) => c.peers[d.peer]);
  const m = d.top; const sender = useAccount(account, (c) => (m && !m.action && !m.out && p?.kind === "group" ? c.peers[m.from]?.first || c.peers[m.from]?.name : ""));
  const typing = useAccount(account, (c) => typingLine(c, d.peer));
  const quiet = muted(d); const on = p?.seen?.kind === "online" && (p.seen.at ?? 0) > now() && !p.me && p.kind === "user";
  return <button type="button" className="item chat" data-peer={d.peer} aria-current={active || undefined} onClick={() => onOpen(d.peer)}>
    <span className="face-box"><Face account={account} id={d.peer} notes={p?.me} />{on && <i className="online" aria-label="Online" />}</span>
    <span className="item-main"><span className="item-top"><b><Name p={p} />{quiet && <BellSlash size={13} weight="fill" className="quiet" aria-label="Muted" />}</b><time>{m?.out && !p?.me && !m.action && <Ticks m={m} read={m.id <= d.readOut} />}{m && short(m.date)}</time></span>
      <span className="item-sub"><span>{typing ? <em className="typing">{typing}</em> : d.draft?.text && !active ? <><em className="draft-word">Draft:</em> {d.draft.text}</> : m ? <>{m.out && !m.action && !p?.me && p?.kind !== "channel" ? <em className="who">You: </em> : sender ? <em className="who">{sender}: </em> : null}{m.media?.thumb && ["photo", "video", "gif"].includes(m.media.type) && <img className="tiny" src={m.media.thumb} alt="" />}{line(m)}</> : ""}</span>
        {!!d.mentions && <i className="badge" title="You were mentioned">@</i>}{d.unread > 0 && !(d.mentions && d.unread === 1) ? <i className={`badge ${quiet ? "quiet" : ""}`}>{d.unread > 9999 ? "9999+" : d.unread}</i> : d.marked ? <i className={`badge empty ${quiet ? "quiet" : ""}`} aria-label="Marked as unread" /> : d.pinned && !d.mentions && <PushPin size={14} weight="fill" className="pin" aria-label="Pinned" />}</span></span></button>;
});

/** Whose chats these are, and the way to another account's. */
function Switch({ account }: { account: string }) {
  const { accounts } = useStore(); const by = useChats((s) => s.by);
  const [q, setQ] = useState(""); const [open, setOpen] = useState(false);
  const a = accounts.find((x) => x.id === account); const { up, state } = by[account] ?? { up: true, state: "" };
  const found = accounts.filter((x) => `${x.name} ${x.handle} ${x.phone}`.toLowerCase().includes(q.toLowerCase())).slice(0, 100);
  return <Popover.Root open={open} onOpenChange={(o) => { setOpen(o); setQ(""); }}><Popover.Trigger className="whose" title="Chats of another account"><span className="face-box">{by[account]?.me ? <Face account={account} id={by[account].me} size={32} /> : <Avatar name={a?.name ?? ""} hue={a?.hue ?? 0} size={32} />}</span><span className="item-main"><b className="cut">{a?.name}</b><small>{state === "" ? "Connecting…" : up ? a?.proxy ?? "Your own address" : "Not connected, trying again…"}</small></span><CaretDown size={13} weight="bold" /></Popover.Trigger>
    <Popover.Portal><Popover.Positioner sideOffset={2} align="start" className="positioner"><Popover.Popup className="popup accounts-popup" aria-label="Accounts">
      {accounts.length > 6 && <input autoFocus className="popup-search" placeholder="Find an account" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && found[0]) { setOpen(false); openAccount(found[0].id); } }} />}
      {found.map((x) => { const c = by[x.id]; const n = c ? loud(c) : 0; return <button type="button" key={x.id} className="popup-item" onClick={() => { setOpen(false); openAccount(x.id); }}><Avatar name={x.name} hue={x.hue} size={30} state={x.state} /><span className="popup-text"><span>{x.name}</span><small>{x.why || x.phone}</small></span>{n ? <i className="badge">{n}</i> : x.id === account && <Check size={14} weight="bold" />}</button>; })}
      <button type="button" className="popup-item" onClick={() => { setOpen(false); useStore.getState().go("accounts"); }}><UsersThree size={22} /><span className="popup-text"><span>All accounts</span></span></button>
    </Popover.Popup></Popover.Positioner></Popover.Portal></Popover.Root>;
}

interface Found { q: string; mine: string[]; public: string[]; messages: Msg[] }
/** The left column: the account, the search, and its chats. */
export function ChatList({ account, folder, inside, onInside }: { account: string; folder: Folder | null; /** Searching in one chat. */ inside: string | null; onInside(peer: string | null): void }) {
  const c = useAccount(account, (x) => x); const open = useChats((s) => s.open[account] ?? null);
  const [q, setQ] = useState(""); const [old, setOld] = useState(false); const [found, setFound] = useState<Found | null>(null); const [people, setPeople] = useState<string[] | null>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => { setQ(""); setOld(false); setFound(null); setPeople(null); }, [account]);
  useEffect(() => { if (inside) { setQ(""); setFound(null); field.current?.focus(); } }, [inside]);
  const text = q.trim();
  useEffect(() => {
    if (text.length < (inside ? 1 : 2)) return setFound(null);
    let gone = false;
    const t = setTimeout(async () => {
      try {
        const a = inside ? await ask(account, { do: "search", peer: inside, q: text, only: "", id: 0 }) : await ask(account, { do: "searchAll", q: text });
        if (!gone) setFound({ q: text, mine: (a.mine as string[]) ?? [], public: (a.public as string[]) ?? [], messages: a.messages ?? [] });
      } catch { if (!gone) setFound({ q: text, mine: [], public: [], messages: [] }); }
    }, 350);
    return () => { gone = true; clearTimeout(t); };
  }, [text, inside, account]);
  const all = useMemo(() => sortChats(listed(c).filter((d) => (folder ? inFolder(folder, d, c.peers[d.peer]) : d.archived === old)), folder?.pinned), [c.dialogs, c.peers, folder, old]);
  const hidden = useMemo(() => listed(c).filter((d) => d.archived), [c.dialogs]);
  const names = (id: string) => { const p = c.peers[id]; return p ? `${p.me ? "Saved Messages" : p.name} ${p.username ?? ""}`.toLowerCase() : ""; };
  const matches = text && !inside ? sortChats(listed(c).filter((d) => names(d.peer).split(/\s+/).some((w) => w.startsWith(text.toLowerCase())) || names(d.peer).startsWith(text.toLowerCase().replace(/^@/, "")))).slice(0, 30) : [];
  const go = (id: string) => { openChat(account, id); setPeople(null); };
  const me = c.peers[c.me]; const notes = !!text && !inside && !!me && !c.dialogs[c.me] && "saved messages".startsWith(text.toLowerCase()); // no list has it until something is in it
  const extra = found ? [...found.mine, ...found.public].filter((id) => !matches.some((d) => d.peer === id)) : [];
  const menu = useMenu((el) => {
    const d = chatsOf(account).dialogs[(el.closest("[data-peer]") as HTMLElement)?.dataset.peer ?? ""]; if (!d) return null;
    const p = chatsOf(account).peers[d.peer]; const group = d.peer[0] !== "u";
    return [{ label: d.pinned ? "Unpin" : "Pin to the top", run: () => pinChat(account, d) }, { label: d.unread || d.marked ? "Mark as read" : "Mark as unread", run: () => markRead(account, d) }, !p?.me && { label: muted(d) ? "Unmute" : "Mute", run: () => mute(account, d.peer, muted(d) ? 0 : Infinity) },
      !p?.me && { label: d.archived ? "Move out of the archive" : "Archive", run: () => archive(account, d) }, d.peer[0] !== "c" && { label: "Clear history", danger: true, run: () => removeChat(account, d.peer, "clear") },
      group ? { label: `Leave the ${p?.kind ?? "group"}`, danger: true, run: () => removeChat(account, d.peer, "leave") } : { label: "Delete the chat", danger: true, run: () => removeChat(account, d.peer, "delete") }, p?.kind === "user" && !p.me && { label: "Delete for both of you", danger: true, run: () => removeChat(account, d.peer, "both") }];
  });
  const line1 = (id: string, m?: Msg) => { const p = c.peers[id]; return <button type="button" key={m ? `${id}/${m.id}` : id} className="item chat" onClick={() => (m ? void jump(account, id, m.id) : go(id))}><Face account={account} id={m && inside ? m.from : id} size={m ? 46 : 42} notes={!inside && p?.me} /><span className="item-main"><span className="item-top"><b>{m && inside ? <Name p={c.peers[m.from]} /> : <Name p={p} />}</b>{m && <time>{short(m.date)}</time>}</span><span className="item-sub"><span>{m ? line(m) : p?.username ? `@${p.username}${p.members ? `, ${p.members.toLocaleString("en")} ${p.kind === "channel" ? "subscribers" : "members"}` : ""}` : p?.kind}</span></span></span></button>; };
  return <section className="listcol" aria-label="Chats" {...menu.bind}>{menu.node}
    <Switch account={account} />
    <div className="search">{(old || inside || people) && <IconButton label="Back" onClick={() => { if (inside) onInside(null); setOld(false); setPeople(null); setQ(""); }}><CaretLeft size={20} /></IconButton>}
      <input ref={field} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape" && q) { e.preventDefault(); setQ(""); } if (e.key === "Enter" && !inside && (matches[0]?.peer ?? extra[0])) go(matches[0]?.peer ?? extra[0]); }} placeholder={inside ? `Search in ${c.peers[inside]?.name ?? "this chat"}` : old ? "Archived chats" : "Search"} aria-label="Search" />
      {!inside && !people && <IconButton label="New chat" onClick={() => { setPeople([]); void ask<string[]>(account, { do: "contacts" }).then(setPeople).catch(() => {}); }}><PencilSimple size={22} /></IconButton>}</div>
    <div className="items" key={`${account} ${folder?.id ?? ""} ${old}`}>
      {text ? <>
        {matches.map((d) => <Row key={d.peer} account={account} d={d} active={open === d.peer} onOpen={go} />)}
        {notes && line1(c.me)}
        {!!extra.length && <h3 className="group">Found on Telegram</h3>}{extra.map((id) => line1(id))}
        {!!found?.messages.length && <h3 className="group">{inside ? "Messages in this chat" : "Messages"}</h3>}{found?.messages.map((m) => line1(m.peer, m))}
        {found ? !matches.length && !notes && !extra.length && !found.messages.length && <p className="none">Nothing found</p> : !matches.length && text.length > 1 && <p className="none">Searching…</p>}
      </> : inside ? <p className="none"><MagnifyingGlass size={22} /><br />Type a word to find it in this chat</p>
        : people ? <>{me && line1(c.me)}<h3 className="group">Contacts</h3>{people.map((id) => line1(id))}{!people.length && <p className="none">No contacts. Search for a name, a @username or a phone number instead.</p>}</>
          : <>{!folder && !old && !!hidden.length && <button type="button" className="item chat" onClick={() => setOld(true)}><span className="avatar own"><Archive size={24} weight="fill" /></span><span className="item-main"><span className="item-top"><b>Archived chats</b></span><span className="item-sub"><span>{sortChats([...hidden]).slice(0, 4).map((d) => c.peers[d.peer]?.name).join(", ")}</span>{hidden.some((d) => d.unread) && <i className="badge quiet">{hidden.filter((d) => d.unread).length}</i>}</span></span></button>}
            {all.map((d) => <Row key={d.peer} account={account} d={d} active={open === d.peer} onOpen={go} />)}
            {c.state === "ready" ? !all.length && <p className="none">{folder ? "No chats in this folder" : old ? "The archive is empty" : "No chats yet"}</p> : c.state ? <div className="none"><p>{c.state}</p><button type="button" className="button" onClick={() => void connect(account)}>Try again</button></div> : !all.length && <Bones />}</>}
    </div></section>;
}
const Bones = () => <div aria-label="Loading">{Array.from({ length: 9 }, (_, i) => <div className="item bone" key={i}><span className="avatar" style={{ width: 46, height: 46 }} /><span className="item-main"><i style={{ width: `${45 + ((i * 17) % 40)}%` }} /><i style={{ width: `${60 + ((i * 23) % 35)}%` }} /></span></div>)}</div>;
