import { type MouseEvent, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export type Item = false | undefined | { label: string; icon?: ReactNode; danger?: boolean; run(): void };
/** One right-click menu for a whole list, made for whatever was clicked. */
export function useMenu(items: (target: HTMLElement) => Item[] | null, head?: (close: () => void) => ReactNode) {
  const [at, setAt] = useState<{ x: number; y: number; items: Item[] } | null>(null);
  const box = useRef<HTMLDivElement>(null); const back = useRef<HTMLElement | null>(null);
  const close = () => { setAt(null); back.current?.focus?.(); };
  const show = (target: HTMLElement, x: number, y: number) => { const list = items(target); if (!list) return false; back.current = document.activeElement as HTMLElement; setAt({ x, y, items: list }); return true; };
  useLayoutEffect(() => {
    const el = box.current; if (!at || !el) return;
    const k = Number(document.documentElement.style.getPropertyValue("--scale")) || 1; const r = el.getBoundingClientRect();
    el.style.left = `${Math.max(4, Math.min(at.x, innerWidth - r.width - 6)) / k}px`; el.style.top = `${Math.max(4, at.y + r.height > innerHeight - 6 ? Math.max(4, at.y - r.height) : at.y) / k}px`;
    (el.querySelector("[role=menuitem]") as HTMLElement)?.focus({ preventScroll: true });
  }, [at]);
  useEffect(() => { if (!at) return; const out = (e: Event) => { if (!box.current?.contains(e.target as Node)) setAt(null); }; addEventListener("pointerdown", out, true); addEventListener("blur", out); addEventListener("wheel", out, true); return () => { removeEventListener("pointerdown", out, true); removeEventListener("blur", out); removeEventListener("wheel", out, true); }; }, [at]);
  const node = at && createPortal(<div ref={box} className="popup context" role="menu" onContextMenu={(e) => e.preventDefault()} onKeyDown={(e) => {
    const all = [...box.current!.querySelectorAll<HTMLElement>("[role=menuitem]")]; const i = all.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); all[(i + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length]?.focus(); } else if (e.key === "Tab") { e.preventDefault(); close(); }
  }}>{head?.(close)}{at.items.map((i) => i && <button type="button" role="menuitem" key={i.label} className={`popup-item ${i.danger ? "danger" : ""}`} onClick={() => { close(); i.run(); }}>{i.icon}<span className="popup-text"><span>{i.label}</span></span></button>)}</div>, document.body);
  return { node, show, bind: { onContextMenu: (e: MouseEvent) => { if (window.getSelection()?.toString() && (e.target as HTMLElement).closest(".text")) return; if (show(e.target as HTMLElement, e.clientX, e.clientY)) e.preventDefault(); } } };
}
