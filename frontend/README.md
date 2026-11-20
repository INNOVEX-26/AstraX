# AstraX frontend

The React/Vite/Leaflet dashboard supports two isolated modes. DEMO displays visibly labelled synthetic records. LIVE calls the FastAPI v1 backend and reports connection, refresh, API, empty-data, and evidence-loading states without substituting demo data when the API is unavailable.

## Setup

```powershell
npm ci
Copy-Item .env.example .env
npm run dev
```

Set `VITE_API_BASE_URL` to the backend origin (default `http://127.0.0.1:8000`). The backend must allow the Vite origin through its `FRONTEND_ORIGIN` setting when using a non-default host or port.

## Checks

```powershell
npm run lint
npm test
npm run build
```

The frontend uses the documented API in `../docs/API_CONTRACT.md`. See `../docs/DEVELOPER_SETUP.md` for the complete local stack.
