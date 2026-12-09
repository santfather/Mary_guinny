import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "./icons";

export function Modal({ open, onClose, title, children, footer }: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") { onClose(); return; }
      if (event.key !== "Tab" || ref.current === null) return;
      const focusable = Array.from(ref.current.querySelectorAll<HTMLElement>("button, input, select, textarea, a[href], [tabindex]:not([tabindex='-1'])"))
        .filter((element) => !element.hasAttribute("disabled"));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey);
    const firstInput = ref.current?.querySelector<HTMLElement>("input, textarea, select, button");
    (firstInput ?? ref.current)?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="ms-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="ms-modal" role="dialog" aria-modal="true" aria-labelledby="ms-modal-title" ref={ref} tabIndex={-1}>
        <header className="ms-modal__head">
          <h2 id="ms-modal-title">{title}</h2>
          <button type="button" className="ms-icon-button" onClick={onClose} aria-label="Закрыть"><Icon name="close" /></button>
        </header>
        <div className="ms-modal__body">{children}</div>
        {footer !== undefined && <footer className="ms-modal__foot">{footer}</footer>}
      </div>
    </div>
  );
}
