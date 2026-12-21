import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The backend's `make run` listens here. Production serving is Phase 4's call.
const BACKEND_URL = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    // Same origin in development: the browser calls /api/v1/... on the dev
    // server, which forwards it to FastAPI, so no CORS policy is needed.
    proxy: {
      "/api": BACKEND_URL,
    },
  },
});
