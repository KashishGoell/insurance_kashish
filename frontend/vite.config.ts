import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const svc = (port: number) => ({ target: `http://localhost:${port}`, changeOrigin: true });

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api/auth": svc(8001),
      "/api/products": svc(8002),
      "/api/policies": svc(8002),
      "/api/quotes": svc(8003),
      "/api/claims": svc(8004),
      "/api/billing": svc(8005),
      "/api/agent": svc(8006),
    },
  },
});
