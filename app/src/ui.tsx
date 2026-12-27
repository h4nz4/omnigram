import { Checkbox } from "@base-ui/react/checkbox";
import { Menu } from "@base-ui/react/menu";
import { Select } from "@base-ui/react/select";
import { Switch } from "@base-ui/react/switch";
import { Toggle } from "@base-ui/react/toggle";
import { ToggleGroup } from "@base-ui/react/toggle-group";
import { CaretLeft, CaretDown, Check, CircleNotch, HourglassMedium, type Icon, Megaphone, Moon, Plugs, Prohibit, SignOut, X } from "@phosphor-icons/react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { type Account, type AState, STATE, useStore } from "./store";

const parts = new Intl.Segmenter(undefined, { granularity: "grapheme" });
function initials(name: string) {
  const words = name.replace(/[,@].*/, "").split(/[\s.]+/).filter((w) => /[\p{L}\p{N}]/u.test(w));
  const letters = [words[0], words.length > 1 ? words[words.length - 1] : ""].map((w) => (w ? [...parts.segment(w)][0].segment : ""));
  return letters.join("").toUpperCase() || "?";
}

export const STATE_ICON: Record<Exclude<AState, "ok">, Icon> = { out: SignOut, proxy: Plugs, limited: Prohibit, rest: Moon, new: HourglassMedium, busy: CircleNotch };

/** Telegram's own seven picture colours. */
export const peer = (hue: number) => `peer${(hue % 7) + 1}`;
export function Avatar({ name, hue, size = 46, state }: { name: string; hue: number; size?: number; state?: AState }) {
  const Mark = state && state !== "ok" ? STATE_ICON[state] : null;
  return (
    <span className={`avatar ${peer(hue)}`} style={{ width: size, height: size, fontSize: size * 0.37 }} aria-hidden="true">
      {initials(name)}{Mark && <span className={`avatar-state ${state}`}><Mark size={11} weight="bold" /></span>}
    </span>
  );
}
export function RoundIcon({ icon: Mark, size = 46, tone = "peer4" }: { icon: Icon; size?: number; tone?: string }) {
  return <span className={`avatar ${tone}`} style={{ width: size, height: size }} aria-hidden="true"><Mark size={size * 0.5} weight="fill" /></span>;
}
export const CastIcon = ({ size }: { size?: number }) => <RoundIcon icon={Megaphone} size={size} tone="peer7" />;
export const Tag = ({ account }: { account: Account }) => <span className={`tag ${peer(account.hue)}`}>{account.name}</span>;

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "primary" | "plain" | "danger"; icon?: ReactNode };
export function Button({ kind = "plain", icon, children, className = "", ...rest }: ButtonProps) {
  return <button type="button" className={`button ${kind} ${className}`} {...rest}>{icon}{children}</button>;
}
export function IconButton({ label, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return <button type="button" className="icon-button" aria-label={label} title={label} {...rest}>{children}</button>;
}

export function State({ state }: { state: AState }) {
  if (state === "ok") return <span className="state ok">{STATE.ok}</span>;
  const Mark = STATE_ICON[state];
  return <span className={`state ${state}`}><Mark size={14} weight="bold" />{STATE[state]}</span>;
}
export function Bar({ value, max, label, tone = "run" }: { value: number; max: number; label: string; tone?: "run" | "idle" }) {
  return (
    <span className={`bar ${tone}`} role="progressbar" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}>
      <i style={{ transform: `scaleX(${max ? Math.min(value / max, 1) : 0})` }} />
    </span>
  );
}

export interface Option { value: string; label: ReactNode; note?: ReactNode; disabled?: boolean }
export function Pick({ value, options, onChange, label, empty = "Choose", className = "" }: {
  value: string; options: Option[]; onChange(value: string): void; label: string; empty?: string; className?: string;
}) {
  return (
    <Select.Root value={value} onValueChange={(v) => v !== null && onChange(v as string)}>
      <Select.Trigger className={`pick ${className}`} aria-label={label}>
        <span className="pick-value">{options.find((o) => o.value === value)?.label ?? empty}</span><CaretDown size={11} weight="bold" />
      </Select.Trigger>
      <Select.Portal>
        <Select.Positioner sideOffset={4} align="start" alignItemWithTrigger={false} className="positioner">
          <Select.Popup className="popup">
            {options.map((o) => (
              <Select.Item key={o.value} value={o.value} disabled={o.disabled} className="popup-item">
                <Select.ItemText className="popup-text"><span>{o.label}</span>{o.note && <small>{o.note}</small>}</Select.ItemText>
                <Select.ItemIndicator className="popup-check"><Check size={14} weight="bold" /></Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Popup>
        </Select.Positioner>
      </Select.Portal>
    </Select.Root>
  );
}
export function Segments<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange(v: T): void; label: string }) {
  return (
    <ToggleGroup value={[value]} onValueChange={(v) => v.length && onChange(v[0] as T)} className="segments" aria-label={label}>
      {options.map(([v, text]) => <Toggle key={v} value={v} className="segment">{text}</Toggle>)}
    </ToggleGroup>
  );
}
export function OnOff({ on, onChange, label }: { on: boolean; onChange(on: boolean): void; label: string }) {
  return <Switch.Root checked={on} onCheckedChange={onChange} className="switch" aria-label={label}><Switch.Thumb className="switch-thumb" /></Switch.Root>;
}
export function Tick({ on, onChange, label }: { on: boolean; onChange(on: boolean): void; label: string }) {
  return (
    <Checkbox.Root checked={on} onCheckedChange={onChange} className="tick" aria-label={label} onClick={(e) => e.stopPropagation()}>
      <Checkbox.Indicator className="tick-mark"><Check size={12} weight="bold" /></Checkbox.Indicator>
    </Checkbox.Root>
  );
}
export function Row({ label, note, wide, children }: { label: string; note?: ReactNode; wide?: boolean; children: ReactNode }) {
  return <div className={`row ${wide ? "wide" : ""}`}><div className="row-text"><span>{label}</span>{note && <small>{note}</small>}</div><div className="row-control">{children}</div></div>;
}
/** A wide page under Telegram's top bar: which view on the left, what you can start on the right. */
export function Page({ actions, bulk, children }: { actions: ReactNode; bulk?: ReactNode; children: ReactNode }) {
  const { page, go } = useStore();
  return <main className="page"><header className="topbar"><Segments label="View" value={page === "proxies" ? page : "accounts"} options={[["accounts", "Accounts"], ["proxies", "Proxies"]]} onChange={go} /><span className="grow" />{actions}</header>
    <div className="page-scroll"><div className="page-in wide">{children}</div>{bulk}</div></main>;
}
export function PanelHead({ title, onClose }: { title: string; onClose(): void }) {
  return <header className="topbar"><h2>{title}</h2><IconButton label="Close" onClick={onClose}><X size={20} /></IconButton></header>;
}
/** A page one level below a panel's list, as in Telegram's settings. */
export function SubPage({ title, sub, onBack, onClose, foot, children }: { title: string; sub?: string; onBack(): void; onClose(): void; foot?: ReactNode; children: ReactNode }) {
  return <section className="panel" aria-label={title}><header className="topbar back"><IconButton label="Back" onClick={onBack}><CaretLeft size={20} /></IconButton><div className="topbar-name"><h2>{title}</h2>{sub && <small>{sub}</small>}</div><IconButton label="Close" onClick={onClose}><X size={20} /></IconButton></header><div className="panel-body">{children}</div>{foot && <footer className="panel-foot">{foot}</footer>}</section>;
}
export function PageRow({ icon: Mark, label, value, badge, onClick }: { icon: Icon; label: string; value?: ReactNode; badge?: number; onClick(): void }) {
  return <button type="button" className="choice" onClick={onClick}><Mark size={22} /><span>{label}</span>{badge ? <i className="badge">{badge}</i> : <em>{value}</em>}</button>;
}
/** Things done now and then, behind one button. A falsy entry is left out. */
export function MoreMenu({ label, trigger, className = "icon-button", items }: { label: string; trigger: ReactNode; className?: string; items: (false | { label: string; icon?: ReactNode; note?: string; danger?: boolean; run(): void })[] }) {
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger className={className} aria-label={label} title={label}>{trigger}</Menu.Trigger>
      <Menu.Portal><Menu.Positioner sideOffset={4} align="end" className="positioner"><Menu.Popup className="popup">
        {items.map((i) => i && <Menu.Item key={i.label} className={`popup-item ${i.danger ? "danger" : ""}`} onClick={i.run}>{i.icon}<span className="popup-text"><span>{i.label}</span>{i.note && <small>{i.note}</small>}</span></Menu.Item>)}
      </Menu.Popup></Menu.Positioner></Menu.Portal>
    </Menu.Root>
  );
}
export function Logo({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <defs><linearGradient id="omni" x1="3" y1="4" x2="21" y2="20" gradientUnits="userSpaceOnUse"><stop stopColor="#22b8e6" /><stop offset="1" stopColor="#8b6cf6" /></linearGradient></defs>
      <path d="M12 12 5 6M12 12l7.5-4.5M12 12l-5.5 7M12 12l6 6.5" stroke="url(#omni)" strokeWidth="1.8" strokeLinecap="round" />
      <g fill="url(#omni)"><circle cx="12" cy="12" r="3.6" /><circle cx="4.8" cy="5.8" r="2.1" /><circle cx="19.6" cy="7.4" r="2.1" /><circle cx="6.3" cy="19.2" r="2.1" /><circle cx="18.2" cy="18.8" r="2.1" /></g>
    </svg>
  );
}
