# Twiggy Genie frontend

Real Next.js App Router + TypeScript client, not a seeded UI or mocked API. Ivory/charcoal/orange Operate workspace, responsive Explore catalogue, and order history. No remote images, fonts, or analytics are needed by the interface.

## Run

From this directory:

```sh
npm ci
npm run dev -- --port 3000
```

Backend defaults to `http://127.0.0.1:8000`. To change it, copy `.env.example` to `.env.local`, set `BACKEND_URL`, and restart/rebuild Next. The value is used only in Next rewrites; it is not a public environment variable. Requests use `/api/*`, forwarding `Authorization: Bearer …` headers. Tokens never go in URLs.

```sh
npm test
npm run typecheck
npm run build
npm start -- --port 3000
```

Production build and dev use separate Next output directories by default (`.next` and `.next/dev`). Stop the dev process before starting production on the same port.

## Implemented flows

- Sign-up/login, editable address/city/diet/allergens/budget. Account session lives in tab-scoped sessionStorage, cleared on sign-out; no built-in credentials or eval-token signup.
- Fetch-streamed SSE chat, cancellation, preserved conversation ID, collapsible tool inputs/results, backend cart/order events. Enter sends; Shift+Enter inserts a line break. Assistant text is never interpreted as a tool invocation or order placement.
- Restaurant filters: city, cuisine, dish price, rating, open-only, pure-veg-only, approximate ETA; actual menu details and server-validated Add.
- Cart add/update/remove/clear; refreshes after mutations and chat; backend totals/quantities only. No client-side price truth.
- Address → preview → explicit place action. A high-value placement challenge replaces the confirmation ID and shows a warning; it **never retries automatically**. A second, separate click is required. Cart/address edits invalidate a preview.
- Order history, selection, 5-second polling of an active order, cancellation only while placed/accepted. Demo simulation and city-centre ETA approximation are labeled.
- Empty/error/loading states, keyboard focus indicators, mobile controls, narrow-screen layout.

## Integration contract and current blocker

The running backend OpenAPI inspected during implementation exposed discovery, menu, GET cart, POST cart items, preview, place, order status and cancellation. Authenticated restaurant calls through the Next rewrite correctly returned `401` without a bearer header.

At the initial inspection the running process had not yet exposed the endpoints below. The parent subsequently integrated and restarted the backend; these routes are now implemented:

- `POST /api/auth/signup` and `/api/auth/login` → `{token, profile}`
- `GET /api/profile`, `PATCH /api/profile` → profile including `address,diet,allergens,city,budget,email`
- `POST /api/chat` → SSE `token/tool_start/tool_end/cart/order/error/done` events
- `PUT /api/cart/items/{dish_id}` → `{quantity}`; `DELETE /api/cart/items/{dish_id}`; `DELETE /api/cart`
- `GET /api/orders` → array or `{orders: array}`

The initial `404` was from the old process, not the integrated implementation. Parent verification subsequently exercised real signup/login through the Next proxy, profile hydration, menu browsing, unsafe-dish disabling, cart quantity editing, preview, explicit browser confirmation, persisted order readback and emptied cart. Menu uses `eligible_for_user`; unknown eligibility is disabled. Add remains backend-authorized. The temporary browser account and its records were removed with verified readback.

## Verification performed

- Production `next build`: success, route `/` statically prerendered with client interactions.
- `npm run typecheck`: success.
- `npm test`: 5 passing tests: SSE parsing and backend menu-eligibility handling.
- Actual dev HTTP `/`: 200. `/api/restaurants`: backend 401. Missing auth: backend 404 (not a fake result).
- Browser: inspected desktop 1258px and mobile 390px screenshots, account dialog, navigation; mobile document width exactly equals viewport width (390px).

Scope: student demo, not production payments or a hardened session platform. Allergy labels are not a guarantee against restaurant cross-contact. A fresh full real-agent evaluation is blocked by the current Groq daily request quota; do not confuse successful browser ordering/build checks with broad model-quality evidence.
