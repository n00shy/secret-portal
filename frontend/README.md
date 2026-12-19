# Secret Portal Frontend

React + Vite + TypeScript. Requires Node.js 20.19+ or 22.12+.

```bash
npm install
npm run dev
```

Open http://localhost:5173. Run the backend on port 8000 first; Vite proxies `/api` to it.
For local HTTP, keep `COOKIE_SECURE=false` in `backend/.env`.

## Container image

`frontend/Dockerfile` builds the app and serves the static files with unprivileged nginx on port 8080, with a strict Content-Security-Policy (`security-headers.conf`). It does not proxy `/api`: route `/api` to the backend at the ingress, so the browser sees one origin.
