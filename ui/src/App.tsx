import type { ChangeEvent } from "react";

import { api } from "./api/client";
import { StateView } from "./components/StateView";
import { useAsync } from "./hooks/useAsync";
import { useHashRoute, libraryKindOf, navigate } from "./hooks/useHashRoute";
import { useProjectSelection } from "./hooks/useProjectSelection";
import { AttemptsPage } from "./pages/AttemptsPage";
import { CharacterDetailPage } from "./pages/CharacterDetailPage";
import { CharacterListPage } from "./pages/CharacterListPage";
import { ExportPage } from "./pages/ExportPage";
import { JobsPage } from "./pages/JobsPage";
import { LibraryDetailPage, LibraryListPage } from "./pages/LibraryPages";
import { PlanPage } from "./pages/PlanPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { QuickGeneratePage } from "./pages/QuickGeneratePage";
import { SeriesRunPage } from "./pages/SeriesRunPage";
import { ShotDetailPage } from "./pages/ShotDetailPage";
import { ShotsPage } from "./pages/ShotsPage";

export function App() {
  const route = useHashRoute();
  const projects = useAsync(() => api.projects(), []);

  const list = projects.state.status === "ready" ? projects.state.data : [];
  const { project: active, selectProject } = useProjectSelection(route, list);
  const inProjects = route.name === "projects";
  const inQuick = route.name === "quick";
  const inCharacters = route.name === "characters" || route.name === "character";
  const inShots = route.name === "shots" || route.name === "shot";
  const inAttempts = route.name === "attempts";
  const inExports = route.name === "exports";
  const inJobs = route.name === "jobs";
  const inPlan = route.name === "plan";
  const libraryKind = libraryKindOf(route);

  function renderContent() {
    if (route.name === "character") {
      return <CharacterDetailPage characterId={route.id} />;
    }
    if (route.name === "location") {
      return <LibraryDetailPage kind="location" entityId={route.id} />;
    }
    if (route.name === "prop") {
      return <LibraryDetailPage kind="prop" entityId={route.id} />;
    }
    if (route.name === "shot") {
      return <ShotDetailPage shotId={route.id} />;
    }
    if (route.name === "series") {
      return <SeriesRunPage runId={route.id} />;
    }
    if (route.name === "quick") {
      return <QuickGeneratePage projectId={active?.id ?? null} />;
    }
    if (route.name === "projects") {
      return (
        <ProjectsPage
          projects={list}
          loading={projects.state.status === "loading"}
          error={projects.state.status === "error" ? projects.state.error.message : null}
          activeProjectId={active?.id ?? null}
          onSelect={selectProject}
          onReload={projects.reload}
        />
      );
    }
    if (projects.state.status === "loading") {
      return <StateView kind="loading" title="Загрузка проектов" />;
    }
    if (projects.state.status === "error") {
      return (
        <StateView
          kind="error"
          title="Не удалось загрузить проекты"
          message={projects.state.error.message}
          onRetry={projects.reload}
        />
      );
    }
    if (active === null) {
      return (
        <StateView
          kind="empty"
          title="Проектов нет"
          message="Создайте проект в базе, чтобы наполнить библиотеку."
        />
      );
    }
    if (route.name === "locations") {
      return <LibraryListPage kind="location" projectId={active.id} />;
    }
    if (route.name === "props") {
      return <LibraryListPage kind="prop" projectId={active.id} />;
    }
    if (route.name === "shots") {
      return <ShotsPage projectId={active.id} />;
    }
    if (route.name === "attempts") {
      return <AttemptsPage projectId={active.id} />;
    }
    if (route.name === "exports") {
      return <ExportPage projectId={active.id} />;
    }
    if (route.name === "jobs") {
      return <JobsPage projectId={active.id} />;
    }
    if (route.name === "plan") {
      return <PlanPage projectId={active.id} />;
    }
    return <CharacterListPage projectId={active.id} />;
  }

  const hasEntityId = "id" in route;

  // На detail-маршруте проект задаётся сущностью из прямой ссылки, поэтому после
  // явного выбора уводим на список страниц выбранного проекта.
  function changeProject(projectId: string): void {
    selectProject(projectId);
    if (!hasEntityId) return;
    if (route.name === "shot" || route.name === "series") {
      navigate("#/shots");
      return;
    }
    if (route.name === "location" || route.name === "prop") {
      navigate(libraryKind === "prop" ? "#/props" : "#/locations");
      return;
    }
    navigate("#/characters");
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand__name">Mary Studio</span>
          <span className="brand__tag">библиотека</span>
        </div>
        <nav className="nav" aria-label="Разделы">
          <a
            href="#/projects"
            className={inProjects ? "nav__link nav__link--active" : "nav__link"}
          >
            Проекты
          </a>
          <a
            href="#/quick"
            className={inQuick ? "nav__link nav__link--active" : "nav__link"}
          >
            Быстрая генерация
          </a>
          <a
            href="#/characters"
            className={inCharacters ? "nav__link nav__link--active" : "nav__link"}
          >
            Персонажи
          </a>
          <a
            href="#/locations"
            className={libraryKind === "location" ? "nav__link nav__link--active" : "nav__link"}
          >
            Локации
          </a>
          <a
            href="#/props"
            className={libraryKind === "prop" ? "nav__link nav__link--active" : "nav__link"}
          >
            Предметы
          </a>
          <a
            href="#/shots"
            className={inShots ? "nav__link nav__link--active" : "nav__link"}
          >
            Шоты
          </a>
          <a
            href="#/attempts"
            className={inAttempts ? "nav__link nav__link--active" : "nav__link"}
          >
            Попытки
          </a>
          <a
            href="#/jobs"
            className={inJobs ? "nav__link nav__link--active" : "nav__link"}
          >
            Очередь
          </a>
          <a
            href="#/exports"
            className={inExports ? "nav__link nav__link--active" : "nav__link"}
          >
            Сборка
          </a>
          <a
            href="#/plan"
            className={inPlan ? "nav__link nav__link--active" : "nav__link"}
          >
            План
          </a>
        </nav>
        {list.length > 1 && active !== null && (
          <label className="field field--inline">
            <span>Проект</span>
            <select
              value={active.id}
              onChange={(event: ChangeEvent<HTMLSelectElement>) =>
                changeProject(event.target.value)
              }
            >
              {list.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.title}
                </option>
              ))}
            </select>
          </label>
        )}
      </header>
      <main className="main">{renderContent()}</main>
    </div>
  );
}
