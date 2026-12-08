import type { ReferenceAsset } from "../api/types";
import { canApproveReference, canRejectReference, poseLabel, viewLabel } from "../labels";
import { AlphaBadge } from "./AlphaBadge";
import { StatusBadge } from "./StatusBadge";
import { Button } from "../ui/Button";

interface ReferenceCardProps {
  asset: ReferenceAsset;
  pending: boolean;
  onOpen: (asset: ReferenceAsset) => void;
  onApprove: (asset: ReferenceAsset) => void;
  onReject: (asset: ReferenceAsset) => void;
  extraAction?: { label: string; onSelect: (asset: ReferenceAsset) => void };
}

export function ReferenceCard({
  asset,
  pending,
  onOpen,
  onApprove,
  onReject,
  extraAction,
}: ReferenceCardProps) {
  const details = [viewLabel(asset.view), poseLabel(asset.pose), asset.expression].filter(
    (value): value is string => value !== null && value !== "",
  );
  const size =
    asset.width !== null && asset.height !== null
      ? `${asset.width}×${asset.height}`
      : "размер неизвестен";

  return (
    <article className="reference">
      <button
        type="button"
        className="reference__image"
        onClick={() => onOpen(asset)}
        aria-label="Открыть референс"
      >
        <img
          src={asset.content_url}
          alt={`Референс ${asset.sha256.slice(0, 8)}`}
          loading="lazy"
        />
      </button>

      <div className="reference__meta">
        <StatusBadge status={asset.status} />
        <AlphaBadge hasAlpha={asset.has_alpha} />
        {asset.role === "primary" && <span className="badge badge--ok">основной</span>}
      </div>

      {details.length > 0 && <p className="muted">{details.join(" · ")}</p>}
      <p className="muted mono">{size}</p>
      {asset.approved_at !== null && (
        <p className="muted">утверждён {new Date(asset.approved_at).toLocaleString("ru-RU")}</p>
      )}

      <div className="reference__actions">
        <Button
          type="button"
          variant="ghost" size="sm"
          onClick={() => onOpen(asset)}
        >
          Открыть
        </Button>
        {extraAction !== undefined && (
          <Button
            type="button"
            variant="secondary" size="sm"
            disabled={pending}
            onClick={() => extraAction.onSelect(asset)}
          >
            {extraAction.label}
          </Button>
        )}
        {canApproveReference(asset.status) && (
          <Button
            type="button"
            variant="approve" size="sm"
            disabled={pending}
            onClick={() => onApprove(asset)}
          >
            {pending ? "…" : "Утвердить"}
          </Button>
        )}
        {canRejectReference(asset.status) && (
          <Button
            type="button"
            variant="danger" size="sm"
            disabled={pending}
            onClick={() => onReject(asset)}
          >
            Отклонить
          </Button>
        )}
      </div>
    </article>
  );
}
