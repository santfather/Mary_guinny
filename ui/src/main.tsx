import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ensureSession, startSessionKeepAlive } from "./api/client";
import "./styles/index.css";

const container = document.getElementById("root");
if (container === null) {
  throw new Error("root element is missing");
}

void ensureSession().catch((error: unknown) => {
  // Не блокируем рендер: API-запросы всё равно идут через Vite proxy,
  // который добавляет X-Mary-Token; cookie нужна для media-тегов.
  console.warn("Mary Studio: session cookie is unavailable", error);
});
startSessionKeepAlive();

createRoot(container).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
