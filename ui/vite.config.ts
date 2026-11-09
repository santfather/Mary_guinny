import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

function readToken(): string {
  const env = process.env.MARY_UI_TOKEN || process.env.MARY_API_TOKEN;
  if (env && env.trim() !== "") return env.trim();
  const file =
    process.env.MARY_API_TOKEN_FILE ||
    path.join(os.homedir(), ".mary-studio", "api-token");
  try {
    return fs.readFileSync(file, "utf8").trim();
  } catch {
    return "";
  }
}

export default defineConfig(({ command }) => {
  const token = command === "serve" ? readToken() : "";
  if (command === "serve" && token === "") {
    throw new Error(
      "Mary Studio UI: MARY_API_TOKEN/MARY_UI_TOKEN or ~/.mary-studio/api-token is required; run ./mary.sh start",
    );
  }
  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      proxy: {
        "/api": {
          target: process.env.MARY_API_URL || "http://127.0.0.1:8000",
          configure: (proxy) => {
            proxy.on("proxyReq", (proxyReq) => {
              if (token !== "") proxyReq.setHeader("X-Mary-Token", token);
            });
          },
        },
      },
    },
  };
});
