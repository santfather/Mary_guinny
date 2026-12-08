import type { Route } from "../hooks/useHashRoute";
import type { Project } from "../api/types";

const LABELS: Partial<Record<Route["name"], string>> = {
  overview: "Обзор",
  projects: "Все проекты",
  characters: "Персонажи",
  character: "Персонаж",
  locations: "Локации",
  location: "Локация",
  props: "Предметы",
  prop: "Предмет",
  shots: "Раскадровка",
  shot: "Шот",
  attempts: "Дубли",
  exports: "Сборка",
  jobs: "Очередь",
  plan: "План по песне",
  quick: "Быстрая генерация",
  series: "Прогон серии",
};

export function Breadcrumbs({ project, route }: { project: Project | null; route: Route }) {
  const label = LABELS[route.name] ?? "Mary Studio";
  return (
    <nav className="ms-breadcrumbs" aria-label="Хлебные крошки">
      <span>{project?.title ?? "Mary Studio"}</span>
      <span aria-hidden="true">/</span>
      <strong>{label}</strong>
      {"id" in route && <><span aria-hidden="true">/</span><span className="ms-breadcrumbs__id">{route.id.slice(0, 8)}</span></>}
    </nav>
  );
}
