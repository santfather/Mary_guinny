import { Button } from "../ui/Button";

interface StateViewProps {
  kind: "loading" | "empty" | "error";
  title: string;
  message?: string;
  onRetry?: () => void;
}

export function StateView({ kind, title, message, onRetry }: StateViewProps) {
  return (
    <div className={`state state--${kind}`} role={kind === "error" ? "alert" : "status"}>
      {kind === "loading" && <span className="spinner" aria-hidden="true" />}
      <h2 className="state__title">{title}</h2>
      {message !== undefined && <p className="state__message">{message}</p>}
      {onRetry !== undefined && (
        <Button type="button" variant="secondary" onClick={onRetry}>
          Повторить
        </Button>
      )}
    </div>
  );
}
