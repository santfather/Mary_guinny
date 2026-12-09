import { useEffect, useState } from "react";

import type { LibraryKind } from "../api/types";

export type Route =
  | { name: "overview" }
  | { name: "projects" }
  | { name: "quick" }
  | { name: "characters" }
  | { name: "character"; id: string }
  | { name: "locations" }
  | { name: "location"; id: string }
  | { name: "props" }
  | { name: "prop"; id: string }
  | { name: "shots" }
  | { name: "shot"; id: string; tab?: string }
  | { name: "attempts" }
  | { name: "exports" }
  | { name: "jobs" }
  | { name: "plan" }
  | { name: "series"; id: string };

export function parseRoute(hash: string): Route {
  const [rawPath, rawQuery = ""] = hash.split("?", 2);
  const path = rawPath.replace(/^#\/?/, "").replace(/\/+$/, "");
  const [head, id] = path.split("/");
  const tab = new URLSearchParams(rawQuery).get("tab") ?? undefined;
  if (head === "overview") return { name: "overview" };
  if (head === "projects") return { name: "projects" };
  if (head === "quick") return { name: "quick" };
  if (head === "characters" && id) return { name: "character", id };
  if (head === "characters") return { name: "characters" };
  if (head === "locations" && id) return { name: "location", id };
  if (head === "locations") return { name: "locations" };
  if (head === "props" && id) return { name: "prop", id };
  if (head === "props") return { name: "props" };
  if (head === "shots" && id) return { name: "shot", id, ...(tab === undefined ? {} : { tab }) };
  if (head === "shots") return { name: "shots" };
  if (head === "attempts") return { name: "attempts" };
  if (head === "exports") return { name: "exports" };
  if (head === "jobs") return { name: "jobs" };
  if (head === "plan") return { name: "plan" };
  if (head === "series" && id) return { name: "series", id };
  return { name: "overview" };
}

export function libraryKindOf(route: Route): LibraryKind | null {
  if (route.name === "locations" || route.name === "location") return "location";
  if (route.name === "props" || route.name === "prop") return "prop";
  return null;
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  return route;
}

export function navigate(hash: string): void {
  window.location.hash = hash;
}
