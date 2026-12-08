import { useState, type CSSProperties } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import type { CharacterSummary, ReferenceAsset } from "../api/types";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { kindLabel } from "../labels";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { useToast } from "../ui/Toast";
import { Icon } from "../ui/icons";

export function CharacterListPage({ projectId }: { projectId: string }) {
  const { state, reload } = useAsync(() => api.characters(projectId), [projectId]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"cat" | "human" | "other">("cat");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);

  async function create(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (name.trim() === "") return;
    setBusy(true);
    setError(null);
    try {
      await api.createCharacter(projectId, {
        name: name.trim(),
        kind,
        description: description.trim() === "" ? null : description.trim(),
      });
      setName("");
      setDescription("");
      setCreateOpen(false);
      toast.push({ tone: "ok", title: "Персонаж создан" });
      reload();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Персонажи</h1>
          <p className="muted">Bible, референсы и статусы утверждения.</p>
        </div>
        <Button variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>Персонаж</Button>
      </header>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Новый персонаж"
        footer={(
          <>
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>Отмена</Button>
            <Button variant="primary" type="submit" form="create-character" loading={busy} disabled={name.trim() === ""}>Создать</Button>
          </>
        )}
      >
        <form id="create-character" onSubmit={create}>
          <div className="form-row">
            <label className="field field--grow">
              <span>Имя</span>
              <input autoFocus value={name} maxLength={200} onChange={(event) => setName(event.target.value)} />
            </label>
            <label className="field">
              <span>Тип</span>
              <select value={kind} onChange={(event) => setKind(event.target.value as "cat" | "human" | "other")}>
                <option value="cat">кот</option>
                <option value="human">человек</option>
                <option value="other">другое</option>
              </select>
            </label>
          </div>
          <label className="field field--grow">
            <span>Описание</span>
            <input value={description} maxLength={2000} onChange={(event) => setDescription(event.target.value)} />
          </label>
          {error !== null && <p className="alert" role="alert">{error}</p>}
        </form>
      </Modal>

      {state.status === "loading" && <StateView kind="loading" title="Загрузка персонажей" />}

      {state.status === "error" && (
        <StateView
          kind="error"
          title="Не удалось загрузить персонажей"
          message={state.error.message}
          onRetry={reload}
        />
      )}

      {state.status === "ready" && state.data.length === 0 && (
        <StateView
          kind="empty"
          title="Персонажей нет"
          message="В этом проекте пока нет записей библиотеки."
        />
      )}

      {state.status === "ready" && state.data.length > 0 && (
        <div className="cards casting-grid">
          {state.data.map((character) => (
            <CharacterCard key={character.id} character={character} />
          ))}
        </div>
      )}
    </section>
  );
}


function CharacterCard({ character }: { character: CharacterSummary }) {
  const references = useAsync<ReferenceAsset[]>(
    () => api.references(character.id, { status: "approved", view: "", pose: "" }),
    [character.id],
  );
  const portrait = references.state.status === "ready" ? references.state.data[0] : undefined;
  const ratio = character.reference_count === 0 ? 0 : character.approved_reference_count / character.reference_count;
  return (
    <a className="card character-card" href={`#/characters/${character.id}`}>
      <div className="character-card__media">
        {portrait !== undefined ? (
          <img src={portrait.content_url} alt={`Портрет ${character.name}`} loading="lazy" />
        ) : (
          <span className="character-card__placeholder"><Icon name="users" size={30} /><span>Нет портрета</span></span>
        )}
        <span className="character-card__ring" style={{ "--value": `${Math.round(ratio * 100)}%` } as CSSProperties}>
          {character.approved_reference_count}/{character.reference_count}
        </span>
      </div>
      <div className="card__head">
        <h2>{character.name}</h2>
        <StatusBadge status={character.status} />
      </div>
      <p className="muted">{kindLabel(character.kind)} · {character.slug}</p>
      {character.description !== null && <p className="character-card__description">{character.description}</p>}
      <div className="character-card__meta">
        <span>Референсы {character.approved_reference_count}/{character.reference_count}</span>
        <span>Bible {character.latest_bible_version === null ? "—" : `v${character.latest_bible_version}`}</span>
      </div>
    </a>
  );
}
