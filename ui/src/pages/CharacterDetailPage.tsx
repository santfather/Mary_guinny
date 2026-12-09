import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type {
  BibleVersion,
  CharacterDetail,
  ReferenceAsset,
  ReferenceFilters,
} from "../api/types";
import { FilterBar } from "../components/FilterBar";
import { ReferenceCard } from "../components/ReferenceCard";
import { ReferenceLightbox } from "../components/ReferenceLightbox";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { useReferenceReview } from "../hooks/useReferenceReview";
import {
  canApproveReference,
  canRejectReference,
  kindLabel,
} from "../labels";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";

const SOURCE_LABELS: Record<string, string> = {
  manual: "вручную",
  import: "импорт",
};

type LibraryData = [CharacterDetail, BibleVersion[]];

export function CharacterDetailPage({ characterId }: { characterId: string }) {
  const [filters, setFilters] = useState<ReferenceFilters>({ status: "", view: "", pose: "" });
  const [tab, setTab] = useState<"refs" | "bible" | "voice">("refs");
  const [snapshot, setSnapshot] = useState<LibraryData | null>(null);
  const [preview, setPreview] = useState<ReferenceAsset | null>(null);
  const [voiceFile, setVoiceFile] = useState<File | null>(null);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editKind, setEditKind] = useState<"cat" | "human" | "other">("cat");
  const [editDescription, setEditDescription] = useState("");
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const voiceInput = useRef<HTMLInputElement>(null);
  const { pendingId, actionError, review } = useReferenceReview();

  const library = useAsync(
    () => Promise.all([api.character(characterId), api.bible(characterId)]),
    [characterId],
  );
  const references = useAsync(
    () => api.references(characterId, filters),
    [characterId, filters.status, filters.view, filters.pose],
  );

  useEffect(() => {
    if (library.state.status === "ready") {
      setSnapshot(library.state.data);
    }
  }, [library.state]);

  const characterIdForEdit =
    snapshot === null ? null : snapshot[0].id;
  useEffect(() => {
    if (snapshot === null) return;
    const character = snapshot[0];
    setEditName(character.name);
    setEditKind(character.kind as "cat" | "human" | "other");
    setEditDescription(character.description ?? "");
    // Initialize only when switching character; reloads keep local edits.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [characterIdForEdit]);

  async function handleReview(
    asset: ReferenceAsset,
    action: "approve" | "reject",
  ): Promise<void> {
    const updated = await review(asset, action);
    if (updated === null) return;
    setPreview((current) => (current !== null && current.id === updated.id ? updated : current));
    references.reload();
    library.reload();
  }

  async function handleMultiView(asset: ReferenceAsset, value: boolean): Promise<void> {
    const updated = await api.relabel(asset.id, { multi_view: value }, asset.project_id);
    setPreview((current) => (current !== null && current.id === updated.id ? updated : current));
    references.reload();
  }

  async function saveCharacter(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (snapshot === null || editName.trim() === "") return;
    setEditBusy(true);
    setEditError(null);
    try {
      await api.updateCharacter(snapshot[0].id, {
        name: editName.trim(),
        kind: editKind,
        description: editDescription.trim() === "" ? null : editDescription.trim(),
      });
      library.reload();
    } catch (error) {
      setEditError(errorMessage(error));
    } finally {
      setEditBusy(false);
    }
  }

  async function handleVoiceUpload(): Promise<void> {
    if (voiceFile === null) return;
    setVoiceBusy(true);
    setVoiceError(null);
    setVoiceNotice(null);
    try {
      await api.uploadVoice(characterId, voiceFile);
      setVoiceFile(null);
      if (voiceInput.current !== null) voiceInput.current.value = "";
      setVoiceNotice("Голосовой образец загружен");
      references.reload();
      library.reload();
    } catch (error) {
      setVoiceError(errorMessage(error));
    } finally {
      setVoiceBusy(false);
    }
  }

  if (snapshot === null) {
    if (library.state.status === "error") {
      return (
        <StateView
          kind="error"
          title="Не удалось загрузить персонажа"
          message={library.state.error.message}
          onRetry={library.reload}
        />
      );
    }
    return <StateView kind="loading" title="Загрузка персонажа" />;
  }

  const [character, bible] = snapshot;
  const latestBible = bible[0] ?? null;
  const allReferences = references.state.status === "ready" ? references.state.data : [];
  const voiceReferences = allReferences.filter((asset) => asset.role === "voice");
  const imageReferences = allReferences.filter((asset) => asset.role !== "voice");

  return (
    <section className="page">
      <a className="back" href="#/characters">
        ← К персонажам
      </a>

      <section className="character-hero">
        <div className="character-hero__portrait">
          {imageReferences[0] !== undefined ? <img src={imageReferences[0].content_url} alt={`Портрет ${character.name}`} /> : <span>Нет портрета</span>}
        </div>
        <div className="character-hero__body">
          <div className="character-hero__title"><h1>{character.name}</h1><StatusBadge status={character.status} /></div>
          <p className="muted">{kindLabel(character.kind)} · {character.slug}</p>
          {character.description !== null && <p>{character.description}</p>}
          <dl className="stats stats--wide">
            <div><dt>Референсы</dt><dd>{character.reference_count}</dd></div>
            <div><dt>Утверждено</dt><dd>{character.approved_reference_count}</dd></div>
            <div><dt>Версий bible</dt><dd>{character.bible_version_count}</dd></div>
            <div><dt>Последняя bible</dt><dd>{character.latest_bible_version === null ? "—" : `v${character.latest_bible_version}`}</dd></div>
          </dl>
        </div>
      </section>

      <details className="panel character-edit">
        <summary>Редактировать карточку</summary>
      <form onSubmit={saveCharacter}>
        <div className="form-row">
          <label className="field field--grow">
            <span>Имя</span>
            <input value={editName} maxLength={200} onChange={(event) => setEditName(event.target.value)} />
          </label>
          <label className="field">
            <span>Тип</span>
            <select value={editKind} onChange={(event) => setEditKind(event.target.value as "cat" | "human" | "other")}>
              <option value="cat">кот</option>
              <option value="human">человек</option>
              <option value="other">другое</option>
            </select>
          </label>
          <Button variant="approve" type="submit" disabled={editBusy || editName.trim() === ""}>
            {editBusy ? "…" : "Сохранить"}
          </Button>
        </div>
        <label className="field field--grow">
          <span>Описание</span>
          <input value={editDescription} maxLength={2000} onChange={(event) => setEditDescription(event.target.value)} />
        </label>
        {editError !== null && <p className="alert" role="alert">{editError}</p>}
      </form>
      </details>

      <div className="character-tabs" role="tablist" aria-label="Разделы персонажа">
        {([["refs", "Референсы"], ["bible", "Bible"], ["voice", "Голос"]] as const).map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? "is-active" : ""} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>

      <section className={`panel character-tab ${tab === "bible" ? "is-active" : ""}`} data-char-tab="bible">
        <h2>Bible</h2>
        {latestBible === null ? (
          <p className="muted">Bible ещё не загружена.</p>
        ) : (
          <>
            <div className="bible__meta">
              <strong>Версия {latestBible.version}</strong>
              <StatusBadge status={latestBible.status} />
              <span className="muted">
                источник: {SOURCE_LABELS[latestBible.source] ?? latestBible.source}
              </span>
            </div>
            <pre className="bible">{latestBible.body}</pre>
          </>
        )}
      </section>

      <section className={`panel character-tab ${tab === "refs" ? "is-active" : ""}`} data-char-tab="refs">
        <div className="panel__head">
          <h2>Референсы</h2>
          <span className="muted">
            {references.state.status === "ready"
              ? `${imageReferences.length} из ${character.reference_count}`
              : "…"}
          </span>
        </div>

        <FilterBar value={filters} onChange={setFilters} />

        {actionError !== null && (
          <p className="alert" role="alert">
            {actionError}
          </p>
        )}

        {references.state.status === "loading" && (
          <StateView kind="loading" title="Загрузка референсов" />
        )}

        {references.state.status === "error" && (
          <StateView
            kind="error"
            title="Не удалось загрузить референсы"
            message={references.state.error.message}
            onRetry={references.reload}
          />
        )}

        {references.state.status === "ready" &&
          (imageReferences.length === 0 ? (
            <StateView
              kind="empty"
              title="Референсов нет"
              message="Измените фильтры или добавьте файлы в библиотеку."
            />
          ) : (
            <div className="grid">
              {imageReferences.map((asset) => (
                <ReferenceCard
                  key={asset.id}
                  asset={asset}
                  pending={pendingId === asset.id}
                  onOpen={setPreview}
                  onApprove={(item) => void handleReview(item, "approve")}
                  onReject={(item) => void handleReview(item, "reject")}
                />
              ))}
            </div>
          ))}
      </section>

      <section className={`panel character-tab ${tab === "voice" ? "is-active" : ""}`} data-char-tab="voice">
        <div className="panel__head">
          <h2>Голос</h2>
          <span className="muted">
            {voiceReferences.length === 0 ? "нет образца" : `${voiceReferences.length} шт.`}
          </span>
        </div>
        <p className="muted">
          Образец тембра до 30 секунд (mp3, wav, m4a, aac). Синтез речи не выполняется:
          файл хранится как референс и в рендере не участвует.
        </p>

        <div className="voice__upload">
          <input
            ref={voiceInput}
            type="file"
            accept="audio/*"
            disabled={voiceBusy}
            onChange={(event) => {
              setVoiceFile(event.currentTarget.files?.[0] ?? null);
              setVoiceError(null);
              setVoiceNotice(null);
            }}
          />
          <Button
            type="button"
            variant="secondary"
            disabled={voiceBusy || voiceFile === null}
            onClick={() => void handleVoiceUpload()}
          >
            {voiceBusy ? "Загрузка…" : "Загрузить голос"}
          </Button>
        </div>

        {voiceNotice !== null && <p className="notice">{voiceNotice}</p>}
        {voiceError !== null && (
          <p className="alert" role="alert">
            {voiceError}
          </p>
        )}

        {voiceReferences.length === 0 ? (
          <p className="muted">Голосовой образец не загружен.</p>
        ) : (
          <ul className="voice__list">
            {voiceReferences.map((asset) => (
              <li key={asset.id} className="voice">
                <div className="reference__meta">
                  <StatusBadge status={asset.status} />
                  <span className="muted">
                    {asset.duration_s === null
                      ? "длительность неизвестна"
                      : `${asset.duration_s.toFixed(2)} с`}
                  </span>
                  <span className="mono muted">{asset.sha256.slice(0, 12)}</span>
                </div>
                <audio className="voice__player" controls preload="none" src={asset.content_url}>
                  <track kind="captions" />
                </audio>
                <div className="reference__actions">
                  {canApproveReference(asset.status) && (
                    <Button
                      type="button"
                      variant="approve" size="sm"
                      disabled={pendingId === asset.id}
                      onClick={() => void handleReview(asset, "approve")}
                    >
                      {pendingId === asset.id ? "…" : "Утвердить"}
                    </Button>
                  )}
                  {canRejectReference(asset.status) && (
                    <Button
                      type="button"
                      variant="danger" size="sm"
                      disabled={pendingId === asset.id}
                      onClick={() => void handleReview(asset, "reject")}
                    >
                      Отклонить
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {preview !== null && (
        <ReferenceLightbox
          asset={preview}
          pending={pendingId === preview.id}
          onClose={() => setPreview(null)}
          onApprove={(asset) => void handleReview(asset, "approve")}
          onReject={(asset) => void handleReview(asset, "reject")}
          onMultiViewChange={handleMultiView}
        />
      )}
    </section>
  );
}
