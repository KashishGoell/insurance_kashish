# InsureCo frontend

React 18 + Vite + TypeScript SPA with two portals:

| Portal | Path | Role |
|---|---|---|
| Customer | `/app` — dashboard, quote wizard, policies, claims, billing, AI assistant | `client` |
| Admin | `/admin` — overview KPIs, claims queue, policies, products, customers, copilot, agent audit | `admin` |

## Develop

```bash
npm install
npm run dev        # http://localhost:5173
```

The Vite dev server proxies `/api/*` to the services on localhost (`auth` 8001, `products`/`policies` 8002, `quotes` 8003, `claims` 8004, `billing` 8005, `agent` 8006) — see `vite.config.ts`.

Dev admin login: `admin@insure.local` / `Admin123!`. Customers self-register at `/register`.
Test cards: `4242 4242 4242 4242` approves, `4000 0000 0000 0002` declines.

## Build

```bash
npm run typecheck
npm run build      # dist/
docker build -t insureco-frontend .   # nginx serving dist with SPA fallback
```

## Layout

```
src/
  api/        client.ts (fetch + bearer + error mapping), services.ts (per-service calls), types.ts (contract shapes)
  auth/       AuthContext (token/user in localStorage), RequireRole guard
  components/ Layout, Chat (agent UI + pending-action cards), Markdown (safe renderer), ui primitives
  pages/      auth/, client/, admin/
  lib/        format helpers, useAsync hook
```