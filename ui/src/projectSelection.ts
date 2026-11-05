import type { Project } from "./api/types";

/**
 * D-01: выбранный проект живёт в localStorage, чтобы переживать reload и
 * не сбрасываться на «Mary Studio». Ключ читается один раз при старте.
 */
export const PROJECT_STORAGE_KEY = "mary.projectId";

/** Минимальный контракт хранилища: в тестах вместо localStorage подставляется объект. */
export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** Проект по умолчанию: «Mary Studio», иначе первый доступный. */
export function preferredProject(projects: Project[]): Project | null {
  return projects.find((project) => project.title === "Mary Studio") ?? projects[0] ?? null;
}

export interface ProjectSelectionInput {
  projects: Project[];
  storedId: string;
  /** project_id сущности из прямой ссылки (шот, серия, персонаж, локация, предмет). */
  entityProjectId?: string | null;
}

export interface ProjectSelection {
  project: Project | null;
  /** false — сохранённый id отсутствует в списке проектов и будет очищен. */
  storedIdValid: boolean;
}

/**
 * Приоритет выбора: проект сущности из прямой ссылки → сохранённый проект →
 * проект по умолчанию. Функция чистая: localStorage и сеть снаружи.
 */
export function selectProject(input: ProjectSelectionInput): ProjectSelection {
  const { projects, storedId, entityProjectId = null } = input;
  const storedIdValid = storedId === "" || projects.some((p) => p.id === storedId);
  if (entityProjectId !== null) {
    const entityProject = projects.find((p) => p.id === entityProjectId);
    if (entityProject !== undefined) return { project: entityProject, storedIdValid };
  }
  const stored = projects.find((p) => p.id === storedId);
  if (stored !== undefined) return { project: stored, storedIdValid };
  return { project: preferredProject(projects), storedIdValid };
}

export function readStoredProjectId(storage: StorageLike | null): string {
  if (storage === null) return "";
  try {
    return storage.getItem(PROJECT_STORAGE_KEY) ?? "";
  } catch {
    // приватный режим или запрет доступа: работаем без сохранения
    return "";
  }
}

export function storeProjectId(storage: StorageLike | null, projectId: string): void {
  if (storage === null) return;
  try {
    if (projectId === "") storage.removeItem(PROJECT_STORAGE_KEY);
    else storage.setItem(PROJECT_STORAGE_KEY, projectId);
  } catch {
    // сохранение не критично: выбор остаётся в состоянии React
  }
}

export function browserStorage(): StorageLike | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}
