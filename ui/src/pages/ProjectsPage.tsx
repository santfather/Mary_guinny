import { useState } from "react";
import type { FormEvent } from "react";

import { api } from "../api/client";
import type { Project, SceneSummary } from "../api/types";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { errorMessage } from "../errorMessage";
import { useAsync } from "../hooks/useAsync";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { useToast } from "../ui/Toast";
import { Icon } from "../ui/icons";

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
  const [createOpen, setCreateOpen] = useState(false);
  const toast = useToast();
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
      setCreateOpen(false);
      toast.push({ tone: "ok", title: "Проект создан" });
      onReload();
      onSelect(project.id);
    } catch (failure) {
      setActionError(errorMessage(failure));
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
      setActionError(errorMessage(failure));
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
        <Button variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>Новый проект</Button>
      </header>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Новый проект"
        footer={(
          <>
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>Отмена</Button>
            <Button variant="primary" type="submit" form="create-project" loading={busy} disabled={title.trim() === ""}>Создать</Button>
          </>
        )}
      >
        <form id="create-project" onSubmit={create}>
          <label className="field field--grow">
            <span>Название</span>
            <input value={title} maxLength={200} onChange={(event) => setTitle(event.target.value)} placeholder="Например, Nine Lives Band" />
          </label>
        </form>
      </Modal>

      {actionError !== null && !editing && (
        <p className="alert" role="alert">{actionError}</p>
      )}

      {loading && <StateView kind="loading" title="Загрузка проектов" />}
      {error !== null && !loading && (
        <StateView kind="error" title="Не удалось загрузить проекты" message={error} onRetry={onReload} />
      )}
      {!loading && error === null && projects.length === 0 && (
        <StateView kind="empty" title="Проектов нет" message="Создайте первый проект кнопкой «Новый проект»." />
      )}

      {!loading && projects.length > 0 && (
        <div className="cards">
          {projects.map((project) => (
            <ProjectCard
              key={project.id}
              project={project}
              active={project.id === activeProjectId}
              editing={editing?.id === project.id}
              editTitle={editTitle}
              editStatus={editStatus}
              busy={busy}
              actionError={actionError}
              onSelect={() => { onSelect(project.id); window.location.hash = "#/characters"; }}
              onEdit={() => { setEditing(project); setEditTitle(project.title); setEditStatus(project.status); setActionError(null); }}
              onEditTitle={setEditTitle}
              onEditStatus={setEditStatus}
              onCancel={() => setEditing(null)}
              onSave={save}
            />
          ))}
        </div>
      )}
    </section>
  );
}


function ProjectCard({
  project, active, editing, editTitle, editStatus, busy, actionError,
  onSelect, onEdit, onEditTitle, onEditStatus, onCancel, onSave,
}: {
  project: Project;
  active: boolean;
  editing: boolean;
  editTitle: string;
  editStatus: string;
  busy: boolean;
  actionError: string | null;
  onSelect: () => void;
  onEdit: () => void;
  onEditTitle: (value: string) => void;
  onEditStatus: (value: string) => void;
  onCancel: () => void;
  onSave: (event: React.FormEvent<HTMLFormElement>) => void;
}) {
  const scenes = useAsync<SceneSummary[]>(() => api.scenes(project.id), [project.id]);
  const shots = scenes.state.status === "ready" ? scenes.state.data.flatMap((scene) => scene.shots) : [];
  const approved = shots.filter((shot) => shot.approved_attempt_id !== null).length;
  const covers = shots.filter((shot) => shot.start_keyframe_content_url !== null).slice(0, 3);
  return (
    <article className={`card project-card ${active ? "is-active" : ""}`}>
      <a className="project-card__media" href="#/shots" onClick={onSelect} aria-label={`Открыть проект ${project.title}`}>
        {covers.length === 0 ? (
          <span className="project-card__placeholder"><Icon name="film" size={28} />Нет кадров</span>
        ) : covers.map((shot) => (
          <img key={shot.id} src={shot.start_keyframe_content_url ?? ""} alt="" loading="lazy" />
        ))}
      </a>
      <div className="card__head">
        <h2>{project.title}</h2>
        <StatusBadge status={project.status} />
      </div>
      <p className="muted">{shots.length} шотов · {approved} утверждено</p>
      {editing ? (
        <form onSubmit={onSave}>
          <label className="field">
            <span>Название</span>
            <input value={editTitle} maxLength={200} onChange={(event) => onEditTitle(event.target.value)} />
          </label>
          <label className="field">
            <span>Статус</span>
            <select value={editStatus} onChange={(event) => onEditStatus(event.target.value)}>
              <option value="draft">Черновик</option>
              <option value="active">Активен</option>
              <option value="archived">В архиве</option>
            </select>
          </label>
          {actionError !== null && <p className="alert">{actionError}</p>}
          <div className="actions">
            <Button variant="secondary" type="submit" loading={busy}>Сохранить</Button>
            <Button variant="ghost" type="button" onClick={onCancel}>Отмена</Button>
          </div>
        </form>
      ) : (
        <div className="actions">
          <Button variant={active ? "approve" : "secondary"} type="button" onClick={onSelect}>
            {active ? "Текущий" : "Выбрать"}
          </Button>
          <Button variant="secondary" type="button" onClick={onEdit}>Переименовать</Button>
        </div>
      )}
    </article>
  );
}
