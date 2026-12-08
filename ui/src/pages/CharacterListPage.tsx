import { useState } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import { StateView } from "../components/StateView";
import { useAsync } from "../hooks/useAsync";
import { kindLabel } from "../labels";
import { errorMessage } from "../errorMessage";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { useToast } from "../ui/Toast";
import { LibraryGrid } from "../ui/LibraryGrid";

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
        <LibraryGrid
          aspect="4/5"
          loadCover={(item) => api.references(item.id, { status: "approved", view: "", pose: "" })}
          items={state.data.map((character) => ({
            id: character.id,
            name: character.name,
            href: `#/characters/${character.id}`,
            status: character.status,
            subtitle: `${kindLabel(character.kind)} · ${character.slug}`,
            description: character.description,
            count: character.reference_count,
            approved: character.approved_reference_count,
            meta: `Bible ${character.latest_bible_version === null ? "—" : `v${character.latest_bible_version}`}`,
          }))}
        />
      )}
    </section>
  );
}

