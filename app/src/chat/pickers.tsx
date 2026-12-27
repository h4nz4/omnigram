import { useEffect, useMemo, useState } from "react";
import { ask, type Media } from "./data";
import { Picture, Sticker, useNear } from "./media";

// The system font draws them. In Unicode's own order, by the blocks they come from.
const RANGES: [string, [number, number][]][] = [
  ["Smileys and people", [[0x1f600, 0x1f64f], [0x1f910, 0x1f92f], [0x1f970, 0x1f97a], [0x1fae0, 0x1fae9], [0x1f440, 0x1f487], [0x1f930, 0x1f93e], [0x1f9b0, 0x1f9df], [0x1faf0, 0x1faf8], [0x270a, 0x270d]]],
  ["Animals and food", [[0x1f400, 0x1f43f], [0x1f980, 0x1f9ae], [0x1f330, 0x1f37f], [0x1f950, 0x1f96f], [0x1f32d, 0x1f32f], [0x1fab0, 0x1fadb]]],
  ["Places and weather", [[0x1f30d, 0x1f32c], [0x1f3d4, 0x1f3f0], [0x1f680, 0x1f6d2], [0x1f5fb, 0x1f5ff], [0x2600, 0x2614], [0x26c4, 0x26c5]]],
  ["Things and play", [[0x1f380, 0x1f3d3], [0x1f488, 0x1f4ff], [0x1f50a, 0x1f53d], [0x1f97b, 0x1f97f], [0x1fa70, 0x1faaf], [0x1f9e0, 0x1f9ff], [0x26bd, 0x26be]]],
  ["Signs", [[0x2705, 0x2705], [0x2728, 0x2728], [0x274c, 0x274c], [0x2753, 0x2757], [0x2764, 0x2764], [0x1f493, 0x1f49f], [0x1f500, 0x1f509], [0x1f534, 0x1f53d], [0x1f7e0, 0x1f7eb], [0x2b50, 0x2b50]]],
];
const EMOJI = RANGES.map(([name, all]) => [name, all.flatMap(([a, b]) => Array.from({ length: b - a + 1 }, (_, i) => String.fromCodePoint(a + i))).filter((c) => /\p{Emoji}/u.test(c)).map((c) => (/\p{Emoji_Presentation}/u.test(c) ? c : `${c}\ufe0f`))] as const);
const KEY = "omnigram-emoji";
const used = (): string[] => { try { return JSON.parse(localStorage.getItem(KEY) ?? "[]"); } catch { return []; } };

type Set_ = { id: string; hash: string; name: string; n: number };
const cache: Record<string, { recent: Media[]; liked: Media[]; sets: Set_[] }> = {};
const sets: Record<string, Media[]> = {}; const gifs: Record<string, Media[]> = {};

export function Pickers({ account, onEmoji, onMedia }: { account: string; onEmoji(e: string): void; onMedia(m: Media): void }) {
  const [tab, setTab] = useState<"emoji" | "stickers" | "gifs">("emoji");
  const [recent, setRecent] = useState(used);
  const [, again] = useState(0); const [why, setWhy] = useState("");
  const all = cache[account]; const saved = gifs[account];
  useEffect(() => {
    setWhy("");
    const done = () => again((n) => n + 1); const bad = (e: unknown) => setWhy(String(e));
    if (tab === "stickers") void ask<(typeof cache)[string]>(account, { do: "stickers" }).then((x) => { cache[account] = x; done(); }).catch(bad);
    if (tab === "gifs") void ask<Media[]>(account, { do: "gifs" }).then((x) => { gifs[account] = x; done(); }).catch(bad);
  }, [tab, account]);
  const put = (e: string) => { onEmoji(e); const next = [e, ...used().filter((x) => x !== e)].slice(0, 36); localStorage.setItem(KEY, JSON.stringify(next)); };
  const row = (list: readonly string[]) => <div className="emoji-grid">{list.map((e) => <button type="button" key={e} onClick={() => put(e)}>{e}</button>)}</div>;
  return <div className="pickers" onKeyDown={(e) => { if (e.key !== "Escape") return; e.preventDefault(); }}>
    <div className="pickers-body">
      {tab === "emoji" && <>{!!recent.length && <><h4>Used lately</h4>{row(recent)}</>}{EMOJI.map(([name, list]) => <div key={name} className="lazy"><h4>{name}</h4>{row(list)}</div>)}</>}
      {tab === "stickers" && (all ? <>{!!all.liked.length && <><h4>Favourites</h4><Grid account={account} list={all.liked} onPick={onMedia} /></>}{!!all.recent.length && <><h4>Used lately</h4><Grid account={account} list={all.recent} onPick={onMedia} /></>}{all.sets.map((s) => <StickerSet key={s.id} account={account} s={s} onPick={onMedia} />)}{!all.sets.length && !all.recent.length && <p className="none">This account has no stickers yet. Right-click a sticker in a chat to send it again.</p>}</> : <p className="none">{why || "Loading…"}</p>)}
      {tab === "gifs" && (saved ? saved.length ? <div className="gif-grid">{saved.map((g) => <span key={g.file} onClickCapture={(e) => { e.stopPropagation(); onMedia(g); }}><Picture account={account} m={{ id: 1 } as never} x={g} cell={{ width: "100%", aspectRatio: `${g.w || 1} / ${g.h || 1}` }} /></span>)}</div> : <p className="none">This account has no saved GIFs</p> : <p className="none">{why || "Loading…"}</p>)}
    </div>
    <div className="pickers-tabs" role="tablist">{(["emoji", "stickers", "gifs"] as const).map((t) => <button type="button" role="tab" key={t} aria-selected={tab === t} onClick={() => { setTab(t); setRecent(used()); }}>{t === "emoji" ? "Emoji" : t === "stickers" ? "Stickers" : "GIFs"}</button>)}</div>
  </div>;
}
const Grid = ({ account, list, onPick }: { account: string; list: Media[]; onPick(m: Media): void }) => <div className="sticker-grid">{list.map((m) => <button type="button" key={m.file} aria-label={`Send the sticker ${m.emoji ?? ""}`} onClick={() => onPick(m)}><Sticker account={account} m={m} px={62} /></button>)}</div>;
/** A set is asked for once it is scrolled to. */
function StickerSet({ account, s, onPick }: { account: string; s: Set_; onPick(m: Media): void }) {
  const [ref, near] = useNear<HTMLDivElement>(); const [list, setList] = useState(sets[s.id]);
  useEffect(() => { if (near && !list) void ask<Media[]>(account, { do: "stickerSet", id: s.id, hash: s.hash }).then((x) => { sets[s.id] = x; setList(x); }).catch(() => {}); }, [near]);
  const height = useMemo(() => Math.ceil(s.n / 5) * 70, [s.n]);
  return <div ref={ref}><h4>{s.name}</h4>{list ? <Grid account={account} list={list} onPick={onPick} /> : <div style={{ height }} />}</div>;
}
