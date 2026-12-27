import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { toast } from "sonner";
import { create } from "zustand";
import { useStore } from "../store";
import { LONGEST, SIDE, turning, turnRound } from "./round";

/** The chats of real accounts. The engine keeps the connections and tells what changes; this is the page's copy. */
export interface Seen { kind: "online" | "last" | "recently" | "week" | "month" | "long"; at?: number }
export interface Peer {
  id: string; kind: "user" | "bot" | "group" | "channel"; name: string; first?: string; username?: string; phone?: string; me?: boolean; deleted?: boolean; contact?: boolean; verified?: boolean;
  premium?: boolean; fake?: boolean; seen?: Seen; photo?: string; thumb?: string; members?: number; left?: boolean; shut?: boolean; locked?: boolean; admin?: boolean; asks?: boolean; service?: boolean;
  /** What this account may do here. */ post: boolean; drop?: boolean; pin?: boolean;
}
export interface Mark { t: string; o: number; l: number; v?: string }
/** A picture, video, sound, file, sticker, link preview or poll. `type` says which of the fields there are. */
export interface Media {
  type: string; file?: string; big?: string; cover?: string; thumb?: string; w?: number; h?: number; size?: number; mime?: string; name?: string; dur?: number; title?: string; by?: string; bars?: number[];
  emoji?: string; set?: { id: string; hash: string } | null; spoiler?: boolean; label?: string; text?: string; id?: string; url?: string; site?: string; photo?: Media | null; doc?: Media | null; large?: boolean;
  phone?: string; who?: string; at?: { lat?: number; long?: number }; value?: number; list?: { text: string; done: boolean }[]; mono?: boolean;
  total?: number; closed?: boolean; quiz?: boolean; many?: boolean; public?: boolean; solution?: string; answers?: { id: string; text: string; n: number }[]; votes?: { id: string; n?: number; mine: boolean; right: boolean }[];
}
export interface Reaction { e?: string; doc?: string; paid?: boolean; n: number; mine: boolean }
export interface Key { text: string; do: string; v?: string }
export interface Keys { kind: "inline" | "keyboard" | "hide" | "reply"; rows?: Key[][]; hint?: string; once?: boolean }
export interface Msg {
  id: number; peer: string; from: string; out: boolean; date: number; text: string; marks?: Mark[]; edited?: boolean; action?: string; media?: Media | null; reply?: { id: number; peer?: string; quote?: string } | null;
  fwd?: { from?: string; name: string; post?: number; date: number } | null; views?: number; comments?: number | null; sign?: string; group?: string; reactions?: Reaction[] | null; keys?: Keys | null; pinned?: boolean;
  silent?: boolean; locked?: boolean; mentioned?: boolean; unheard?: boolean; via?: string;
  /** Not at Telegram yet: "wait", or why it failed. */ state?: string; /** Its upload. */ job?: string;
}
export interface Draft { text: string; marks?: Mark[]; reply?: number | null }
export interface Dialog {
  peer: string; top: Msg | null; pinned: boolean; marked: boolean; unread: number; mentions: number; readIn: number; readOut: number; mute: number; archived: boolean; draft?: Draft | null; order: number;
}
export interface Folder {
  id: number; name: string; emoji?: string; pinned: string[]; with: string[]; without: string[]; contacts?: boolean; others?: boolean; groups?: boolean; channels?: boolean; bots?: boolean; noMuted?: boolean; noRead?: boolean; noArchived?: boolean;
}
/** The part of a conversation that is loaded, oldest first. */
export interface Thread { msgs: Msg[]; start: boolean; end: boolean; busy?: boolean; why?: string }
export interface Info {
  about?: string; blocked?: boolean; common?: number; members?: number; online?: number; seeMembers?: boolean; link?: string; linked?: string; slow?: number; scheduled?: boolean; reactions?: string[] | null;
  commands?: { name: string; text: string }[] | null; canPin?: boolean;
}
export interface Chats {
  /** "" while it loads, "ready", or why there is nothing. */ state: string; up: boolean; me: string; peers: Record<string, Peer>; dialogs: Record<string, Dialog>; threads: Record<string, Thread>; folders: Folder[];
  typing: Record<string, { who: string; what: string; until: number }[]>; infos: Record<string, Info>; pins: Record<string, Msg[]>; progress: Record<string, number>;
}
const NONE: Chats = { state: "", up: true, me: "", peers: {}, dialogs: {}, threads: {}, folders: [], typing: {}, infos: {}, pins: {}, progress: {} };
export interface Attached { file: string; name: string; size: number; mime: string; w?: number; h?: number; dur?: number; spoiler?: boolean; voice?: boolean; round?: boolean; bars?: number[] }

interface State {
  by: Record<string, Chats>;
  /** The open chat of each account. */ open: Record<string, string | null>;
  /** The message to scroll to and light up. */ jump: { peer: string; id: number; n: number } | null;
  /** Being answered or edited, by account and chat. */ reply: Record<string, Msg | null>; edit: Record<string, Msg | null>;
  picked: number[]; view: { account: string; peer: string; id: number } | null; files: Attached[]; drag: boolean;
}
export const useChats = create<State>(() => ({ by: {}, open: {}, jump: null, reply: {}, edit: {}, picked: [], view: null, files: [], drag: false }));
const set = useChats.setState;
const get = useChats.getState;
export const chatsOf = (account: string) => get().by[account] ?? NONE;
export const useAccount = <T,>(account: string, pick: (c: Chats) => T) => useChats((s) => pick(s.by[account] ?? NONE));
/** Changes one account's copy. */
const put = (account: string, change: (c: Chats) => Partial<Chats>) => set((s) => { const c = s.by[account] ?? NONE; return { by: { ...s.by, [account]: { ...c, ...change(c) } } }; });

let base = "";
export const src = (account: string, file: string) => `${(base ||= convertFileSrc("", "media"))}${account}/${file}`;
export const now = () => Date.now() / 1000;
export const muted = (d?: Dialog) => !!d && d.mute > now();

export const say = (text: string, action?: { label: string; onClick(): void }) => void toast(text, { id: "done", action, duration: 5000 });
type Reply = { is?: unknown; peers?: Peer[]; messages?: Msg[]; dialogs?: Dialog[]; count?: number; end?: boolean; [k: string]: unknown };
/** Asks the engine. People it brings along are kept before anything else is shown. */
export async function ask<T = Reply>(account: string, what: Record<string, unknown>): Promise<T> {
  const answer = await invoke<Reply>("chat", { account, ask: what });
  meet(account, answer.peers);
  return ("is" in answer ? answer.is : answer) as T;
}
/** Asks, and says why when it didn't work. */
export const tryTo = async (job: () => Promise<unknown>) => { try { await job(); return true; } catch (e) { say(String(e)); return false; } };
function meet(account: string, peers?: Peer[]) { if (peers?.length) put(account, (c) => ({ peers: { ...c.peers, ...Object.fromEntries(peers.map((p) => [p.id, p])) } })); }

// ---- loading ------------------------------------------------------------------------------------------------------------

const loading = new Map<string, Promise<void>>();
/** Connects an account and loads its chat list, all of it, because folders and search need every chat. */
export function connect(account: string) {
  const old = loading.get(account);
  if (old) return old;
  const job = (async () => {
    try {
      put(account, (c) => ({ state: c.state === "ready" ? "ready" : "" }));
      const [, folders] = await Promise.all([pageOf(account, false, true), ask<Folder[]>(account, { do: "folders" })]);
      const me = Object.values(chatsOf(account).peers).find((p) => p.me)?.id ?? "";
      put(account, () => ({ state: "ready", up: true, folders, me }));
      const open = get().open[account];
      if (open) void show(account, open, true);
      void pageOf(account, true, true).catch(() => {});
    } catch (e) { put(account, (c) => ({ state: c.state === "ready" && Object.keys(c.dialogs).length ? "ready" : String(e), up: false })); if (chatsOf(account).state === "ready") say(String(e)); }
    finally { loading.delete(account); }
  })();
  loading.set(account, job);
  return job;
}

let order = 0;
/** The first hundred chats at once, the rest behind the user's back. */
async function pageOf(account: string, archive: boolean, first: boolean, from: Dialog | null = null): Promise<void> {
  const { dialogs = [], end } = await ask(account, { do: "dialogs", archive, date: from?.top?.date ?? 0, id: from?.top?.id ?? 0, peer: from?.peer ?? null });
  keep(account, dialogs, first ? archive : undefined);
  const last = [...dialogs].reverse().find((d) => d.top && !d.pinned);
  if (!end && last && last.peer !== from?.peer) setTimeout(() => void pageOf(account, archive, false, last).catch(() => {}), 400);
}
/** `fresh`: a first page, whose pinned chats are all there are. */
function keep(account: string, dialogs: Dialog[], fresh?: boolean) {
  put(account, (c) => {
    const all = { ...c.dialogs };
    if (fresh !== undefined) for (const d of Object.values(all)) if (d.pinned && d.archived === fresh) all[d.peer] = { ...d, pinned: false };
    // An answer can be older than the news that came while it was on its way.
    for (const d of dialogs) all[d.peer] = { ...d, readOut: Math.max(d.readOut, all[d.peer]?.readOut ?? 0), order: fresh !== undefined ? order++ : all[d.peer]?.order ?? order++ };
    return { dialogs: all };
  });
}
const wanted = new Map<string, Set<string>>();
/** A chat the list doesn't have, or whose state isn't certain. */
function refresh(account: string, peer: string) {
  const list = wanted.get(account) ?? new Set(); wanted.set(account, list);
  if (!list.size) setTimeout(() => { const peers = [...list].slice(0, 100); list.clear(); void ask(account, { do: "dialog", peers }).then((a) => keep(account, a.dialogs ?? [])).catch(() => {}); }, 300);
  list.add(peer);
}

const sorted = (msgs: Msg[]) => [...new Map(msgs.map((m) => [m.id, m])).values()].sort((a, b) => rank(a) - rank(b));
/** Those still on their way come last. */
const rank = (m: Msg) => (m.id < 0 ? 2 ** 40 - m.id : m.id);
const PAGE = 50;
/** More than this many messages at once make scrolling slow; the far end is let go and loaded again when needed. */
const MOST = 400;

const thread = (account: string, peer: string, change: (t: Thread) => Partial<Thread>) => put(account, (c) => { const t = c.threads[peer] ?? { msgs: [], start: false, end: false }; return { threads: { ...c.threads, [peer]: { ...t, ...change(t) } } }; });

/** Loads what a chat needs to be read: from the first unread message, or the newest. */
export async function show(account: string, peer: string, again = false) {
  const { threads, dialogs } = chatsOf(account);
  if (threads[peer]?.busy || (threads[peer]?.msgs.length && !again)) return;
  const d = dialogs[peer];
  const from = d && d.unread > 0 && d.readIn ? d.readIn : 0;
  await window_(account, peer, from);
  void ask(account, { do: "info", peer }).then((i) => put(account, (c) => ({ infos: { ...c.infos, [peer]: i as Info } }))).catch(() => {});
  void pins(account, peer);
}
const pins = (account: string, peer: string) => ask(account, { do: "search", peer, q: "", only: "pinned", id: 0 }).then((a) => put(account, (c) => ({ pins: { ...c.pins, [peer]: a.messages ?? [] } }))).catch(() => {});

/** The messages around one, or the newest. */
async function window_(account: string, peer: string, id: number) {
  thread(account, peer, () => ({ busy: true, why: undefined }));
  try {
    const { messages = [] } = await ask(account, { do: "history", peer, id, add: id ? -PAGE / 2 : 0, limit: PAGE });
    const top = chatsOf(account).dialogs[peer]?.top?.id ?? 0;
    thread(account, peer, (t) => ({ msgs: sorted([...messages, ...t.msgs.filter((m) => m.id < 0)]), start: !messages.length, end: !id || messages.some((m) => m.id >= top), busy: false }));
  } catch (e) { thread(account, peer, () => ({ busy: false, why: String(e) })); }
}
export async function more(account: string, peer: string, older: boolean) {
  const t = chatsOf(account).threads[peer];
  if (!t || t.busy || (older ? t.start : t.end) || !t.msgs.length) return;
  const real = t.msgs.filter((m) => m.id > 0);
  if (!real.length) return;
  const id = older ? real[0].id : real[real.length - 1].id;
  thread(account, peer, () => ({ busy: true }));
  try {
    const { messages = [] } = await ask(account, { do: "history", peer, id, add: older ? 0 : -PAGE, limit: PAGE });
    const news = messages.filter((m) => (older ? m.id < id : m.id > id));
    thread(account, peer, (x) => {
      let msgs = sorted([...x.msgs, ...news]); let { start, end } = x;
      if (!news.length) { if (older) start = true; else end = true; }
      if (msgs.length > MOST) { if (older) { msgs = msgs.slice(0, MOST); end = false; } else { msgs = msgs.slice(-MOST); start = false; } }
      return { msgs, start, end, busy: false };
    });
  } catch { thread(account, peer, () => ({ busy: false })); }
}
let hops = 0;
export async function jump(account: string, peer: string, id: number) {
  if (get().open[account] !== peer) openChat(account, peer, false);
  if (!chatsOf(account).threads[peer]?.msgs.some((m) => m.id === id)) await window_(account, peer, id);
  if (!chatsOf(account).threads[peer]?.msgs.some((m) => m.id === id)) return say("That message is gone");
  set({ jump: { peer, id, n: ++hops } });
}
export async function newest(account: string, peer: string) { if (!chatsOf(account).threads[peer]?.end) await window_(account, peer, 0); }

export function openChat(account: string, peer: string | null, load = true) {
  set((s) => ({ open: { ...s.open, [account]: peer }, picked: [], files: s.open[account] === peer ? s.files : [], jump: null }));
  if (peer && load) void show(account, peer);
  if (peer && !chatsOf(account).dialogs[peer]) refresh(account, peer);
  const side = useStore.getState();
  if (side.panel?.type === "peer" && peer) side.open({ type: "peer", account, id: peer });
}
/** Another account's chats. */
export function openAccount(account: string) {
  localStorage.setItem("omnigram-chats", account);
  useStore.getState().go(`chats:${account}`);
  if (chatsOf(account).state !== "ready") void connect(account);
}

// ---- news from the engine -----------------------------------------------------------------------------------------------

type News = { k: string; m: Msg; peer: string; ids: number[]; id: number; [x: string]: any }; // eslint-disable-line
const waiting = new Map<string, News[]>();
let timer = 0;
let started = false;
export function hear() {
  if (started) return;
  started = true;
  void listen<[string, News[]]>("chat", ({ payload: [account, news] }) => {
    waiting.set(account, [...(waiting.get(account) ?? []), ...news]);
    timer ||= window.setTimeout(() => { timer = 0; const all = [...waiting]; waiting.clear(); for (const [a, n] of all) for (const x of n) take(a, x); }, 40);
  });
  void listen<boolean>("drag", ({ payload }) => set({ drag: payload }));
  void listen<{ files?: Attached[]; why?: string }>("drop", ({ payload }) => { set({ drag: false }); if (payload.why) say(payload.why); else attach(payload.files ?? []); });
}

/** Shows a message where it belongs: in the list, and in the conversation if its end is loaded. */
function arrive(account: string, m: Msg) {
  const d = chatsOf(account).dialogs[m.peer];
  put(account, (c) => {
    const t = c.threads[m.peer];
    const typing = c.typing[m.peer]?.filter((x) => x.who !== m.from);
    const out: Partial<Chats> = { typing: { ...c.typing, [m.peer]: typing ?? [] } };
    if (t?.end || t?.msgs.some((x) => x.id === m.id)) {
      // The same message, sent from here a moment ago
      const mine = m.out && !t.msgs.some((x) => x.id === m.id) ? t.msgs.find((x) => x.id < 0 && x.state === "wait" && !x.job && x.text === m.text) : undefined;
      out.threads = { ...c.threads, [m.peer]: { ...t, msgs: sorted([...t.msgs.filter((x) => x !== mine), m]) } };
    }
    if (d && m.id > (d.top?.id ?? 0)) out.dialogs = { ...c.dialogs, [m.peer]: { ...d, top: m, unread: m.out ? 0 : m.id > d.readIn ? d.unread + 1 : d.unread, mentions: d.mentions + (m.mentioned && !m.out ? 1 : 0), draft: m.out ? null : d.draft, readIn: m.out ? Math.max(d.readIn, m.id) : d.readIn } };
    return out;
  });
  if (!d) refresh(account, m.peer);
}
/** Changes messages that are loaded, wherever they are shown. */
function alter(account: string, peer: string | null, which: (m: Msg) => boolean, change: (m: Msg) => Msg | null) {
  put(account, (c) => {
    const threads = { ...c.threads }; const dialogs = { ...c.dialogs };
    for (const [key, t] of Object.entries(threads)) if ((peer ? key === peer : key[0] !== "c") && t.msgs.some(which)) threads[key] = { ...t, msgs: t.msgs.flatMap((m) => (which(m) ? change(m) ?? [] : m)) };
    for (const d of Object.values(dialogs)) if ((peer ? d.peer === peer : d.peer[0] !== "c") && d.top && which(d.top)) { const top = change(d.top); if (top) dialogs[d.peer] = { ...d, top }; else refresh(account, d.peer); }
    return { threads, dialogs };
  });
}
const dialog = (account: string, peer: string, change: (d: Dialog) => Partial<Dialog>) => put(account, (c) => { const d = c.dialogs[peer]; return d ? { dialogs: { ...c.dialogs, [peer]: { ...d, ...change(d) } } } : {}; });

function take(account: string, n: News) {
  switch (n.k) {
    case "peers": return meet(account, n.peers);
    case "message": return arrive(account, n.m);
    case "edited": return alter(account, n.m.peer, (m) => m.id === n.m.id, () => n.m);
    case "deleted": return alter(account, n.peer ?? null, (m) => n.ids.includes(m.id), () => null);
    case "readIn": return dialog(account, n.peer, (d) => ({ readIn: Math.max(d.readIn, n.id), unread: n.left, marked: false }));
    case "readOut": return !chatsOf(account).dialogs[n.peer] ? refresh(account, n.peer) : dialog(account, n.peer, (d) => ({ readOut: Math.max(d.readOut, n.id) }));
    case "typing": return put(account, (c) => ({ typing: { ...c.typing, [n.peer]: [...(c.typing[n.peer] ?? []).filter((t) => t.who !== n.who && t.until > now()), ...(n.what ? [{ who: n.who, what: n.what, until: now() + 6 }] : [])] } }));
    case "seen": return put(account, (c) => (c.peers[n.peer] ? { peers: { ...c.peers, [n.peer]: { ...c.peers[n.peer], seen: n.seen } } } : {}));
    case "mute": return dialog(account, n.peer, () => ({ mute: n.until }));
    case "pin": return dialog(account, n.peer, () => ({ pinned: n.on, order: -++order }));
    case "marked": return dialog(account, n.peer, () => ({ marked: n.on }));
    case "archive": return dialog(account, n.peer, () => ({ archived: n.on, pinned: false }));
    case "draft": return get().open[account] === n.peer ? undefined : dialog(account, n.peer, () => ({ draft: n.draft }));
    case "again": return void pageOf(account, false, true).catch(() => {});
    case "folders": return void ask<Folder[]>(account, { do: "folders" }).then((folders) => put(account, () => ({ folders }))).catch(() => {});
    case "reactions": return alter(account, n.peer, (m) => m.id === n.id, (m) => ({ ...m, reactions: n.reactions }));
    case "views": return alter(account, n.peer, (m) => m.id === n.id, (m) => ({ ...m, views: n.views }));
    case "heard": return alter(account, n.peer ?? null, (m) => n.ids.includes(m.id), (m) => ({ ...m, unheard: false }));
    case "poll": return put(account, (c) => ({ threads: Object.fromEntries(Object.entries(c.threads).map(([k, t]) => [k, t.msgs.some((m) => m.media?.type === "poll" && m.media.id === String(n.id)) ? { ...t, msgs: t.msgs.map((m) => (m.media?.type === "poll" && m.media.id === String(n.id) ? { ...m, media: { ...m.media, ...n.poll, votes: n.poll.votes?.map((v: { id: string; mine: boolean }) => (n.poll.min ? { ...v, mine: !!m.media!.votes?.find((o) => o.id === v.id)?.mine } : v)) ?? m.media.votes } } : m)) } : t])) }));
    case "page": return put(account, (c) => ({ threads: Object.fromEntries(Object.entries(c.threads).map(([k, t]) => [k, { ...t, msgs: t.msgs.map((m) => (m.media?.type === "page" && m.media.id === n.media.id ? { ...m, media: n.media } : m)) }])) }));
    case "pinned": { alter(account, n.peer, (m) => n.ids.includes(m.id), (m) => ({ ...m, pinned: n.on })); if (chatsOf(account).pins[n.peer]) void pins(account, n.peer); return; }
    case "chat": return refresh(account, n.peer);
    case "scheduled": return put(account, (c) => ({ infos: { ...c.infos, [n.peer]: { ...c.infos[n.peer], scheduled: true } } }));
    case "progress": return put(account, (c) => ({ progress: { ...c.progress, [n.job]: n.total ? n.done / n.total : 0 } }));
    case "connection": put(account, () => ({ up: n.up })); if (n.up) void connect(account); return; // whatever was missed meanwhile
    case "closed": put(account, () => ({ up: false })); if (useStore.getState().page === `chats:${account}` && useStore.getState().accounts.some((a) => a.id === account)) setTimeout(() => void connect(account), 1500); return;
  }
}

// ---- doing something ----------------------------------------------------------------------------------------------------

const local = () => -Math.floor(Math.random() * 2 ** 31) - 1;
/** What Telegram made of a message takes the place of the one shown meanwhile. */
function settle(account: string, peer: string, id: number, messages: Msg[], later = false) {
  thread(account, peer, (t) => ({ msgs: t.msgs.filter((m) => m.id !== id) }));
  if (!later) for (const m of messages) arrive(account, m);
}
function fail(account: string, peer: string, id: number, why: unknown) {
  thread(account, peer, (t) => ({ msgs: t.msgs.map((m) => (m.id === id ? { ...m, state: String(why), job: undefined } : m)) }));
}
export interface Way { silent?: boolean; at?: number }
const random = () => String(BigInt.asIntN(64, crypto.getRandomValues(new BigInt64Array(1))[0]));

async function pending(account: string, peer: string, m: Partial<Msg>, way: Way, send: (reply: number | null) => Promise<Reply>) {
  await newest(account, peer);
  const reply = get().reply[account + peer]?.id ?? null;
  set((s) => ({ reply: { ...s.reply, [account + peer]: null } }));
  const id = local();
  if (!way.at) thread(account, peer, (t) => ({ msgs: [...t.msgs, { id, peer, from: chatsOf(account).me, out: true, date: now(), text: "", reply: reply ? { id: reply } : null, state: "wait", ...m }] }));
  try {
    const { messages = [] } = await send(reply);
    settle(account, peer, id, messages, !!way.at);
    if (way.at) { put(account, (c) => ({ infos: { ...c.infos, [peer]: { ...c.infos[peer], scheduled: true } } })); say(`It will be sent ${when(way.at)}`); }
  } catch (e) { if (way.at) say(String(e)); else if (String(e) === "Cancelled") settle(account, peer, id, []); else fail(account, peer, id, e); }
}
export const sendText = (account: string, peer: string, text: string, marks: Mark[], way: Way = {}) => {
  const id = random();
  return pending(account, peer, { text, marks }, way, (reply) => ask(account, { do: "send", peer, text, marks, reply, silent: !!way.silent, at: way.at ?? null, id }));
};
export const sendAgain = (account: string, peer: string, media: Media) => { const id = random(); return pending(account, peer, { media }, {}, (reply) => ask(account, { do: "sendAgain", peer, file: media.file, reply, id })); };
/** A round video goes alone, and is converted on the way. */
export function sendFiles(account: string, peer: string, files: Attached[], plain: boolean, text: string, marks: Mark[], way: Way = {}) {
  const job = `up${local()}`;
  const look = (f: Attached): Media => ({ type: f.voice ? "voice" : f.round ? "round" : !plain && /^image\/(jpeg|png|webp)$/.test(f.mime) ? "photo" : !plain && f.mime.startsWith("video/") && f.w ? "video" : "file", file: f.file, name: f.name, size: f.size, mime: f.mime, w: f.w, h: f.h, dur: f.dur, bars: f.bars, spoiler: f.spoiler });
  return pending(account, peer, { text, marks, job, media: look(files[0]) }, way, async (reply) => {
    if (files[0].round) {
      const bytes = await turnRound(src("outbox", files[0].file), files[0], job, (part) => put(account, (c) => ({ progress: { ...c.progress, [job]: part } })));
      const f = await measure(await pasteFile("video.mp4", bytes));
      files = [{ ...f, dur: f.dur || Math.min(files[0].dur || LONGEST, LONGEST), w: SIDE, h: SIDE, round: true }];
    }
    const parcels = files.map(({ file, w = 0, h = 0, dur = 0, spoiler = false, voice = false, round = false, bars = [] }) => ({ file, w, h, dur, spoiler, voice, round, bars }));
    const answer = await invoke<Reply>("send_files", { account, shipment: { peer, files: parcels, plain, text, marks, reply, silent: !!way.silent, at: way.at ?? null, job } });
    meet(account, answer.peers);
    return answer;
  });
}
export const cancel = (account: string, job: string) => turning.has(job) ? turning.get(job)!() : void invoke("cancel_job", { account, job }).catch(() => {});
export function retry(account: string, m: Msg) {
  thread(account, m.peer, (t) => ({ msgs: t.msgs.filter((x) => x.id !== m.id) }));
  if (m.media?.file && m.media.type !== "sticker" && m.media.type !== "gif") say("Choose the files again to send them");
  else if (m.media) void sendAgain(account, m.peer, m.media); else void sendText(account, m.peer, m.text, m.marks ?? []);
}
export const drop = (account: string, m: Msg) => thread(account, m.peer, (t) => ({ msgs: t.msgs.filter((x) => x.id !== m.id) }));

export const pickFiles = () => tryTo(async () => attach(await invoke<Attached[]>("pick_files")));
export const pasteFile = (name: string, bytes: ArrayBuffer) => invoke<Attached>("paste_file", new Uint8Array(bytes), { headers: { name } });
/** Adds files to what is about to be sent, with the sizes only the page can measure. */
export async function attach(files: Attached[]) {
  if (!files.length) return;
  const page = useStore.getState().page;
  if (!page.startsWith("chats:") || !get().open[page.slice(6)]) return say("Open a chat first");
  const known = await Promise.all(files.map(measure));
  set((s) => ({ files: [...s.files, ...known].slice(0, 100) }));
}
export const measure = (f: Attached) => new Promise<Attached>((done) => {
  const at = src("outbox", f.file);
  const stop = setTimeout(() => done(f), 4000);
  const end = (more: Partial<Attached>) => { clearTimeout(stop); done({ ...f, ...more }); };
  if (/^image\/(jpeg|png|webp)$/.test(f.mime)) { const i = new Image(); i.onload = () => end({ w: i.naturalWidth, h: i.naturalHeight }); i.onerror = () => end({}); i.src = at; }
  else if (/^(video|audio)\//.test(f.mime)) { const v = document.createElement(f.mime.startsWith("video/") ? "video" : "audio"); v.preload = "metadata"; v.onloadedmetadata = () => end({ dur: Number.isFinite(v.duration) ? v.duration : 0, ...(v instanceof HTMLVideoElement && v.videoWidth ? { w: v.videoWidth, h: v.videoHeight } : {}) }); v.onerror = () => end({}); v.src = at; }
  else end({});
});

let latest: (() => void) | null = null;
/** Something that can't be taken back at Telegram: it happens here at once and there after a few seconds, so Undo works. */
export function soon(text: string, here: () => () => void, there: () => Promise<unknown>) {
  latest?.();
  const back = here();
  let over = false;
  const go = () => { if (over) return; over = true; latest = null; clearTimeout(t); void there().catch((e) => { back(); say(String(e)); }); };
  const t = setTimeout(go, 5000);
  latest = go;
  say(text, { label: "Undo", onClick: () => { if (over) return; over = true; latest = null; clearTimeout(t); back(); } });
}
addEventListener("beforeunload", () => latest?.());

export function remove(account: string, peer: string, ids: number[], all: boolean) {
  set({ picked: [] });
  soon(ids.length === 1 ? "Message deleted" : `${ids.length} messages deleted`, () => {
    const before = chatsOf(account).threads[peer]?.msgs.filter((m) => ids.includes(m.id)) ?? [];
    thread(account, peer, (t) => ({ msgs: t.msgs.filter((m) => !ids.includes(m.id)) }));
    return () => thread(account, peer, (t) => ({ msgs: sorted([...t.msgs, ...before]) }));
  }, async () => { await ask(account, { do: "delete", peer, ids, all }); alter(account, peer, (m) => ids.includes(m.id), () => null); });
}
/** The whole chat: delete it, leave it, or only clear it. */
export function removeChat(account: string, peer: string, how: "delete" | "both" | "clear" | "leave") {
  const name = chatsOf(account).peers[peer]?.name ?? "Chat";
  soon(how === "leave" ? `You left ${name}` : how === "clear" ? "History cleared" : `Chat with ${name} deleted`, () => {
    const { dialogs, threads } = chatsOf(account); const open = get().open[account];
    if (how !== "clear") { put(account, (c) => { const { [peer]: _, ...rest } = c.dialogs; return { dialogs: rest }; }); if (open === peer) openChat(account, null); useStore.getState().close(); }
    else thread(account, peer, () => ({ msgs: [], start: true, end: true }));
    return () => { put(account, (c) => ({ dialogs: { ...c.dialogs, [peer]: dialogs[peer] }, threads: { ...c.threads, ...(threads[peer] ? { [peer]: threads[peer] } : {}) } })); if (open === peer) openChat(account, peer); };
  }, () => (how === "leave" ? ask(account, { do: "leave", peer }) : ask(account, { do: "deleteChat", peer, all: how === "both", keep: how === "clear" })));
}

export const edit = (account: string, m: Msg, text: string, marks: Mark[]) => tryTo(async () => { const { messages = [] } = await ask(account, { do: "edit", peer: m.peer, id: m.id, text, marks }); for (const x of messages) take(account, { k: "edited", m: x } as News); });
export const forward = (account: string, peer: string, ids: number[], to: string, hide: boolean) => tryTo(async () => { const { messages = [] } = await ask(account, { do: "forward", peer, ids, to, silent: false, hide }); for (const m of messages) arrive(account, m); });
export function react(account: string, m: Msg, r: string) {
  const name = (x: Reaction) => (x.doc ? `doc:${x.doc}` : x.e!);
  const mine = (m.reactions ?? []).filter((x) => x.mine).map(name);
  const next = mine.includes(r) ? mine.filter((x) => x !== r) : [r]; // one each without Premium
  const list = (m.reactions ?? []).map((x) => { const on = next.includes(name(x)); return { ...x, mine: on, n: x.n + Number(on) - Number(x.mine) }; }).filter((x) => x.n > 0);
  for (const x of next) if (!list.some((y) => name(y) === x)) list.push({ ...(x.startsWith("doc:") ? { doc: x.slice(4) } : { e: x }), n: 1, mine: true });
  alter(account, m.peer, (x) => x.id === m.id, (x) => ({ ...x, reactions: list }));
  void ask(account, { do: "react", peer: m.peer, id: m.id, with: next }).catch((e) => { alter(account, m.peer, (x) => x.id === m.id, (x) => ({ ...x, reactions: m.reactions })); say(String(e)); });
}
export const pinMessage = (account: string, m: Msg) => tryTo(async () => { await ask(account, { do: "pin", peer: m.peer, id: m.id, on: !m.pinned, silent: true }); alter(account, m.peer, (x) => x.id === m.id, (x) => ({ ...x, pinned: !m.pinned })); void pins(account, m.peer); });
/** Changes a chat here first, and puts it back if Telegram refuses. */
const flip = (account: string, peer: string, change: Partial<Dialog>, what: Record<string, unknown>) => { const old = chatsOf(account).dialogs[peer]; dialog(account, peer, () => change); void ask(account, { ...what, peer }).catch((e) => { if (old) dialog(account, peer, () => old); say(String(e)); }); };
export const pinChat = (a: string, d: Dialog) => flip(a, d.peer, { pinned: !d.pinned, order: -++order }, { do: "pinChat", on: !d.pinned });
export const mute = (a: string, peer: string, seconds: number) => { const until = seconds === Infinity ? 2 ** 31 - 1 : seconds ? Math.floor(now() + seconds) : 0; flip(a, peer, { mute: until }, { do: "mute", until }); };
export const archive = (a: string, d: Dialog) => flip(a, d.peer, { archived: !d.archived, pinned: false }, { do: "archive", on: !d.archived });
export function markRead(a: string, d: Dialog) {
  if (!d.unread && !d.marked) return flip(a, d.peer, { marked: true }, { do: "mark", on: true });
  if (d.marked) flip(a, d.peer, { marked: false }, { do: "mark", on: false });
  if (d.unread && d.top) flip(a, d.peer, { unread: 0, readIn: d.top.id }, { do: "read", id: d.top.id });
  if (d.mentions) flip(a, d.peer, { mentions: 0 }, { do: "readMentions" });
}
let reading = 0;
/** The user has seen everything up to this message. */
export function seenUpTo(account: string, peer: string, id: number) {
  const c = chatsOf(account); const d = c.dialogs[peer]; const t = c.threads[peer];
  if (!d || !t || id <= d.readIn || (!d.unread && !d.marked)) return;
  const last = t.end && t.msgs.filter((m) => m.id > 0).at(-1)?.id === id;
  const seen = t.msgs.filter((m) => !m.out && m.id > d.readIn && m.id <= id);
  dialog(account, peer, () => ({ readIn: id, unread: last ? 0 : Math.max(0, d.unread - seen.length), marked: false, mentions: Math.max(0, d.mentions - seen.filter((m) => m.mentioned).length) }));
  clearTimeout(reading); // one request for a whole scroll
  reading = window.setTimeout(() => { void ask(account, { do: "read", peer, id: chatsOf(account).dialogs[peer]?.readIn ?? id }).catch(() => {}); if (seen.some((m) => m.mentioned)) void ask(account, { do: "heard", peer, ids: seen.filter((m) => m.mentioned).map((m) => m.id) }).catch(() => {}); }, 350);
}
export const heard = (account: string, m: Msg) => { if (m.unheard && !m.out) { alter(account, m.peer, (x) => x.id === m.id, (x) => ({ ...x, unheard: false })); void ask(account, { do: "heard", peer: m.peer, ids: [m.id] }).catch(() => {}); } };
export function saveDraft(account: string, peer: string, text: string, marks: Mark[]) {
  const d = chatsOf(account).dialogs[peer];
  if ((d?.draft?.text ?? "") === text) return;
  dialog(account, peer, () => ({ draft: text ? { text, marks } : null }));
  void ask(account, { do: "draft", peer, text, marks, reply: null }).catch(() => {});
}
export const saveFile = (account: string, m: Media) => tryTo(async () => {
  const name = await invoke<string>("save_file", { account, file: m.big ?? m.file, job: `down${m.file}` });
  say(`${name} is in Downloads, folder Omnigram`, { label: "Show", onClick: () => void tryTo(() => invoke("show_file", { account, file: m.big ?? m.file })) });
});
export const update = (account: string, peer: string, change: Partial<Info>) => put(account, (c) => ({ infos: { ...c.infos, [peer]: { ...c.infos[peer], ...change } } }));
export const join = (account: string, peer: string) => tryTo(async () => { await ask(account, { do: "join", peer }); refresh(account, peer); await show(account, peer, true); });

/** A link in a message: Telegram's own open here, others in the browser. A link that shows another text is asked about first. */
export function follow(account: string, url: string, hidden = false) {
  const full = /^[a-z]+:/i.test(url) ? url : `https://${url}`;
  const tg = full.match(/^https?:\/\/(?:www\.)?(?:t|telegram)\.me\/(.+)$/i)?.[1];
  const invite = tg?.match(/^(?:\+|joinchat\/)([\w-]+)/)?.[1] ?? full.match(/^tg:\/\/join\?invite=([\w-]+)/)?.[1];
  if (invite) return void tryTo(async () => {
    const about = await ask<{ peer?: string; name?: string; members?: number }>(account, { do: "invite", hash: invite, join: false });
    if (about.peer) return openChat(account, about.peer);
    say(`Join ${about.name} (${about.members} members)?`, { label: "Join", onClick: () => void tryTo(async () => { const { peer } = await ask<{ peer?: string }>(account, { do: "invite", hash: invite, join: true }); if (peer) { refresh(account, peer); openChat(account, peer); } }) });
  });
  const inside = tg?.match(/^c\/(\d+)\/(?:\d+\/)?(\d+)/);
  if (inside) return void tryTo(() => jump(account, `c${inside[1]}`, Number(inside[2])));
  const named = tg?.match(/^([a-z]\w{3,31})(?:\/(?:\d+\/)?(\d+))?\/?(?:\?.*)?$/i) ?? full.match(/^tg:\/\/resolve\?domain=(\w+)(?:.*post=(\d+))?/);
  if (named) return void openName(account, named[1], named[2] ? Number(named[2]) : undefined);
  if (hidden) return say(`Open ${full.slice(0, 120)}?`, { label: "Open", onClick: () => browse(full) });
  browse(full);
}
export const browse = (url: string) => void tryTo(() => invoke("open_link", { url }));
export const openName = (account: string, name: string, post?: number) => tryTo(async () => { const peer = await ask<string>(account, { do: "resolve", name }); if (post) await jump(account, peer, post); else openChat(account, peer); });

// ---- how things read ------------------------------------------------------------------------------------------------------

const day = (t: number) => new Date(t * 1000).toDateString();
export const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
export const dayName = (t: number) => { const d = new Date(t * 1000); return day(t) === day(now()) ? "Today" : day(t) === day(now() - 86400) ? "Yesterday" : d.toLocaleDateString([], { day: "numeric", month: "long", ...(d.getFullYear() !== new Date().getFullYear() && { year: "numeric" }) }); };
export const sameDay = (a: number, b: number) => day(a) === day(b);
export const short = (t: number) => (day(t) === day(now()) ? clock(t) : now() - t < 6 * 86400 ? new Date(t * 1000).toLocaleDateString([], { weekday: "short" }) : new Date(t * 1000).toLocaleDateString([], { day: "2-digit", month: "2-digit", year: "2-digit" }));
export const when = (t: number) => `${dayName(t).replace(/^(To|Yes)/, (x) => x.toLowerCase())} at ${clock(t)}`;
export const size = (n = 0) => (n < 1024 ? `${n} B` : n < 1 << 20 ? `${(n / 1024).toFixed(0)} KB` : n < 1 << 30 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${(n / (1 << 30)).toFixed(2)} GB`);
export const span = (s = 0) => { const n = Math.round(s); return `${n >= 3600 ? `${Math.floor(n / 3600)}:` : ""}${String(Math.floor(n / 60) % 60).padStart(n >= 3600 ? 2 : 1, "0")}:${String(n % 60).padStart(2, "0")}`; };
export const big = (n: number) => (n < 1000 ? String(n) : n < 1e6 ? `${(n / 1000).toFixed(n < 10000 ? 1 : 0).replace(/\.0$/, "")}K` : `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`);
/** Telegram sends a heart without the sign that makes it a picture. */
export const colourful = (e: string) => (/^\p{Emoji_Presentation}/u.test(e) || e.includes("\ufe0f") ? e : `${e}\ufe0f`);
/** Telegram's own order of picture colours, by the last digits of the number. */
export const hue = (id: string) => [0, 2, 4, 1, 6, 3, 5][Number(id.slice(1)) % 7];

export function status(p: Peer | undefined, info?: Info): string {
  if (!p) return "";
  if (p.me) return "your own notes";
  if (p.kind === "bot") return "bot";
  if (p.kind === "group" || p.kind === "channel") {
    const n = info?.members ?? p.members; const word = p.kind === "channel" ? "subscriber" : "member";
    return n ? `${n.toLocaleString("en")} ${word}${n === 1 ? "" : "s"}${info?.online && info.online > 1 ? `, ${info.online.toLocaleString("en")} online` : ""}` : p.kind;
  }
  if (p.service) return "service notifications";
  const at = p.seen?.at ?? 0;
  switch (p.seen?.kind) {
    case "online": if (at > now()) return "online"; // falls through: it ended meanwhile
    case "last": { const ago = now() - at; return ago < 60 ? "last seen just now" : ago < 3600 ? `last seen ${Math.floor(ago / 60)} min ago` : `last seen ${when(at)}`; }
    case "recently": return "last seen recently"; case "week": return "last seen within a week"; case "month": return "last seen within a month";
    default: return "last seen a long time ago";
  }
}
const NAMES: Record<string, string> = { photo: "Photo", video: "Video", round: "Video message", voice: "Voice message", gif: "GIF", poll: "Poll", contact: "Contact", place: "Location" };
/** A message in one line. */
export function line(m: Msg): string {
  if (m.action) return m.action;
  const x = m.media; if (!x) return m.text;
  const what = x.type === "page" ? "" : x.type === "sticker" ? `${x.emoji ?? ""} Sticker` : x.type === "file" ? x.name || "File" : x.type === "audio" ? [x.by, x.title].filter(Boolean).join(" - ") || x.name || "Music" : x.type === "poll" ? x.title! : x.type === "dice" ? x.emoji! : x.type === "todo" ? x.title! : x.label ?? NAMES[x.type] ?? "Message";
  return m.text && what && (x.type === "photo" || x.type === "video") ? m.text : [what, m.text].filter(Boolean).join(", ");
}
export function inFolder(f: Folder, d: Dialog, p?: Peer) {
  if (f.pinned.includes(d.peer) || f.with.includes(d.peer)) return true;
  if (f.without.includes(d.peer) || !p) return false;
  if ((f.noMuted && muted(d) && !d.mentions) || (f.noRead && !d.unread && !d.marked) || (f.noArchived && d.archived)) return false;
  return !!(p.kind === "bot" ? f.bots : p.kind === "channel" ? f.channels : p.kind === "group" ? f.groups : p.contact ? f.contacts : f.others);
}
export const sortChats = (list: Dialog[], pinned?: string[]) => {
  const top = (d: Dialog) => (pinned ? pinned.indexOf(d.peer) >= 0 : d.pinned);
  return list.sort((a, b) => Number(top(b)) - Number(top(a)) || (top(a) ? (pinned ? pinned.indexOf(a.peer) - pinned.indexOf(b.peer) : a.order - b.order) : (b.top?.date ?? 0) - (a.top?.date ?? 0)));
};
/** The chats an account is in. One that was only looked at, or a person never written to, isn't among them. */
export const listed = (c: Chats) => Object.values(c.dialogs).filter((d) => !(d.peer[0] === "c" && c.peers[d.peer]?.left) && (d.top || d.draft || d.pinned));
/** Unread chats that make a sound. */
export const loud = (c: Chats, f?: Folder) => listed(c).filter((d) => (d.unread || d.marked) && !muted(d) && (f ? inFolder(f, d, c.peers[d.peer]) : !d.archived)).length;
