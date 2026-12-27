# Architecture

## Runtime

```text
Next.js :3000 ── /api proxy ── FastAPI :8000 ── PostgreSQL 16
                                  │
                            chat SSE + Gemini/Groq
                                  │ authenticated Streamable HTTP
                            FastMCP :8001/mcp
                                  │
                         shared commerce services ── PostgreSQL
```

Both HTTP commerce routes and MCP tools call `backend/app/services/commerce.py`. The agent does not maintain an independent cart or calculate trusted totals. The catalogue preserves the supplied R001–R120 and dish identifiers. MCP outputs deliberately omit untrusted restaurant descriptions; they expose typed, bounded commerce fields instead of instructions from catalogue text.

## Authentication and isolation

Registered accounts use Argon2 password hashes and independent random bearer sessions. Only SHA-256 token digests are stored; web sessions expire after seven days. A registered user's ID is not a credential. API dependencies and MCP middleware use the same resolver. The required evaluation endpoint creates a fresh legacy-style evaluation user/token; these tokens have no expiry and are for evaluator/demo use, not the normal registration flow. Do not expose a demo evaluation endpoint on an unrestricted production commerce platform without rate limiting and lifecycle controls.

Every cart/order lookup is scoped to the authenticated user. Chat state is keyed by authenticated user and opaque conversation ID, bounded to 256 conversations / eight per user, with one-hour idle expiry. Overlapping turns are rejected. This state is single-process and ephemeral; deploying multiple backend replicas requires sticky routing or a shared session store. PostgreSQL commerce state remains persistent.

## Confirmation and guardrails

Diet, Jain compatibility, allergens, quantity, and restaurant availability are enforced in commerce services. Common allergen spelling aliases are canonicalized. Profile changes expire pending previews. The default budget is a soft warning; an explicitly requested meal budget must be respected by the agent, not enforced by silently editing the cart.

`preview_order` snapshots dish IDs, quantities, prices and the requested delivery address for ten minutes. `place_order` locks the user's cart and confirmation, rechecks eligibility/availability, verifies the snapshot, creates immutable purchase lines and consumes the confirmation in the same transaction. Above INR 2,000, the first placement approval only consumes the original confirmation and creates a fresh second-stage confirmation. A separate approval must use that new ID. The backend cannot prove a human clicked an arbitrary third-party client, but it enforces separate capability exchanges and never trusts an LLM's claim of approval.

The Genie model cannot call `place_order`; Python handles explicit approvals without erasing amounts, Unicode negation or hidden characters. Streaming execution stops at preview and displays the backend result. Non-approval edits invalidate local pending state. Cart mutations get a backend readback. Middleware refreshes authenticated MCP profile data once per human turn, not every internal model/tool step.

Genie wrapper guards bind cancellation to a literal requested order ID or a verified prior placement and consume permission before I/O. Address previews use complete selected destinations, not substrings; revocation persists until a new selection. A separate human-only address context prevents older directives/refusals from overriding a newly verified address. These controls do not attest to human intent in arbitrary third-party MCP clients and do not establish universal prompt-injection immunity.

## Discovery and simulator

Ordinary vegetarian searches require eligible vegetarian dishes, not a vegetarian-only kitchen. Explicit `pure_veg` requires every menu item to be vegetarian. Price and ETA filters apply to eligible dishes, not unsafe cheaper menu items. City and cuisine/rating/availability filters apply to restaurants.

ETA is an approximation: maximum preparation time is not inferred from simulator timing; per-dish search estimates use prep time plus Haversine distance to a documented city-centre proxy, a 1.3 road multiplier, 18 km/h, and minimum five-minute travel. This is not geocoded address routing, traffic data, or a delivery guarantee.

Orders progress `placed → accepted → preparing → out_for_delivery → delivered` on a 15-second-per-stage accelerated demo clock. A background worker persists changes; tracking/cancellation also advance elapsed state. Restarting the backend does not restart the clock. Cancellation is allowed only while placed/accepted. Cancelled and delivered states do not regress.

## Evaluation and limitations

`evaluations/runner.py` runs original supplied intents with the configured Gemini/Groq provider and authenticated MCP. A separate database oracle reads persisted state. Text checks remain heuristics; absent evidence is unverified, not a pass. Unknown API cost is null. The complete version-3 local run recorded 23/25 before subsequent security/deployment hardening; no deployed score is claimed. Injection fixtures alter tool text only in memory, not catalogue rows.

## Deployment

The same Python image runs as either backend or MCP according to `TWIGGY_SERVICE`, binding Render's supplied `PORT`. Only backend startup migrates and calls the empty-catalogue-only seeder. `DATABASE_URL` preserves hosted PostgreSQL TLS options and takes precedence over local `POSTGRES_*`; secrets are redacted in settings representations. Render's exact platform hostname is allowlisted rather than trusting request headers. MCP `/health` is public and contains no user data; `/mcp` stays bearer-authenticated.

The free demo targets Vercel frontend, two Render web services and Neon. Backend middleware enforces shared per-process budgets on chat and account/eval-token POSTs, returning 429 with `Retry-After`. These are not distributed per-user quotas and do not cover raw MCP. Keep one backend worker; cold starts can lose in-memory conversations but not persisted commerce records. Details and exact dashboard values are in `DEPLOYMENT.md`.

No payment processing or real restaurant dispatch occurs. Public deployment still requires TLS, explicitly allowed MCP hosts/origins, request throttling, credential provisioning, and remote-client smoke verification. Browser tokens are tab-scoped sessionStorage; protect the frontend from XSS and use HTTPS. Optional voice/group-order/weather features are not implemented.
