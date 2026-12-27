import { Archive, At, Broadcast, ChatsCircle, Folder as FolderIcon, Robot, User, UsersThree } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { Hint, type RailItem, Shell } from "../shell";
import { useStore } from "../store";
import { ask, chatsOf, connect, hear, loud, useAccount, useChats } from "./data";
import { ChatList } from "./list";
import { Talk } from "./thread";
import { Viewer } from "./viewer";

const ICONS: Record<string, typeof FolderIcon> = { "👤": User, "👥": UsersThree, "📢": Broadcast, "🤖": Robot, "✅": ChatsCircle, "💬": ChatsCircle, "🔔": At, "📁": FolderIcon, "🗂": Archive };
const NONE = 0;
/** The folder each account was left in. */
const folders: Record<string, number> = {};

/** One account's chats: its folders on the rail, its list, and the open conversation. */
export function ChatsPage({ account, foot }: { account: string; foot: RailItem[] }) {
  const c = useAccount(account, (x) => x); const open = useChats((s) => s.open[account] ?? null);
  const [folder, setFolder] = useState(folders[account] ?? NONE); const [inside, setInside] = useState<string | null>(null);
  useEffect(() => { hear(); setFolder(folders[account] ?? NONE); setInside(null); if (chatsOf(account).state !== "ready") void connect(account); }, [account]);
  useEffect(() => { setInside(null); }, [open]);
  // Telegram Desktop shows the account as online while its window is in front, and only then.
  useEffect(() => {
    if (c.state !== "ready") return;
    const tell = () => void ask(account, { do: "online", on: document.hasFocus() }).catch(() => {});
    tell(); const t = setInterval(() => { if (document.hasFocus()) tell(); }, 180_000);
    addEventListener("focus", tell); addEventListener("blur", tell);
    return () => { clearInterval(t); removeEventListener("focus", tell); removeEventListener("blur", tell); void ask(account, { do: "online", on: false }).catch(() => {}); };
  }, [account, c.state]);
  const go = (id: number) => () => { folders[account] = id; setFolder(id); if (useStore.getState().panel?.type === "settings") useStore.getState().close(); };
  const items: RailItem[] = [{ id: "all", label: "All chats", icon: ChatsCircle, badge: loud(c), run: go(NONE) }, ...c.folders.map((f) => ({ id: `f${f.id}`, label: f.name, icon: ICONS[f.emoji ?? ""] ?? FolderIcon, badge: loud(c, f), quiet: true, run: go(f.id) })), ...foot];
  const current = c.folders.find((f) => f.id === folder);
  return <><Shell items={items} current={current ? `f${current.id}` : "all"}>
    <ChatList account={account} folder={current ?? null} inside={inside} onInside={setInside} />
    {open ? <Talk account={account} peer={open} onSearch={() => setInside(open)} /> : <Hint>{c.state === "ready" ? "Select a chat to start messaging" : c.state || "Connecting…"}</Hint>}
  </Shell><Viewer /></>;
}
