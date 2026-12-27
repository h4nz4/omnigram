import { ArrowBendUpLeft, Check, Clock, File, Microphone, PaperPlaneRight, Paperclip, PencilSimple, Smiley, Trash, X } from "@phosphor-icons/react";
import { type ClipboardEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Button, IconButton } from "../ui";
import { ask, type Attached, attach, chatsOf, type Dialog, edit, type Info, join, measure, mute, muted, now, pasteFile, type Peer, pickFiles, saveDraft, say, sendAgain, sendFiles, sendText, size, span, src, tryTo, update, useAccount, useChats, type Way } from "./data";
import { Face } from "./media";
import { LONGEST } from "./round";
import { useMenu } from "./menu";
import { Quote } from "./message";
import { Pickers } from "./pickers";
import { parse, split, unparse } from "./text";

const tomorrow = (hour: number) => { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(hour, 0, 0, 0); return Math.floor(d.getTime() / 1000); };
const localTime = (t: number) => { const d = new Date(t * 1000); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };

/** The writing field, or what stands in its place where this account can't write. */
export function Composer({ account, peer, p, d, info }: { account: string; peer: string; p?: Peer; d?: Dialog; info?: Info }) {
  const empty = useAccount(account, (c) => c.threads[peer]?.start && !c.threads[peer].msgs.length);
  const bar = (text: string, run: () => void) => <footer className="write own-foot"><button type="button" onClick={run}>{text}</button></footer>;
  if (!p) return <footer className="write" />;
  if (p.shut) return <footer className="write own-foot"><span className="muted">This account can't see this chat any more</span></footer>;
  if (info?.blocked) return bar("Unblock", () => void tryTo(async () => { await ask(account, { do: "block", peer, on: false }); update(account, peer, { blocked: false }); }));
  if (p.left && peer[0] === "c" && !p.post) return bar(p.asks ? "Ask to join" : p.kind === "channel" ? "Join the channel" : "Join the group", () => void join(account, peer));
  if (p.kind === "bot" && empty) return bar("Start", () => void sendText(account, peer, "/start", []));
  if (!p.post) return p.kind === "channel" ? bar(muted(d) ? "Unmute" : "Mute", () => mute(account, peer, muted(d) ? 0 : Infinity)) : <footer className="write own-foot"><span className="muted">{p.left ? "This account isn't in the group any more" : "Only admins can write here"}</span></footer>;
  return <Field account={account} peer={peer} p={p} d={d} info={info} />;
}

type Tip = { key: string; label: string; note?: string; id?: string; put: string };
function Field({ account, peer, p, d, info }: { account: string; peer: string; p: Peer; d?: Dialog; info?: Info }) {
  const at = account + peer;
  const [text, setText] = useState(() => (d?.draft ? unparse(d.draft.text, d.draft.marks) : "")); const [plain, setPlain] = useState(false);
  const [pickers, setPickers] = useState(false); const [later, setLater] = useState(""); const [tips, setTips] = useState<Tip[]>([]); const [tip, setTip] = useState(0);
  const reply = useChats((s) => s.reply[at]); const editing = useChats((s) => s.edit[at]); const files = useChats((s) => s.files);
  const field = useRef<HTMLTextAreaElement>(null); const typed = useRef(0); const latest = useRef(text); latest.current = text; const isEdit = useRef(false); const kept = useRef("");
  const set = (files: Attached[]) => useChats.setState({ files });
  useEffect(() => { field.current?.focus({ preventScroll: true }); return () => { if (!isEdit.current) { const { text: t, marks } = parse(latest.current); saveDraft(account, peer, t, marks); } }; }, []);
  useEffect(() => { // so that closing the app loses nothing
    if (isEdit.current || editing) return;
    const t = setTimeout(() => { const { text: x, marks } = parse(text); saveDraft(account, peer, x, marks); }, 2000); return () => clearTimeout(t);
  }, [text]);
  useEffect(() => { // editing borrows the field, and gives back what was being written
    if (editing) { if (!isEdit.current) kept.current = latest.current; isEdit.current = true; setText(unparse(editing.text, editing.marks)); } else if (isEdit.current) { isEdit.current = false; setText(kept.current); }
  }, [editing?.id]);
  const circles = files.length > 0 && files.every((f) => f.round);
  const stop = () => useChats.setState((s) => ({ reply: { ...s.reply, [at]: null }, edit: { ...s.edit, [at]: null } }));

  /** Puts something in at the cursor, or around what is selected. The browser's own way, so Ctrl Z works. */
  const insert = (a: string, b = "") => { const el = field.current!; el.focus(); const [x, y] = [el.selectionStart, el.selectionEnd]; const inside = el.value.slice(x, y); document.execCommand("insertText", false, a + inside + b); if (b) el.setSelectionRange(x + a.length, x + a.length + inside.length); };
  const word = (value: string, to: number) => value.slice(0, to).match(/(?:^|\s)([@/][\w]*)$/)?.[1];
  const change = (value: string) => {
    setText(value); setTip(0);
    if (value && !editing && !p.me && p.kind !== "channel" && now() - typed.current > 5) { typed.current = now(); void ask(account, { do: "typing", peer, on: true }).catch(() => {}); }
    const w = word(value, field.current?.selectionStart ?? value.length);
    if (w?.[0] === "/" && info?.commands?.length) setTips(info.commands.filter((c) => c.name.startsWith(w.slice(1).toLowerCase())).slice(0, 8).map((c) => ({ key: c.name, label: `/${c.name}`, note: c.text, put: `/${c.name}` })));
    else if (w?.[0] === "@" && p.kind === "group") void ask<{ members: { id: string }[] }>(account, { do: "members", peer, q: w.slice(1), skip: 0 }).then(({ members }) => {
      const { peers } = chatsOf(account); const q = w.slice(1).toLowerCase();
      setTips(members.map((m) => peers[m.id]).filter((x) => x && !x.me && `${x.name} ${x.username ?? ""}`.toLowerCase().includes(q)).slice(0, 8).map((x) => ({ key: x.id, id: x.id, label: x.name, note: x.username && `@${x.username}`, put: x.username ? `@${x.username} ` : `[${(x.first || x.name).replace(/[[\]]/g, "")}](${x.id}) ` })));
    }).catch(() => setTips([]));
    else setTips([]);
  };
  const take = (t: Tip) => { const el = field.current!; const to = el.selectionStart; const w = word(el.value, to) ?? ""; el.setSelectionRange(to - w.length, to); setTips([]); if (t.put[0] === "/") { setText(""); void sendText(account, peer, t.put, []); } else insert(t.put); };

  const send = async (way: Way = {}) => {
    const { text: t, marks } = parse(text);
    if (editing) { if (!t && !editing.media) return say("To remove the message, delete it"); if (await edit(account, editing, t, marks)) stop(); return; }
    if (!t && !files.length) return;
    setText(""); setTips([]); setLater("");
    if (circles) { set([]); for (const f of files) await sendFiles(account, peer, [f], false, "", [], way); if (!t) return; }
    else if (files.length) { set([]); const long = t.length > 1024; void sendFiles(account, peer, files, plain, long ? "" : t, long ? [] : marks, way); if (!long) return; }
    for (const part of split(t, marks)) await sendText(account, peer, part.text, part.marks, way);
  };
  const key = (e: KeyboardEvent) => {
    if (e.nativeEvent.isComposing) return;
    if (tips.length) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); return setTip((tip + (e.key === "ArrowDown" ? 1 : -1) + tips.length) % tips.length); }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); return take(tips[tip]); }
      if (e.key === "Escape") { e.preventDefault(); return setTips([]); }
    }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); }
    else if (e.key === "Escape" && (pickers || later || editing || reply || files.length)) { e.preventDefault(); if (pickers) setPickers(false); else if (later) setLater(""); else if (editing || reply) stop(); else set([]); }
    else if (e.key === "ArrowUp" && !text && !files.length) { const m = chatsOf(account).threads[peer]?.msgs.findLast((x) => x.out && x.id > 0 && x.text && !x.fwd && !x.action); if (m && (p.me || p.kind === "channel" || now() - m.date < 48 * 3600)) { e.preventDefault(); useChats.setState((s) => ({ edit: { ...s.edit, [at]: m } })); } }
    else if (e.ctrlKey || e.metaKey) { const sign = { b: "**", i: "__", ...(e.shiftKey ? { x: "~~", m: "`", p: "||" } : {}) }[e.key.toLowerCase()]; if (sign) { e.preventDefault(); insert(sign, sign); } }
  };
  const paste = (e: ClipboardEvent) => {
    const list = [...e.clipboardData.files]; if (!list.length || editing) return;
    e.preventDefault();
    void tryTo(async () => attach(await Promise.all(list.map(async (f, i) => { if (f.size > 200 << 20) throw "This file is too large to paste. Use the paper clip instead."; return pasteFile(f.name && f.name !== "image.png" ? f.name.replace(/[^\x20-\x7e]/g, "_") : `picture ${i + 1}.png`, await f.arrayBuffer()); }))));
  };
  const menu = useMenu((el) => (el.closest(".send") && !editing && (text.trim() || files.length) ? [{ label: "Send without a sound", run: () => void send({ silent: true }) }, { label: "Send in an hour", icon: <Clock size={18} />, run: () => void send({ at: Math.floor(now() + 3600) }) }, { label: "Send tomorrow at 9:00", icon: <Clock size={18} />, run: () => void send({ at: tomorrow(9) }) }, { label: "Choose a time", icon: <Clock size={18} />, run: () => setLater(localTime(now() + 7200)) }] : null));
  const videos = files.length > 0 && files.every((f) => f.w && f.mime.startsWith("video/"));
  const looks = !circles && files.length > 0 && files.every((f) => /^(image\/(jpeg|png|webp)|video\/)/.test(f.mime));
  return <div className="compose" {...menu.bind}>{menu.node}
    {!!tips.length && <div className="tips" role="listbox">{tips.map((t, i) => <button type="button" role="option" aria-selected={i === tip} key={t.key} onPointerDown={(e) => { e.preventDefault(); take(t); }}>{t.id && <Face account={account} id={t.id} size={28} />}<b>{t.label}</b><small className="cut">{t.note}</small></button>)}</div>}
    {pickers && <Pickers account={account} onEmoji={(e) => insert(e)} onMedia={(m) => { setPickers(false); void sendAgain(account, peer, m); }} />}
    {(editing || reply) && <div className="above">{editing ? <PencilSimple size={22} /> : <ArrowBendUpLeft size={22} />}<Quote account={account} peer={peer} id={(editing ?? reply)!.id} title={editing ? "Edit the message" : undefined} onClick={() => useChats.setState((s) => ({ jump: { peer, id: (editing ?? reply)!.id, n: (s.jump?.n ?? 0) + 1e6 } }))} /><IconButton label="Cancel" onClick={stop}><X size={20} /></IconButton></div>}
    {later && <form className="above" onSubmit={(e) => { e.preventDefault(); const t = Math.floor(new Date(later).getTime() / 1000); if (!(t > now() + 10)) return say("Choose a time in the future"); void send({ at: t }); }}><Clock size={22} /><input type="datetime-local" aria-label="When to send it" value={later} min={localTime(now())} onChange={(e) => setLater(e.target.value)} /><Button kind="primary" type="submit">Send then</Button><IconButton label="Cancel" onClick={() => setLater("")}><X size={20} /></IconButton></form>}
    {!!files.length && !editing && <div className="tray"><div className="tray-files">{files.map((f) => <figure key={f.file} title={f.name} data-round={circles || undefined}>{f.w && !plain ? f.mime.startsWith("video/") ? <video src={src("outbox", f.file)} muted preload="metadata" /> : <img src={src("outbox", f.file)} alt="" className={f.spoiler ? "blurred" : ""} /> : <span className="tray-file"><File size={22} weight="fill" /><small className="cut">{f.name}</small></span>}
      <button type="button" aria-label={`Remove ${f.name}`} onClick={() => set(files.filter((x) => x !== f))}><X size={12} weight="bold" /></button></figure>)}</div>
      <div className="tray-foot"><small>{files.length === 1 ? files[0].name : `${files.length} files`}, {size(files.reduce((n, f) => n + f.size, 0))}</small>{videos && <label><input type="checkbox" checked={circles} onChange={(e) => { setPlain(false); set(files.map((f) => ({ ...f, round: e.target.checked }))); }} />Send as a round video message{files.some((f) => (f.dur ?? 0) > LONGEST) && ", only the first minute"}</label>}{looks && <label><input type="checkbox" checked={plain} onChange={(e) => setPlain(e.target.checked)} />Send uncompressed, as files</label>}{looks && !plain && <label><input type="checkbox" checked={files.every((f) => f.spoiler)} onChange={(e) => set(files.map((f) => ({ ...f, spoiler: e.target.checked })))} />Hide behind a blur</label>}</div></div>}
    <footer className="write"><Recorder account={account} peer={peer} idle={!text.trim() && !files.length && !editing} onSend={() => void send()} editing={!!editing}>
      <IconButton label="Attach files (Ctrl O)" disabled={!!editing} onClick={pickFiles}><Paperclip size={23} /></IconButton>
      <textarea ref={field} rows={1} value={text} placeholder={files.length && !circles ? "Add a caption" : p.kind === "channel" ? "Write to all subscribers" : "Write a message"} aria-label="Message" onChange={(e) => change(e.target.value)} onKeyDown={key} onPaste={paste} onFocus={() => setPickers(false)} />
      <IconButton label="Emoji, stickers and GIFs" aria-pressed={pickers} onClick={() => setPickers(!pickers)}><Smiley size={24} /></IconButton></Recorder></footer>
  </div>;
}

const KINDS: [string, string][] = [["audio/ogg;codecs=opus", "voice.ogg"], ["audio/mp4;codecs=mp4a.40.2", "voice.m4a"], ["audio/mp4", "voice.m4a"]];
/** How loud a recording is along the way: a hundred steps from 0 to 31. */
async function shape(bytes: ArrayBuffer) {
  try {
    const a = (await new OfflineAudioContext(1, 1, 16000).decodeAudioData(bytes)).getChannelData(0); const n = Math.max(1, Math.floor(a.length / 100));
    const peaks = Array.from({ length: 100 }, (_, i) => a.subarray(i * n, (i + 1) * n).reduce((m, x) => Math.max(m, Math.abs(x)), 0)); const top = Math.max(...peaks, 0.01);
    return peaks.map((p) => Math.round((p / top) * 31));
  } catch { return []; }
}
/** The round button: sends what is written, or records a voice message when nothing is. */
function Recorder({ account, peer, idle, editing, onSend, children }: { account: string; peer: string; idle: boolean; editing: boolean; onSend(): void; children: React.ReactNode }) {
  const rec = useRef<{ r: MediaRecorder; start: number; keep: boolean; name: string } | null>(null); const [on, setOn] = useState(0); const [, tick] = useState(0);
  useEffect(() => { if (!on) return; const t = setInterval(() => tick((n) => n + 1), 200); return () => clearInterval(t); }, [on]);
  useEffect(() => () => { if (rec.current) { rec.current.keep = false; rec.current.r.stop(); } }, []);
  const start = async () => {
    const kind = KINDS.find(([k]) => MediaRecorder.isTypeSupported(k)); if (!kind) return say("Voice messages can't be recorded on this computer");
    let stream: MediaStream; try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { return say("Omnigram can't use the microphone. Allow it in the system's privacy settings."); }
    const r = new MediaRecorder(stream, { mimeType: kind[0], audioBitsPerSecond: 32000 }); const parts: Blob[] = [];
    const now_ = { r, start: Date.now(), keep: false, name: kind[1] }; rec.current = now_;
    r.ondataavailable = (e) => parts.push(e.data);
    r.onstop = () => { for (const t of stream.getTracks()) t.stop(); const dur = (Date.now() - now_.start) / 1000; rec.current = null; setOn(0); if (now_.keep && dur > 0.7) void tryTo(async () => { const bytes = await new Blob(parts).arrayBuffer(); const bars = await shape(bytes.slice(0)); const f = await measure(await pasteFile(now_.name, bytes)); await sendFiles(account, peer, [{ ...f, dur: f.dur || dur, voice: true, bars }], false, "", []); }); };
    r.start(); setOn(now_.start); if (chatsOf(account).me !== peer) void ask(account, { do: "typing", peer, on: true }).catch(() => {});
  };
  const end = (keep: boolean) => { if (rec.current) { rec.current.keep = keep; rec.current.r.stop(); } };
  if (on) return <><IconButton label="Throw it away" onClick={() => end(false)}><Trash size={22} /></IconButton><span className="recording"><i />Recording {span((Date.now() - on) / 1000)}</span><IconButton label="Send the voice message" className="icon-button send-on" autoFocus onClick={() => end(true)}><PaperPlaneRight size={24} weight="fill" /></IconButton></>;
  return <>{children}{idle ? <IconButton label="Record a voice message" onClick={start}><Microphone size={23} /></IconButton> : <span className="send"><button type="button" className="icon-button send-on" aria-label={editing ? "Save" : "Send"} title={editing ? "Save" : "Send. Right-click for later or without a sound"} onClick={onSend}>{editing ? <Check size={24} weight="bold" /> : <PaperPlaneRight size={24} weight="fill" />}</button></span>}</>;
}
