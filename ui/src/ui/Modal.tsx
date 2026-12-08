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
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    ref.current?.focus();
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
