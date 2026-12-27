import { isTauri } from "@tauri-apps/api/core";
import { toast } from "sonner";
import { create } from "zustand";
import * as real from "./real";

/** The sample data. Real accounts come from the engine, see real.ts. Everything here is made up. "Now" is always 19:24 on a Tuesday, so the day has a past and a future. */
export const NOW = 19.4;
export type AState = "ok" | "out" | "proxy" | "limited" | "rest" | "new" | "busy";
export type Ai = "off" | "suggest" | "auto";
export interface Account {
  id: string; name: string; handle: string; phone: string; group: string; hue: number; state: AState; proxy: string | null;
  warm: { day: number; of: number } | null; ai: Ai; used: number; limit: number; wrote: number; mutual: number; members: number;
  bio?: string; twofa?: boolean; premium?: boolean; stars?: number; server?: boolean; signedOut?: string[];
  /** Said once to everyone who writes for the first time. */ greet?: string;
  /** Words to tell the user about, in any chat the account is in. */ words?: string;
  /** Real accounts: allowed to connect from the user's own address, and what went wrong last. */ own?: boolean; why?: string;
  /** Extras of the warm-up. */ online?: boolean; partner?: string; stories?: boolean;
}
/** A channel or group one of the accounts runs. A group with a conversation opens as a chat. */
export interface Channel {
  id: string; accountId: string; kind: "channel" | "group"; name: string; hue: number; members: number; chatId?: string; asks: { name: string; hue: number; note: string }[];
  posts: Post[]; react: string; comments: string; words: string; hidden?: boolean; boosts: number;
}
export interface Post { id: number; text: string; t: string; views?: number; planned?: boolean }
/** Something that takes a while: invites, copying, joining. */
export interface Job { id: string; title: string; accountId: string; channelId?: string; done: number; total: number; paused?: boolean; end: string }
export interface Msg { id: number; out: boolean; text: string; t: string; ai?: boolean; later?: string }
export interface Chat {
  id: string; accountId: string; name: string; hue: number; unread: number; why: string | null; draft: string | null; msgs: Msg[]; at: number;
}
export interface Broadcast {
  id: string; title: string; accountId: string; text: string; total: number; sent: number; left: number;
  state: "running" | "paused" | "done" | "planned"; start: number; end: number; tomorrow?: boolean;
  /** A series: what each person gets after the first message, and how many days later. */ then?: { days: number; text: string }[]; newOnly?: boolean;
}
export interface Proxy { name: string; host: string; ok: boolean; ms: number; tested?: boolean; waiting?: boolean; /** Two letters, as Telegram sees it. */ country?: string }
export interface Out { name: string; at: string; how: string }
/** The app's real profiles: messages an hour and a day from one account. */
export const PACES = {
  slowest: ["Slowest", 5, 20, "For new accounts and accounts Telegram limited recently"], careful: ["Careful", 15, 50, "For most accounts"],
  faster: ["Faster", 25, 100, "For accounts in normal daily use for a month or more"], fastest: ["Fastest", 40, 150, "The most likely to get an account limited"],
} as const;
export type Pace = keyof typeof PACES;
export type Panel =
  | { type: "account"; id: string; at?: AccountPage } | { type: "broadcast"; id: string } | { type: "chat"; id: string }
  | { type: "compose"; accountId?: string; who?: "wrote" | "mutual" | "members" | "new"; series?: boolean } | { type: "add"; added?: string } | { type: "settings"; at?: SettingsPage }
  | { type: "peer"; account: string; id: string } | { type: "forward"; account: string; peer: string; ids: number[] } | { type: "scheduled"; account: string; peer: string }
  | { type: "channel"; id: string; at?: ChannelPage } | { type: "newchannel"; copy?: string } | { type: "join"; link?: string } | { type: "numbers"; text?: string } | { type: "names" } | { type: "running" } | { type: "report"; id: string };
export type AccountPage = "profile" | "safety" | "auto" | "warm" | "tidy";
export type ChannelPage = "asks" | "members" | "invite" | "posts" | "react" | "words" | "copy" | "boost";
export type SettingsPage = "api" | "ai" | "pace" | "texts" | "out" | "server" | "phone" | "backup" | "look" | "sample";
export type Theme = "system" | "dark" | "light";
export type Sample = "real" | "demo" | "worst" | "empty" | "one" | "200";

export const PROXIES: Proxy[] = [
  { name: "Frankfurt 1", country: "DE", host: "192.0.2.10", ok: true, ms: 48 }, { name: "Frankfurt 2", country: "DE", host: "192.0.2.11", ok: true, ms: 51 }, { name: "Warsaw 1", country: "PL", host: "198.51.100.4", ok: true, ms: 64 },
  { name: "Warsaw 2", country: "PL", host: "198.51.100.5", ok: false, ms: 0 }, { name: "Prague 1", country: "CZ", host: "203.0.113.20", ok: true, ms: 39 }, { name: "Helsinki 1", country: "FI", host: "203.0.113.31", ok: true, ms: 72 },
];
/** A long list, for the big sample: a few countries with hundreds, many with a handful. */
const manyProxies = (n: number): Proxy[] => {
  const codes = "US DE GB NL FR PL ES IT CZ FI SE TR BR IN JP CA AU UA KZ RS HR AT CH PT GR RO BG HU DK NO IE BE LT LV EE SG KR MX AR ZA".split(" ");
  const r = rng(11);
  return Array.from({ length: n }, (_, i) => { const tested = r() > 0.02; const ok = tested && r() > 0.05; return { name: `Proxy ${i + 1}`, host: `203.0.113.${i % 250}`, ok, tested, ms: ok ? 30 + Math.floor(r() * 400) : 0, country: tested ? codes[Math.floor(r() ** 2.5 * codes.length)] : undefined }; });
};
export const OWN_IP = "My own internet address";

const NAMES: [string, string][] = [
  ["Lena Hartmann", "Shop"], ["Marco Rossi", "Shop"], ["Petra Novak", "Shop"], ["Orders Desk", "Shop"], ["Jonas Lind", "Shop"], ["Daria Sokol", "Shop"],
  ["Support Berlin", "Support"], ["Support Prague", "Support"], ["Nina Zeller", "Support"], ["Tomas Berg", "Support"], ["Elena Rusu", "Support"],
  ["Ceramics Club", "Community"], ["Events Team", "Community"], ["News Desk", "Community"], ["Mila Tanaka", "Community"], ["Karl Olsen", "Community"], ["Workshop Host", "Community"],
  ["Personal", "Private"], ["Family", "Private"], ["Backup", "Private"],
];

function rng(seed: number) {
  return () => { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; };
}

function accounts(n: number): Account[] {
  const r = rng(7);
  return Array.from({ length: n }, (_, i) => {
    const [base, group] = NAMES[i % NAMES.length];
    const name = i < NAMES.length ? base : `${base} ${Math.floor(i / NAMES.length) + 1}`;
    const proxy = PROXIES[[0, 2, 1, 4, 5][i % 5]].name;
    return {
      id: `a${i}`, name, group, handle: name.toLowerCase().replace(/\W+/g, "_"), phone: `+1 202 555 01${String(i % 100).padStart(2, "0")}`,
      hue: Math.round((i * 137.5) % 360), state: "ok", proxy, limit: 50, used: Math.floor(r() * 22),
      warm: i % 4 === 3 ? { day: 2 + Math.floor(r() * 9), of: 14 } : null, ai: (["suggest", "off", "auto"] as Ai[])[i % 3],
      wrote: 40 + Math.floor(r() * 260), mutual: 12 + Math.floor(r() * 60), members: 0, stars: i % 6 === 0 ? 50 + i * 15 : 0, premium: i === 0 || i === 11, twofa: i % 3 !== 1,
    } satisfies Account;
  });
}

const m = (id: number, out: boolean, text: string, t: string, ai = false): Msg => ({ id, out, text, t, ai });

const TEXTS = [{ name: "Order is ready", text: "Hi {first name}, your order is ready. You can pick it up from 10:00 to 18:00." }, { name: "Workshop reminder", text: "Hi {first name}, see you at the workshop tomorrow at 10:00." }];
const NOTHING = { accounts: [] as Account[], chats: [] as Chat[], broadcasts: [] as Broadcast[], proxies: [] as Proxy[], out: [] as Out[], channels: [] as Channel[], jobs: [] as Job[], texts: [] as { name: string; text: string }[], server: null as string | null, bot: false };

function demo(n = 20) {
  const list = accounts(n);
  const set = (i: number, patch: Partial<Account>) => { if (list[i]) list[i] = { ...list[i], ...patch }; };
  set(0, { ai: "auto", used: 28, wrote: 214 });
  set(1, { state: "out" });
  set(2, { state: "limited", ai: "suggest", limit: PACES.slowest[2] });
  set(6, { ai: "auto" });
  set(13, { state: "proxy", proxy: "Warsaw 2" });
  set(19, { state: "rest", warm: null });
  const chats: Chat[] = [
    { id: "c1", accountId: "a0", name: "Sofia Lindqvist", hue: 20, unread: 2, at: 9, why: "asks for a refund, so the AI left this one to you",
      draft: "Hi Sofia, I'm sorry it arrived broken. I'll refund the vase today. You don't need to send it back.",
      msgs: [m(1, false, "Hello! My order came today, thank you", "18:52"), m(2, true, "Great to hear! I hope you like it.", "18:53", true),
        m(3, false, "The blue vase is cracked though, right along the side", "19:10"), m(4, false, "Can I get my money back?", "19:11")] },
    { id: "c2", accountId: "a6", name: "Hugo Martins", hue: 250, unread: 1, at: 8, why: "wants to talk to a person",
      draft: "Hi Hugo, this is a real person now. What went wrong with the delivery?",
      msgs: [m(1, false, "My parcel still says 'in transit' after 9 days", "17:40"), m(2, true, "That's longer than usual. Could you send me the order number?", "17:41", true),
        m(3, false, "Already did, twice. Please let me talk to a person", "18:58")] },
    { id: "c3", accountId: "a3", name: "Aiko Mori", hue: 330, unread: 1, at: 7, why: null, draft: "Yes, both sizes are back on Thursday. Shall I put one aside for you?",
      msgs: [m(1, false, "Do you still have the small bowls?", "18:31")] },
    { id: "c4", accountId: "a11", name: "Clay & Co. members", hue: 150, unread: 0, at: 6, why: null, draft: null,
      msgs: [m(1, false, "Kiln night is on Friday, right?", "17:02"), m(2, true, "Yes, doors open at 18:00.", "17:04", true)] },
    { id: "c5", accountId: "a0", name: "Ben Okafor", hue: 95, unread: 0, at: 5, why: null, draft: null,
      msgs: [m(1, false, "Is shipping to Lisbon free?", "16:20"), m(2, true, "It is from 60 euros. Below that it costs 7 euros.", "16:20", true), m(3, false, "Perfect, ordering now", "16:24")] },
    { id: "c6", accountId: "a12", name: "Greta Holm", hue: 200, unread: 0, at: 4, why: null, draft: null,
      msgs: [m(1, false, "Can I bring my sister to the workshop?", "15:12"), m(2, true, "Of course, there are two places left.", "15:30")] },
    { id: "c7", accountId: "a17", name: "Dad", hue: 60, unread: 0, at: 3, why: null, draft: null, msgs: [m(1, false, "Sunday lunch at ours?", "12:05"), m(2, true, "We'll be there", "12:40")] },
  ].filter((c) => list.some((a) => a.id === c.accountId));
  const broadcasts: Broadcast[] = [
    { id: "b1", title: "Spring glazes are here", accountId: "a0", text: "Hi {first name}, the spring glazes are here. Want me to send you a few photos?", total: 129, sent: 41, left: 9, state: "running", start: 17.5, end: 21 },
    { id: "b2", title: "Workshop reminder", accountId: "a12", text: "Hi {first name}, see you at the workshop tomorrow at 10:00.", total: 24, sent: 0, left: 1, state: "planned", start: 20.5, end: 21.2 },
    { id: "b3", title: "Holiday opening hours", accountId: "a3", text: "Hi {first name}, we're closed from 24 to 26 December.", total: 86, sent: 86, left: 4, state: "done", start: 10, end: 13.4 },
  ].filter((b) => list.some((a) => a.id === b.accountId)) as Broadcast[];
  const out: Out[] = [{ name: "@marta_k", at: "Today", how: "Answered with “stop”" }, { name: "@old_client", at: "18 Dec", how: "Added by you" }];
  const channels: Channel[] = [
    { id: "g1", accountId: "a11", kind: "channel" as const, name: "Clay & Co.", hue: 3, members: 2340, asks: [], react: "", comments: "", words: "", boosts: 6,
      posts: [{ id: 1, text: "The kiln is loaded. 64 cups, 12 plates and one very large bowl.", t: "Mon 18:05", views: 1204 }, { id: 2, text: "Spring glazes are here: moss, clay pink and a new white.", t: "10:15", views: 861 }, { id: 3, text: "Open studio on Sunday from 11:00. Bring a friend.", t: "Tomorrow 09:00", planned: true }] },
    { id: "g2", accountId: "a11", kind: "group" as const, name: "Clay & Co. members", hue: 150, members: 318, chatId: "c4", asks: [], react: "", comments: "", words: "", boosts: 0, posts: [] },
    { id: "g3", accountId: "a12", kind: "group" as const, name: "Workshop Berlin", hue: 5, members: 86, react: "", comments: "", words: "", boosts: 0,
      asks: [{ name: "Ada Winter", hue: 1, note: "Greta told me about you" }, { name: "Leo Brandt", hue: 2, note: "" }, { name: "Ines Costa", hue: 6, note: "I booked the Saturday workshop" }], posts: [{ id: 1, text: "Aprons are in the blue box by the door.", t: "Mon 16:40" }] },
    { id: "g4", accountId: "a13", kind: "channel" as const, name: "Shop News", hue: 4, members: 1120, hidden: true, asks: [], react: "", comments: "", words: "", boosts: 1, posts: [{ id: 1, text: "We're closed from 24 to 26 December.", t: "10:02", views: 512 }] },
  ].filter((c) => list.some((a) => a.id === c.accountId));
  for (const c of channels) { const a = list.find((x) => x.id === c.accountId)!; a.members += c.members; }
  return { ...NOTHING, accounts: list, chats, broadcasts, proxies: PROXIES, out, channels, texts: TEXTS };
}

/** Plausible, but the hardest to fit: long and one-letter names, other scripts, big numbers. */
function worst() {
  const d = demo();
  const names = ["Aleksandra Wiśniewska-Kowalczyk, International Orders and Returns", "J", "Общество любителей керамики Санкт-Петербурга", "🌿 Green Corner", "陶芸教室 東京", "نورة الهاشمي", "bartholomew.fitzgerald@northwind-industries.example"];
  names.forEach((name, i) => { d.accounts[i] = { ...d.accounts[i], name, used: i ? d.accounts[i].used : 50, wrote: i ? d.accounts[i].wrote : 12840 }; });
  d.accounts[4].state = "out"; d.accounts[5].state = "proxy"; d.accounts[5].proxy = null; d.accounts[3].state = "limited"; d.accounts[3].limit = PACES.slowest[2];
  d.chats[0].name = "Maximiliane Freifrau von Hohenberg-Schwarzenfeld"; d.chats[1].name = "K";
  d.chats[0].msgs.push(m(9, false, "https://example.com/orders/2026/12/returns?reference=88412-AA-000912-very-long-link-without-any-spaces-in-it", "19:20"));
  d.broadcasts[0] = { ...d.broadcasts[0], title: "Reminder: updated delivery times, new opening hours and the winter workshop programme", total: 12840, sent: 11999, left: 1204 };
  return d;
}

function sample(kind: Sample) {
  if (kind === "empty" || kind === "real") return NOTHING;
  if (kind === "one") { const d = demo(1); d.chats = d.chats.slice(0, 1); d.broadcasts[0] = { ...d.broadcasts[0], total: 1, sent: 0, left: 1, state: "planned", start: 20 }; return d; }
  if (kind === "200") { const d = demo(200); return { ...d, proxies: [...d.proxies, ...manyProxies(3000)] }; }
  return kind === "worst" ? worst() : demo();
}

interface State {
  channels: Channel[]; jobs: Job[]; texts: { name: string; text: string }[]; server: string | null; bot: boolean;
  accounts: Account[]; chats: Chat[]; broadcasts: Broadcast[]; proxies: Proxy[]; out: Out[]; pace: Pace; about: string; sample: Sample; panel: Panel | null; page: string; picked: string[]; palette: boolean; log: Msg[]; theme: Theme; scale: string;
  /** Real accounts only: whether the user entered an API ID of their own, and "loading", "ready" or why the engine can't start. */ api: boolean; engine: string;
  load(kind: Sample): void; open(panel: Panel): void; close(): void; go(page: string): void; pick(ids: string[]): void; setPalette(on: boolean): void; setTheme(theme: Theme): void; setScale(scale: string): void;
  /** Change something and offer Undo: small steps need no confirmation window. */
  act(done: string, change: (s: State) => Partial<State>, undo?: boolean): void;
  account(id: string, patch: Partial<Account>, done: string): void;
  channel(id: string, patch: Partial<Channel>, done: string): void;
  start(job: Omit<Job, "id" | "done">, done: string): void;
  send(chatId: string, text: string, ai?: boolean, later?: string): void;
  tick(): void;
}

const LOG: Msg[] = [m(1, false, "Holiday opening hours reached 86 people", "13:24"), m(2, false, "Spring glazes are here started from Lena Hartmann", "17:30")];

const params = new URLSearchParams(location.search);
const first = (params.get("data") as Sample) || (isTauri() ? "real" : "demo");

/** History only for the accounts the sample has. */
const logFor = (kind: Sample) => (kind === "empty" || kind === "real" ? [] : kind === "one" ? LOG.slice(1) : LOG);
/** Real accounts have only what the engine does. Anything else says so instead of pretending. */
const notYet = (s: State) => s.sample === "real" && !!toast("That isn't connected to Telegram yet", { id: "done", action: undefined });
export const useStore = create<State>((set, get) => ({
  ...sample(first), sample: first, api: false, engine: "loading", panel: null, page: params.get("page") ?? "all", pace: "careful", about: "I run a small ceramics shop in Berlin. Friendly, short answers. I never promise delivery dates.", picked: [], palette: false,
  log: logFor(first), theme: (localStorage.getItem("omnigram-theme") as Theme) ?? "dark",
  scale: localStorage.getItem("omnigram-scale") ?? (screen.width >= 1800 ? "1.25" : "1"),
  load(kind) {
    const url = new URL(location.href); url.searchParams.set("data", kind); history.replaceState(null, "", url);
    set({ ...sample(kind), sample: kind, panel: null, picked: [], page: "all", log: logFor(kind) });
    if (kind === "real") void real.start();
  },
  open: (panel) => {
    set({ panel });
    if (panel.type === "chat") set((s) => ({ chats: s.chats.map((c) => (c.id === panel.id ? { ...c, unread: 0 } : c)) }));
  },
  close: () => set({ panel: null }),
  go: (page) => set({ page, panel: null, picked: [] }),
  pick: (picked) => set({ picked }),
  setPalette: (palette) => set({ palette }),
  setScale: (scale) => { localStorage.setItem("omnigram-scale", scale); set({ scale }); },
  setTheme: (theme) => { localStorage.setItem("omnigram-theme", theme); set({ theme }); },
  act(done, change, undo = true) {
    if (notYet(get())) return;
    const { accounts, chats, broadcasts, proxies, out, pace, channels, jobs, texts, server, bot, log } = get();
    set({ ...change(get()), log: [...log, m(Date.now(), false, done, "19:24")] });
    // One message at a time: Undo only ever takes back the latest change.
    toast(done, { id: "done", ...(undo ? { action: { label: "Undo", onClick: () => set({ accounts, chats, broadcasts, proxies, out, pace, channels, jobs, texts, server, bot, log }) } } : { action: undefined }) });
  },
  account(id, patch, done) { get().act(done, (s) => ({ accounts: s.accounts.map((a) => (a.id === id ? { ...a, ...patch } : a)) })); },
  channel(id, patch, done) { get().act(done, (s) => ({ channels: s.channels.map((c) => (c.id === id ? { ...c, ...patch } : c)) })); },
  start(job, done) { get().act(done, (s) => ({ jobs: [{ ...job, id: `j${Date.now()}`, done: 0 }, ...s.jobs] })); },
  send(chatId, text, ai = false, later) {
    if (notYet(get())) return;
    toast.dismiss("done"); // its Undo would take this message back too
    set((s) => ({
      chats: s.chats.map((c) => (c.id === chatId ? {
        ...c, why: null, draft: null, unread: 0, at: Math.max(...s.chats.map((x) => x.at)) + 1,
        msgs: [...c.msgs, { id: Date.now(), out: true, text, t: later ?? "19:24", ai, later }],
      } : c)),
    }));
  },
  tick() {
    if (get().jobs.some((j) => !j.paused)) set((s) => {
      const jobs = s.jobs.map((j) => (j.paused ? j : { ...j, done: j.done + 1 }));
      const over = jobs.filter((j) => j.done >= j.total);
      return { jobs: jobs.filter((j) => j.done < j.total), log: [...s.log, ...over.map((j, i) => m(Date.now() + i, false, j.end, "19:24"))] };
    });
    const live = get().broadcasts.filter((b) => b.state === "running" && b.sent < b.total);
    if (!live.length) return;
    const from = new Set(live.map((b) => b.accountId));
    set((s) => ({
      broadcasts: s.broadcasts.map((b) => (live.includes(b) ? { ...b, sent: b.sent + 1, state: b.sent + 1 === b.total ? "done" : b.state } : b)),
      accounts: s.accounts.map((a) => (from.has(a.id) && a.used < a.limit ? { ...a, used: a.used + 1 } : a)),
    }));
  },
}));

// ---- words and numbers -------------------------------------------------------------------------------------------------

export const num = (n: number) => new Intl.NumberFormat("en").format(n);
const rules = new Intl.PluralRules("en");
export const count = (n: number, one: string, many = `${one}s`) => `${num(n)} ${rules.select(n) === "one" ? one : many}`;
export const people = (n: number) => count(n, "person", "people");
export const clock = (h: number) => `${String(Math.floor(h) % 24).padStart(2, "0")}:${String(Math.round((h % 1) * 60) % 60).padStart(2, "0")}`;
export const STATE: Record<AState, string> = { ok: "Working", out: "Logged out", proxy: "Can't connect", limited: "Limited by Telegram", rest: "Resting", new: "Not checked yet", busy: "Checking" };
export const AI: Record<Ai, string> = { off: "Off", suggest: "Suggests", auto: "Answers" };

const regions = new Intl.DisplayNames("en", { type: "region" });
export const country = (code?: string) => { try { return code ? regions.of(code) ?? code : "Country not known"; } catch { return code!; } };

/** How many accounts each proxy carries. */
export function loads(list: Account[]) {
  const load = new Map<string, number>();
  for (const a of list) if (a.proxy) load.set(a.proxy, (load.get(a.proxy) ?? 0) + 1);
  return load;
}
/** The working proxy with the fewest accounts on it, in the same country as the one it replaces if there is any. */
export function freeProxy(list: Account[], proxies: Proxy[], old?: string | null): Proxy | undefined {
  const load = loads(list);
  const home = old ? proxies.find((p) => p.name === old)?.country : undefined;
  const away = (p: Proxy) => Number(!!home && p.country !== home);
  let best: Proxy | undefined;
  for (const p of proxies) if (p.ok && p.name !== old && (!best || (away(p) - away(best) || (load.get(p.name) ?? 0) - (load.get(best.name) ?? 0) || p.ms - best.ms) < 0)) best = p;
  return best;
}

export interface Need { id: string; account: Account; chat?: Chat; title: string; why: string; action: string; run(): void }

/** What only the user can solve: a problem, why it matters, and one button named after what it does. */
export function needs(s: State): Need[] {
  const by = (id: string) => s.accounts.find((a) => a.id === id)!;
  const people = s.chats.filter((c) => c.why && by(c.accountId)).map((c): Need => ({
    id: c.id, account: by(c.accountId), chat: c, title: `${c.name} is waiting for you`, why: `${c.name.split(" ")[0]} ${c.why}.`, action: "Reply",
    run: () => s.open({ type: "chat", id: c.id }),
  }));
  const broken = s.accounts.filter((a) => a.state === "out" || a.state === "proxy" || a.state === "limited").map((a): Need => { const spare = a.state === "proxy" ? freeProxy(s.accounts, s.proxies, a.proxy) : undefined; return {
    id: a.id, account: a,
    ...(a.state === "out" ? {
      title: `${a.name} is logged out`, why: "Telegram ended this login. Nothing runs on this account until you log in again.", action: "Log in again",
      run: () => s.account(a.id, { state: "ok" }, `${a.name} is logged in again`),
    } : a.state === "proxy" ? {
      title: `${a.name} can't connect`, why: a.proxy ? `Its proxy ${a.proxy} stopped answering at 19:02.` : "It has no proxy, and it never connects from your own address without asking.",
      ...(spare ? { action: `Use ${spare.name}`, run: () => s.account(a.id, { state: "ok", proxy: spare.name }, `${a.name} now connects through ${spare.name}`) } : { action: "Add a proxy", run: () => s.go("proxies") }),
    } : {
      title: `Telegram limited ${a.name}`, why: "It can't write to new people until Thursday. Trying again would make that longer.", action: "Rest until Thursday",
      run: () => s.account(a.id, { state: "rest" }, `${a.name} rests until Thursday`),
    }),
  }; });
  const asks = s.channels.filter((c) => c.asks.length).map((c): Need => ({
    id: c.id, account: by(c.accountId), title: `${count(c.asks.length, "person wants", "people want")} to join ${c.name}`, why: "You decide who gets in.", action: "See who", run: () => s.open({ type: "channel", id: c.id, at: "asks" }),
  }));
  return [...people, ...asks, ...broken];
}

export const groups = (list: Account[]) => [...new Set(list.map((a) => a.group))];

/** Proxies as people paste them, one per line: host:port, host:port:user:password, or a link. The login is never shown again. */
export function readProxies(text: string, have: Proxy[]): { added: Proxy[]; bad: number } {
  const added: Proxy[] = [];
  const seen = new Set<string>();
  let bad = 0;
  for (const line of text.split("\n").map((l) => l.trim().replace(/^\w+:\/\//, "")).filter(Boolean)) {
    const host = line.replace(/^.*@/, "").match(/^([\w.-]+):(\d{2,5})(?:[:/]|$)/)?.[1];
    if (!host || !host.includes(".")) bad++;
    else if (!seen.has(line) && !have.some((p) => p.host === host)) { seen.add(line); added.push({ name: `Proxy ${have.length + added.length + 1}`, host, ok: true, ms: 40 + ((host.length * 7) % 50) }); }
  }
  return { added, bad };
}
