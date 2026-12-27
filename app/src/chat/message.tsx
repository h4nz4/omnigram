import { ArrowBendUpRight, CaretRight, ChatCircle, Check, Eye, PushPin } from "@phosphor-icons/react";
import { memo, type ReactNode, useState } from "react";
import { peer as colour } from "../ui";
import { ask, big, clock, colourful, drop, follow, hue, jump, type Key, line, type Media, type Msg, openChat, type Peer, react, retry, say, tryTo, useAccount, useChats } from "./data";
import { Ticks } from "./list";
import { CustomEmoji, Face, Other, Picture, Sticker } from "./media";
import { Rich } from "./rich";

const PICTURES = ["photo", "video", "gif"];
export const isPicture = (m: Msg) => !!m.media && PICTURES.includes(m.media.type);
const parts = new Intl.Segmenter(undefined, { granularity: "grapheme" });
/** Up to three emoji and nothing else are shown large. */
function onlyEmoji(m: Msg) {
  if (m.media || !m.text || m.text.length > 40 || m.marks?.some((x) => x.t !== "emoji")) return 0;
  const all = [...parts.segment(m.text.trim())].map((x) => x.segment);
  return all.length <= 3 && all.every((x) => /^(\p{Extended_Pictographic}|\p{Regional_Indicator}{2}|[\d#*]\ufe0f?\u20e3)/u.test(x)) ? all.length : 0;
}

/** The message something answers, or the one being written about. */
export function Quote({ account, peer, id, quote, title, onClick }: { account: string; peer: string; id: number; quote?: string; title?: string; onClick?(): void }) {
  const m = useAccount(account, (c) => c.threads[peer]?.msgs.find((x) => x.id === id) ?? extra[`${account}/${peer}/${id}`]);
  const from = useAccount(account, (c) => (m ? c.peers[m.from] : undefined));
  useMissing(account, peer, id, !!m);
  const text = quote ?? (m ? line(m) : m === null ? "Deleted message" : "…");
  return <button type="button" className={`quote ${m ? colour(hue(m.from)) : ""}`} onClick={onClick}>{m && isPicture(m) && m.media!.thumb && <img src={m.media!.thumb} alt="" />}<span><b className="cut">{title ?? (from?.name || "Message")}</b><span className="cut">{text}</span></span></button>;
}
/** Answered messages that aren't loaded: fetched in one go, null when they are gone. */
const extra: Record<string, Msg | null> = {};
const queue = new Map<string, Set<number>>();
function useMissing(account: string, peer: string, id: number, there: boolean) {
  const [, again] = useState(0); const name = `${account}/${peer}/${id}`;
  if (there || name in extra || peer[0] === "x") return;
  const list = queue.get(`${account}/${peer}`) ?? new Set(); queue.set(`${account}/${peer}`, list);
  if (list.has(id)) return;
  if (!list.size) setTimeout(() => { const ids = [...list].slice(0, 100); void ask(account, { do: "messages", peer, ids }).then(({ messages = [] }) => { for (const i of ids) extra[`${account}/${peer}/${i}`] = messages.find((m) => m.id === i) ?? null; }).catch(() => {}).finally(() => { list.clear(); useChats.setState((s) => ({ by: { ...s.by, [account]: { ...s.by[account] } } })); again((n) => n + 1); }); }, 80);
  list.add(id);
}

function Poll({ account, m, x }: { account: string; m: Msg; x: Media }) {
  const [chosen, setChosen] = useState<string[]>([]); const [busy, setBusy] = useState(false);
  const voted = !!x.votes?.some((v) => v.mine); const show = voted || x.closed;
  const vote = async (ids: string[]) => { setBusy(true); await tryTo(() => ask(account, { do: "vote", peer: m.peer, id: m.id, with: ids })); setBusy(false); setChosen([]); };
  return <div className="poll"><b>{x.title}</b><small>{x.closed ? "Final results" : `${x.public ? "Public" : "Anonymous"} ${x.quiz ? "quiz" : "poll"}`}</small>
    {x.answers?.map((a) => { const v = x.votes?.find((o) => o.id === a.id); const n = v?.n ?? a.n; const part = x.total ? Math.round((n / x.total) * 100) : 0;
      return <button type="button" key={a.id} className="answer" disabled={show || busy || m.id < 0} aria-pressed={v?.mine || chosen.includes(a.id)} onClick={() => (x.many ? setChosen((c) => (c.includes(a.id) ? c.filter((i) => i !== a.id) : [...c, a.id])) : void vote([a.id]))}>
        <span className={`answer-mark ${v?.mine ? "mine" : ""} ${x.quiz && show && (v?.right || v?.mine) ? (v.right ? "right" : "wrong") : ""}`}>{show ? `${part}%` : chosen.includes(a.id) ? <Check size={12} weight="bold" /> : null}</span><span>{a.text}{show && <i className="answer-bar" style={{ transform: `scaleX(${part / 100})` }} />}</span></button>; })}
    {x.solution && show && <p className="muted">{x.solution}</p>}
    <div className="poll-foot">{x.many && !show ? <button type="button" disabled={!chosen.length || busy} onClick={() => vote(chosen)}>Vote</button> : voted && !x.closed && !x.quiz ? <button type="button" disabled={busy} onClick={() => vote([])}>{x.total} votes. Take mine back</button> : <span className="muted">{x.total ? `${x.total} vote${x.total === 1 ? "" : "s"}` : "No votes yet"}</span>}</div></div>;
}

function Page({ account, m, x }: { account: string; m: Msg; x: Media }) {
  const doc = x.doc && x.doc.type !== "file" ? x.doc : null; const pic = doc && PICTURES.includes(doc.type) ? doc : x.photo;
  const large = !!pic && (x.large || !!doc || (!x.title && !x.text));
  return <div className={`page-card ${large ? "" : "small"}`}><button type="button" className="page-text" onClick={() => follow(account, x.url!)}>{x.site && <b className="site">{x.site}</b>}{x.title && <b>{x.title}</b>}{x.text && <span className="clamp">{x.text}</span>}</button>
    {pic && <Picture account={account} m={m} x={pic} cell={large ? undefined : { width: 64, height: 64 }} />}{doc && !PICTURES.includes(doc.type) && <Other account={account} m={m} x={doc} />}</div>;
}

export function Keyboard({ rows, onKey }: { rows: Key[][]; onKey(k: Key): Promise<unknown> | void }) {
  const [busy, setBusy] = useState("");
  return <div className="keys">{rows.map((r, i) => <div key={i}>{r.map((k, j) => <button type="button" key={j} data-busy={busy === `${i}/${j}` || undefined} onClick={async () => { setBusy(`${i}/${j}`); await onKey(k); setBusy(""); }}>{k.text}{k.do === "url" && <ArrowBendUpRight size={11} className="corner" />}</button>)}</div>)}</div>;
}
const press = (account: string, m: Msg) => async (k: Key) => {
  if (k.do === "url") return follow(account, k.v!, true);
  if (k.do === "copy") { await navigator.clipboard.writeText(k.v!); return say("Copied"); }
  if (k.do === "person") return openChat(account, k.v!);
  if (k.do !== "press") return say("This button only works in a Telegram app");
  await tryTo(async () => { const a = await ask<{ text?: string; url?: string }>(account, { do: "press", peer: m.peer, id: m.id, data: k.v }); if (a.text) say(a.text); if (a.url) follow(account, a.url, true); });
};

/** An album's pictures in rows, each as wide as its shape asks for. */
function Album({ account, all }: { account: string; all: Msg[] }) {
  const n = all.length; const rows: Msg[][] = [];
  const first = n === 3 || n === 5 || n === 7 ? (n === 3 ? 1 : 2) : n > 4 ? 3 : 2;
  let at = 0; for (const size of [first, ...Array(10).fill(n <= 4 ? 2 : 3)]) { if (at < n) rows.push(all.slice(at, at + size)); at += size; }
  const shape = (m: Msg) => Math.min(2, Math.max(0.6, (m.media!.w || 1) / (m.media!.h || 1)));
  return <div className="album">{rows.map((r, i) => { const sum = r.reduce((s, m) => s + shape(m), 0); return <div key={i} style={{ aspectRatio: String(Math.min(3, Math.max(1.1, sum))) }}>{r.map((m) => <Picture key={m.id} account={account} m={m} x={m.media!} cell={{ flex: shape(m), minWidth: 0 }} />)}</div>; })}</div>;
}

export interface Look { /** First and last of those one person sent in a row. */ first: boolean; last: boolean; group: boolean; read: boolean; picking: boolean; picked: boolean; lit: number }
/** One message, or an album, which is several with one text. */
export const Message = memo(function Message({ account, all, p, look, onCommand, onTag }: { account: string; all: Msg[]; p?: Peer; look: Look; onCommand(c: string): void; onTag(t: string): void }) {
  const m = all.find((x) => x.text) ?? all[0]; const last = all[all.length - 1]; const x = m.media;
  const from = useAccount(account, (c) => c.peers[m.from]); const via = m.via;
  if (m.action) return <div className="line middle" data-mid={m.id}><span className="service">{m.action}</span>{x?.type === "photo" && <Picture account={account} m={m} x={x} cell={{ width: 130, height: 130, borderRadius: "50%" }} />}</div>;
  const emoji = onlyEmoji(m); const bare = !!emoji || x?.type === "sticker" || x?.type === "round" || x?.type === "dice";
  const pictures = all.length > 1 ? all.every(isPicture) : isPicture(m); const channel = p?.kind === "channel";
  const plain = pictures && !m.text; const heads = (look.group && look.first && !m.out) || !!m.fwd || !!m.reply || !!via;
  const shown = m.out && !channel;
  const meta: ReactNode = <small className="meta">{m.pinned && <PushPin size={12} weight="fill" aria-label="Pinned" />}{!!m.views && <><Eye size={14} />{big(m.views)}</>}{m.sign && <span className="cut">{m.sign}</span>}{m.edited && "edited"}<time title={new Date(m.date * 1000).toLocaleString()}>{clock(m.date)}</time>{(shown || (channel && last.id < 0)) && <Ticks m={last} read={look.read} />}</small>;
  const chips = (time?: ReactNode) => !!m.reactions?.length && <div className="reactions">{m.reactions.map((r) => { const name = r.doc ? `doc:${r.doc}` : r.e!; return <button type="button" key={name} aria-pressed={r.mine} disabled={r.paid} onClick={() => react(account, m, name)}>{r.doc ? <CustomEmoji account={account} id={r.doc} alt="🙂" px={18} /> : <span>{colourful(r.e!)}</span>}{big(r.n)}</button>; })}{time}</div>;
  return <div className={`line ${m.out && !channel ? "own" : ""} ${look.last ? "end" : ""} ${look.picking ? "picking" : ""}`} data-mid={last.id} data-picked={look.picked || undefined} data-lit={look.lit || undefined} key={look.lit}>
    {look.picking && <span className="line-tick" aria-hidden="true">{look.picked && <Check size={13} weight="bold" />}</span>}
    {look.group && !m.out && !channel && <span className="line-face">{look.last && <button type="button" onClick={() => openChat(account, m.from)} aria-label={from?.name}><Face account={account} id={m.from} size={33} /></button>}</span>}
    <div className="line-main">
      <div className={`bubble ${m.out && !channel ? "out" : "in"} ${look.first ? "" : "next"} ${look.last && !bare ? "last" : ""} ${bare ? "bare" : ""} ${pictures ? "framed" : ""} ${plain && !heads && !m.reactions?.length ? "only" : ""}`}>
        {heads && <div className="heads">{look.group && look.first && !m.out && !channel && <b className={`from ${colour(hue(m.from))}`}><button type="button" onClick={() => openChat(account, m.from)}>{from?.name ?? "…"}</button></b>}
          {m.fwd && <span className="fwd">Forwarded from <button type="button" disabled={!m.fwd.from} onClick={() => (m.fwd!.post ? void jump(account, m.fwd!.from!, m.fwd!.post) : openChat(account, m.fwd!.from!))}>{m.fwd.name}</button></span>}{via && <span className="fwd">via {via}</span>}
          {m.reply && <Quote account={account} peer={m.reply.peer ?? m.peer} id={m.reply.id} quote={m.reply.quote} onClick={() => void jump(account, m.reply!.peer ?? m.peer, m.reply!.id)} />}</div>}
        {pictures ? all.length > 1 ? <Album account={account} all={all} /> : <Picture account={account} m={m} x={x!} /> : x?.type === "sticker" ? <Sticker account={account} m={x} /> : x?.type === "poll" ? <Poll account={account} m={m} x={x} /> : x && x.type !== "page" && all.map((a) => <Other key={a.id} account={account} m={a} x={a.media!} />)}
        {emoji ? <div className={`big-emoji n${emoji}`}>{m.marks?.length ? <Rich account={account} text={m.text} marks={m.marks} /> : m.text}</div>
          : (m.text || !pictures) && !bare && <div className="text">{m.text && <Rich account={account} text={m.text} marks={m.marks} onCommand={onCommand} onTag={onTag} />}{x?.type === "page" && <Page account={account} m={m} x={x} />}{chips(meta) || meta}</div>}
        {(plain || bare) && <>{chips()}{meta}</>}
        {channel && m.comments !== null && m.comments !== undefined && <button type="button" className="comments" onClick={() => tryTo(async () => { const { messages = [] } = await ask(account, { do: "comments", peer: m.peer, id: m.id }); if (messages[0]) await jump(account, messages[0].peer, messages[0].id); })}><ChatCircle size={18} />{m.comments ? `${m.comments.toLocaleString("en")} comment${m.comments === 1 ? "" : "s"}` : "Leave a comment"}<CaretRight size={14} /></button>}
      </div>
      {m.keys?.kind === "inline" && <Keyboard rows={m.keys.rows!} onKey={press(account, m)} />}
      {m.state && m.state !== "wait" && <p className="failed">{m.state} <button type="button" onClick={() => retry(account, m)}>Try again</button> <button type="button" onClick={() => drop(account, m)}>Remove</button></p>}
    </div></div>;
});
