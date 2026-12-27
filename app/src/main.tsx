import "@fontsource-variable/open-sans";
import { CSPProvider } from "@base-ui/react/csp-provider";
import { Command } from "cmdk";
import { useEffect, useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Toaster } from "sonner";
import "sonner/dist/styles.css"; // the app's content security blocks the styles sonner adds by itself
import { chatsOf, openAccount, openChat } from "./chat/data";
import { Face } from "./chat/media";
import { Messenger } from "./messenger";
import "./styles.css";
import "./chat/chat.css";
import { start } from "./real";
import { useStore } from "./store";
import { TOOLS } from "./tools";
import { Avatar } from "./ui";

/** One entry for each thing to do, found by any of the old names it replaces. */
const THINGS = [...new Set(TOOLS.map((t) => t[2]))].map((now) => { const all = TOOLS.filter((t) => t[2] === now); return { now, olds: all.map((t) => t[1]), where: all[0][3], go: all[0][4] }; });

function Palette() {
  const s = useStore();
  const real = s.sample === "real";
  const [q, setQ] = useState("");
  useEffect(() => { if (!s.palette) setQ(""); }, [s.palette]);
  const run = (fn: () => void) => () => { s.setPalette(false); fn(); };
  return (
    <Command.Dialog open={s.palette} onOpenChange={s.setPalette} label="Search and commands" filter={(value, search) => (value.toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0)} className="palette" overlayClassName="palette-overlay">
      <Command.Input value={q} onValueChange={setQ} placeholder="Find an account, a chat or something to do" />
      <Command.List><Command.Empty>Nothing found</Command.Empty>
        <Command.Group heading="Do">{real && <><Command.Item onSelect={run(() => s.open({ type: "add" }))}>Add an account</Command.Item><Command.Item onSelect={run(() => s.go("proxies"))}>Proxies</Command.Item></>}{!real && THINGS.map(({ now, olds, where, go }) => { const old = q.length > 1 && !now.toLowerCase().includes(q.toLowerCase()) && olds.find((x) => x.toLowerCase().includes(q.toLowerCase())); return <Command.Item key={now} value={`${now} ${olds.join(" ")}`} onSelect={run(go)}><span>{now}</span><small>{old ? `${where} · was “${old}”` : where}</small></Command.Item>; })}
          {!real && <><Command.Item onSelect={run(() => s.open({ type: "running" }))}>What's running</Command.Item><Command.Item onSelect={run(() => s.open({ type: "settings", at: "pace" }))}>Sending pace</Command.Item><Command.Item onSelect={run(() => s.open({ type: "settings", at: "server" }))}>Your server</Command.Item></>}<Command.Item onSelect={run(() => s.open({ type: "settings" }))}>All settings</Command.Item><Command.Item onSelect={run(() => s.setTheme("dark"))}>Night look</Command.Item><Command.Item onSelect={run(() => s.setTheme("light"))}>Day look</Command.Item></Command.Group>
        {real && s.page.startsWith("chats:") && <Command.Group heading="Chats">{Object.values(chatsOf(s.page.slice(6)).dialogs).map((d) => { const p = chatsOf(s.page.slice(6)).peers[d.peer]; return p && <Command.Item key={d.peer} value={`${p.me ? "Saved Messages" : p.name} ${p.username ?? ""} ${d.peer}`} onSelect={run(() => openChat(s.page.slice(6), d.peer))}><Face account={s.page.slice(6)} id={d.peer} size={24} notes={p.me} />{p.me ? "Saved Messages" : p.name}</Command.Item>; })}</Command.Group>}
        <Command.Group heading="Chats">{s.chats.map((c) => <Command.Item key={c.id} value={`${c.name} ${c.id}`} onSelect={run(() => s.open({ type: "chat", id: c.id }))}><Avatar name={c.name} hue={c.hue} size={24} />{c.name}</Command.Item>)}</Command.Group>
        <Command.Group heading="Accounts">{s.accounts.map((a) => <Command.Item key={a.id} value={`${a.name} ${a.id}`} onSelect={run(() => (real && a.state !== "out" ? openAccount(a.id) : s.open({ type: "account", id: a.id })))}><Avatar name={a.name} hue={a.hue} size={24} />{a.name}</Command.Item>)}</Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}

function App() {
  const { theme, scale, tick, setPalette, close } = useStore();
  useEffect(() => { if (useStore.getState().sample === "real") void start(); }, []);
  useEffect(() => { const id = setInterval(tick, 2500); return () => clearInterval(id); }, [tick]);
  useEffect(() => {
    const dark = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => { document.documentElement.dataset.theme = theme === "system" ? (dark.matches ? "dark" : "light") : theme; };
    apply(); dark.addEventListener("change", apply); return () => dark.removeEventListener("change", apply);
  }, [theme]);
  useLayoutEffect(() => { document.documentElement.style.setProperty("--scale", scale); }, [scale]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(!useStore.getState().palette); } else if (e.key === "Escape" && !e.defaultPrevented && !useStore.getState().palette) close(); };
    addEventListener("keydown", key); return () => removeEventListener("keydown", key);
  }, [setPalette, close]);
  return <CSPProvider disableStyleElements><Messenger /><Palette /><Toaster position="bottom-center" offset={112} toastOptions={{ className: "toast" }} /></CSPProvider>;
}
createRoot(document.getElementById("root")!).render(<App />);
