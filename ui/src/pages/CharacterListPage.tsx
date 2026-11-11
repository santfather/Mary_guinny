import { useState } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { kindLabel } from "../labels";
import { errorMessage } from "../errorMessage";

export function CharacterListPage({ projectId }: { projectId: string }) {
  const { state, reload } = useAsync(() => api.characters(projectId), [projectId]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"cat" | "human" | "other">("cat");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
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
      </header>

      <form className="panel" onSubmit={create}>
        <h2>Новый персонаж</h2>
        <div className="form-row">
          <label className="field field--grow">
            <span>Имя</span>
            <input value={name} maxLength={200} onChange={(event) => setName(event.target.value)} />
          </label>
          <label className="field">
            <span>Тип</span>
            <select value={kind} onChange={(event) => setKind(event.target.value as "cat" | "human" | "other")}>
              <option value="cat">кот</option>
              <option value="human">человек</option>
              <option value="other">другое</option>
            </select>
          </label>
          <button className="button button--ok" type="submit" disabled={busy || name.trim() === ""}>
            {busy ? "…" : "Создать"}
          </button>
        </div>
        <label className="field field--grow">
          <span>Описание</span>
          <input value={description} maxLength={2000} onChange={(event) => setDescription(event.target.value)} />
        </label>
        {error !== null && <p className="alert" role="alert">{error}</p>}
      </form>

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
        <div className="cards">
          {state.data.map((character) => (
            <a key={character.id} className="card" href={`#/characters/${character.id}`}>
              <div className="card__head">
                <h2>{character.name}</h2>
                <StatusBadge status={character.status} />
              </div>
              <p className="muted">
                {kindLabel(character.kind)} · {character.slug}
              </p>
              {character.description !== null && <p>{character.description}</p>}
              <dl className="stats">
                <div>
                  <dt>Референсы</dt>
                  <dd>
                    {character.approved_reference_count} / {character.reference_count}
                  </dd>
                </div>
                <div>
                  <dt>Bible</dt>
                  <dd>
                    {character.latest_bible_version === null
                      ? "—"
                      : `v${character.latest_bible_version}`}
                  </dd>
                </div>
              </dl>
            </a>
          ))}
        </div>
      )}
    </section>
  );
}
