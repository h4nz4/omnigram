import { BookmarkSimple, DownloadSimple, File, MapPin, Pause, Play, X } from "@phosphor-icons/react";
import { memo, type ReactNode, useEffect, useRef, useState } from "react";
import { Avatar, peer } from "../ui";
import { ask, cancel, heard, hue, type Media, type Msg, openChat, saveFile, size, span, src, useAccount, useChats } from "./data";

/** True once it has come near the window: nothing is loaded for what nobody scrolls to. */
export function useNear<T extends Element>() {
  const ref = useRef<T>(null);
  const [near, setNear] = useState(false);
  useEffect(() => { const el = ref.current; if (!el) return; const o = new IntersectionObserver(([e]) => setNear(e.isIntersecting), { rootMargin: "300px" }); o.observe(el); return () => o.disconnect(); }, []);
  return [ref, near] as const;
}

/** Someone's picture. `notes`: the account's own chat, which Telegram shows as a bookmark. */
export function Face({ account, id, size: px = 46, name = "", notes }: { account: string; id: string; size?: number; name?: string; notes?: boolean }) {
  const p = useAccount(account, (c) => c.peers[id]);
  const [bad, setBad] = useState(false);
  if (notes) return <span className="avatar own notes" style={{ width: px, height: px }}><BookmarkSimple size={px * 0.46} weight="fill" /></span>;
  if (!p?.photo || bad) return <Avatar name={p?.name ?? name} hue={hue(id)} size={px} />;
  return <span className={`avatar face ${peer(hue(id))}`} style={{ width: px, height: px, backgroundImage: p.thumb && `url(${p.thumb})` }}><img src={src(account, p.photo)} alt="" loading="lazy" draggable={false} onError={() => setBad(true)} /></span>;
}

const lotties = new Map<string, Promise<unknown>>();
/** Telegram's animated stickers: packed Lottie files. */
function Animated({ url }: { url: string }) {
  const [ref, near] = useNear<HTMLSpanElement>();
  useEffect(() => {
    if (!near) return;
    let stop = () => {}; let gone = false;
    void (async () => {
      let data = lotties.get(url);
      if (!data) { data = fetch(url).then((r) => new Response(r.body!.pipeThrough(new DecompressionStream("gzip"))).json()); lotties.set(url, data); data.catch(() => lotties.delete(url)); if (lotties.size > 200) lotties.delete(lotties.keys().next().value!); }
      const [{ default: lottie }, animationData] = await Promise.all([import("lottie-web/build/player/lottie_light_canvas"), data]);
      if (gone || !ref.current) return;
      const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      const a = lottie.loadAnimation({ container: ref.current, renderer: "canvas", loop: !still, autoplay: !still, animationData: structuredClone(animationData) });
      if (still) a.goToAndStop(0, true);
      stop = () => a.destroy();
    })().catch((e) => console.warn("sticker", e));
    return () => { gone = true; stop(); };
  }, [near, url]);
  return <span ref={ref} className="fill" />;
}
/** Any sticker or custom emoji: still, animated or a small video. */
export function Sticker({ account, m, px = 200 }: { account: string; m: Media; px?: number }) {
  const [w, h] = [m.w || 512, m.h || 512]; const k = px / Math.max(w, h);
  const url = src(account, m.file!);
  return <span className={`sticker ${m.mono ? "mono" : ""}`} style={{ width: w * k, height: h * k }} role="img" aria-label={m.emoji ? `Sticker ${m.emoji}` : "Sticker"}>
    {m.mime === "application/x-tgsticker" ? <Animated url={url} /> : m.mime === "video/webm" ? <Loop url={url} /> : <img src={url} alt="" loading="lazy" draggable={false} />}</span>;
}
/** A video without sound that plays while it is on the screen. */
function Loop({ url, poster }: { url: string; poster?: string }) {
  const [ref, near] = useNear<HTMLVideoElement>();
  useEffect(() => { const v = ref.current; if (!v) return; if (near && !matchMedia("(prefers-reduced-motion: reduce)").matches) void v.play().catch(() => {}); else v.pause(); }, [near]);
  return <video ref={ref} className="fill" src={near ? url : undefined} poster={poster} muted loop playsInline preload="none" />;
}

const emojis: Record<string, Media | null> = {};
let asked: { account: string; ids: Set<string>; done: Promise<void> } | null = null;
/** Custom emoji come as numbers. Those that turn up together are asked for together. */
export function CustomEmoji({ account, id, alt, px = 20 }: { account: string; id: string; alt: string; px?: number }) {
  const [m, setM] = useState(emojis[id]);
  useEffect(() => {
    if (m !== undefined) return;
    if (!asked || asked.account !== account || asked.ids.size > 90) { const batch = { account, ids: new Set<string>(), done: Promise.resolve() }; batch.done = new Promise<void>((r) => setTimeout(r, 60)).then(async () => { if (asked === batch) asked = null; const list = await ask<Media[]>(account, { do: "emoji", ids: [...batch.ids] }).catch(() => []); for (const x of list) emojis[x.file!.slice(1)] = x; for (const x of batch.ids) emojis[x] ??= null; }); asked = batch; }
    asked.ids.add(id);
    let gone = false; void asked.done.then(() => { if (!gone) setM(emojis[id]); });
    return () => { gone = true; };
  }, [id]);
  return m ? <span className="custom"><Sticker account={account} m={m} px={px} /></span> : <>{alt}</>;
}

/** How large a picture is shown: Telegram Desktop's limits. */
function fit(m: Media, most = 420, tall = 430) {
  const [w, h] = [m.w || 320, m.h || 320]; const k = Math.min(1, most / w, tall / h);
  return { width: Math.max(100, Math.round(w * k)), aspectRatio: `${Math.max(w, 1)} / ${Math.max(h, 1)}`, minHeight: 60 };
}
export function Progress({ account, job }: { account: string; job: string }) {
  const at = useAccount(account, (c) => c.progress[job] ?? 0);
  return <button type="button" className="ring" aria-label="Cancel" title="Cancel" style={{ "--at": `${Math.max(4, at * 100)}%` } as React.CSSProperties} onClick={(e) => { e.stopPropagation(); cancel(account, job); }}><X size={18} weight="bold" /></button>;
}

/** A photo, a video or a GIF. In an album the grid gives it its size. */
export const Picture = memo(function Picture({ account, m, x, cell }: { account: string; m: Msg; x: Media; cell?: React.CSSProperties }) {
  const [shown, setShown] = useState(!x.spoiler);
  const [failed, setFailed] = useState(false);
  const mine = m.id < 0; const from = mine ? "outbox" : account;
  const still = x.type === "photo" ? x.file : x.cover;
  const open = () => { if (!shown) return setShown(true); if (!mine && x.type !== "gif") useChats.setState({ view: { account, peer: m.peer, id: m.id } }); };
  return <button type="button" className={`picture ${shown ? "" : "hidden"}`} style={{ ...(cell ?? fit(x)), backgroundImage: x.thumb && `url(${x.thumb})` }} onClick={open} aria-label={!shown ? "Show the hidden picture" : x.type === "photo" ? "Open the photo" : x.type === "gif" ? "GIF" : "Play the video"}>
    {x.type === "gif" ? <Loop url={src(from, x.file!)} poster={x.cover && src(from, x.cover)} /> : mine && x.type === "video" ? <video src={src(from, x.file!)} preload="metadata" muted /> : still && !failed && <img src={src(from, still)} alt="" loading="lazy" draggable={false} onError={() => setFailed(true)} />}
    {failed && <span className="lost">Couldn't load it</span>}
    {m.state === "wait" && m.job ? <Progress account={account} job={m.job} /> : x.type === "video" && shown && <span className="play"><Play size={24} weight="fill" /></span>}
    {(x.type === "video" || x.type === "gif") && <span className="length">{x.type === "gif" ? "GIF" : span(x.dur)}</span>}
  </button>;
});

// One sound at a time, wherever it is played from.
const player = typeof Audio === "undefined" ? null : new Audio();
let playing = "";
const listeners = new Set<() => void>();
if (player) for (const e of ["play", "pause", "timeupdate", "ended", "emptied"]) player.addEventListener(e, () => listeners.forEach((l) => l()));
export function Sound({ account, m, x }: { account: string; m: Msg; x: Media }) {
  const [, again] = useState(0);
  const url = src(m.id < 0 ? "outbox" : account, x.file!);
  useEffect(() => { const l = () => again((n) => n + 1); listeners.add(l); return () => { listeners.delete(l); }; }, []);
  const mine = playing === url; const on = mine && !player!.paused; const at = mine ? player!.currentTime : 0; const all = x.dur || 1;
  const toggle = () => { if (!mine) { playing = url; player!.src = url; } if (on) player!.pause(); else { void player!.play().catch(() => {}); heard(account, m); } };
  const seek = (e: React.MouseEvent) => { if (!mine) return toggle(); const r = e.currentTarget.getBoundingClientRect(); player!.currentTime = ((e.clientX - r.left) / r.width) * all; };
  const bars = x.bars?.length ? Array.from({ length: 48 }, (_, i) => x.bars![Math.floor((i * x.bars!.length) / 48)]) : null;
  return <div className="sound">{m.state === "wait" && m.job ? <Progress account={account} job={m.job} /> : <button type="button" className="round" aria-label={on ? "Pause" : "Play"} onClick={toggle}>{on ? <Pause size={20} weight="fill" /> : <Play size={20} weight="fill" />}</button>}
    <div className="sound-main">{x.type === "audio" && <b>{x.title || x.name || "Music"}</b>}
      {bars ? <span className="bars" onClick={seek} aria-hidden="true">{bars.map((b, i) => <i key={i} data-on={(i + 0.5) / 48 <= at / all || undefined} style={{ height: 2 + (b / 31) * 16 }} />)}</span> : (x.type === "voice" || mine) && <span className="bars plain" onClick={seek} aria-hidden="true"><i style={{ width: `${(at / all) * 100}%` }} /></span>}
      <small>{x.type === "audio" && !mine ? x.by || span(x.dur) : mine ? `${span(at)} / ${span(x.dur)}` : span(x.dur)}{x.type === "voice" && m.unheard && <i className="dot" aria-label="Not played yet" />}</small></div></div>;
}
function Round({ account, m, x }: { account: string; m: Msg; x: Media }) {
  const ref = useRef<HTMLVideoElement>(null); const [on, setOn] = useState(false);
  const busy = m.state === "wait" && !!m.job;
  return <div className="round-box"><button type="button" className="round-video" disabled={busy} style={{ backgroundImage: x.thumb && `url(${x.thumb})` }} aria-label={on ? "Pause" : "Play the video message"} onClick={() => { const v = ref.current!; if (v.paused) { void v.play().catch(() => {}); heard(account, m); } else v.pause(); }}>
    <video ref={ref} className="fill" preload={m.id < 0 ? "metadata" : "none"} playsInline src={src(m.id < 0 ? "outbox" : account, x.file!)} poster={x.cover && src(account, x.cover)} onPlay={() => setOn(true)} onPause={() => setOn(false)} />{!on && !busy && <span className="play"><Play size={24} weight="fill" /></span>}</button>{busy && <Progress account={account} job={m.job!} />}</div>;
}
export function FileRow({ account, m, x }: { account: string; m: Msg; x: Media }) {
  const job = `down${x.file}`; const at = useAccount(account, (c) => c.progress[job]);
  const [busy, setBusy] = useState(false);
  const save = async () => { setBusy(true); await saveFile(account, x); setBusy(false); };
  return <div className="file">{busy ? <Progress account={account} job={job} /> : m.state === "wait" && m.job ? <Progress account={account} job={m.job} />
    : <button type="button" className={`round ${x.cover ? "with" : ""}`} aria-label={`Save ${x.name || "the file"}`} title="Save to Downloads" onClick={save} disabled={m.id < 0}>{x.cover ? <img src={src(account, x.cover)} alt="" loading="lazy" /> : <File size={20} weight="fill" className="when-idle" />}<DownloadSimple size={20} weight="bold" className="when-over" /></button>}
    <div className="sound-main"><b>{x.name || "File"}</b><small>{busy ? `${Math.round((at ?? 0) * 100)}% of ${size(x.size)}` : size(x.size)}</small></div></div>;
}

/** Everything that isn't a picture. */
export function Other({ account, m, x, children }: { account: string; m: Msg; x: Media; children?: ReactNode }) {
  switch (x.type) {
    case "voice": case "audio": return <Sound account={account} m={m} x={x} />;
    case "round": return <Round account={account} m={m} x={x} />;
    case "file": return <FileRow account={account} m={m} x={x} />;
    case "contact": return <button type="button" className="file" disabled={!x.who} onClick={() => openChat(account, x.who!)}><Face account={account} id={x.who ?? "u0"} name={x.name} size={44} /><span className="sound-main"><b>{x.name}</b><small>+{x.phone?.replace(/^\+/, "")}</small></span></button>;
    case "place": return <div className="file"><span className="round"><MapPin size={20} weight="fill" /></span><div className="sound-main"><b>{x.title}</b><small>{x.text || (x.at?.lat ? `${x.at.lat.toFixed(5)}, ${x.at.long!.toFixed(5)}` : "")}</small></div></div>;
    case "dice": return <div className="big-emoji" title={`${x.value}`}>{x.emoji}<small>{x.value || "…"}</small></div>;
    case "todo": return <div className="poll"><b>{x.title}</b>{x.list?.map((t, i) => <p key={i} className={t.done ? "muted" : ""}>{t.done ? "☑" : "☐"} {t.text}</p>)}</div>;
    case "other": return <div className="unknown">{x.photo && <Picture account={account} m={m} x={x.photo} />}<b>{x.label}</b>{x.text && <p>{x.text}</p>}</div>;
    default: return <>{children}</>;
  }
}
