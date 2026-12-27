import { ArrowBendUpRight, CaretLeft, CaretRight, DownloadSimple, X } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { useStore } from "../store";
import { IconButton } from "../ui";
import { chatsOf, more, saveFile, src, useAccount, useChats, when } from "./data";
import { isPicture } from "./message";

/** Photos and videos over the whole window, with the arrows to the next one. */
export function Viewer() {
  const view = useChats((s) => s.view); if (!view) return null;
  return <Open key={`${view.account}/${view.peer}`} {...view} />;
}
function Open({ account, peer, id }: { account: string; peer: string; id: number }) {
  const c = useAccount(account, (x) => x); const box = useRef<HTMLDivElement>(null); const [zoom, setZoom] = useState(false); const [ready, setReady] = useState(false);
  const all = (c.threads[peer]?.msgs ?? []).filter((m) => m.id > 0 && isPicture(m) && m.media!.type !== "gif"); const at = all.findIndex((m) => m.id === id); const m = all[at];
  const x = m?.media ?? c.threads[peer]?.msgs.find((y) => y.id === id)?.media?.photo ?? c.threads[peer]?.msgs.find((y) => y.id === id)?.media?.doc; const p = c.peers[peer];
  const close = () => useChats.setState({ view: null });
  const go = (n: number) => { const next = all[at + n]; if (next) { setZoom(false); setReady(false); useChats.setState({ view: { account, peer, id: next.id } }); } if (at + n < 3) void more(account, peer, true); };
  useEffect(() => { const back = document.activeElement as HTMLElement; box.current?.focus(); return () => back?.focus?.({ preventScroll: true }); }, []);
  const file = id ? x?.big ?? x?.file : p?.photo && `${p.photo}.big`; if (!file) return null;
  const from = m && chatsOf(account).peers[m.from];
  return <div className="viewer" ref={box} role="dialog" aria-modal="true" aria-label={x?.type === "video" ? "Video" : "Photo"} tabIndex={-1} onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } else if (e.key === "ArrowLeft" && x?.type !== "video") go(-1); else if (e.key === "ArrowRight" && x?.type !== "video") go(1); else if (e.key === "Tab") { const f = [...box.current!.querySelectorAll<HTMLElement>("button:not(:disabled), video")]; const i = f.indexOf(document.activeElement as HTMLElement); e.preventDefault(); f[(i + (e.shiftKey ? -1 : 1) + f.length) % f.length]?.focus(); } }} onClick={(e) => { if (e.target === e.currentTarget || (e.target as HTMLElement).className === "viewer-in") close(); }}>
    <header><span>{m ? <><b>{from?.name ?? p?.name}</b> {when(m.date)}{all.length > 1 && `, ${at + 1} of ${all.length}`}</> : <b>{p?.name}</b>}</span>{x && !p?.locked && !m?.locked && <><IconButton label="Save to Downloads" onClick={() => void saveFile(account, x)}><DownloadSimple size={22} /></IconButton>{m && <IconButton label="Forward" onClick={() => { close(); useStore.getState().open({ type: "forward", account, peer, ids: [m.id] }); }}><ArrowBendUpRight size={22} /></IconButton>}</>}<IconButton label="Close" onClick={close}><X size={22} /></IconButton></header>
    <div className={`viewer-in ${zoom ? "zoomed" : ""}`}>{x?.type === "video" ? <video key={file} src={src(account, file)} poster={x.cover && src(account, x.cover)} controls autoPlay controlsList="nodownload noremoteplayback" disablePictureInPicture />
      : <>{!ready && (x?.thumb || p?.thumb) && <img src={x?.thumb ?? p?.thumb} alt="" className="viewer-thumb" style={x ? { aspectRatio: `${x.w} / ${x.h}` } : undefined} />}<img key={file} src={src(account, file)} alt="" onLoad={() => setReady(true)} style={ready ? undefined : { position: "absolute", opacity: 0 }} onClick={() => setZoom(!zoom)} draggable={false} /></>}</div>
    {at > 0 && <button type="button" className="viewer-go" data-side="left" aria-label="The one before" onClick={() => go(-1)}><CaretLeft size={30} /></button>}{at >= 0 && at < all.length - 1 && <button type="button" className="viewer-go" data-side="right" aria-label="The next one" onClick={() => go(1)}><CaretRight size={30} /></button>}
    {m?.text && <p className="viewer-text">{m.text}</p>}
  </div>;
}
