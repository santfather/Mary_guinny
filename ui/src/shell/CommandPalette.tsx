import { useEffect, useMemo, useRef, useState } from "react";

import type { Project } from "../api/types";
import { navigate } from "../hooks/useHashRoute";
import { Icon, type IconName } from "../ui/icons";

interface Action { id: string; label: string; hint?: string; icon: IconName; run: () => void }

export function CommandPalette({ open, onClose, projects, active, onSelectProject }: {
  open: boolean;
  onClose: () => void;
  projects: Project[];
  active: Project | null;
  onSelectProject: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const actions = useMemo<Action[]>(() => {
    const navigation: Action[] = [
      { id: "overview", label: "Обзор проекта", hint: "G O", icon: "overview", run: () => navigate("#/overview") },
      { id: "characters", label: "Персонажи", hint: "G C", icon: "users", run: () => navigate("#/characters") },
      { id: "shots", label: "Раскадровка", hint: "G S", icon: "grid", run: () => navigate("#/shots") },
      { id: "attempts", label: "Дубли", hint: "G D", icon: "layers", run: () => navigate("#/attempts") },
      { id: "exports", label: "Сборка", hint: "G E", icon: "play", run: () => navigate("#/exports") },
      { id: "quick", label: "Быстрая генерация", hint: "G Q", icon: "bolt", run: () => navigate("#/quick") },
      { id: "plan", label: "План по песне", hint: "G P", icon: "music", run: () => navigate("#/plan") },
      { id: "jobs", label: "Очередь и история", hint: "G J", icon: "list", run: () => navigate("#/jobs") },
      { id: "projects", label: "Все проекты", icon: "settings", run: () => navigate("#/projects") },
    ];
    const projectActions = projects.map<Action>((project) => ({
      id: `project:${project.id}`,
      label: `Переключить проект: ${project.title}`,
      hint: project.id === active?.id ? "текущий" : undefined,
      icon: "box",
      run: () => { onSelectProject(project.id); navigate("#/overview"); },
    }));
    return [...navigation, ...projectActions];
  }, [active?.id, onSelectProject, projects]);

  const filtered = useMemo(() => {
    const value = query.trim().toLowerCase();
    if (value === "") return actions;
    return actions.filter((action) => action.label.toLowerCase().includes(value));
  }, [actions, query]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setIndex(0);
    window.setTimeout(() => input.current?.focus(), 0);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") { onClose(); }
      else if (event.key === "ArrowDown") { event.preventDefault(); setIndex((value) => Math.min(filtered.length - 1, value + 1)); }
      else if (event.key === "ArrowUp") { event.preventDefault(); setIndex((value) => Math.max(0, value - 1)); }
      else if (event.key === "Enter" && filtered[index] !== undefined) { event.preventDefault(); filtered[index].run(); onClose(); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [filtered, index, onClose, open]);

  if (!open) return null;
  return (
    <div className="ms-palette-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="ms-palette" role="dialog" aria-modal="true" aria-label="Команды Mary Studio">
        <div className="ms-palette__search">
          <Icon name="search" size={17} />
          <input ref={input} value={query} onChange={(event) => { setQuery(event.target.value); setIndex(0); }} placeholder="Перейти или переключить проект…" aria-label="Поиск команды" />
          <kbd>esc</kbd>
        </div>
        <div className="ms-palette__list" role="listbox">
          {filtered.map((action, itemIndex) => (
            <button
              key={action.id}
              type="button"
              role="option"
              aria-selected={itemIndex === index}
              className={`ms-palette__item ${itemIndex === index ? "is-active" : ""}`}
              onMouseEnter={() => setIndex(itemIndex)}
              onClick={() => { action.run(); onClose(); }}
            >
              <Icon name={action.icon} size={16} />
              <span>{action.label}</span>
              {action.hint !== undefined && <kbd>{action.hint}</kbd>}
            </button>
          ))}
          {filtered.length === 0 && <p className="ms-palette__empty">Ничего не найдено</p>}
        </div>
        <footer className="ms-palette__foot"><span>↑↓ выбрать</span><span>↵ открыть</span><span>esc закрыть</span></footer>
      </div>
    </div>
  );
}
