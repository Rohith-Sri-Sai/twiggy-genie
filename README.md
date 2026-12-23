# Twiggy Genie

A food-commerce backend, authenticated Streamable HTTP MCP server, and Next.js ordering workspace using the same commerce tools. Built on the supplied 120 restaurants / 3,000 dishes in six cities; no synthetic replacement catalogue.

**Status:** locally implemented and exercised; not publicly deployed or declared fully evaluated. The integrated model's daily Groq quota blocked the fresh full evaluation. Existing poor baseline results are preserved, not disguised as success.

## Local setup (Windows PowerShell)

Run from the repository root. Python 3.13, Node/npm, Docker Desktop and a Groq API key are needed. Do not overwrite an existing `.env` or delete its database volume.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
# On a fresh checkout only:
Copy-Item .env.example .env
# Edit .env: set database credentials and GROQ_API_KEY.
docker compose up -d db
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m alembic upgrade head
# FRESH database only: the existing seeder clears catalogue rows.
.\.venv\Scripts\python.exe backend/scripts/seed_data.py
```

Keep the existing database if already seeded. The current migration head is `b73ea09c2140`. Launch each server in a separate root PowerShell terminal:

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn mcp_server.server:app --host 127.0.0.1 --port 8001
```

```powershell
Set-Location frontend
npm ci
npm run build
npm start -- --port 3000
```

Open `http://127.0.0.1:3000`, create an account and set address, city, diet, allergens and default budget. HTTP docs: `http://127.0.0.1:8000/docs`. Browser requests use the Next `/api` proxy; no public API key is shipped to the client. To use another backend, set server-only `BACKEND_URL` when building Next.

## Working flows

- Signup/login with Argon2 hashes and expiring hashed bearer sessions; profile editing and per-user carts/orders.
- Restaurant search: cuisine, eligible vegetarian/Jain food, explicit pure-veg, price, rating and approximate city-centre ETA.
- Streaming Groq chat with visible tool calls, backend cart readbacks and multi-turn edits.
- Menu eligibility, add/set/remove/clear cart, preview, explicit confirmation, high-value extra approval, order history and live demo tracking.
- Backend diet/allergen/availability/quantity guardrails, expiring snapshot-bound confirmations, serialized checkout and consumed-confirmation replay rejection.

The default budget is a soft preference, not permission to silently alter an order. Above INR 2,000, a separate second approval is required. ETAs are approximate; the 15-second simulator is accelerated and not real courier timing. No payments are collected.

## MCP test token and real-client connection

```powershell
$body = @{diet='veg'; allergens=@('peanut'); city='Bengaluru'; budget=500} | ConvertTo-Json
$issued = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
$env:TWIGGY_TOKEN = $issued.token
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m mcp_server.test_client
```

For MCP Inspector or another Streamable HTTP client use `http://127.0.0.1:8001/mcp` with `Authorization: Bearer <issued token>`. This endpoint was exercised with the official Python MCP SDK as a real network client. Never put a bearer token in a URL or committed configuration. The eval endpoint creates a fresh user on every request; registered web sessions also authenticate to MCP.

Required tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Additional tools: `get_profile`, `set_cart_quantity`, `remove_from_cart`, `clear_cart`. Tools publish field-level output schemas. For a high-value order the first `place_order` returns a new confirmation ID and no order; ask the user again and use the new ID. A valid `order_id`, not merely a non-error response, proves placement.

## Verification and evaluation

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest backend.test_web evaluations.test_runner -v
.\.venv\Scripts\python.exe scripts/smoke_mcp.py
# Real LLM calls; requires available Groq quota:
.\.venv\Scripts\python.exe -m evaluations.runner --limit 25 --pause 3 --timeout 90 --output evaluations/results/fresh25.json
# Frontend, from frontend/:
npm test
npm run typecheck
npm run build
```

The network smoke creates and removes only its own users. Unit/integration service tests roll back writes. Do not reset the dataset for tests.

| Recorded run | Result | Meaning |
|---|---|---|
| Historical 25 distinct intents, disjoint interrupted shards | 7 passed / 18 failed; 2 reported response violations | Pre-integration baseline, not a clean uninterrupted run; six execution errors and incomplete expectations preserved |
| Historical average calls / latency | 1.24 MCP calls; 23.49 seconds/case | Recorded measurements, not a target or performance guarantee |
| Integrated version-2 pilot, IDs 12/1/5 | 1 passed, 1 quota-blocked, 1 not run | Egg-allergy response passed; subsequent request hit the 100-request daily quota |
| API cost | unknown (`null`) | No fabricated free/zero-cost claim |

The historical baseline predates evaluator fixes for Unicode menu names and unsafe allergy-waiver wording. New runs record evaluator version 2. Do not attribute scoring-method changes to model improvements. Exact evidence and reproduction: `evaluations/README.md`, `evaluations/FINDINGS.md`, and JSON reports in `evaluations/results/`.

Browser verification exercised a real temporary registered account through the Next proxy: signup/login, profile hydration, catalogue/menu, disabled unsafe dishes, cart quantity edit, preview with zero prior orders, explicit placement, actual order history and emptied cart. Real Groq/MCP web smoke also demonstrated high-value first approval with zero orders and second approval with one order. This does not replace a successful fresh 25-intent run.

## Deployment boundary

See `DEPLOYMENT.md` and `ARCHITECTURE.md`. Container definitions are provided as deployment preparation, not a claim of hosted deployment. Public hosting, domains, spending and publishing require the owner's approval. Production must use HTTPS, request throttling and explicit MCP host/origin allowlists. Chat memory is single-process/in-memory; restart loses conversation state, not database orders. Optional voice, group ordering and weather recommendations are not implemented.
