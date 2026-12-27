import { ArrowBendUpLeft, ArrowBendUpRight, ArrowDown, At, BellSlash, CaretDown, CheckCircle, CopySimple, DotsThreeVertical, DownloadSimple, MagnifyingGlass, PaperPlaneRight, PencilSimple, PushPin, SidebarSimple, Trash, X } from "@phosphor-icons/react";
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useStore } from "../store";
import { Button, IconButton, MoreMenu } from "../ui";
import { Composer } from "./compose";
import { archive, ask, chatsOf, colourful, dayName, type Dialog, jump, line, markRead, more, type Msg, mute, muted, newest, now, pickFiles, type Peer, pinMessage, react, remove, removeChat, sameDay, saveFile, say, seenUpTo, sendAgain, sendText, show, status, tryTo, useAccount, useChats } from "./data";
import { Name, typingLine } from "./list";
import { Face } from "./media";
import { type Item, useMenu } from "./menu";
import { Keyboard, type Look, Message } from "./message";

const picked = (ids: number[]) => useChats.setState({ picked: ids });
export const focusField = () => setTimeout(() => (document.querySelector(".compose textarea") as HTMLElement)?.focus(), 0);
const copyText = (list: Msg[]) => { void navigator.clipboard.writeText(list.map((m) => m.text || line(m)).join("\n\n")); say("Copied"); picked([]); };

/** One conversation, as Telegram Desktop shows it. */
export function Talk({ account, peer, onSearch }: { account: string; peer: string; onSearch(): void }) {
  const p = useAccount(account, (c) => c.peers[peer]); const d = useAccount(account, (c) => c.dialogs[peer]); const info = useAccount(account, (c) => c.infos[peer]);
  const up = useAccount(account, (c) => c.up); const typing = useAccount(account, (c) => typingLine(c, peer));
  const chosen = useChats((s) => s.picked); const panel = useStore((s) => s.panel);
  const about = () => (panel?.type === "peer" ? useStore.getState().close() : useStore.getState().open({ type: "peer", account, id: peer }));
  const [, tick] = useState(0); useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 5000); return () => clearInterval(t); }, []); // "last seen" and "typing" get old
  useEffect(() => { void show(account, peer); }, [account, peer]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") { e.preventDefault(); onSearch(); } else if (e.key === "Escape" && !e.defaultPrevented && useChats.getState().picked.length) { e.preventDefault(); picked([]); } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o") { e.preventDefault(); void pickFiles(); } };
    addEventListener("keydown", key, true); return () => removeEventListener("keydown", key, true);
  }, [onSearch]);
  const group = peer[0] !== "u"; const quiet = muted(d);
  const list = chosen.length ? chatsOf(account).threads[peer]?.msgs.filter((m) => chosen.includes(m.id)) ?? [] : [];
  return <section className="thread talk" aria-label={p?.name}>
    {chosen.length ? <header className="topbar choosing"><Button kind="primary" disabled={p?.locked || list.some((m) => m.locked)} onClick={() => useStore.getState().open({ type: "forward", account, peer, ids: chosen })}>Forward {chosen.length}</Button><Button onClick={() => copyText(list)}>Copy</Button><DeleteButton account={account} p={p} list={list} /><span className="grow" /><Button onClick={() => picked([])}>Cancel</Button></header>
      : <header className="topbar"><button type="button" className="talk-head" onClick={about} title="About this chat"><Face account={account} id={peer} notes={p?.me} size={36} /><span className="topbar-name"><b><Name p={p} />{quiet && <BellSlash size={13} weight="fill" className="quiet" />}</b><small className={up && typing ? "typing" : ""}>{!up ? "Connecting…" : typing || status(p, info)}</small></span></button>
        <IconButton label="Search in this chat (Ctrl F)" onClick={onSearch}><MagnifyingGlass size={21} /></IconButton>
        <IconButton label="About this chat" aria-pressed={panel?.type === "peer"} onClick={about}><SidebarSimple size={21} mirrored /></IconButton>
        <MoreMenu label="More" trigger={<DotsThreeVertical size={22} weight="bold" />} items={[!p?.me && { label: quiet ? "Unmute" : "Mute", run: () => mute(account, peer, quiet ? 0 : Infinity) }, !quiet && !p?.me && { label: "Mute for 8 hours", run: () => mute(account, peer, 8 * 3600) }, !!info?.scheduled && { label: "Scheduled messages", run: () => useStore.getState().open({ type: "scheduled", account, peer }) },
          { label: "Select messages", run: () => { const last = chatsOf(account).threads[peer]?.msgs.findLast((m) => m.id > 0 && !m.action); if (last) picked([last.id]); } }, !!d && { label: d.unread || d.marked ? "Mark as read" : "Mark as unread", run: () => markRead(account, d) }, !!d && !p?.me && { label: d.archived ? "Move out of the archive" : "Archive", run: () => archive(account, d) },
          peer[0] !== "c" && { label: "Clear history", danger: true, run: () => removeChat(account, peer, "clear") }, group ? !p?.left && { label: `Leave the ${p?.kind ?? "group"}`, danger: true, run: () => removeChat(account, peer, "leave") } : { label: "Delete the chat", danger: true, run: () => removeChat(account, peer, "delete") }]} /></header>}
    <Pinned account={account} peer={peer} p={p} />
    <Messages key={`${account}/${peer}`} account={account} peer={peer} p={p} d={d} />
    <Composer key={`c${account}/${peer}`} account={account} peer={peer} p={p} d={d} info={info} />
  </section>;
}

function DeleteButton({ account, p, list }: { account: string; p?: Peer; list: Msg[] }) {
  const items = deletes(account, p, list); if (!items.length) return null;
  return items.length === 1 ? <Button kind="danger" onClick={items[0].run}>Delete</Button> : <MoreMenu label="Delete" className="button danger" trigger="Delete" items={items} />;
}
/** What Telegram lets this account delete, and for whom. */
function deletes(account: string, p: Peer | undefined, list: Msg[]) {
  if (!p || !list.length) return [];
  const ids = list.map((m) => m.id); const go = (all: boolean) => () => remove(account, p.id, ids, all);
  if (p.id[0] === "c") return p.drop || list.every((m) => m.out) ? [{ label: "Delete", danger: true, run: go(true) }] : [];
  if (p.me) return [{ label: "Delete", danger: true, run: go(false) }];
  const all = p.id[0] === "u" ? p.kind !== "bot" : p.drop || list.every((m) => m.out);
  return [{ label: "Delete for me", danger: true, run: go(false) }, ...(all ? [{ label: p.id[0] === "u" ? `Delete for me and ${p.first || p.name}` : "Delete for everyone", danger: true, run: go(true) }] : [])];
}

function Pinned({ account, peer, p }: { account: string; peer: string; p?: Peer }) {
  const pins = useAccount(account, (c) => c.pins[peer]); const [at, setAt] = useState(0); const [hidden, setHidden] = useState(0);
  useEffect(() => { setAt(0); }, [peer, pins?.[0]?.id]);
  if (!pins?.length || hidden === pins[0].id) return null;
  const m = pins[at % pins.length];
  return <div className="pinned"><button type="button" onClick={() => { void jump(account, peer, m.id); setAt((at + 1) % pins.length); }}><span className="pinned-marks" aria-hidden="true">{pins.slice(0, 4).map((x, i) => <i key={x.id} data-on={i === Math.min(at % pins.length, 3) || undefined} />)}</span><span><b>Pinned message{pins.length > 1 ? ` ${pins.length - (at % pins.length)}` : ""}</b><span className="cut">{line(m)}</span></span></button>
    <IconButton label={p?.pin || peer[0] === "u" ? "Unpin" : "Hide"} onClick={() => (p?.pin || peer[0] === "u" ? void pinMessage(account, { ...m, pinned: true }) : setHidden(pins[0].id))}><X size={18} /></IconButton></div>;
}

let quick: Record<string, string[]> = {};
function Messages({ account, peer, p, d }: { account: string; peer: string; p?: Peer; d?: Dialog }) {
  const t = useAccount(account, (c) => c.threads[peer]); const info = useAccount(account, (c) => c.infos[peer]);
  const chosen = useChats((s) => s.picked); const hop = useChats((s) => (s.jump?.peer === peer ? s.jump : null)); const drag = useChats((s) => s.drag);
  const box = useRef<HTMLDivElement>(null); const inner = useRef<HTMLDivElement>(null);
  const place = useRef<{ stuck: boolean; id: string; top: number; ready: boolean }>({ stuck: true, id: "", top: 0, ready: false });
  const [low, setLow] = useState(true); const [lit, setLit] = useState<{ id: number; n: number } | null>(null);
  // Where reading stopped when the chat was opened. The line stays there while it is open.
  const [unread] = useState(() => (d && d.unread > 0 && (d.readIn || d.unread <= 50) ? d.readIn : -1)); // 0: never read, and all of it is loaded
  const msgs = t?.msgs ?? []; const group = p?.kind === "group";

  const blocks = useMemo(() => {
    const out: Msg[][] = [];
    for (const m of msgs) { const b = out[out.length - 1]; if (m.group && b?.[0].group === m.group && b[0].from === m.from) b.push(m); else out.push([m]); }
    return out;
  }, [msgs]);
  const together = (a?: Msg, b?: Msg) => !!a && !!b && !a.action && !b.action && a.from === b.from && a.out === b.out && b.date - a.date < 900 && sameDay(a.date, b.date) && !(a.id <= unread && b.id > unread && !b.out);
  const firstNew = unread >= 0 ? blocks.find((b) => b[0].id > unread && !b[0].out)?.[0].id : 0;

  /** Remembers what is at the top of the window, so that nothing jumps when something is added or loads. */
  const note = () => {
    const el = box.current; if (!el) return;
    const all = el.querySelectorAll<HTMLElement>("[data-mid]"); let a = 0; let b = all.length - 1;
    while (a < b) { const mid = (a + b) >> 1; if (all[mid].offsetTop + all[mid].offsetHeight > el.scrollTop) b = mid; else a = mid + 1; }
    const top = all[a]; if (top) Object.assign(place.current, { id: top.dataset.mid, top: top.offsetTop - el.scrollTop });
  };
  const settle = () => {
    const el = box.current; if (!el || !place.current.ready) return;
    if (place.current.stuck) { el.scrollTop = el.scrollHeight; return; }
    const top = el.querySelector<HTMLElement>(`[data-mid="${place.current.id}"]`); if (top) el.scrollTop = top.offsetTop - place.current.top;
  };
  const look = () => {
    const el = box.current; const x = chatsOf(account).threads[peer]; if (!el || !x || !place.current.ready) return;
    const below = el.scrollHeight - el.scrollTop - el.clientHeight;
    place.current.stuck = below < 30 && x.end; setLow(below < 200 && x.end); note();
    if (el.scrollTop < 1200) void more(account, peer, true); else if (below < 1200) void more(account, peer, false);
    if (!document.hasFocus()) return;
    const all = el.querySelectorAll<HTMLElement>("[data-mid]"); // read is what has been on the screen down to its end
    for (let i = all.length - 1; i >= 0; i--) if (all[i].offsetTop + all[i].offsetHeight <= el.scrollTop + el.clientHeight + 12 && Number(all[i].dataset.mid) > 0) { seenUpTo(account, peer, Number(all[i].dataset.mid)); break; }
  };
  const lastId = msgs.at(-1)?.id ?? 0; const before = useRef(0);
  useLayoutEffect(() => {
    const el = box.current; if (!el || !msgs.length) return;
    if (!place.current.ready) {
      place.current.ready = true;
      const line = el.querySelector<HTMLElement>(".unread-line");
      if (line) { place.current.stuck = false; el.scrollTop = line.offsetTop - el.clientHeight / 4; note(); } else el.scrollTop = el.scrollHeight;
    } else { if (lastId < 0 && lastId !== before.current) place.current.stuck = true; settle(); }
    before.current = lastId;
    const f = requestAnimationFrame(look); return () => cancelAnimationFrame(f);
  }, [msgs]);
  useEffect(() => { const o = new ResizeObserver(() => settle()); if (inner.current) o.observe(inner.current); if (box.current) o.observe(box.current); addEventListener("focus", look); return () => { o.disconnect(); removeEventListener("focus", look); }; }, []);
  useLayoutEffect(() => {
    if (!hop) return;
    const el = box.current?.querySelector<HTMLElement>(`[data-mid="${hop.id}"]`) ?? box.current?.querySelector<HTMLElement>(`[data-mid="${blocks.find((b) => b.some((m) => m.id === hop.id))?.at(-1)?.id}"]`);
    if (!el || !box.current) return;
    place.current.stuck = false; place.current.ready = true; box.current.scrollTop = el.offsetTop - (box.current.clientHeight - Math.min(el.offsetHeight, box.current.clientHeight)) / 2; note();
    setLit({ id: Number(el.dataset.mid), n: hop.n }); const f = setTimeout(() => setLit(null), 1800); return () => clearTimeout(f);
  }, [hop?.n]);

  const reply = (m: Msg) => { useChats.setState((s) => ({ reply: { ...s.reply, [account + peer]: m }, edit: { ...s.edit, [account + peer]: null } })); focusField(); };
  const toggle = (ids: number[]) => picked(chosen.includes(ids[0]) ? chosen.filter((i) => !ids.includes(i)) : [...chosen, ...ids]);
  const of = (el: HTMLElement) => { const id = Number((el.closest("[data-mid]") as HTMLElement)?.dataset.mid); return blocks.find((b) => b.at(-1)!.id === id); };
  const target = useRef<Msg | null>(null); const [wide, setWide] = useState(false);
  const menu = useMenu((el): Item[] | null => {
    const all = of(el); if (!all || all[0].action) return null;
    const m = all.find((x) => x.text) ?? all[0]; target.current = m; setWide(false);
    if (m.id < 0) return m.state === "wait" ? null : [{ label: "Copy the text", run: () => copyText(all) }];
    if (!quick[account]) void ask<string[]>(account, { do: "reactions" }).then((r) => { quick = { ...quick, [account]: r }; }).catch(() => {});
    const closed = p?.locked || m.locked; const selected = window.getSelection()?.toString(); const at = m.media;
    const mine = m.out && !m.fwd && !["sticker", "round", "poll", "contact", "place", "dice"].includes(at?.type ?? "") && (p?.kind === "channel" || p?.me || now() - m.date < 48 * 3600);
    return [
      (p?.post || p?.kind === "group") && !p?.left && { label: "Reply", icon: <ArrowBendUpLeft size={18} />, run: () => reply(m) },
      mine && { label: "Edit", icon: <PencilSimple size={18} />, run: () => { useChats.setState((s) => ({ edit: { ...s.edit, [account + peer]: m }, reply: { ...s.reply, [account + peer]: null } })); focusField(); } },
      (p?.pin || peer[0] === "u") && { label: m.pinned ? "Unpin" : "Pin", icon: <PushPin size={18} />, run: () => void pinMessage(account, m) },
      !!m.text && !closed && { label: selected ? "Copy the selected text" : "Copy the text", icon: <CopySimple size={18} />, run: () => (selected ? (void navigator.clipboard.writeText(selected), say("Copied")) : copyText(all)) },
      peer[0] === "c" && { label: "Copy the link", icon: <CopySimple size={18} />, run: () => void tryTo(async () => { await navigator.clipboard.writeText(await ask<string>(account, { do: "link", peer, id: m.id })); say("Link copied"); }) },
      !!at?.file && at.type !== "sticker" && !closed && { label: "Save to Downloads", icon: <DownloadSimple size={18} />, run: () => void saveFile(account, at) },
      (at?.type === "sticker" || at?.type === "gif") && p?.post && { label: at.type === "sticker" ? "Send this sticker" : "Send this GIF", icon: <PaperPlaneRight size={18} />, run: () => void sendAgain(account, peer, at) },
      !closed && { label: "Forward", icon: <ArrowBendUpRight size={18} />, run: () => useStore.getState().open({ type: "forward", account, peer, ids: all.map((x) => x.id) }) },
      { label: "Select", icon: <CheckCircle size={18} />, run: () => toggle(all.map((x) => x.id)) }, ...deletes(account, p, all).map((x) => ({ ...x, icon: <Trash size={18} /> })),
    ];
  }, (close) => {
    const m = target.current; const list = info?.reactions ?? quick[account] ?? ["👍", "❤", "🔥", "🎉", "😁", "😢", "🙏"]; if (!m || m.id < 0 || !list.length || p?.left || p?.me) return null; // in Saved Messages they are tags, which only Premium has
    return <div className={`quick ${wide ? "wide" : ""}`}>{(wide ? list : list.slice(0, 7)).map((e) => <button type="button" key={e} aria-pressed={m.reactions?.some((r) => r.mine && r.e === e)} onClick={() => { close(); react(account, m, e); }}>{colourful(e)}</button>)}{!wide && list.length > 7 && <button type="button" aria-label="All reactions" onClick={() => setWide(true)}><CaretDown size={15} weight="bold" /></button>}</div>;
  });
  const command = (c: string) => void sendText(account, peer, c, []);
  const tag = (q: string) => void ask(account, { do: "search", peer, q, only: "", id: 0 }).then(({ messages = [] }) => { const older = messages.find((m) => m.id < (lit?.id ?? Infinity)); if (older) void jump(account, peer, older.id); });

  const days: { day: string; blocks: { all: Msg[]; look: Look }[] }[] = [];
  blocks.forEach((b, i) => {
    const day = dayName(b[0].date); if (days.at(-1)?.day !== day) days.push({ day, blocks: [] });
    const last = b.at(-1)!;
    days.at(-1)!.blocks.push({ all: b, look: { first: !together(blocks[i - 1]?.at(-1), b[0]), last: !together(last, blocks[i + 1]?.[0]), group, read: last.id <= (d?.readOut ?? 0) || !!p?.me, picking: !!chosen.length, picked: chosen.includes(last.id), lit: lit?.id === last.id ? lit.n : 0 } });
  });
  const down = async () => { await newest(account, peer); place.current.stuck = true; const el = box.current; if (el) el.scrollTo({ top: el.scrollHeight, behavior: el.scrollHeight - el.scrollTop > 6000 ? "auto" : "smooth" }); };
  const keyboard = msgs.findLast((m) => m.keys && m.keys.kind !== "inline" && !m.out)?.keys;
  return <div className="talk-body">
    <div className="messages" ref={box} onScroll={look} tabIndex={-1} {...menu.bind}
      onClickCapture={(e) => { const b = (chosen.length || e.ctrlKey) && of(e.target as HTMLElement); if (!b || b[0].action || b[0].id < 0) return; e.preventDefault(); e.stopPropagation(); toggle(b.map((m) => m.id)); }}
      onDoubleClick={(e) => { const b = of(e.target as HTMLElement); if (b && !b[0].action && b[0].id > 0 && !(e.target as HTMLElement).closest("button, a, .text") && p?.post) reply(b.find((m) => m.text) ?? b[0]); }}>
      <div className="messages-in" ref={inner}>
        {!t || (t.busy && !msgs.length) ? <span className="service">Loading…</span> : t.why && !msgs.length ? <div className="service">{t.why} <button type="button" onClick={() => void show(account, peer, true)}>Try again</button></div> : !msgs.length && <Empty account={account} p={p} />}
        {!t?.start && !!msgs.length && <span className="service">Loading…</span>}
        {days.map((g) => <div key={g.day} className="day"><span className="service day-name">{g.day}</span>{g.blocks.map(({ all, look }) => <Fragment key={all[0].id}>{all[0].id === firstNew && <div className="unread-line">Unread messages</div>}<Message account={account} all={all} p={p} look={look} onCommand={command} onTag={tag} /></Fragment>)}</div>)}
      </div>
    </div>{menu.node}
    <div className="corner-buttons">{!!d?.mentions && <button type="button" className="down" aria-label="Go to where you were mentioned" onClick={() => void ask(account, { do: "search", peer, q: "", only: "mentions", id: 0 }).then(({ messages = [] }) => { const m = messages.filter((x) => x.id > d.readIn).at(-1) ?? messages[0]; if (m) void jump(account, peer, m.id); })}><At size={20} weight="bold" /><i className="badge">{d.mentions}</i></button>}
      {!low && <button type="button" className="down" aria-label="To the newest message" onClick={down}><ArrowDown size={20} weight="bold" />{!!d?.unread && <i className={`badge ${muted(d) ? "quiet" : ""}`}>{d.unread}</i>}</button>}</div>
    {keyboard?.kind === "keyboard" && p?.post && <div className="reply-keys"><Keyboard rows={keyboard.rows!} onKey={(k) => (k.do === "text" ? void sendText(account, peer, k.text, []) : say("This button only works in a Telegram app"))} /></div>}
    {drag && p?.post && <div className="dropping">Drop the files here to send them to {p.me ? "yourself" : p.name}</div>}
  </div>;
}
function Empty({ account, p }: { account: string; p?: Peer }) {
  return <div className="service empty">{p?.me ? "Write or send anything here to keep it. Only this account sees it." : p?.kind === "bot" ? `Press Start to talk to ${p.name}.` : p && p.kind !== "user" ? "No messages here yet" : <>No messages here yet.{p?.post && <><br /><button type="button" onClick={() => void sendText(account, p.id, "👋", [])}>Say hello 👋</button></>}</>}</div>;
}
