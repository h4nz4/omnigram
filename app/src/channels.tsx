import { CalendarBlank, Copy, Eye, Heart, PaperPlaneRight, Prohibit, Rocket, SidebarSimple, UserPlus, UserCirclePlus, UsersThree } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { Avatar, Button, IconButton, MoreMenu, PageRow, PanelHead, Pick, Row, Segments, SubPage, Tag } from "./ui";
import { type Channel, type ChannelPage, count, num, PACES, type Post, STATE, useStore } from "./store";

const size = (c: Channel) => count(c.members, c.kind === "channel" ? "subscriber" : "member");
export const LATER = ["Today 21:00", "Tomorrow 09:00", "Tomorrow 18:00"];

export function ChannelRow({ c, active, onOpen }: { c: Channel; active: boolean; onOpen(): void }) {
  const a = useStore((s) => s.accounts.find((x) => x.id === c.accountId))!;
  const last = c.posts.filter((p) => !p.planned).at(-1);
  return <button type="button" className="item tagged" aria-current={active || undefined} onClick={onOpen}><Avatar name={c.name} hue={c.hue} /><span className="item-main"><span className="item-top"><b>{c.name}</b><time>{last?.t.split(" ").at(-1)}</time></span>
    <span className="item-sub"><span>{last?.text ?? size(c)}</span>{!!c.asks.length && <i className="badge" title="People who want to join">{c.asks.length}</i>}</span><Tag account={a} /></span></button>;
}

/** A channel's posts, with the field to write the next one. */
export function Feed({ id }: { id: string }) {
  const s = useStore();
  const c = s.channels.find((x) => x.id === id)!;
  const a = s.accounts.find((x) => x.id === c.accountId)!;
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => setText(""), [id]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [id, c.posts.length]);
  const post = (t?: string) => { if (!text.trim()) return; s.channel(id, { posts: [...c.posts, { id: Date.now(), text: text.trim(), t: t ?? "19:24", views: t || c.kind === "group" ? undefined : 0, planned: !!t }] }, t ? `Planned for ${t.toLowerCase()} in ${c.name}` : `Posted in ${c.name}`); setText(""); };
  const about = () => (s.panel?.type === "channel" ? s.close() : s.open({ type: "channel", id }));
  const bubble = (p: Post) => <div key={p.id} className="bubble in last"><p>{p.text}<small>{p.views !== undefined && <><Eye size={14} />{num(p.views)}<i className="gap" /></>}{p.planned && <CalendarBlank size={13} />}{p.t}</small></p></div>;
  const planned = c.posts.filter((p) => p.planned);
  return (
    <section className="thread" aria-label={c.name}>
      <header className="topbar"><button type="button" className="topbar-name" onClick={about}><b>{c.name}</b><small>{size(c)}, you are {a.name}</small></button><IconButton label={`Manage ${c.name}`} onClick={about}><SidebarSimple size={22} mirrored /></IconButton></header>
      <div className="messages"><div className="messages-in">{c.posts.filter((p) => !p.planned).map(bubble)}{!!planned.length && <span className="service">Planned</span>}{planned.map(bubble)}{!c.posts.length && <span className="service">Nothing posted yet</span>}<div ref={end} /></div></div>
      {a.state !== "ok" ? <footer className="write"><p className="none tight">{a.name} can't post right now: {STATE[a.state].toLowerCase()}</p></footer> : <footer className="write">
        <textarea rows={1} value={text} placeholder={c.kind === "channel" ? "Write a post..." : "Write a message..."} aria-label="Post" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); post(); } }} />
        {text.trim() && <MoreMenu label="Post later" trigger={<CalendarBlank size={24} />} items={LATER.map((t) => ({ label: t, run: () => post(t) }))} />}
        <IconButton label="Post" disabled={!text.trim()} onClick={() => post()}><PaperPlaneRight size={24} weight="fill" className={text.trim() ? "send-on" : ""} /></IconButton></footer>}
    </section>
  );
}

const TITLES: Record<ChannelPage, string> = { asks: "Join requests", members: "Members", invite: "Invite people", posts: "Planned posts", react: "Reactions and comments", words: "Blocked words", copy: "Copy posts", boost: "Boosts" };

/** Everything you can do with a channel or group you run. */
export function ChannelPanel({ id, at, onClose }: { id: string; at?: ChannelPage; onClose(): void }) {
  const s = useStore();
  const [page, setPage] = useState<ChannelPage | null>(at ?? null);
  const c = s.channels.find((x) => x.id === id);
  const a = s.accounts.find((x) => x.id === c?.accountId);
  if (!c || !a) return null;
  const props = { c, title: TITLES[page ?? "asks"], sub: c.name, onBack: () => setPage(null), onClose };
  if (page) return { asks: <Asks {...props} />, members: <Members {...props} />, invite: <Invite {...props} />, posts: <Planned {...props} />, react: <React {...props} />, words: <Words {...props} />, copy: <CopyPosts {...props} />, boost: <Boost {...props} /> }[page];
  const jobs = s.jobs.filter((j) => j.channelId === id);
  return (
    <section className="panel" aria-label={c.name}><PanelHead title={c.kind === "channel" ? "Channel" : "Group"} onClose={onClose} /><div className="panel-body">
      <div className="cover"><Avatar name={c.name} hue={c.hue} size={72} /><div><h3>{c.name}</h3><p className="muted">{size(c)}</p><Tag account={a} /></div></div>
      {a.state !== "ok" && <div className="callout"><p>{a.name} runs it, but right now: {STATE[a.state].toLowerCase()}. New work waits until that is fixed.</p><Button kind="primary" onClick={() => s.open({ type: "account", id: a.id })}>Open {a.name}</Button></div>}
      {jobs.map((j) => <p className="hint" key={j.id}>{j.title}: {num(j.done)} of {num(j.total)}</p>)}
      <div className="choices menu-list ruled">
        <PageRow icon={UserCirclePlus} label="Join requests" badge={c.asks.length} value="None" onClick={() => setPage("asks")} />
        <PageRow icon={UsersThree} label="Members" value={num(c.members)} onClick={() => setPage("members")} />
        <PageRow icon={UserPlus} label="Invite people" onClick={() => setPage("invite")} />
        <PageRow icon={CalendarBlank} label="Planned posts" value={c.posts.filter((p) => p.planned).length || "None"} onClick={() => setPage("posts")} />
        <PageRow icon={Heart} label={c.kind === "channel" ? "Reactions and comments" : "Reactions"} value={c.react || (c.comments ? "On" : "Off")} onClick={() => setPage("react")} />
        {c.kind === "group" && <PageRow icon={Prohibit} label="Blocked words" value={c.words ? count(c.words.split(",").length, "word") : "Off"} onClick={() => setPage("words")} />}
        <PageRow icon={Copy} label="Copy posts" onClick={() => setPage("copy")} />
        {c.kind === "channel" && <PageRow icon={Rocket} label="Boosts" value={c.boosts} onClick={() => setPage("boost")} />}
      </div>
    </div></section>
  );
}
type Props = { c: Channel; title: string; sub: string; onBack(): void; onClose(): void };
const useWorks = (c: Channel) => useStore((s) => s.accounts.find((a) => a.id === c.accountId)?.state === "ok");

function Asks({ c, ...page }: Props) {
  const s = useStore();
  const answer = (names: string[], yes: boolean) => s.channel(c.id, { asks: c.asks.filter((x) => !names.includes(x.name)), members: c.members + (yes ? names.length : 0) }, `${names.length === 1 ? names[0] : count(names.length, "person", "people")} ${yes ? "let in" : "turned down"}`);
  return <SubPage {...page} foot={c.asks.length > 1 && <Button kind="primary" onClick={() => answer(c.asks.map((x) => x.name), true)}>Let all {c.asks.length} in</Button>}>
    {c.asks.map((x) => <div className="ask-row" key={x.name}><Avatar name={x.name} hue={x.hue} size={40} /><span className="need-text"><b>{x.name}</b><span>{x.note || "No message"}</span><span className="pair"><Button kind="primary" onClick={() => answer([x.name], true)}>Let in</Button><Button onClick={() => answer([x.name], false)}>Turn down</Button></span></span></div>)}
    {!c.asks.length && <p className="none">Nobody is waiting to join</p>}</SubPage>;
}

const SOME = [["Greta Holm", "@greta_h"], ["Ben Okafor", "@ben_makes"], ["Sofia Lindqvist", "no username"], ["Aiko Mori", "@aiko.m"], ["Hugo Martins", "no username"]] as const;
function Members({ c, ...page }: Props) {
  const s = useStore();
  const works = useWorks(c);
  const [q, setQ] = useState("");
  const shown = SOME.filter((p) => p.join(" ").toLowerCase().includes(q.toLowerCase()));
  if (c.hidden) return <SubPage {...page}><p className="hint top">The member list of {c.name} is hidden, so Telegram doesn't show it here. You can still post, and invite people.</p></SubPage>;
  return <SubPage {...page}>
    <div className="actions top"><Button kind="primary" disabled={!works} onClick={() => s.open({ type: "compose", accountId: c.accountId, who: "members" })}>Write to them</Button><Button onClick={() => s.act(`${size(c)} saved as a table`, () => ({}), false)}>Save as a table</Button></div>
    <div className="search"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search members" aria-label="Search members" /></div>
    {shown.map(([name, handle], i) => <div className="need slim" key={name}><Avatar name={name} hue={i + 1} size={36} /><span className="need-text"><b>{name}</b><span>{handle}</span></span></div>)}
    {!shown.length ? <p className="none">No member matches</p> : !q && <p className="hint">And {num(c.members - SOME.length)} more. The table has everyone Telegram shows.</p>}</SubPage>;
}

function Invite({ c, ...page }: Props) {
  const s = useStore();
  const works = useWorks(c);
  const a = s.accounts.find((x) => x.id === c.accountId)!;
  const [who, setWho] = useState<"mutual" | "list">("mutual");
  const [text, setText] = useState("");
  const names = [...new Set(text.split(/[\s,]+/).filter((x) => /^@?\w{5,}$/.test(x)).map((x) => x.replace(/^@/, "").toLowerCase()))];
  const n = who === "mutual" ? a.mutual : names.length;
  return <SubPage {...page} foot={<Button kind="primary" disabled={!n || !works} onClick={() => { s.start({ title: `Inviting to ${c.name}`, accountId: a.id, channelId: c.id, total: n, end: `Invited ${count(n, "person", "people")} to ${c.name}` }, `Inviting ${count(n, "person", "people")}`); page.onBack(); }}>Invite {n ? count(n, "person", "people") : "people"}</Button>}>
    <div className="choices" role="radiogroup" aria-label="Whom to invite">{([["mutual", `Contacts of ${a.name}`, `${count(a.mutual, "person", "people")} who also have this account as a contact`], ["list", "People I name", "Who asked to join, or agreed to it"]] as const).map(([id, label, note]) => <button type="button" role="radio" aria-checked={who === id} key={id} className="choice" onClick={() => setWho(id)}><i className="radio" /><span>{label}<small>{note}</small></span></button>)}</div>
    {who === "list" && <label className="field">Usernames<textarea rows={4} placeholder="@greta_h, @ben_makes" value={text} onChange={(e) => setText(e.target.value)} /><small>{names.length ? `${count(names.length, "person", "people")} found` : "One per line, or with commas"}</small></label>}
    <p className="hint">It goes at your sending pace, {PACES[s.pace][0].toLowerCase()}. Whoever doesn't allow invites is left out. Inviting strangers gets an account limited quickly.</p></SubPage>;
}

function Planned({ c, ...page }: Props) {
  const s = useStore();
  const works = useWorks(c);
  const [text, setText] = useState("");
  const [every, setEvery] = useState("day");
  const planned = c.posts.filter((p) => p.planned);
  const parts = text.split(/\n\s*---\s*\n/).map((x) => x.trim()).filter(Boolean);
  const when = (i: number) => { const d = planned.length + i * (every === "week" ? 7 : every === "two" ? 2 : 1); return d === 0 ? "Tomorrow 09:00" : `In ${d + 1} days, 09:00`; };
  return <SubPage {...page} foot={<Button kind="primary" disabled={!parts.length || !works} onClick={() => { s.channel(c.id, { posts: [...c.posts, ...parts.map((p, i) => ({ id: Date.now() + i, text: p, t: when(i), planned: true }))] }, `${count(parts.length, "post")} planned in ${c.name}`); setText(""); }}>Plan {parts.length ? count(parts.length, "post") : "posts"}</Button>}>
    {planned.map((p) => <div className="need slim" key={p.id}><span className="need-text"><b>{p.t}</b><span>{p.text}</span></span><Button onClick={() => s.channel(c.id, { posts: c.posts.filter((x) => x !== p) }, "Planned post removed")}>Remove</Button></div>)}
    {!planned.length && <p className="hint top">Nothing planned yet. Telegram sends planned posts itself, even when this computer is off.</p>}
    <label className="field first">Plan several at once<textarea rows={7} placeholder={"First post\n---\nSecond post"} value={text} onChange={(e) => setText(e.target.value)} /><small>A line with --- starts the next post.</small></label>
    <div className="rows flat"><Row label="One post every" wide><Segments label="One post every" value={every} onChange={setEvery} options={[["day", "Day"], ["two", "2 days"], ["week", "Week"]]} /></Row></div></SubPage>;
}

function React({ c, ...page }: Props) {
  const s = useStore();
  const works = useWorks(c);
  const [react, setReact] = useState(c.react);
  const [text, setText] = useState(c.comments);
  const [old, setOld] = useState(false);
  return <SubPage {...page} foot={<Button kind="primary" disabled={!works || (react === c.react && text === c.comments && !old)} onClick={() => { s.channel(c.id, { react, comments: text.trim() }, old ? `Saved for ${c.name}, and doing it for the last 5 posts` : `Reactions saved for ${c.name}`); setOld(false); }}>Save</Button>}>
    <p className="hint top">What this account does under every new {c.kind === "channel" ? "post" : "message"} here.</p>
    <div className="emoji" role="radiogroup" aria-label="Reaction">{["", "👍", "❤️", "🔥", "👏", "🎉"].map((e) => <button type="button" role="radio" aria-checked={react === e} key={e} onClick={() => setReact(e)}>{e || "None"}</button>)}</div>
    {c.kind === "channel" && <label className="field">First comment<textarea rows={4} placeholder="Questions? Write them here, we answer every day." value={text} onChange={(e) => setText(e.target.value)} /><small>One per line, used in turn. Needs a channel with comments turned on. Empty means no comment.</small></label>}
    <div className="rows flat"><Row label="Also for the last 5 posts" note="Once, right now"><input type="checkbox" className="check" aria-label="Also for the last 5 posts" checked={old} onChange={(e) => setOld(e.target.checked)} /></Row></div></SubPage>;
}

function Words({ c, ...page }: Props) {
  const s = useStore();
  const [words, setWords] = useState(c.words);
  return <SubPage {...page} foot={<Button kind="primary" disabled={words === c.words} onClick={() => s.channel(c.id, { words: words.split(",").map((w) => w.trim()).filter(Boolean).join(", ") }, words.trim() ? `Messages with these words are deleted in ${c.name}` : "No words are blocked")}>Save</Button>}>
    <label className="field first">Delete messages that contain<textarea rows={4} placeholder="casino, crypto giveaway" value={words} onChange={(e) => setWords(e.target.value)} /><small>Separate them with commas. Works in this group, for everyone except its admins. Empty means off.</small></label></SubPage>;
}

const sources = (s: ReturnType<typeof useStore.getState>, not = "") => s.channels.filter((x) => x.id !== not).map((x) => ({ value: x.id, label: x.name, note: size(x) }));
const HOW_MANY: [string, string][] = [["50", "Last 50"], ["500", "Last 500"], ["all", "All"]];
const amount = (n: string) => (n === "all" ? 1280 : Number(n));

function CopyPosts({ c, ...page }: Props) {
  const s = useStore();
  const works = useWorks(c);
  const [from, setFrom] = useState("");
  const [many, setMany] = useState("50");
  const src = s.channels.find((x) => x.id === from);
  return <SubPage {...page} foot={<Button kind="primary" disabled={!src || !works} onClick={() => { s.start({ title: `Copying posts from ${src!.name}`, accountId: c.accountId, channelId: c.id, total: amount(many), end: `Posts from ${src!.name} are in ${c.name}` }, "Copying posts"); page.onBack(); }}>Copy here</Button>}>
    <div className="rows flat"><Row label="From" wide><Pick label="From" value={from} options={sources(s, c.id)} onChange={setFrom} /></Row><Row label="How many" wide><Segments label="How many" value={many} options={HOW_MANY} onChange={setMany} /></Row></div>
    <p className="hint">The posts arrive in {c.name} one by one, the oldest first.</p>
    <div className="rows"><h3 className="group">Or the other way round</h3><div className="actions"><Button onClick={() => s.open({ type: "newchannel", copy: c.id })}>Start a new channel with these posts</Button><Button onClick={() => s.act(`${c.name} saved as a file`, () => ({}), false)}>Save all posts as a file</Button></div></div></SubPage>;
}

function Boost({ c, ...page }: Props) {
  const s = useStore();
  const able = s.accounts.filter((a) => a.premium && a.state === "ok");
  const [from, setFrom] = useState(able[0]?.id ?? "");
  return <SubPage {...page} foot={<Button kind="primary" disabled={!from} onClick={() => s.channel(c.id, { boosts: c.boosts + 1 }, `${s.accounts.find((a) => a.id === from)!.name} boosted ${c.name}`)}>Boost</Button>}>
    <p className="hint top">{count(c.boosts, "boost")} so far. Boosts unlock stories and extra looks for a channel. Telegram gives them only to Premium accounts.</p>
    <div className="rows flat"><Row label="Boost from" wide><Pick label="Boost from" value={from} empty="No Premium account" options={able.map((a) => ({ value: a.id, label: a.name }))} onChange={setFrom} /></Row></div></SubPage>;
}

export function NewChannel({ copy, onClose }: { copy?: string; onClose(): void }) {
  const s = useStore();
  const able = s.accounts.filter((a) => a.state === "ok");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Channel["kind"]>("channel");
  const [owner, setOwner] = useState(able[0]?.id ?? "");
  const [from, setFrom] = useState(copy ?? "");
  const [many, setMany] = useState("50");
  const src = s.channels.find((c) => c.id === from);
  const make = () => {
    const id = `g${Date.now()}`;
    s.act(`${name.trim()} created`, (x) => ({ channels: [{ id, accountId: owner, kind, name: name.trim(), hue: x.channels.length + 1, members: 1, asks: [], posts: [], react: "", comments: "", words: "", boosts: 0 }, ...x.channels],
      jobs: src ? [{ id: `j${Date.now()}`, title: `Copying posts from ${src.name}`, accountId: owner, channelId: id, done: 0, total: amount(many), end: `Posts from ${src.name} are in ${name.trim()}` }, ...x.jobs] : x.jobs }));
    s.go("channels"); s.open({ type: "channel", id });
  };
  return <section className="panel" aria-label="New channel or group"><PanelHead title="New channel or group" onClose={onClose} /><div className="panel-body">
    <div className="rows flat"><Row label="What kind" wide><Segments<Channel["kind"]> label="Kind" value={kind} options={[["channel", "Channel"], ["group", "Group"]]} onChange={setKind} /></Row></div>
    <p className="hint">{kind === "channel" ? "Only you post, others read." : "Everyone can write."}</p>
    <label className="field">Name<input autoFocus value={name} onChange={(e) => setName(e.target.value)} /></label>
    <div className="rows flat"><Row label="Owner" wide><Pick label="Owner" value={owner} empty="No working account" options={able.map((a) => ({ value: a.id, label: a.name }))} onChange={setOwner} /></Row>
      <Row label="Start with posts from" wide><Pick label="Start with posts from" value={from} options={[{ value: "", label: "Nothing, start empty" }, ...sources(s)]} onChange={setFrom} /></Row>
      {src && <Row label="How many" wide><Segments label="How many" value={many} options={HOW_MANY} onChange={setMany} /></Row>}</div>
  </div><footer className="panel-foot"><Button kind="primary" disabled={!name.trim() || !owner} onClick={make}>Create</Button></footer></section>;
}
