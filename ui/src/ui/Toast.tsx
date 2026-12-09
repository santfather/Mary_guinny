import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { Icon } from "./icons";

type Tone = "info" | "ok" | "warn" | "danger";
interface ToastItem { id: number; tone: Tone; title: string; message?: string }
interface ToastApi { push: (toast: Omit<ToastItem, "id">) => void }
const ToastContext = createContext<ToastApi | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((toast: Omit<ToastItem, "id">) => {
    const id = Date.now() + Math.random();
    setItems((current) => [...current, { ...toast, id }]);
    window.setTimeout(() => setItems((current) => current.filter((item) => item.id !== id)), 4500);
  }, []);
  const value = useMemo(() => ({ push }), [push]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="ms-toasts" aria-live="polite">
        {items.map((item) => (
          <div key={item.id} className={`ms-toast ms-toast--${item.tone}`} role="status">
            <Icon name={item.tone === "danger" ? "alert" : item.tone === "ok" ? "check" : "clock"} size={16} />
            <div><strong>{item.title}</strong>{item.message !== undefined && <p>{item.message}</p>}</div>
            <button type="button" className="ms-icon-button" aria-label="Закрыть" onClick={() => setItems((current) => current.filter((entry) => entry.id !== item.id))}>
              <Icon name="close" size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const value = useContext(ToastContext);
  if (value === null) throw new Error("useToast must be used inside ToastProvider");
  return value;
}
