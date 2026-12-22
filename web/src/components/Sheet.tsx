import { useEffect, useRef, type ReactNode } from "react";
import BackLink from "./BackLink";
import { CloseIcon } from "./Icons";

// the sheets open now, the newest last: Esc closes only the one on top
const stack: { close?: () => void }[] = [];

function onKey(e: KeyboardEvent) {
  if (e.key !== "Escape" || e.isComposing || e.defaultPrevented || !stack.length) return;
  e.preventDefault();
  stack[stack.length - 1].close?.();
}

/** A sheet: from the bottom on a phone, centered on an iPad. The title is at the top left and the ✕ at the top right;
 * the ✕, a tap outside it and Esc close it. Without `onClose` it's a question that needs an answer, so none of them do.
 * With `back`, the way back takes the title's place, and the title goes in the page under it. */
export default function Sheet({ title, onClose, back, label, className = "", backdrop = "", role = "dialog", children }: {
  title?: ReactNode;
  onClose?: () => void;
  back?: { to: string; onClick: () => void };
  label?: string; // the sheet's name for a screen reader, when its title isn't plain text
  className?: string;
  backdrop?: string; // extra classes for the backdrop
  role?: "dialog" | "alertdialog";
  children: ReactNode;
}) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const me = { close: () => close.current?.() };
    if (!stack.length) document.addEventListener("keydown", onKey);
    stack.push(me);
    return () => {
      stack.splice(stack.indexOf(me), 1);
      if (!stack.length) document.removeEventListener("keydown", onKey);
    };
  }, []);
  return (
    <div
      className={`sheet-backdrop ${backdrop}`}
      onClick={(e) => {
        e.stopPropagation(); // a pop-up opened from inside a label or another sheet: the tap stays here
        onClose?.();
      }}
    >
      <div className={`sheet ${className}`} role={role} aria-modal="true" aria-label={label ?? (typeof title === "string" ? title : undefined)} onClick={(e) => e.stopPropagation()}>
        {(title || back || onClose) && (
          <div className="sheet-top">
            {back ? <BackLink to={back.to} onClick={back.onClick} /> : <h2>{title}</h2>}
            {onClose && (
              <button className="close" onClick={onClose} aria-label="Close">
                <CloseIcon />
              </button>
            )}
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
