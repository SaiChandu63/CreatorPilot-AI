# CreatorPilot AI

**CreatorPilot AI** is a self-learning marketing agent for small businesses and social-media creators. Its core feature is persistent semantic memory powered by **Hindsight** (by Vectorize) paired with **Groq** for generation: the agent remembers your brand voice, learns from real campaign performance (reach, engagement %, saves), adapts to your likes/rejections, and explains which recalled facts shaped every recommendation.

---

## What the Project Does

- **Learns Over Time:** Stores brand profile details, planned campaigns, measured campaign outcomes, and user feedback as dated facts in Hindsight (with a local `data.json` mirror).
- **Measures What Actually Works:** Computes deterministic hook-style and format analytics (`patterns()`) directly from logged campaign results—no LLM hallucinated metrics.
- **Applies Memory to Every Generation:** Recalls relevant memories and real hook performance before generating 25-second Reel scripts, captions + 8 hashtags, and marketing chat replies.
- **Shows Its Reasoning:**
  - Every generated script, caption, and chat answer includes a **"Why I suggested this"** panel listing the exact memories recalled.
  - The **Reel Script** page includes a **Memory ON / OFF** toggle to compare personalized memory-backed output against no-memory output side by side.
- **Graceful Fallbacks:**
  - If Hindsight is unreachable or times out (`60s` limit inside a single-thread executor), it falls back to local keyword-overlap recall over `data.json` and surfaces `Memory: local fallback` vs. `Memory: Hindsight` on the Dashboard.
  - If Groq's primary model (`openai/gpt-oss-120b`) fails, it retries with `openai/gpt-oss-20b` and falls back to a clearly labelled demo-mode response if both are unavailable.

---

## Repository Structure

```text
CREATORPILOT AI/
├── creatorpilot/              # Lightweight FastAPI + single-file HTML/CSS/JS app
│   ├── main.py                # FastAPI routes (/api/* and GET /)
│   ├── memory.py              # Single-thread Hindsight client + local keyword fallback
│   ├── llm.py                 # Groq REST client (primary -> fallback -> demo-mode)
│   ├── analytics.py           # data.json persistence, patterns(), and demo seed data
│   ├── static/index.html      # 7-page dark-theme UI (vanilla HTML/CSS/JS, no CDN)
│   ├── requirements.txt       # fastapi, uvicorn, httpx, hindsight-client
│   ├── .env.example           # Environment template
│   ├── README.md              # App-specific architecture & Hindsight usage table
│   └── test_acceptance.py     # Acceptance test suite (TestClient)
├── backend/                   # Full-stack Postgres + SQLAlchemy FastAPI service
├── frontend/                  # Vite + React + Tailwind frontend
├── compose.yml                # Docker Compose for Postgres + backend + frontend
└── .env.example               # Compose environment template
```

---

## Architecture (`creatorpilot/`)

```text
+-----------------------------------------------------------------------+
|                    Browser UI (static/index.html)                     |
|   Dashboard | AI Chat | Reel Script (ON/OFF) | Caption | Analytics    |
|   Memory    | Campaigns   (Dark Theme, Vanilla HTML/CSS/JS, No CDN)   |
+-----------------------------------+-----------------------------------+
                                    | HTTP/JSON (/api/*)
                                    v
+-----------------------------------------------------------------------+
|                         FastAPI Backend (main.py)                     |
|                                                                       |
|  +---------------------------+    +--------------------------------+  |
|  | analytics.py              |    | llm.py                         |  |
|  | - data.json CRUD & seed   |    | - Groq REST API (45s timeout)  |  |
|  | - compute_patterns()      |    | - Primary: openai/gpt-oss-120b |  |
|  | - deterministic_insights  |    | - Fallback: openai/gpt-oss-20b |  |
|  +-------------+-------------+    | - Demo-mode fallback           |  |
|                |                  +----------------+---------------+  |
|                v                                   ^                  |
|  +---------------------------+                     |                  |
|  | data.json                 |---------------------+ prompt + facts   |
|  | - brand, campaigns, facts |                                        |
|  +-------------+-------------+                                        |
|                | keyword-overlap fallback                             |
|                v                                                      |
|  +-----------------------------------------------------------------+  |
|  | memory.py (ThreadPoolExecutor(max_workers=1), 60s timeout)      |  |
|  | - retain_fact() / recall_facts() / reflect_insights()           |  |
|  | - exposes memory_engine: "Hindsight" or "local fallback"        |  |
|  +--------------------------------+--------------------------------+  |
+-----------------------------------|-----------------------------------+
                                    | hindsight-client
                                    v
                    +-------------------------------+
                    |   Hindsight Server / Cloud    |
                    +-------------------------------+
```

### How Hindsight Is Used

| Operation | Where Used | Purpose |
|---|---|---|
| `retain` | `POST /api/brand`, `POST /api/campaigns`, `POST /api/campaigns/{id}/results`, `POST /api/feedback`, `POST /api/seed` | Saves dated facts (`BRAND PROFILE:`, `CAMPAIGN PLANNED:`, `CAMPAIGN RESULT:`, `PREFERENCE:`) |
| `recall` | `POST /api/script` (`use_memory=true`), `POST /api/caption`, `POST /api/chat` | Retrieves relevant memories before every generation and populates **"Why I suggested this"** |
| `reflect` | `GET /api/insights` | Synthesizes winning/losing hooks, formats, and audience preferences for the Analytics view |

---

## Setup Steps

### Prerequisites
- Python **3.11+**
- A **Groq API key** (`GROQ_API_KEY`)
- **Hindsight** (either local via Docker or Hindsight Cloud)

### 1. Start Hindsight

**Option A — Local Docker:**
```bash
docker run --rm -it -p 8888:8888 -p 9999:9999 \
  -e HINDSIGHT_API_LLM_PROVIDER=groq \
  -e HINDSIGHT_API_LLM_API_KEY=$GROQ_API_KEY \
  -e HINDSIGHT_API_LLM_MODEL=openai/gpt-oss-120b \
  -v $HOME/.hindsight-docker:/home/hindsight/.pg0 \
  ghcr.io/vectorize-io/hindsight:latest
```
*(API runs on `http://localhost:8888`, Hindsight UI on `http://localhost:9999`.)*

**Option B — Hindsight Cloud:**
Use `HINDSIGHT_URL=https://api.hindsight.ai` and your Hindsight Cloud key in `HINDSIGHT_API_KEY`.

### 2. Install & Run `creatorpilot/`

```bash
cd creatorpilot
python -m venv .venv
```

Activate the virtual environment and install dependencies:

- **Linux / macOS:**
  ```bash
  source .venv/bin/activate
  pip install -r requirements.txt
  cp .env.example .env   # fill in GROQ_API_KEY, HINDSIGHT_URL, and optional HINDSIGHT_API_KEY
  uvicorn main:app --reload
  ```
- **Windows PowerShell:**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  Copy-Item .env.example .env   # fill in GROQ_API_KEY, HINDSIGHT_URL, and optional HINDSIGHT_API_KEY
  uvicorn main:app --reload
  ```

Open **`http://localhost:8000`** in your browser.

### Optional: Full-Stack Docker Compose (`backend/` + `frontend/` + Postgres)

If you want to run the Postgres-backed multi-container stack at the repository root instead:

```bash
cp .env.example .env   # configure DATABASE_URL, SECRET_KEY, GROQ_API_KEY, HINDSIGHT_BASE_URL, HINDSIGHT_API_KEY
docker compose up --build
```

---

## How to Use CreatorPilot AI

1. **Seed or Set Up Your Brand:**
   - On **Dashboard**, click **Load demo data** to populate the sample `BITESHOOTS` brand, 8 campaigns, and a rejection preference—or go to **Memory → Brand info** and save your own brand profile.
   - Check the badge at the top right (`Memory: Hindsight` when connected, or `Memory: local fallback` when offline).
2. **Generate Content & Compare Memory:**
   - Open **Reel Script**, enter a topic, and leave **Memory ON / OFF (Compare side by side)** checked to view how recalled facts and winning hook patterns shape the script vs. a cold prompt.
   - Use **Caption & Hashtags** (with **Copy**) or **AI Chat** for ongoing strategy advice.
   - Inspect the **"Why I suggested this"** list beneath every output to see which memories were recalled.
3. **Teach the Agent With Feedback & Real Metrics:**
   - Click **Good** or **Not my style** (with a reason) on generated scripts/captions to store `PREFERENCE:` facts.
   - Go to **Campaigns**, add new campaigns, and click **Enter results** to record `reach`, `engagement %`, and `saves`.
4. **Review Learned Insights:**
   - Visit **Analytics** and click **Refresh** to view hook/format performance tables alongside Hindsight's synthesized reflection.

---

## Running Tests

From `creatorpilot/` (with your virtual environment activated):

```bash
python test_acceptance.py
```

Individual stage checks are also included in `creatorpilot/`:
- `python test_memory.py` — verifies Hindsight `retain`, `recall`, `reflect`, and local fallback
- `python test_llm.py` — verifies Groq completion and model selection

---

## How to Contribute

1. **Fork & Create a Branch:**
   ```bash
   git checkout -b feat/your-feature-name
   ```
2. **Keep Secrets Out of Git:**
   - Never commit `.env`, API keys, `.venv/`, `__pycache__/`, or runtime `data.json` files (already ignored in `.gitignore`).
3. **Keep Code Modular & Tested:**
   - Place memory/Hindsight changes in `creatorpilot/memory.py`, Groq prompt/model logic in `creatorpilot/llm.py`, deterministic metrics in `creatorpilot/analytics.py`, and routes in `creatorpilot/main.py`.
   - Keep `creatorpilot/static/index.html` self-contained without external CDN dependencies.
   - Run `python creatorpilot/test_acceptance.py` and verify the UI loads with zero console errors before opening a pull request.
4. **Open a Pull Request:**
   - Describe what changed, which endpoints or UI pages were affected, and paste your test output.
