import { isTauri } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { CornersIn, Minus, Square, X } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { useStore } from "./store";
import { Logo } from "./ui";

/** Telegram's thin title bar with its own window buttons. A browser has none, and macOS draws its own. */
const OWN_BUTTONS = isTauri() && !navigator.userAgent.includes("Mac");

export function TitleBar() {
  const real = useStore((s) => s.sample === "real");
  const [big, setBig] = useState(false);
  useEffect(() => {
    if (!OWN_BUTTONS) return;
    const win = getCurrentWindow();
    const read = () => void win.isMaximized().then(setBig);
    read();
    const off = win.onResized(read);
    return () => void off.then((stop) => stop());
  }, []);
  return (
    <div className="titlebar" data-tauri-drag-region>
      <Logo size={15} /><span>{real ? "Omnigram" : "Omnigram, sample data"}</span>
      {OWN_BUTTONS && <div className="window-buttons">
        <button type="button" aria-label="Minimize" onClick={() => getCurrentWindow().minimize()}><Minus size={12} /></button>
        <button type="button" aria-label={big ? "Restore" : "Maximize"} onClick={() => getCurrentWindow().toggleMaximize()}>{big ? <CornersIn size={12} /> : <Square size={11} />}</button>
        <button type="button" className="close" aria-label="Close" onClick={() => getCurrentWindow().close()}><X size={12} /></button>
      </div>}
    </div>
  );
}
