import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { api, libraryApi } from "../api/client";
import type { ReferenceUploadParams } from "../api/client";
import type {
  LibraryEntityDetail,
  LibraryKind,
  ReferenceAsset,
} from "../api/types";
import { ReferenceCard } from "../components/ReferenceCard";
import { ReferenceLightbox } from "../components/ReferenceLightbox";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { useReferenceReview } from "../hooks/useReferenceReview";
import { canApproveReference } from "../labels";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";
import { LibraryGrid } from "../ui/LibraryGrid";
import { Modal } from "../ui/Modal";
import { useToast } from "../ui/Toast";

interface LibraryCopy {
  title: string;
  subtitle: string;
  createLabel: string;
  emptyTitle: string;
  emptyMessage: string;
  uploadHint: string;
}

const COPY: Record<LibraryKind, LibraryCopy> = {
  location: {
    title: "Локации",
    subtitle: "Места проекта: описание и утверждённые референсы для композиции и плана сцены.",
    createLabel: "Новая локация",
    emptyTitle: "Локаций нет",
    emptyMessage: "Создайте первую локацию: название, описание и изображения.",
    uploadHint: "PNG или JPEG. Альфа-канал для локации не требуется.",
  },
  prop: {
    title: "Предметы",
    subtitle: "Реквизит проекта: описание и утверждённые референсы для композиции и плана сцены.",
    createLabel: "Новый предмет",
    emptyTitle: "Предметов нет",
    emptyMessage: "Создайте первый предмет: название, описание и изображения.",
    uploadHint: "PNG с альфа-каналом предпочтителен: без него композиция покажет предупреждение.",
  },
};

const BASE_HASH: Record<LibraryKind, string> = {
  location: "#/locations",
  prop: "#/props",
};

function errorText(failure: unknown): string {
  return errorMessage(failure);
}

export function LibraryListPage({
  kind,
  projectId,
}: {
  kind: LibraryKind;
  projectId: string;
}) {
  const copy = COPY[kind];
  const client = libraryApi[kind];
  const { state, reload } = useAsync(() => client.list(projectId), [kind, projectId]);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const toast = useToast();

  async function create(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (name.trim() === "") {
      setError("Укажите название.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await client.create(projectId, {
        name: name.trim(),
        description: description.trim() === "" ? undefined : description.trim(),
      });
      setName("");
      setDescription("");
      setCreateOpen(false);
      toast.push({ tone: "ok", title: "Запись создана" });
      reload();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>{copy.title}</h1>
          <p className="muted">{copy.subtitle}</p>
        </div>
        <Button variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>{copy.createLabel}</Button>
      </header>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title={copy.createLabel}
        footer={(
          <>
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>Отмена</Button>
            <Button variant="primary" type="submit" form="create-library" loading={busy}>Создать</Button>
          </>
        )}
      >
        <form id="create-library" onSubmit={(event) => void create(event)}>
          <label className="field field--grow">
            <span>Название</span>
            <input autoFocus value={name} maxLength={200} placeholder={kind === "location" ? "Например, Кухня" : "Например, Красный мяч"} onChange={(event) => setName(event.target.value)} />
          </label>
          <label className="field">
            <span>Описание</span>
            <textarea value={description} rows={2} maxLength={2000} onChange={(event) => setDescription(event.target.value)} />
          </label>
          {error !== null && <p className="alert" role="alert">{error}</p>}
        </form>
      </Modal>

      {state.status === "loading" && <StateView kind="loading" title={`Загрузка: ${copy.title}`} />}

      {state.status === "error" && (
        <StateView
          kind="error"
          title={`Не удалось загрузить: ${copy.title}`}
          message={state.error.message}
          onRetry={reload}
        />
      )}

      {state.status === "ready" && state.data.length === 0 && (
        <StateView kind="empty" title={copy.emptyTitle} message={copy.emptyMessage} />
      )}

      {state.status === "ready" && state.data.length > 0 && (
        <LibraryGrid
          aspect={kind === "location" ? "16/9" : "1/1"}
          loadCover={(item) => client.get(item.id).then((detail) => detail.references)}
          items={state.data.map((entity) => ({
            id: entity.id,
            name: entity.name,
            href: `${BASE_HASH[kind]}/${entity.id}`,
            status: entity.status,
            subtitle: entity.slug,
            description: entity.description,
            count: entity.reference_count,
            approved: 0,
            meta: `Референсы ${entity.reference_count}`,
          }))}
        />
      )}
    </section>
  );
}

export function LibraryDetailPage({
  kind,
  entityId,
}: {
  kind: LibraryKind;
  entityId: string;
}) {
  const copy = COPY[kind];
  const client = libraryApi[kind];
  const detail = useAsync(() => client.get(entityId), [kind, entityId]);

  const [snapshot, setSnapshot] = useState<LibraryEntityDetail | null>(null);
  const [preview, setPreview] = useState<ReferenceAsset | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const { pendingId, actionError, review } = useReferenceReview();

  useEffect(() => {
    if (detail.state.status === "ready") setSnapshot(detail.state.data);
  }, [detail.state]);

  if (snapshot === null) {
    if (detail.state.status === "error") {
      return (
        <StateView
          kind="error"
          title="Не удалось загрузить карточку"
          message={detail.state.error.message}
          onRetry={detail.reload}
        />
      );
    }
    return <StateView kind="loading" title="Загрузка карточки" />;
  }

  const entity = snapshot;
  const references = [...entity.references].sort(
    (left, right) => Number(right.role === "primary") - Number(left.role === "primary"),
  );
  const approvedWithoutAlpha =
    kind === "prop" &&
    references.some((asset) => asset.status === "approved" && asset.has_alpha === false);
  const approvedPrimary = references.find(
    (asset) => asset.status === "approved" && asset.role === "primary",
  );

  async function run(key: string, action: () => Promise<unknown>, success: string): Promise<void> {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(success);
      detail.reload();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(null);
    }
  }

  async function handleReview(
    asset: ReferenceAsset,
    action: "approve" | "reject",
  ): Promise<void> {
    const updated = await review(asset, action);
    if (updated === null) return;
    setPreview((current) => (current !== null && current.id === updated.id ? updated : current));
    detail.reload();
  }

  async function handleMultiView(asset: ReferenceAsset, value: boolean): Promise<void> {
    const updated = await api.relabel(asset.id, { multi_view: value }, asset.project_id);
    setPreview((current) => (current !== null && current.id === updated.id ? updated : current));
    detail.reload();
  }

  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const name = String(data.get("name") ?? "").trim();
    if (name === "") {
      setError("Укажите название.");
      return;
    }
    const description = String(data.get("description") ?? "").trim();
    await run(
      "save",
      () => client.update(entity.id, { name, description: description === "" ? null : description }),
      "Изменения сохранены.",
    );
  }

  async function upload(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (files.length === 0) {
      setError("Выберите один или несколько файлов PNG/JPEG.");
      return;
    }
    const form = event.currentTarget;
    const params: ReferenceUploadParams = { kind: client.kind };
    params[client.ownerParam] = entity.id;
    setBusy("upload");
    setError(null);
    setNotice(null);
    try {
      const uploaded = await api.uploadReferences(entity.project_id, params, files);
      form.reset();
      setFiles([]);
      detail.reload();
      setNotice(
        uploaded.some((asset) => asset.status === "approved")
          ? "Часть файлов уже была в проекте — референс переиспользован."
          : `Загружено файлов: ${uploaded.length}. Утвердите нужные вручную.`,
      );
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="page">
      <a className="back" href={BASE_HASH[kind]}>
        ← К списку
      </a>

      <section className="library-hero">
        <div className="library-hero__cover">
          {(() => {
            const cover = snapshot.references.find((asset) => asset.status === "approved") ?? snapshot.references[0];
            return cover === undefined ? <span>Нет обложки</span> : <img src={cover.content_url} alt={`Обложка ${snapshot.name}`} />;
          })()}
        </div>
        <div className="library-hero__body">
          <div className="character-hero__title"><h1>{snapshot.name}</h1><StatusBadge status={snapshot.status} /></div>
          <p className="muted">{snapshot.slug}</p>
          {snapshot.description !== null && <p>{snapshot.description}</p>}
        </div>
      </section>

      <dl className="stats">
        <div>
          <dt>Референсы</dt>
          <dd>{snapshot.reference_count}</dd>
        </div>
        <div>
          <dt>Утверждено</dt>
          <dd>{snapshot.references.filter((asset) => asset.status === "approved").length}</dd>
        </div>
      </dl>

      <form className="panel" key={snapshot.id} onSubmit={(event) => void save(event)}>
        <div className="panel__head">
          <h2>Карточка</h2>
        </div>
        <div className="form-row">
          <label className="field field--grow">
            <span>Название</span>
            <input name="name" defaultValue={snapshot.name} maxLength={200} />
          </label>
          <Button type="submit" variant="secondary" disabled={busy !== null}>
            {busy === "save" ? "…" : "Сохранить"}
          </Button>
        </div>
        <label className="field">
          <span>Описание</span>
          <textarea name="description" defaultValue={snapshot.description ?? ""} rows={3} maxLength={2000} />
        </label>
      </form>

      <section className="panel">
        <div className="panel__head">
          <h2>Изображения</h2>
          <span className="muted">{snapshot.references.length}</span>
        </div>

        <form className="form-row" onSubmit={(event) => void upload(event)}>
          <label className="field field--grow">
            <span>Файлы PNG/JPEG</span>
            <input
              type="file"
              multiple
              accept="image/png,image/jpeg"
              onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
            />
          </label>
          <Button type="submit" variant="approve" disabled={busy !== null}>
            {busy === "upload" ? "…" : "Загрузить"}
          </Button>
        </form>
        <p className="muted">{copy.uploadHint}</p>

        {error !== null && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
        {actionError !== null && (
          <p className="alert" role="alert">
            {actionError}
          </p>
        )}
        {notice !== null && <p className="notice">{notice}</p>}
        {approvedWithoutAlpha && (
          <p className="warn" role="status">
            У предмета есть утверждённый референс без альфа-канала: при использовании в композиции
            появится предупреждение.
          </p>
        )}
        {approvedPrimary !== undefined && (
          <p className="muted">
            Основной референс уже утверждён; утверждённые данные неизменяемы, поэтому выбрать
            другой основной нельзя.
          </p>
        )}

        {references.length === 0 ? (
          <StateView
            kind="empty"
            title="Изображений нет"
            message="Загрузите один или несколько файлов PNG/JPEG, затем утвердите нужные."
          />
        ) : (
          <div className="grid">
            {references.map((asset) => (
              <ReferenceCard
                key={asset.id}
                asset={asset}
                pending={pendingId === asset.id || busy === `primary-${asset.id}`}
                onOpen={setPreview}
                onApprove={(item) => void handleReview(item, "approve")}
                onReject={(item) => void handleReview(item, "reject")}
                extraAction={
                  approvedPrimary === undefined &&
                  asset.role !== "primary" &&
                  canApproveReference(asset.status)
                    ? {
                        label: "Сделать основным",
                        onSelect: (item) =>
                          void run(
                            `primary-${item.id}`,
                            () => api.relabel(item.id, { role: "primary" }, item.project_id),
                            "Референс выбран основным.",
                          ),
                      }
                    : undefined
                }
              />
            ))}
          </div>
        )}
      </section>

      {preview !== null && (
        <ReferenceLightbox
          asset={preview}
          pending={pendingId === preview.id}
          onClose={() => setPreview(null)}
          onApprove={(item) => void handleReview(item, "approve")}
          onReject={(item) => void handleReview(item, "reject")}
          onMultiViewChange={handleMultiView}
        />
      )}
    </section>
  );
}
