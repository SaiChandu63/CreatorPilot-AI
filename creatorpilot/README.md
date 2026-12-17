# CreatorPilot AI

CreatorPilot AI is a self-learning marketing agent for small businesses and social-media creators. It remembers your brand profile, campaign history, real engagement outcomes, and creative preferences using **Hindsight** (by Vectorize) and generates tailored scripts, captions, and strategy recommendations using **Groq**.

## Architecture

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
|  | data.json                 |                     | prompt + facts   |
|  | - brand, campaigns        |---------------------+                  |
|  | - facts (local mirror)    |                                        |
|  +-------------+-------------+                                        |
|                | fallback (keyword overlap)                           |
|                v                                                      |
|  +-----------------------------------------------------------------+  |
|  | memory.py (ThreadPoolExecutor(max_workers=1), 60s timeout)      |  |
|  | - retain_fact() / recall_facts() / reflect_insights()           |  |
|  | - tracks hs_ok -> memory_engine ("Hindsight" | "local fallback")|  |
|  +--------------------------------+--------------------------------+  |
+-----------------------------------|-----------------------------------+
                                    | hindsight-client
                                    v
                    +-------------------------------+
                    |   Hindsight Server / Cloud    |
                    |   Bank: CREATORPILOTAI        |
                    +-------------------------------+
```

---

## Features

- **Persistent Semantic Memory (Hindsight + Local Mirror):** Remembers brand voice, campaign results, and user rejections across sessions, with automatic keyword-overlap local fallback if Hindsight is unreachable.
- **Deterministic Analytics (`patterns()`):** Computes average engagement, average reach, and post counts grouped by hook style and format directly from real campaign results.
- **Groq Content Generation:** Calls `POST https://api.groq.com/openai/v1/chat/completions` (no tool calling) with primary model `openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`, and a labelled demo-mode fallback.
- **Side-by-Side Memory Comparison & Traceability:** Reel Script includes a **Memory ON / OFF** toggle to compare recalled-memory generation vs. no-memory output side by side, and every generated script, caption, and chat reply displays a **"Why I suggested this"** panel listing the recalled memories.
- **Single-File UI (`static/index.html`):** Dark-theme responsive dashboard with 7 pages (Dashboard, AI Chat, Reel Script, Caption & Hashtags, Analytics, Memory, Campaigns) and zero CDN or build-step dependencies.

---

## How Hindsight is used

CreatorPilot uses a single memory bank (`HINDSIGHT_BANK`, default `CREATORPILOTAI`) accessed lazily inside a dedicated single-thread `ThreadPoolExecutor(max_workers=1)` with a `60s` timeout per call (`memory.py`). Every operation is wrapped in `try/except`, mirrored into `data.json` (`facts`), and tracked via `memory_engine` (`"Hindsight"` or `"local fallback"`) on `/api/stats`.

| Operation | Where & When Called | What It Stores / Queries | Fallback Behavior |
|---|---|---|---|
| `client.retain(...)` | After `POST /api/brand`, `POST /api/campaigns`, `POST /api/campaigns/{id}/results`, `POST /api/feedback`, and `POST /api/seed` | Saves dated sentence-style facts prefixed with `BRAND PROFILE:`, `CAMPAIGN PLANNED:`, `CAMPAIGN RESULT:`, or `PREFERENCE:` | Appends to `data.json` `facts` mirror and sets `hs_ok = False` |
| `client.recall(...)` | Before every `POST /api/script` (`use_memory=true`), `POST /api/caption`, and `POST /api/chat` | Retrieves relevant brand, performance, and rejection memories for the task prompt and "Why I suggested this" panel | Keyword-overlap scoring (`local_recall()`) over `data.json` `facts` |
| `client.reflect(...)` | On `GET /api/insights` (Analytics page & Refresh button) | Synthesizes why winning hooks/formats outperform, what to stop doing, and what the audience wants | Groq summary of local `facts` → deterministic best-vs-worst hook summary |

---

## How to Run

### 1. Start Hindsight (Docker or Hindsight Cloud)

**Option A — Local Docker:**
```bash
docker run --rm -it -p 8888:8888 -p 9999:9999 \
  -e HINDSIGHT_API_LLM_PROVIDER=groq \
  -e HINDSIGHT_API_LLM_API_KEY=$GROQ_API_KEY \
  -e HINDSIGHT_API_LLM_MODEL=openai/gpt-oss-120b \
  -v $HOME/.hindsight-docker:/home/hindsight/.pg0 \
  ghcr.io/vectorize-io/hindsight:latest
```
*(API runs on `:8888`, Hindsight UI on `:9999`.)*

**Option B — Hindsight Cloud:**
Set `HINDSIGHT_URL=https://api.hindsight.ai`, `HINDSIGHT_API_KEY=<your-cloud-key>`, and optionally `HINDSIGHT_BANK=CREATORPILOTAI`.

### 2. Install & Run CreatorPilot AI

```bash
cd creatorpilot
pip install -r requirements.txt
```

Set environment variables (or create `.env` from `.env.example`):

**Linux / macOS:**
```bash
export GROQ_API_KEY=your_groq_key
export HINDSIGHT_URL=http://localhost:8888
uvicorn main:app --reload
```

**Windows PowerShell:**
```powershell
$env:GROQ_API_KEY="your_groq_key"
$env:HINDSIGHT_URL="http://localhost:8888"
uvicorn main:app --reload
```

Open `http://localhost:8000`.

### 3. Run Acceptance Tests

```bash
python test_acceptance.py
```
