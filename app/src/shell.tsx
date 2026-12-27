import { type Icon, List } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { AnyPanel } from "./panels";
import { useStore } from "./store";
import { TitleBar } from "./titlebar";

export interface RailItem { id: string; label: string; icon: Icon; badge?: number; quiet?: boolean; foot?: boolean; run?(): void }

/** Telegram's window: title bar, folder bar, columns, and one side panel instead of pop-up windows. */
export function Shell({ items, current, children }: { items: RailItem[]; current: string; children: ReactNode }) {
  const { panel, close, go, setPalette } = useStore();
  const button = ({ id, label, icon: Mark, badge, quiet, run }: RailItem) => (
    <button type="button" key={id} className="rail-item" aria-current={current === id || undefined} onClick={run ?? (() => go(id))}>
      <span className="rail-icon"><Mark size={27} weight="fill" />{!!badge && <i className={`rail-badge ${quiet ? "quiet" : ""}`}>{badge > 99 ? "99+" : badge}</i>}</span><span className="rail-label">{label}</span>
    </button>
  );
  return (
    <div className="app">
      <TitleBar />
      <nav className="rail" aria-label="Main">
        <button type="button" className="rail-item menu" aria-label="Search and commands (Ctrl K)" title="Search and commands (Ctrl K)" onClick={() => setPalette(true)}><List size={26} /></button>
        <div className="rail-scroll">{items.filter((i) => !i.foot).map(button)}</div>
        {items.filter((i) => i.foot).map(button)}
      </nav>
      <div className="columns">{children}{panel && panel.type !== "chat" && <aside className="side"><AnyPanel panel={panel} onClose={close} /></aside>}</div>
    </div>
  );
}

export const Hint = ({ children }: { children: ReactNode }) => <div className="empty-chat"><span className="service">{children}</span></div>;
