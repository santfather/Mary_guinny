import { useCallback, useEffect, useMemo, useState } from "react";

import { api, libraryApi } from "../api/client";
import type { Project } from "../api/types";
import {
  browserStorage,
  readStoredProjectId,
  selectProject,
  storeProjectId,
} from "../projectSelection";
import type { Route } from "./useHashRoute";
import { libraryKindOf } from "./useHashRoute";

/**
 * project_id сущности из прямой ссылки. Для шота и серии он есть в ответе API;
 * карточка персонажа project_id не отдаёт, поэтому персонаж ищется по спискам
 * проектов (API не меняем).
 */
async function fetchEntityProjectId(route: Route): Promise<string | null> {
  if (route.name === "shot") return (await api.shot(route.id)).project_id;
  if (route.name === "series") return (await api.seriesRun(route.id)).project_id;
  if (route.name === "character") {
    const projects = await api.projects();
    for (const project of projects) {
      const characters = await api.characters(project.id);
      if (characters.some((character) => character.id === route.id)) return project.id;
    }
    return null;
  }
  const kind = libraryKindOf(route);
  if (kind !== null && "id" in route) {
    return (await libraryApi[kind].get(route.id)).project_id;
  }
  return null;
}

export interface ProjectSelectionState {
  project: Project | null;
  selectProject: (projectId: string) => void;
}

/**
 * D-01: единая точка выбора проекта для всех проектных страниц.
 * Приоритет: проект сущности (прямая ссылка) → localStorage → проект по умолчанию.
 */
export function useProjectSelection(
  route: Route,
  projects: Project[],
): ProjectSelectionState {
  const [storage] = useState(browserStorage);
  const [storedId, setStoredId] = useState(() => readStoredProjectId(storage));
  const [entity, setEntity] = useState<{ key: string; projectId: string | null } | null>(
    null,
  );

  const entityKey = "id" in route ? `${route.name}:${route.id}` : "";

  useEffect(() => {
    if (entityKey === "") {
      setEntity(null);
      return;
    }
    let cancelled = false;
    setEntity(null);
    fetchEntityProjectId(route)
      .then((projectId) => {
        if (!cancelled) setEntity({ key: entityKey, projectId });
      })
      .catch(() => {
        if (!cancelled) setEntity({ key: entityKey, projectId: null });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entityKey]);

  const entityProjectId = entity !== null && entity.key === entityKey ? entity.projectId : null;

  const selection = useMemo(
    () => selectProject({ projects, storedId, entityProjectId }),
    [projects, storedId, entityProjectId],
  );

  useEffect(() => {
    if (projects.length === 0 || selection.storedIdValid) return;
    storeProjectId(storage, "");
    setStoredId("");
  }, [projects.length, selection.storedIdValid, storage]);

  const select = useCallback(
    (projectId: string) => {
      setStoredId(projectId);
      storeProjectId(storage, projectId);
    },
    [storage],
  );

  return { project: selection.project, selectProject: select };
}
