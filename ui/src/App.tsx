import { useEffect, useState } from "react";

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
import { OverviewPage } from "./pages/OverviewPage";
import { PlanPage } from "./pages/PlanPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { QuickGeneratePage } from "./pages/QuickGeneratePage";
import { SeriesRunPage } from "./pages/SeriesRunPage";
import { ShotDetailPage } from "./pages/ShotDetailPage";
import { ShotsPage } from "./pages/ShotsPage";
import { Breadcrumbs } from "./shell/Breadcrumbs";
import { CommandPalette } from "./shell/CommandPalette";
import { RenderDock } from "./shell/RenderDock";
import { Sidebar } from "./shell/Sidebar";
import { useRenderAgent } from "./shell/useRenderAgent";
import { ToastProvider } from "./ui/Toast";
import { Icon } from "./ui/icons";

function readSidebarCollapsed(): boolean {
  try {
    return window.localStorage.getItem("mary.sidebar") === "1";
  } catch {
    return false;
  }
}

export function App() {
  const route = useHashRoute();
  const projects = useAsync(() => api.projects(), []);
  const [collapsed, setCollapsed] = useState(readSidebarCollapsed);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const { data: agent, error: agentError } = useRenderAgent();

  const list = projects.state.status === "ready" ? projects.state.data : [];
  const { project: active, selectProject } = useProjectSelection(route, list);
  const inShots = route.name === "shots" || route.name === "shot";
  const inAttempts = route.name === "attempts";
  const inExports = route.name === "exports";
  const inJobs = route.name === "jobs";
  const inPlan = route.name === "plan";
  const libraryKind = libraryKindOf(route);

  useEffect(() => {
    setMobileOpen(false);
  }, [route]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((value) => !value);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function toggleSidebar(): void {
    setCollapsed((value) => {
      const next = !value;
      try {
        window.localStorage.setItem("mary.sidebar", next ? "1" : "0");
      } catch {
        // localStorage is best-effort here; layout still works without it.
      }
      return next;
    });
  }

  function changeProject(projectId: string): void {
    selectProject(projectId);
    setMobileOpen(false);
    if (!("id" in route)) return;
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

  function renderContent() {
    if (route.name === "character") return <CharacterDetailPage characterId={route.id} />;
    if (route.name === "location") return <LibraryDetailPage kind="location" entityId={route.id} />;
    if (route.name === "prop") return <LibraryDetailPage kind="prop" entityId={route.id} />;
    if (route.name === "shot") return <ShotDetailPage shotId={route.id} initialTab={route.tab} />;
    if (route.name === "series") return <SeriesRunPage runId={route.id} />;
    if (route.name === "quick") return <QuickGeneratePage projectId={active?.id ?? null} />;
    if (route.name === "overview" && active !== null) return <OverviewPage project={active} agent={agent} />;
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
    if (projects.state.status === "loading") return <StateView kind="loading" title="Загрузка проектов" />;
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
      return <StateView kind="empty" title="Проектов нет" message="Создайте проект в базе, чтобы наполнить библиотеку." />;
    }
    if (route.name === "overview") return <OverviewPage project={active} agent={agent} />;
    if (route.name === "locations") return <LibraryListPage kind="location" projectId={active.id} />;
    if (route.name === "props") return <LibraryListPage kind="prop" projectId={active.id} />;
    if (inShots) return <ShotsPage projectId={active.id} />;
    if (inAttempts) return <AttemptsPage projectId={active.id} />;
    if (inExports) return <ExportPage projectId={active.id} />;
    if (inJobs) return <JobsPage projectId={active.id} />;
    if (inPlan) return <PlanPage projectId={active.id} />;
    return <CharacterListPage projectId={active.id} />;
  }

  const pending = (agent?.queue.active_render_jobs ?? 0) + (agent?.queue.pending_render_jobs ?? 0);

  return (
    <ToastProvider>
      <div className={`ms-app ${collapsed ? "is-sidebar-collapsed" : ""}`}>
        <Sidebar
          projects={list}
          project={active}
          route={route}
          collapsed={collapsed}
          mobileOpen={mobileOpen}
          onToggle={toggleSidebar}
          onSelectProject={changeProject}
          onCloseMobile={() => setMobileOpen(false)}
          queueCount={pending}
        />
        <div className="ms-shell">
          <header className="ms-contentbar">
            <button type="button" className="ms-icon-button ms-menu-button" onClick={() => setMobileOpen(true)} aria-label="Открыть меню">
              <Icon name="menu" size={18} />
            </button>
            <Breadcrumbs project={active} route={route} />
            <div className="ms-contentbar__actions">
              <button type="button" className="ms-command-trigger" onClick={() => setPaletteOpen(true)} aria-label="Открыть палитру команд">
                <Icon name="search" size={14} /> <span>Команды</span> <kbd>⌘K</kbd>
              </button>
              <a className="ms-quick-link" href="#/quick"><Icon name="bolt" size={15} /> Быстрая генерация</a>
            </div>
          </header>
          <main className="main ms-content">{renderContent()}</main>
        </div>
        {mobileOpen && <button type="button" className="ms-scrim" onClick={() => setMobileOpen(false)} aria-label="Закрыть меню" />}
        <RenderDock data={agent} error={agentError} onOpenMenu={() => setMobileOpen(true)} />
        <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} projects={list} active={active} onSelectProject={selectProject} />
      </div>
    </ToastProvider>
  );
}
