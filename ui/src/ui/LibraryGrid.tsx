import type { CSSProperties } from "react";

import type { ReferenceAsset } from "../api/types";
import { StatusPill } from "./StatusPill";
import { useAsync } from "../hooks/useAsync";
import { Icon } from "./icons";

export interface LibraryGridItem {
  id: string;
  name: string;
  href: string;
  status: string;
  subtitle: string;
  description?: string | null;
  count: number;
  approved: number;
  meta?: string;
}

function LibraryGridCard({ item, aspect, loadCover }: {
  item: LibraryGridItem;
  aspect: "4/5" | "16/9" | "1/1";
  loadCover: (item: LibraryGridItem) => Promise<ReferenceAsset[]>;
}) {
  const covers = useAsync(() => loadCover(item), [item.id]);
  const list = covers.state.status === "ready" ? covers.state.data : [];
  const cover = list.find((asset) => asset.status === "approved") ?? list[0];
  const ratio = item.count === 0 ? 0 : Math.round((item.approved / item.count) * 100);
  return (
    <a className="card library-grid-card" href={item.href}>
      <div className="library-grid-card__media" style={{ aspectRatio: aspect }}>
        {cover !== undefined ? <img src={cover.content_url} alt={`Обложка ${item.name}`} loading="lazy" /> : <span className="library-grid-card__placeholder"><Icon name="grid" size={28} /><span>Нет обложки</span></span>}
        <span className="library-grid-card__ring" style={{ "--value": `${ratio}%` } as CSSProperties}>{item.approved}/{item.count}</span>
      </div>
      <div className="card__head"><h2>{item.name}</h2><StatusPill status={item.status} /></div>
      <p className="muted">{item.subtitle}</p>
      {item.description != null && item.description !== "" && <p className="library-grid-card__description">{item.description}</p>}
      {item.meta !== undefined && <span className="library-grid-card__meta">{item.meta}</span>}
    </a>
  );
}

export function LibraryGrid({ items, aspect = "4/5", loadCover }: {
  items: LibraryGridItem[];
  aspect?: "4/5" | "16/9" | "1/1";
  loadCover: (item: LibraryGridItem) => Promise<ReferenceAsset[]>;
}) {
  return <div className="library-grid">{items.map((item) => <LibraryGridCard key={item.id} item={item} aspect={aspect} loadCover={loadCover} />)}</div>;
}
