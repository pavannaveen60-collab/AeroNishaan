# AeroNishaan frontend

A responsive Next.js dashboard for community air-quality observations, built with TypeScript, Tailwind CSS, and MapLibre GL.

## Run locally

```sh
npm install
npm run dev
```

Open http://localhost:3000. Use `npm run lint`, `npx tsc --noEmit`, and `npm run build` for checks.

## API connection

The API client uses `/api/v1` by default. Set `NEXT_PUBLIC_API_BASE_URL` to the FastAPI service base path when it is hosted elsewhere. The dashboard reads `GET /environment` and `GET /incidents`, and requests an incident PDF with `POST /incidents/{id}/pdf`.

The shared contract does not yet define the `/uploads` request body, detailed response schemas, or a Cognito client/session flow. The photo interface therefore keeps image previews local and does not transmit files. Connect the upload form and authenticated API requests when those contracts are available. API response locations are rounded before display; demo values and the generated sample PDF are explicitly marked simulated.

Map tiles are loaded from OpenFreeMap and include OpenStreetMap attribution.
