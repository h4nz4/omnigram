import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { hue } from "./chat/data";
import { toast } from "sonner";
import { type Account, type AState, count, type Proxy, useStore } from "./store";

/** The Rust engine, as the page sees it. Logins and proxy passwords go in and never come back out. */
interface AccountRow { id: string; name: string; username: string; phone: string; user_id: number; state: Extract<AState, "new" | "ok" | "out" | "proxy">; why: string; proxy: string | null; own: boolean }
interface ProxyRow { name: string; host: string; ok: boolean | null; ms: number; country: string }
export interface Route { proxy: string | null; own: boolean }

const checking = new Set<string>();
const testing = new Set<string>();

const account = (r: AccountRow): Account => ({
  id: r.id, name: r.name || `New login ${r.id.slice(0, 4)}`, handle: r.username, phone: r.phone && `+${r.phone}`, group: "Your accounts", hue: r.user_id ? hue(`u${r.user_id}`) : parseInt(r.id.slice(0, 6), 16),
  state: checking.has(r.id) ? "busy" : r.state, why: r.why, proxy: r.proxy, own: r.own, warm: null, ai: "off", used: 0, limit: 0, wrote: 0, mutual: 0, members: 0,
});
const proxy = (r: ProxyRow): Proxy => ({ name: r.name, host: r.host, ok: !!r.ok, ms: r.ms, waiting: testing.has(r.name) || undefined, tested: r.ok !== null, country: r.country || undefined });

export const say = (text: string, undo?: () => void) => void toast(text, { id: "done", action: undo ? { label: "Undo", onClick: undo } : undefined });
/** Runs something that may be refused, and says why if it is. */
const attempt = async (job: () => Promise<void>) => { try { await job(); } catch (e) { say(String(e)); await load(); } };

/** Everything afresh from the engine. */
export async function load() {
  try {
    const now = await invoke<{ accounts: AccountRow[]; proxies: ProxyRow[]; api: boolean }>("snapshot");
    if (useStore.getState().sample === "real") useStore.setState({ accounts: now.accounts.map(account), proxies: now.proxies.map(proxy), api: now.api, engine: "ready" });
  } catch (e) { useStore.setState({ engine: String(e) }); }
}

// Changes arrive one by one, a thousand in a big check. The page takes them in several times a second.
const rows = { account: new Map<string, AccountRow>(), proxy: new Map<string, ProxyRow>(), gone: new Set<string>() };
let timer = 0;
function soon() {
  timer ||= window.setTimeout(() => {
    timer = 0;
    const { account: a, proxy: p, gone } = { account: new Map(rows.account), proxy: new Map(rows.proxy), gone: new Set(rows.gone) };
    for (const part of Object.values(rows)) part.clear();
    if (useStore.getState().sample === "real") useStore.setState((s) => ({
      accounts: s.accounts.filter((x) => !gone.has(x.id)).map((x) => (a.has(x.id) ? account(a.get(x.id)!) : x)), proxies: s.proxies.map((x) => (p.has(x.name) ? proxy(p.get(x.name)!) : x)),
    }));
  }, 150);
}
let listening = false;
export function start() {
  if (!listening) {
    listening = true;
    void listen<AccountRow>("account", ({ payload }) => { checking.delete(payload.id); rows.account.set(payload.id, payload); soon(); });
    void listen<ProxyRow>("proxy", ({ payload }) => { testing.delete(payload.name); rows.proxy.set(payload.name, payload); soon(); });
    void listen<string>("gone", ({ payload }) => { rows.gone.add(payload); soon(); });
  }
  return load().then(() => {
    const lost = useStore.getState().proxies.filter((p) => p.ok && !p.country); // tested before Omnigram asked for countries
    if (lost.length) void testProxies(lost.map((p) => p.name));
  });
}

export const check = (ids: string[]) => attempt(async () => {
  const mine = ids.filter((id) => !checking.has(id));
  mine.forEach((id) => checking.add(id));
  useStore.setState((s) => ({ accounts: s.accounts.map((a) => (checking.has(a.id) ? { ...a, state: "busy" } : a)) }));
  try { await invoke("check", { ids: mine }); } finally { mine.forEach((id) => checking.delete(id)); }
  await load();
  const done = useStore.getState().accounts.filter((a) => mine.includes(a.id));
  const bad = done.filter((a) => a.state !== "ok");
  if (done.length === 1) say(bad.length ? `${done[0].name}: ${done[0].why}` : `${done[0].name} is working`);
  else if (done.length) say(`${count(done.length, "account")} checked, ${bad.length ? `${bad.length} not working` : "all working"}`);
});

/** Spreads the accounts over the proxies, least used first, then checks them there. */
export const useProxies = (ids: string[], names: string[]) => attempt(async () => {
  const changed = await invoke<AccountRow[]>("use_proxies", { ids, names });
  await load();
  if (!changed.length) return say("Nothing changed: the check isn't finished yet");
  await check(changed.filter((r) => r.state !== "out").map((r) => r.id));
});

export const remove = (ids: string[]) => attempt(async () => {
  const names = new Map(useStore.getState().accounts.map((a) => [a.id, a.name]));
  const gone = await invoke<string[]>("remove", { ids });
  await load();
  if (!gone.length) return say("Nothing removed: the check isn't finished yet");
  say(`${gone.length === 1 ? names.get(gone[0]) : count(gone.length, "account")} removed from Omnigram`, () => void attempt(async () => { await invoke("restore"); await load(); }));
});

export const testProxies = (names: string[]) => attempt(async () => {
  names.forEach((n) => testing.add(n));
  await load();
  try { await invoke("test_proxies", { names }); } finally { names.forEach((n) => testing.delete(n)); }
  await load();
});

/** Adds what is new and tests it, with those that were already here. The test of a long list takes a while: `then` runs before it. */
export async function addProxies(text: string, then?: (added: string[], known: string[]) => void) {
  const { added, known } = await invoke<{ added: string[]; known: string[]; bad: number }>("add_proxies", { text });
  then?.(added, known);
  await testProxies([...added, ...known]);
  return { added, known };
}
export const dropProxies = async (names: string[]) => { const gone = await invoke<string[]>("remove_proxies", { names }); await load(); return gone; };
export const removeProxies = (names: string[]) => attempt(async () => {
  const gone = await dropProxies(names);
  const stayed = names.length - gone.length;
  say(`${gone.length === 1 ? gone[0] : count(gone.length, "proxy", "proxies")} removed${stayed ? `, ${stayed} in use stayed` : ""}`, gone.length ? () => void attempt(async () => { await invoke("restore_proxies"); await load(); }) : undefined);
});

// The steps of adding an account. These throw: the form shows the reason next to the field.
export const setApi = async (id: string, hash: string) => { await invoke("set_api", { id, hash }); await load(); };
export const addStrings = (text: string, route: Route) => invoke<{ added: string[]; left_out: [number, string][] }>("add_strings", { text, route });
export const firstCheck = (ids: string[]) => invoke("check", { ids });
export const loginStart = (phone: string, route: Route) => invoke("login_start", { phone, route });
export const loginCode = (code: string) => invoke<{ id: string | null; hint: string }>("login_code", { code });
export const loginPassword = (password: string) => invoke<{ id: string | null; hint: string }>("login_password", { password });
export const loginCancel = () => void invoke("login_cancel").catch(() => {});
