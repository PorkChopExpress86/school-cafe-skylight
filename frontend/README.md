# Frontend contributor guide

The React/Vite SPA is organized by feature, matching the backend's Planner and
Menu Catalog boundaries.

```
src/app/                   application shell, routes, query client
src/features/planner/       Week and Month Planner pages, components, hooks, API types
src/features/menu-catalog/  catalog administration page, components, hooks, API types
src/shared/api/             generic request helper only
```

Keep feature UI, request wrappers, query keys, and types within the owning
feature. Put only reusable HTTP plumbing in `shared/`.

From `frontend/`, run:

```powershell
npm.cmd test
npm.cmd run lint
npm.cmd run build
```

`npm.cmd run dev` starts Vite and proxies `/api` to the backend. The production
build copies `dist/` into `../backend/static/`; do not commit generated assets.
