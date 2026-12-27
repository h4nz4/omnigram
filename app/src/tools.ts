import { toast } from "sonner";
import type { AccountPage, ChannelPage, Panel, SettingsPage } from "./store";
import { useStore } from "./store";

const s = () => useStore.getState();
const open = (panel: Panel) => () => s().open(panel);
const settings = (at: SettingsPage) => open({ type: "settings", at });
/** The account whose panel is open, else the first one that works. */
const account = (at?: AccountPage) => () => {
  const now = s().panel;
  const id = now?.type === "account" ? now.id : (s().accounts.find((a) => a.state === "ok") ?? s().accounts[0])?.id;
  if (!id) return s().open({ type: "add" });
  s().go("accounts"); s().open({ type: "account", id, at });
};
const channel = (at: ChannelPage, kind?: "group") => () => {
  const now = s().panel;
  const fits = s().channels.filter((c) => !kind || c.kind === kind);
  const c = fits.find((x) => now?.type === "channel" && x.id === now.id) ?? (at === "asks" ? fits.find((x) => x.asks.length) : undefined) ?? fits[0];
  if (!c) return s().open({ type: "newchannel" });
  s().go("channels"); s().open({ type: "channel", id: c.id, at });
};
const go = (page: string) => () => s().go(page);
/** For what lives inside a chat: open one and say where to press. */
const inChat = (hint: string) => () => {
  s().go("all");
  const c = s().chats[0];
  if (c) s().open({ type: "chat", id: c.id });
  toast(hint, { id: "done", action: undefined });
};
const search = () => { s().go("all"); setTimeout(() => document.querySelector<HTMLInputElement>(".listcol .search input")?.focus(), 100); };

/** Every tool of today's app: its id there, its old name, what it is called now, where it lives, and how to get there. Search finds it by either name. */
export const TOOLS: [id: string, old: string, now: string, where: string, run: () => void][] = [
  ["import_sessions", "Import sessions", "Add an account", "Accounts", open({ type: "add" })],
  ["import_tdata", "Import tdata", "Add an account", "Accounts", open({ type: "add" })],
  ["paste_strings", "Paste session strings", "Add an account", "Accounts", open({ type: "add" })],
  ["login_phone", "Log in with number", "Add an account", "Accounts", open({ type: "add" })],
  ["check_selected", "Check selected", "Check now", "Account, Login and safety", account("safety")],
  ["check_all", "Check all", "Check all", "Accounts", go("accounts")],
  ["export", "Export selected", "Save session file", "Account, Login and safety", account("safety")],
  ["copy_strings", "Copy session strings", "Copy session string", "Account, Login and safety", account("safety")],
  ["spam_check", "Spam checker", "Check now", "Account, Login and safety", account("safety")],
  ["backup", "Session backups", "Backup", "Settings", settings("backup")],
  ["restore", "Restore sessions", "Backup", "Settings", settings("backup")],
  ["dashboard", "Statistics", "Accounts by status", "Accounts, the filters", go("accounts")],
  ["account_stats", "Account statistics", "Account", "Account", account()],
  ["remote_bot", "Remote control (bot)", "Status on your phone", "Settings", settings("phone")],
  ["account_actions", "Account actions", "Account", "Account", account()],
  ["chats", "Chats", "All chats", "Sidebar", go("all")],
  ["ai_settings", "Account AI settings", "AI answers", "Settings and each account", settings("ai")],
  ["broadcast", "Broadcast", "New broadcast", "Broadcasts", open({ type: "compose" })],
  ["runs", "Runs", "Broadcasts", "Sidebar", go("casts")],
  ["opt_out", "Opt-out list", "Opt-out list", "Settings", settings("out")],
  ["templates", "Templates", "Saved texts", "Settings and New broadcast", settings("texts")],
  ["scheduler", "Scheduler", "Send later", "Calendar next to Send", inChat("Write a message, then press the calendar next to Send")],
  ["auto_post", "Auto-posting", "Planned posts", "Channel", channel("posts")],
  ["auto_watch", "Auto-comments & reactions", "Reactions and comments", "Channel", channel("react")],
  ["comment_now", "Comment on latest posts", "Reactions and comments", "Channel", channel("react")],
  ["moderator", "Channel moderator", "Blocked words", "Group", channel("words", "group")],
  ["parser", "Parser", "Members", "Channel", channel("members")],
  ["word_monitor", "Word monitoring", "Word alerts", "Account", account("auto")],
  ["dm_funnel", "DM funnel", "Series for new people", "New broadcast", open({ type: "compose", who: "new" })],
  ["drip_funnel", "Drip funnel", "Follow-ups", "New broadcast", open({ type: "compose", series: true })],
  ["channel_search", "Channel search", "Search", "Search above the chats", search],
  ["number_checker", "Number checker", "Who uses Telegram?", "Search above the chats", open({ type: "numbers" })],
  ["chat_dump", "Chat dumper", "Save as a file", "Chat menu, Channel", inChat("Press the three dots at the top of a chat")],
  ["inviter", "Inviter", "Invite people", "Channel", channel("invite")],
  ["subscription", "Subscription", "Join a channel or group", "Accounts, tick several", open({ type: "join" })],
  ["mass_join", "Mass joining", "Join a channel or group", "Accounts, tick several", open({ type: "join" })],
  ["join_requests", "Join requests", "Join requests", "Channel", channel("asks")],
  ["boost", "Boosting", "Boosts", "Channel", channel("boost")],
  ["story_views", "Mass story viewing", "Look at stories", "Account, What warm-up does", account("warm")],
  ["forwarder", "Forwarder", "Copy posts", "Channel", channel("copy")],
  ["cloner", "Chat / channel cloner", "New channel with these posts", "Channels", open({ type: "newchannel" })],
  ["chat_create", "Chat creator", "New channel or group", "Channels", open({ type: "newchannel" })],
  ["auto_reply", "AI autopilot", "AI answers", "Settings and each account", settings("ai")],
  ["link_first_dm", "Link on first DM", "Greeting", "Account", account("auto")],
  ["reporter", "Reporter", "Report", "Chat menu", inChat("Press the three dots at the top of a chat")],
  ["warmup", "Account warm-up", "Warm-up", "Account", account("warm")],
  ["dialogues", "Dialogues", "Chat with another account", "Account, What warm-up does", account("warm")],
  ["online_keeper", "Online keeper", "Show as online", "Account, What warm-up does", account("warm")],
  ["twofa", "2FA manager", "Second password", "Account, Login and safety", account("safety")],
  ["sessions_access", "Sessions & access", "Where it's logged in", "Account, Login and safety", account("safety")],
  ["stars", "Stars & gifts", "Stars", "Account", account()],
  ["randomizer", "Randomizer", "Change names", "Accounts, tick several", () => { s().go("accounts"); s().open({ type: "names" }); }],
  ["profiles", "Profiles", "Profile", "Account", account("profile")],
  ["proxy_manager", "Proxies", "Proxies", "Accounts", go("proxies")],
  ["proxy_check", "Check proxy", "Proxies, Test", "Accounts", go("proxies")],
  ["sort_status", "Sort by status", "Accounts by status", "Accounts, the filters", go("accounts")],
  ["chat_cleanup", "Chat cleanup", "Old chats", "Account", account("tidy")],
];
