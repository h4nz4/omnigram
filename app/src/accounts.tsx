import { Flame, Megaphone, Plus, Sparkle } from "@phosphor-icons/react";
import { openAccount } from "./chat/data";
import { useMemo, useState } from "react";
import { BulkBar } from "./panels";
import { Flag } from "./proxies";
import * as real from "./real";
import { type Account, AI, count, country, groups, useStore } from "./store";
import { Avatar, Button, Page, State, Tick } from "./ui";

const FILTERS: [string, string, (a: Account) => boolean][] = [
  ["all", "All", () => true], ["bad", "Not working", (a) => a.state === "out" || a.state === "proxy" || a.state === "limited"], ["warm", "Warm-up", (a) => !!a.warm], ["auto", "AI answers", (a) => a.ai === "auto"], ["rest", "Resting", (a) => a.state === "rest"],
];

/** Every account at a glance: what state it is in and what runs on it. Tick several to change them together. */
export function AccountsPage() {
  const s = useStore();
  const live = s.sample === "real";
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("all");
  const where = useMemo(() => new Map(s.proxies.map((p) => [p.name, p.country])), [s.proxies]);
  const shown = s.accounts.filter((a) => FILTERS.find((f) => f[0] === only)![2](a) && `${a.name} ${a.handle} ${a.group} ${a.proxy} ${a.proxy ? country(where.get(a.proxy)) : ""}`.toLowerCase().includes(q.toLowerCase()));
  const toggle = (id: string) => s.pick(s.picked.includes(id) ? s.picked.filter((x) => x !== id) : [...s.picked, id]);
  return (
    <Page bulk={<BulkBar />} actions={<><Button disabled={s.accounts.some((a) => a.state === "busy")} onClick={() => (live ? real.check(s.accounts.map((a) => a.id)) : s.act(`All ${count(s.accounts.length, "account")} checked`, () => ({}), false))}>Check all</Button><Button kind="primary" icon={<Plus size={16} weight="bold" />} onClick={() => s.open({ type: "add" })}>Add account</Button></>}>
      <div className="search wide"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search accounts" aria-label="Search accounts" /></div>
      <div className="chips">{FILTERS.map(([id, label, test]) => { const n = s.accounts.filter(test).length; return (id === "all" || n > 0 || id === only) && <button type="button" key={id} className="chip" aria-pressed={only === id} onClick={() => setOnly(id)}>{label}<span>{n}</span></button>; })}</div>
      {groups(shown).map((g) => { const rows = shown.filter((a) => a.group === g); const every = rows.every((a) => s.picked.includes(a.id)); return (
        <section key={g}><h2 className="section"><Tick label={`Choose all in ${g}`} on={every} onChange={() => s.pick(every ? s.picked.filter((id) => !rows.some((a) => a.id === id)) : [...new Set([...s.picked, ...rows.map((a) => a.id)])])} />{g}<small>{rows.length}</small></h2>
          <div className="card list">{rows.map((a) => { const casts = s.broadcasts.filter((b) => b.accountId === a.id && b.state === "running").length; return (
            <div className="account-row" key={a.id} onDoubleClick={() => { if (s.sample === "real" && a.state !== "out") openAccount(a.id); }} data-picked={s.picked.includes(a.id) || undefined} aria-current={(s.panel?.type === "account" && s.panel.id === a.id) || undefined}>
              <Tick label={`Choose ${a.name}`} on={s.picked.includes(a.id)} onChange={() => toggle(a.id)} />
              <button type="button" onClick={() => s.open({ type: "account", id: a.id })}><Avatar name={a.name} hue={a.hue} size={40} /><span className="need-text"><b>{a.name}</b><span>{a.handle ? `@${a.handle}` : a.phone}</span></span>
                <State state={a.state} />
                <span className="does">{!!casts && <span><Megaphone size={14} weight="fill" />Broadcast</span>}{a.ai !== "off" && <span><Sparkle size={14} weight="fill" />AI {AI[a.ai].toLowerCase()}</span>}{a.warm && <span><Flame size={14} weight="fill" />Day {a.warm.day} of {a.warm.of}</span>}</span>
                <span className="cell flagged" title={a.proxy ? country(where.get(a.proxy)) : undefined}>{a.proxy ? <><Flag code={where.get(a.proxy)} />{a.proxy}</> : "Your own address"}</span><span className="cell num">{!live && `${a.used} of ${a.limit} today`}</span></button></div>); })}</div></section>); })}
      {!shown.length && <p className="none">No account matches</p>}
    </Page>
  );
}
