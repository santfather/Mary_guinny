import { useState } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import type { Project } from "../api/types";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";

export function ProjectsPage({
  projects,
  loading,
  error,
  activeProjectId,
  onSelect,
  onReload,
}: {
  projects: Project[];
  loading: boolean;
  error: string | null;
  activeProjectId: string | null;
  onSelect: (projectId: string) => void;
  onReload: () => void;
}) {
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Project | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editStatus, setEditStatus] = useState("draft");

  async function create(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (title.trim() === "") return;
    setBusy(true);
    setActionError(null);
    try {
      const project = await api.createProject({ title: title.trim() });
      setTitle("");
      onReload();
      onSelect(project.id);
    } catch (failure) {
      setActionError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (editing === null || editTitle.trim() === "") return;
    setBusy(true);
    setActionError(null);
    try {
      await api.updateProject(editing.id, {
        title: editTitle.trim(),
        status: editStatus as "draft" | "active" | "archived",
      });
      setEditing(null);
      onReload();
    } catch (failure) {
      setActionError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="page">
      <header className="page__head">
        <div>
          <h1>Проекты</h1>
          <p className="muted">Создание и переименование проектов Mary Studio.</p>
        </div>
      </header>

      <form className="panel" onSubmit={create}>
        <h2>Новый проект</h2>
        <div className="form-row">
          <label className="field field--grow">
            <span>Название</span>
            <input
              value={title}
              maxLength={200}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="Например, Nine Lives Band"
            />
          </label>
          <button className="button button--ok" type="submit" disabled={busy || title.trim() === ""}>
            {busy ? "…" : "Создать"}
          </button>
        </div>
      </form>

      {actionError !== null && !editing && (
        <p className="alert" role="alert">{actionError}</p>
      )}

      {loading && <StateView kind="loading" title="Загрузка проектов" />}
      {error !== null && !loading && (
        <StateView kind="error" title="Не удалось загрузить проекты" message={error} onRetry={onReload} />
      )}
      {!loading && error === null && projects.length === 0 && (
        <StateView kind="empty" title="Проектов нет" message="Создайте первый проект формой выше." />
      )}

      {!loading && projects.length > 0 && (
        <div className="cards">
          {projects.map((project) => (
            <article key={project.id} className="card">
              <div className="card__head">
                <h2>{project.title}</h2>
                <StatusBadge status={project.status} />
              </div>
              <p className="muted mono">{project.id}</p>
              {editing?.id === project.id ? (
                <form onSubmit={save}>
                  <label className="field">
                    <span>Название</span>
                    <input
                      value={editTitle}
                      maxLength={200}
                      onChange={(event) => setEditTitle(event.target.value)}
                    />
                  </label>
                  <label className="field">
                    <span>Статус</span>
                    <select value={editStatus} onChange={(event) => setEditStatus(event.target.value)}>
                      <option value="draft">draft</option>
                      <option value="active">active</option>
                      <option value="archived">archived</option>
                    </select>
                  </label>
                  {actionError !== null && <p className="alert">{actionError}</p>}
                  <div className="actions">
                    <button className="button button--ok" type="submit" disabled={busy}>Сохранить</button>
                    <button className="button" type="button" onClick={() => setEditing(null)}>Отмена</button>
                  </div>
                </form>
              ) : (
                <div className="actions">
                  <button
                    className={project.id === activeProjectId ? "button button--ok" : "button"}
                    type="button"
                    onClick={() => {
                      onSelect(project.id);
                      window.location.hash = "#/characters";
                    }}
                  >
                    {project.id === activeProjectId ? "Текущий" : "Выбрать"}
                  </button>
                  <button
                    className="button"
                    type="button"
                    onClick={() => {
                      setEditing(project);
                      setEditTitle(project.title);
                      setEditStatus(project.status);
                      setActionError(null);
                    }}
                  >
                    Переименовать
                  </button>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
