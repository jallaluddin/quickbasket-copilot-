# QuickBasket Support Web Chat

Next.js App Router frontend for the QuickBasket customer support copilot.

## Stack

- Next.js 16 (App Router)
- React 19
- TypeScript
- Tailwind CSS 4

## Run locally

Start the FastAPI backend from the repository root (create the ignored `db/` folder first if it does not exist):

```bash
mkdir -p db
uv run uvicorn copilot.api:create_app --factory --reload
```

Then start the frontend in a second terminal:

```bash
cd web
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

## Backend connection

The browser calls relative `/api/*` paths on the Next.js origin. `next.config.ts` rewrites those requests to the FastAPI backend:

- `BACKEND_URL` defaults to `http://localhost:8000`.
- Set `BACKEND_URL` in the server environment if the backend runs elsewhere.
- FastAPI keeps its own `FRONTEND_ORIGIN` setting, defaulting to `http://localhost:3000`.

The session token returned by `POST /api/login` is held only in React component memory. It is not written to browser storage, cookies, or the URL.

## Checks

```bash
npm run lint
npm run build
```

From the repository root, run the offline tests:

```bash
uv run pytest
```
