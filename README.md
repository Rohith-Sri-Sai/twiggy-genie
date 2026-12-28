# Twiggy Genie

A food-ordering app with chat, restaurant browsing, a cart, and explicit checkout confirmation. It uses the supplied catalogue of 120 restaurants and 3,000 dishes across six cities.

Demo: https://twiggy-genie-zeta-six.vercel.app/

## Architecture

```text
Next.js / React / TypeScript frontend
                  |
          Next.js /api proxy
                  |
           FastAPI backend
            /            \
   Commerce APIs      Chat service
        |                  |
        |          LangChain create_agent
        |          (LangGraph runtime)
        |                  |
        |          Gemini or Groq-hosted model
        |                  |
        |          Guarded MCP tool calls
        |                  |
        |       Authenticated remote MCP server
        |                  |
        +--------+---------+
                 |
       Shared commerce services
                 |
      PostgreSQL via SQLAlchemy
```

The frontend supports direct controls and conversational ordering. FastAPI handles accounts, profiles, commerce routes, and streamed chat responses. The agent uses LangChain's `create_agent`, which runs on LangGraph. This project does not define a custom LangGraph graph or use persistent graph checkpoints.

The agent connects to the MCP server over Streamable HTTP using the user's bearer token. Tools expose restaurant search, menus, cart changes, order previews, tracking, and cancellation. Normal API routes and MCP tools use the same commerce services, so both paths enforce the same dietary, ownership, availability, and cart rules.

After a successful cart mutation, the agent wrapper reads the cart back before reporting success. Order placement follows a separate path: the Genie agent does not expose `place_order` to the LLM. A Python approval handler calls it after explicit user confirmation. The backend validates an expiring confirmation tied to the previewed order and rejects reuse. Orders above INR 2,000 require a second approval. External MCP clients do not automatically inherit Genie's human-approval wrapper.

Profiles, sessions, carts, and orders persist in PostgreSQL. Chat history and pending conversational state stay in process memory. The frontend runs on Vercel, the backend and MCP service on Render, and PostgreSQL on Neon.

### Stack

| Area | Tools |
| --- | --- |
| Frontend | Next.js, React, TypeScript, CSS |
| API | FastAPI, Uvicorn, Pydantic |
| Agent | LangChain, underlying LangGraph runtime, Google/Groq integrations |
| Remote tools | MCP Python SDK, LangChain MCP adapters |
| Database | PostgreSQL, SQLAlchemy, Psycopg, Alembic |
| Authentication | Argon2 password hashes, expiring bearer sessions with hashed tokens |
| Deployment | Docker, Vercel, Render, Neon |

## Local setup

These commands use Windows PowerShell from the repository root. Install Python 3.13, a Node.js version compatible with the frontend dependencies, npm, and Docker Desktop. Chat needs a Gemini or Groq API key with available quota.

### 1. Install dependencies and configure the environment

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt

# Fresh checkout only; do not overwrite an existing .env.
Copy-Item .env.example .env
```

Edit `.env`: choose a local database password and add the API key for your selected provider. Never commit `.env` or put provider keys in frontend code.

### 2. Start and initialize PostgreSQL

```powershell
docker compose up -d db
docker compose ps
```

Wait until the database is healthy, then run:

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe backend/scripts/seed_data.py --if-empty
```

The initializer preserves a populated catalogue. Do not delete the database volume or reseed an existing installation to restart the app.

### 3. Start the Python services

Open two PowerShell terminals at the repository root.

Backend:

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

MCP server:

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn mcp_server.server:app --host 127.0.0.1 --port 8001
```

### 4. Start the frontend

In a third terminal:

```powershell
Set-Location frontend
npm ci
npm run build
npm start -- --port 3000
```

- App: http://127.0.0.1:3000
- API docs: http://127.0.0.1:8000/docs
- MCP endpoint: http://127.0.0.1:8001/mcp

The frontend proxies `/api` to the local backend by default. For a different backend, set the server-only `BACKEND_URL` in the frontend environment before building. The root Python `.env` is not the frontend's environment file.

## Environment variables

`.env.example` provides the template for the Python services and local PostgreSQL container.

| Variable | Purpose |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Local database credentials. Set the password before starting PostgreSQL. |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Database address; the template uses `localhost:5432`. |
| `DATABASE_URL` | Optional complete hosted connection string; overrides separate database variables. |
| `LLM_PROVIDER` | `google` for Gemini or `groq` for the Groq integration. The template selects `google`. |
| `GOOGLE_API_KEY` | Gemini credential; the agent also accepts `GEMINI_API_KEY`. |
| `GROQ_API_KEY` | Groq credential. |
| `GEMINI_MODEL`, `GROQ_MODEL` | Model IDs. The template supplies defaults; account access and quota are required. |
| `MCP_SERVER_URL` | Tool endpoint, locally `http://127.0.0.1:8001/mcp`. |
| `ORDER_SIMULATOR_STEP_SECONDS` | Simulated tracking interval, default 15 seconds. |
| `MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS` | Explicit MCP allowlists for hosted deployment. |
| `DEMO_CHAT_RPM`, `DEMO_AUTH_RPM` | In-process demo request limits. |

For hosted deployment, provider keys belong on the backend, not the frontend or MCP service. Set both keys to enable both providers in chat. Switching preserves the persisted cart but clears pending approval, so request checkout again. Failed requests are not automatically replayed on another provider.

## Test logins and reviewer walkthrough

There is no shared or seeded reviewer login. Use **Create account** in the local app or hosted demo. Choose an email and a password of at least 10 characters, then set the delivery address, city, diet, allergens, and budget. The seed script loads restaurants and dishes, not accounts. Sign in again with the credentials you chose.

A suggested starting profile is Bengaluru, vegetarian, a budget of INR 500, and a fictional delivery address. Add an allergen to check menu restrictions. Do not enter personal delivery details in the demo.

1. Ask: `Find vegetarian restaurants in Bengaluru.`
2. Request the menu of a restaurant from the returned results.
3. Add an available eligible dish and change its quantity.
4. Ask for checkout and inspect the summary. This must not place the order yet.
5. Confirm explicitly, then track the order or open order history.

The app does not collect payments or send orders to real restaurants.

## Feature status

| Feature | Status |
| --- | --- |
| Signup, login, profile editing | Implemented |
| Restaurant search and menu browsing | Implemented using the supplied catalogue |
| Diet and allergen checks | Backend checks using catalogue metadata |
| Add, set quantity, remove, and clear cart | Implemented; one restaurant per cart |
| Streaming chat and visible tool activity | Implemented |
| Gemini/Groq selection | Manual, per conversation; requires keys and quota |
| Order preview and explicit placement | Implemented; extra approval above INR 2,000 |
| Order history and cancellation | Implemented, subject to ownership and order state |
| Order tracking | Simulated, not courier GPS or real delivery timing |
| Public demo | Hosted on Vercel, Render, and Neon |
| Chat persistence across restarts | Not implemented; business data remains in PostgreSQL |
| Payments, voice, group ordering, weather recommendations | Not implemented |

Free-tier services can take time to wake up, and model quotas can interrupt chat. After a failed cart request, inspect the cart before repeating it. The saved budget is a soft preference; explicit meal-price limits are separate constraints. Catalogue eligibility does not establish real-world allergen cross-contact safety.

## AI usage log

I used AI coding assistance through Hermes Agent during development. The assistance covered implementation, debugging, review, and documentation, rather than only autocomplete.

| Area | Assistance used |
| --- | --- |
| Backend and MCP | Drafting and revising routes, schemas, commerce tools, authentication, and deployment configuration |
| Agent | Model integrations, guarded tools, approval handling, provider switching, and stream errors |
| Frontend | Chat and ordering screens, provider controls, layout changes, and icons |
| Debugging and checks | Investigating failures, drafting focused checks, running commands, and inspecting browser flows |
| Documentation | Setup instructions, architecture explanation, and README editing |

During development, a cross-restaurant cart rejection surfaced through MCP as returned error text rather than a raised exception. Handling was changed to recognize the rejection and verify cart state instead of treating transport success as operation success. Another correction separated choosing a dish variant from consenting to replace an existing cart.

The app uses existing models; no model was trained or fine-tuned for this project. Order placement and business validation remain application code rather than model decisions.
