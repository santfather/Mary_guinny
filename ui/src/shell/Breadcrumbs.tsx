import { api } from "../api/client";
import type { Project, SceneSummary, ShotDetail } from "../api/types";
import { useAsync } from "../hooks/useAsync";
import type { Route } from "../hooks/useHashRoute";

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
  shot: "Раскадровка",
  attempts: "Дубли",
  exports: "Сборка",
  jobs: "Очередь",
  plan: "План по песне",
  quick: "Быстрая генерация",
  series: "Прогон серии",
};

interface ShotCrumb {
  shot: ShotDetail;
  scene: SceneSummary | undefined;
}

interface CharacterCrumb {
  name: string;
}

export function Breadcrumbs({ project, route }: { project: Project | null; route: Route }) {
  const shotCrumb = useAsync<ShotCrumb | null>(async () => {
    if (route.name !== "shot") return null;
    const shot = await api.shot(route.id);
    const scenes = await api.scenes(shot.project_id);
    return { shot, scene: scenes.find((scene) => scene.id === shot.scene_id) };
  }, [route.name, "id" in route ? route.id : ""]);

  const characterCrumb = useAsync<CharacterCrumb | null>(async () => {
    if (route.name !== "character") return null;
    const character = await api.character(route.id);
    return { name: character.name };
  }, [route.name, "id" in route ? route.id : ""]);

  const label = LABELS[route.name] ?? "Mary Studio";
  const shot = shotCrumb.state.status === "ready" ? shotCrumb.state.data : null;
  const character = characterCrumb.state.status === "ready" ? characterCrumb.state.data : null;

  return (
    <nav className="ms-breadcrumbs" aria-label="Хлебные крошки">
      <span>{project?.title ?? "Mary Studio"}</span>
      <span aria-hidden="true">/</span>
      <strong>{label}</strong>
      {route.name === "shot" && shot !== null && (
        <>
          <span aria-hidden="true">/</span>
          <span>
            Сцена {shot.scene?.sequence_no ?? "?"}
            {shot.scene?.title !== null && shot.scene?.title !== undefined ? ` · ${shot.scene.title}` : ""}
          </span>
          <span aria-hidden="true">/</span>
          <strong>Шот {shot.shot.sequence_no}</strong>
        </>
      )}
      {route.name === "character" && character !== null && (
        <><span aria-hidden="true">/</span><strong>{character.name}</strong></>
      )}
    </nav>
  );
}
