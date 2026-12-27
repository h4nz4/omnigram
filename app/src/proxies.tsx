import { ArrowsClockwise, CaretDown, CaretRight, GlobeHemisphereWest, Plus, Trash } from "@phosphor-icons/react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import * as real from "./real";
import { country, count, loads, num, type Proxy, readProxies, useStore } from "./store";
import { Button, IconButton, Page, Tick } from "./ui";

const FLAGS = import.meta.glob<string>("/node_modules/country-flag-icons/3x2/??.svg", { eager: true, query: "?no-inline", import: "default" });
export function Flag({ code }: { code?: string }) {
  const src = FLAGS[`/node_modules/country-flag-icons/3x2/${code}.svg`];
  return src ? <img className="flag" src={src} alt="" /> : <GlobeHemisphereWest className="flag" size={21} aria-hidden="true" />;
}
export const useLoads = () => { const accounts = useStore((s) => s.accounts); return useMemo(() => loads(accounts), [accounts]); };

const says = (p: Proxy) => (p.waiting ? "Testing" : p.ok ? `${p.ms} ms` : p.tested === false ? "Not tested yet" : "Not answering");
const dead = (p: Proxy) => !p.ok && !p.waiting && p.tested !== false;
const has = (q: string) => (p: Proxy) => `${p.name} ${p.host} ${country(p.country)}`.toLowerCase().includes(q.trim().toLowerCase());

const ROW = 46; // the height of .proxy-row
/** Rows that exist only while they are near the visible part, so a list of thousands stays quick. */
function Chunk({ rows, row }: { rows: Proxy[]; row(p: Proxy): ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    const watch = new IntersectionObserver((seen) => setNear(seen[seen.length - 1].isIntersecting), { root: box.current!.closest(".page-scroll, .panel-body"), rootMargin: "600px 0px" });
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  return <div ref={box} style={{ height: rows.length * ROW }}>{near && rows.map(row)}</div>;
}

/** Proxies under the country Telegram sees them in. A long list starts as a list of countries. */
function Countries({ list, load, all, first, row, tick }: { list: Proxy[]; load: Map<string, number>; all: boolean; first?: string; row(p: Proxy): ReactNode; tick?(code: string, rows: Proxy[]): ReactNode }) {
  const [turned, setTurned] = useState<Record<string, boolean>>({});
  const groups = useMemo(() => {
    const by = new Map<string, Proxy[]>();
    for (const p of list) { const code = p.country ?? ""; const rows = by.get(code); if (rows) rows.push(p); else by.set(code, [p]); }
    const rank = (code: string) => (code === "" ? 2 : code === first ? 0 : 1);
    return [...by].sort(([a, x], [b, y]) => rank(a) - rank(b) || y.length - x.length || country(a).localeCompare(country(b)));
  }, [list, first]);
  return groups.map(([code, rows]) => {
    const on = turned[code] ?? (all || groups.length === 1 || (!!first && code === first));
    const free = rows.filter((p) => p.ok && !load.get(p.name)).length;
    const bad = rows.filter(dead).length;
    return <section key={code}>
      <h2 className="country">{tick?.(code, rows)}<button type="button" aria-expanded={on} onClick={() => setTurned({ ...turned, [code]: !on })}><Flag code={code} /><b>{country(code)}</b><small>{rows.length}</small><span className="grow" />
        {!!bad && <small className="bad">{bad} not answering</small>}<small>{free ? `${free} free` : "None free"}</small><CaretDown size={13} weight="bold" /></button></h2>
      {on && <div className="card">{Array.from({ length: Math.ceil(rows.length / 40) }, (_, i) => <Chunk key={i} rows={rows.slice(i * 40, i * 40 + 40)} row={row} />)}</div>}
    </section>;
  });
}

const FILTERS: [string, string, (p: Proxy, load: Map<string, number>) => boolean][] = [
  ["all", "All", () => true], ["ok", "Working", (p) => p.ok], ["free", "Free", (p, load) => p.ok && !load.get(p.name)], ["bad", "Not answering", dead], ["new", "Not tested yet", (p) => p.tested === false && !p.waiting],
];

export function ProxiesPage() {
  const s = useStore();
  const live = s.sample === "real";
  const load = useLoads();
  const [text, setText] = useState("");
  const [adding, setAdding] = useState(!s.proxies.length);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("all");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const found = useMemo(() => readProxies(text, live ? [] : s.proxies), [text, live, s.proxies]);
  const shown = useMemo(() => s.proxies.filter((p) => FILTERS.find((f) => f[0] === only)![2](p, load) && has(q)(p)), [s.proxies, load, only, q]);
  const chosen = s.proxies.filter((p) => picked.has(p.name));
  const waiting = s.proxies.filter((p) => p.waiting).length;
  const every = !!shown.length && shown.every((p) => picked.has(p.name));
  const mark = (rows: Proxy[], on: boolean) => { const next = new Set(picked); for (const p of rows) if (on) next.add(p.name); else next.delete(p.name); setPicked(next); };

  const added = (n: number, known: number) => `${count(n, "proxy", "proxies")} added${known ? `, ${known} already here` : ""}`;
  const add = () => {
    if (live) real.addProxies(text, (fresh, known) => real.say(added(fresh.length, known.length))).catch((e) => real.say(String(e)));
    else s.act(added(found.added.length, 0), (x) => ({ proxies: [...x.proxies, ...found.added] }));
    setText(""); setAdding(false);
  };
  const test = (list: Proxy[]) => (live ? void real.testProxies(list.map((p) => p.name)) : s.act(list.length === 1 ? `${list[0].name}: ${says(list[0]).toLowerCase()}` : `${count(list.length, "proxy", "proxies")} tested`, () => ({}), false));
  const remove = (list: Proxy[]) => {
    const free = new Set(list.filter((p) => !load.get(p.name)).map((p) => p.name));
    setPicked(new Set());
    if (live) return void real.removeProxies(list.map((p) => p.name));
    s.act(`${count(free.size, "proxy", "proxies")} removed${free.size < list.length ? `, ${list.length - free.size} in use stayed` : ""}`, (x) => ({ proxies: x.proxies.filter((p) => !free.has(p.name)) }));
  };

  const row = (p: Proxy) => {
    const n = load.get(p.name) ?? 0;
    return <div className="proxy-row" key={p.name} data-picked={picked.has(p.name) || undefined}>
      <Tick label={`Choose ${p.name}`} on={picked.has(p.name)} onChange={(on) => mark([p], on)} /><b>{p.name}</b><span className="cell host">{p.host}</span><span className={`cell ${dead(p) ? "bad" : ""}`}>{says(p)}</span><span className="cell">{n ? count(n, "account") : p.ok ? "Free" : "Unused"}</span>
      <IconButton label={`Test ${p.name}`} disabled={p.waiting} onClick={() => test([p])}><ArrowsClockwise size={18} /></IconButton><IconButton label={n ? `${p.name} is in use` : `Remove ${p.name}`} disabled={!!n} onClick={() => remove([p])}><Trash size={18} /></IconButton></div>;
  };
  const bulk = !!chosen.length && <div className="bulk" role="toolbar" aria-label="Chosen proxies"><strong>{count(chosen.length, "proxy", "proxies")}</strong><Button onClick={() => { test(chosen); setPicked(new Set()); }}>Test</Button><Button kind="danger" disabled={chosen.every((p) => load.get(p.name))} onClick={() => remove(chosen)}>Remove</Button><Button onClick={() => setPicked(new Set())}>Cancel</Button></div>;
  return (
    <Page bulk={bulk} actions={<>{!!s.proxies.length && <Button disabled={!!waiting} onClick={() => test(s.proxies)}>{waiting ? `Testing, ${count(waiting, "proxy", "proxies")} to go` : "Test all"}</Button>}<Button kind="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setAdding(true)}>Add proxies</Button></>}>
      {(adding || !s.proxies.length) && <p className="lead">A proxy is another internet address. Telegram sees that address instead of yours. An account without one never connects unless you allow it.</p>}
      {adding && <div className="card adding"><label className="field">Paste your proxies, one per line<textarea autoFocus rows={6} spellCheck={false} placeholder={"host:port:user:password\nhost:port"} value={text} onChange={(e) => setText(e.target.value)} /><small>{!text.trim() ? live ? "Each one is tested right away, and Telegram says which country it is in." : "Nothing is checked yet. Use made-up ones." : `Found ${count(found.added.length, live ? "proxy" : "new proxy", live ? "proxies" : "new proxies")}${found.bad ? `, ${count(found.bad, "line", "lines")} not understood` : ""}. Logins stay hidden after this.`}</small></label>
        <div className="actions"><Button kind="primary" disabled={!found.added.length} onClick={add}>Add {found.added.length || ""}</Button><Button onClick={() => { setText(""); setAdding(false); }}>Cancel</Button></div></div>}
      {!!s.proxies.length && <>
        <div className="search wide"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by country, name or address" aria-label="Search proxies" /></div>
        <div className="chips">{FILTERS.map(([id, label, fits]) => { const n = s.proxies.filter((p) => fits(p, load)).length; return (id === "all" || n > 0 || id === only) && <button type="button" key={id} className="chip" aria-pressed={only === id} onClick={() => setOnly(id)}>{label}<span>{num(n)}</span></button>; })}
          <span className="grow" />{!!shown.length && <Button onClick={() => mark(shown, !every)}>{every ? "Choose none" : `Choose all ${num(shown.length)}`}</Button>}</div>
        <Countries list={shown} load={load} all={shown.length <= 30} row={row} tick={(code, rows) => { const on = rows.every((p) => picked.has(p.name)); return <Tick label={`Choose all in ${country(code)}`} on={on} onChange={() => mark(rows, !on)} />; }} />
        {!shown.length && <p className="none">No proxy matches</p>}</>}
    </Page>
  );
}

/** Which proxy an account goes through, as a field that opens the list. */
export function ProxyField({ name, onClick }: { name: string | null; onClick(): void }) {
  const p = useStore((s) => s.proxies.find((x) => x.name === name));
  return <button type="button" className="pick" onClick={onClick}><span className="pick-value flagged">{name ? <><Flag code={p?.country} />{name}{p?.country && `, ${country(p.country)}`}</> : "Your own address"}</span><CaretRight size={11} weight="bold" /></button>;
}

/** The list to choose one from: the country it is in now first, and the least used at the top of each. */
export function ProxyChooser({ value, onChoose }: { value: string | null; onChoose(name: string): void }) {
  const proxies = useStore((s) => s.proxies);
  const load = useLoads();
  const [q, setQ] = useState("");
  const list = useMemo(() => proxies.filter(has(q)).sort((a, b) => Number(b.ok) - Number(a.ok) || (load.get(a.name) ?? 0) - (load.get(b.name) ?? 0) || a.ms - b.ms), [proxies, load, q]);
  return <div className="chooser"><div className="search"><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by country, name or address" aria-label="Search proxies" /></div>
    <Countries list={list} load={load} all={list.length <= 30} first={proxies.find((p) => p.name === value)?.country} row={(p) => { const n = load.get(p.name) ?? 0; return (
      <button type="button" className="proxy-row" key={p.name} disabled={dead(p)} aria-current={p.name === value || undefined} onClick={() => onChoose(p.name)}><b>{p.name}</b><span className={`cell ${dead(p) ? "bad" : ""}`}>{says(p)}</span><span className="cell num">{p.name === value ? "Used now" : n ? count(n, "account") : p.ok ? "Free" : ""}</span></button>); }} />
    {!list.length && <p className="none">No proxy matches</p>}</div>;
}
