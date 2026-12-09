import { useEffect, useMemo, useRef, useState } from "react";

import type { Project } from "../api/types";
import type { Route } from "../hooks/useHashRoute";
import { navigate } from "../hooks/useHashRoute";
import { Icon, type IconName } from "../ui/icons";

interface Item { label: string; hash: string; icon: IconName; match: string[] }
const GROUPS: { title: string; items: Item[] }[] = [
  {
    title: "Производство",
    items: [
      { label: "Обзор", hash: "#/overview", icon: "overview", match: ["overview"] },
      { label: "Персонажи", hash: "#/characters", icon: "users", match: ["characters", "character"] },
      { label: "Раскадровка", hash: "#/shots", icon: "grid", match: ["shots", "shot"] },
      { label: "Дубли", hash: "#/attempts", icon: "layers", match: ["attempts"] },
      { label: "Сборка", hash: "#/exports", icon: "play", match: ["exports"] },
    ],
  },
  {
    title: "Библиотека",
    items: [
      { label: "Локации", hash: "#/locations", icon: "home", match: ["locations", "location"] },
      { label: "Предметы", hash: "#/props", icon: "box", match: ["props", "prop"] },
    ],
  },
  {
    title: "Инструменты",
    items: [
      { label: "Быстрая генерация", hash: "#/quick", icon: "bolt", match: ["quick"] },
      { label: "План по песне", hash: "#/plan", icon: "music", match: ["plan"] },
      { label: "Очередь", hash: "#/jobs", icon: "list", match: ["jobs"] },
    ],
  },
];

export function Sidebar({
  projects,
  project,
  route,
  collapsed,
  mobileOpen,
  onToggle,
  onSelectProject,
  onCloseMobile,
  queueCount,
}: {
  projects: Project[];
  project: Project | null;
  route: Route;
  collapsed: boolean;
  mobileOpen: boolean;
  onToggle: () => void;
  onSelectProject: (id: string) => void;
  onCloseMobile: () => void;
  queueCount: number;
}) {
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLElement>(null);
  const filtered = useMemo(
    () => projects.filter((item) => item.title.toLowerCase().includes(query.toLowerCase())),
    [projects, query],
  );

  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (rootRef.current !== null && !rootRef.current.contains(event.target as Node)) setSwitcherOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  return (
    <aside ref={rootRef} className={`ms-sidebar ${collapsed ? "is-collapsed" : ""} ${mobileOpen ? "is-mobile-open" : ""}`} aria-label="Mary Studio">
      <div className="ms-sidebar__top">
        <a className="ms-wordmark" href="#/characters" onClick={onCloseMobile} aria-label="Mary Studio — на главную">
          <span className="ms-wordmark__mark">M</span>
          {!collapsed && <span>Mary Studio</span>}
        </a>
        <button type="button" className="ms-icon-button ms-sidebar__collapse" onClick={onToggle} aria-label={collapsed ? "Развернуть меню" : "Свернуть меню"}>
          <Icon name={collapsed ? "menu" : "close"} size={16} />
        </button>
      </div>

      <div className="ms-project-switch">
        <button
          type="button"
          className="ms-project-switch__button"
          onClick={() => setSwitcherOpen((open) => !open)}
          aria-expanded={switcherOpen}
        >
          <span className="ms-project-switch__cover" aria-hidden="true">
            {project?.title.slice(0, 1).toUpperCase() ?? "M"}
          </span>
          {!collapsed && (
            <span className="ms-project-switch__text">
              <span className="ms-project-switch__label">Проект</span>
              <strong>{project?.title ?? "Выберите проект"}</strong>
            </span>
          )}
          {!collapsed && <Icon name="chevron" size={16} />}
        </button>
        {switcherOpen && !collapsed && (
          <div className="ms-project-popover">
            <label className="ms-popover-search">
              <Icon name="search" size={14} />
              <input autoFocus placeholder="Найти проект" value={query} onChange={(event) => setQuery(event.target.value)} />
            </label>
            <div className="ms-project-popover__list">
              {filtered.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`ms-project-option ${item.id === project?.id ? "is-active" : ""}`}
                  onClick={() => { onSelectProject(item.id); setSwitcherOpen(false); onCloseMobile(); }}
                >
                  <span>{item.title}</span>
                  {item.id === project?.id && <Icon name="check" size={14} />}
                </button>
              ))}
              {filtered.length === 0 && <p className="ms-project-popover__empty">Проектов не найдено</p>}
            </div>
            <div className="ms-project-popover__foot">
              <button type="button" className="ms-link-button" onClick={() => { setSwitcherOpen(false); navigate("#/projects"); }}>Все проекты</button>
              <button type="button" className="ms-link-button" onClick={() => { setSwitcherOpen(false); navigate("#/projects"); }}><Icon name="plus" size={13} /> Новый</button>
            </div>
          </div>
        )}
      </div>

      <nav className="ms-sidebar__nav">
        {GROUPS.map((group) => (
          <div className="ms-nav-group" key={group.title}>
            {!collapsed && <p className="ms-nav-group__title">{group.title}</p>}
            {group.items.map((item) => {
              const active = item.match.includes(route.name);
              return (
                <a
                  key={item.hash}
                  href={item.hash}
                  className={`ms-nav-item ${active ? "is-active" : ""}`}
                  title={collapsed ? item.label : undefined}
                  onClick={onCloseMobile}
                >
                  <Icon name={item.icon} size={18} />
                  {!collapsed && <span>{item.label}</span>}
                  {!collapsed && item.hash === "#/jobs" && queueCount > 0 && <span className="ms-nav-badge">{queueCount}</span>}
                </a>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="ms-sidebar__bottom">
        <a className="ms-nav-item" href="#/projects" title={collapsed ? "Все проекты" : undefined} onClick={onCloseMobile}>
          <Icon name="settings" size={18} />
          {!collapsed && <span>Все проекты</span>}
        </a>
      </div>
    </aside>
  );
}
