import type { SVGProps } from "react";

export type IconName =
  | "overview"
  | "users"
  | "grid"
  | "layers"
  | "play"
  | "home"
  | "box"
  | "bolt"
  | "music"
  | "list"
  | "settings"
  | "chevron"
  | "menu"
  | "close"
  | "plus"
  | "search"
  | "external"
  | "check"
  | "alert"
  | "clock"
  | "cpu"
  | "film";

const PATHS: Record<IconName, string> = {
  overview: "M4 13h6V4H4v9Zm0 7h6v-5H4v5Zm10 0h6V11h-6v9Zm0-16v5h6V4h-6Z",
  users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 9c0-3.3 3.1-6 7-6s7 2.7 7 6M17 11a3 3 0 1 0 0-6m2 15c0-2.5-1.3-4.7-3.3-5.6",
  grid: "M4 4h7v7H4V4Zm9 0h7v7h-7V4ZM4 13h7v7H4v-7Zm9 0h7v7h-7v-7Z",
  layers: "m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 17l9 5 9-5",
  play: "M8 5v14l11-7L8 5Z",
  home: "m3 11 9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1v-9Z",
  box: "M4 7.5 12 3l8 4.5v9L12 21l-8-4.5v-9Zm0 0 8 4.5 8-4.5M12 12v9",
  bolt: "m13 2-8 12h6l-1 8 8-12h-6l1-8Z",
  music: "M9 18V5l11-2v13M9 18a3 3 0 1 1-3-3m14-2a3 3 0 1 1-3-3",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm8-3a8 8 0 0 0-.1-1l2-1.5-2-3.4-2.3 1a8 8 0 0 0-1.7-1L15.5 3h-4l-.4 2.1a8 8 0 0 0-1.7 1l-2.3-1-2 3.4L7.1 10a8 8 0 0 0 0 2l-2 1.5 2 3.4 2.3-1a8 8 0 0 0 1.7 1l.4 2.1h4l.4-2.1a8 8 0 0 0 1.7-1l2.3 1 2-3.4-2-1.5a8 8 0 0 0 0-2Z",
  chevron: "m8 10 4 4 4-4",
  menu: "M4 7h16M4 12h16M4 17h16",
  close: "m6 6 12 12M18 6 6 18",
  plus: "M12 5v14M5 12h14",
  search: "m20 20-4.2-4.2M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z",
  external: "M14 3h7v7M10 14 21 3M21 14v7H3V3h7",
  check: "m5 12 4 4L19 6",
  alert: "M12 3 2 21h20L12 3Zm0 6v6m0 3h.01",
  clock: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z",
  cpu: "M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3M7 7h10v10H7V7Z",
  film: "M4 4h16v16H4V4Zm4 0v16M16 4v16M4 9h4M4 15h4M16 9h4M16 15h4",
};

export function Icon({ name, size = 18, ...props }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
