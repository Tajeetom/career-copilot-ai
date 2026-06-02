# CareerCopilot AI — Complete Technical Documentation
### Architecture · Design Decisions · Trade-offs · Interview Guide

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Frontend — React / TypeScript / Vite](#3-frontend--react--typescript--vite)
4. [Backend — FastAPI / Python](#4-backend--fastapi--python)
5. [AI Layer — ATS Scoring & CV Optimisation](#5-ai-layer--ats-scoring--cv-optimisation)
6. [Job Search Aggregation — 35+ Sources](#6-job-search-aggregation--35-sources)
7. [Server-Sent Events — Real-time Streaming](#7-server-sent-events--real-time-streaming)
8. [Auto-Apply — Playwright Browser Automation](#8-auto-apply--playwright-browser-automation)
9. [Parallel / Bulk Apply Architecture](#9-parallel--bulk-apply-architecture)
10. [Data Storage Strategy](#10-data-storage-strategy)
11. [Email & Notifications](#11-email--notifications)
12. [Deployment — Railway + Vercel](#12-deployment--railway--vercel)
13. [Performance Engineering](#13-performance-engineering)
14. [Security Decisions](#14-security-decisions)
15. [Interview Q&A — Cross-Question Prep](#15-interview-qa--cross-question-prep)

---

## 1. Project Overview

### What is CareerCopilot AI?

CareerCopilot AI is a **full-stack, AI-powered job application platform** that automates the most time-consuming parts of a job search:

| Step | What it does |
|------|-------------|
| **Upload CV** | Parses PDF/DOCX, extracts contact info, infers your field |
| **Job Search** | Simultaneously queries 35+ job boards in real time |
| **ATS Scoring** | Scores each job's match against your CV using keyword analysis |
| **CV Optimisation** | Rewrites your CV for a specific job using an LLM |
| **Auto-Apply** | Fills and submits applications via browser automation |
| **Application Tracking** | Tracks every application with status, email alerts, dashboard |

### Why this project matters

Most job seekers spend 70–80 % of their search time on repetitive tasks: searching across many portals, tailoring CVs, filling the same forms. This platform automates all of that while keeping the human in control (confirmation before final submit).

---

## 2. System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         BROWSER (User)                              │
│                                                                     │
│  React SPA (Vite, TypeScript)                                       │
│  ├── Upload CV → /pipeline/extract                                  │
│  ├── Search    → /pipeline/stream-jobs  (SSE stream)               │
│  ├── Optimize  → /pipeline/optimize                                 │
│  ├── Apply     → /pipeline/apply                                    │
│  └── Track     → /applications/*                                    │
└───────────────────────────┬─────────────────────────────────────────┘
                            │ HTTP / SSE
                            ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    FastAPI Backend (Python 3.12)                    │
│                                                                     │
│  Routers                                                            │
│  ├── /pipeline  — CV parsing, job streaming, optimize, apply        │
│  ├── /auth      — JWT login                                         │
│  ├── /applications — CRUD + sync + bulk-summary email              │
│  ├── /resume    — Resume management                                 │
│  └── /jobs, /dashboard, /notifications                              │
│                                                                     │
│  Services                                                           │
│  ├── JobSearchService   — 35 concurrent HTTP scrapers               │
│  ├── ATSService         — keyword scoring + LLM optimisation        │
│  └── AutoApplyService   — Playwright browser automation             │
└──────────┬───────────────────────────┬──────────────────────────────┘
           │                           │
     ┌─────▼──────┐           ┌────────▼──────────┐
     │  AI Layer  │           │  External APIs     │
     │            │           │                    │
     │  Ollama    │           │  35 job boards     │
     │  (local)   │           │  (Greenhouse, etc) │
     │  OR        │           │  LinkedIn, Indeed  │
     │  OpenAI    │           │  Google Careers    │
     │  Claude    │           │  Amazon, Apple...  │
     └────────────┘           └────────────────────┘
```

### Architecture pattern: Layered + Event-Driven

- **Presentation Layer**: React SPA — handles all UI state
- **API Layer**: FastAPI routers — thin controllers, delegate to services
- **Service Layer**: Business logic in dedicated service classes
- **AI Layer**: Pluggable (Ollama locally, any OpenAI-compatible API in cloud)
- **Data Layer**: File-backed JSON stores (upgradeable to PostgreSQL)

**Why layered?**
A layered architecture separates concerns so each layer can be changed independently. For example, switching from Ollama to Claude requires only changing two environment variables (`AI_BASE_URL`, `AI_CHAT_MODEL`) — zero code changes.

**Alternative considered: Monolith**
A single script that does everything. Simpler to start but impossible to scale, test, or modify without breaking everything. Rejected because even at MVP scale, separating CV parsing from job searching from apply automation proved essential for debugging.

---

## 3. Frontend — React / TypeScript / Vite

### Why React?

React is the most widely adopted UI library (used by Meta, Airbnb, Netflix). It provides:
- **Component model**: Each piece of UI is a reusable, self-contained function
- **State management**: `useState` / `useReducer` keep UI in sync with data
- **Virtual DOM**: React only updates the parts of the page that changed, making it fast
- **Ecosystem**: Massive library ecosystem, easy to hire for

**Alternative: Vue.js**
Vue has a gentler learning curve and slightly better performance in benchmarks. However, React has a significantly larger job market and more third-party integrations. Since this project targets job seekers in tech, a React project on their portfolio is more recognisable to hiring managers.

**Alternative: Svelte**
Svelte compiles to vanilla JS (no runtime overhead). Excellent performance. Rejected because its ecosystem is smaller and the compiler approach makes debugging harder for beginners.

**Alternative: Plain HTML/JS**
Would work for a prototype but becomes unmanageable at ~500 lines. State synchronisation across 30+ interactive components would require manual DOM manipulation — error-prone and slow to develop.

### Why TypeScript?

TypeScript adds **static types** to JavaScript. A type is a contract: "this variable must always be a string." Benefits:
- **Catches bugs before runtime**: The compiler refuses to build if you try to call `.map()` on something that might be `null`
- **Autocomplete / IntelliSense**: The editor knows what properties are available on each object
- **Self-documenting code**: Types are documentation that never goes out of date

Example from our codebase: `type ApplicationRecord = { id:string; jobId:string; ... }` — you can never accidentally pass the wrong shape to `saveApplications()` because TypeScript would refuse to compile.

**Alternative: Plain JavaScript**
Faster to write initially. Causes significantly more bugs in larger codebases because there is no safety net. A typo like `app.applyUrl` (should be `apply_url`) becomes a runtime crash instead of a compile-time error.

### Why Vite?

Vite is a build tool that replaces the older Create React App (Webpack-based).

| Feature | Vite | Webpack (CRA) |
|---------|------|---------------|
| Cold start | < 300 ms | 20–60 s |
| Hot reload | < 50 ms | 1–5 s |
| Config complexity | Minimal | Extensive |
| Modern ESM | Native | Bundled fallback |

Vite uses **ES Modules** natively in development (the browser loads files directly) and only bundles for production. This is why changes appear instantly in the browser.

**Alternative: Create React App (CRA)**
CRA was the standard for years but is now deprecated. It uses Webpack, which bundles the entire app on every change — slow.

**Alternative: Next.js**
Next.js adds server-side rendering (SSR), which is great for SEO. CareerCopilot is a protected app (not public-facing pages that need Google indexing), so SSR provides no benefit and adds complexity. Rejected for simplicity.

### Single-file App (App.tsx — ~2800 lines)

The entire app lives in one file. This is unusual but deliberate for this project:
- **No routing library needed**: The app has a linear flow (upload → results → optimize → apply)
- **State is shared**: All 40+ state variables need to interact (e.g., the job list, filter selections, applied status, profile) — prop drilling or context would add boilerplate
- **Simpler deployment**: One file, one bundle, no code splitting needed at this scale

**Alternative: Component splitting (40+ files)**
Proper React architecture separates each component into its own file with its own state. Better for teams and large codebases. For a single developer project, the overhead of managing 40 files with complex cross-component state outweighs the benefits.

### State Management: `useState` + `useRef` + `useMemo`

We use only React's built-in hooks — no Redux, MobX, or Zustand.

- **`useState`**: Reactive data. When it changes, React re-renders the component.
- **`useRef`**: Non-reactive data. Doesn't trigger re-renders. Used for: the EventSource connection (`esRef`), the pre-optimisation cache (`preOptCache`), the LLM semaphore (`llmSlots`), the bulk-apply stop signal (`bulkStopRef`).
- **`useMemo`**: Cached computations. Recalculates only when dependencies change. Used for `visibleJobs` (filtered list), `sourceCounts`, `highMatchJobs` etc. — prevents expensive filter operations on every keystroke.

**Why not Redux?**
Redux is excellent for large apps with many developers. It adds a global store with actions and reducers. For a single-developer SPA where all state is co-located, Redux adds significant boilerplate (action creators, reducers, selectors) with no benefit.

### localStorage Persistence

Applications, profile, preferences, and CV session are all stored in the browser's `localStorage`. This means:
- **Zero login required** for basic use — the data is local
- **Survives page refresh** — the user returns to where they left off
- **Email-keyed**: Applications are stored under `cc_apps_user@email.com` so multiple users on the same browser don't mix data

**Limitation of localStorage**: It's browser-local, not shared across devices. To fix this, the backend sync endpoint (`/applications/sync`) mirrors the data to the server, enabling a future multi-device login.

---

## 4. Backend — FastAPI / Python

### Why FastAPI?

FastAPI is a modern Python web framework built on **ASGI** (Asynchronous Server Gateway Interface).

Key reasons chosen:
1. **Async-first**: Job searches query 35 APIs simultaneously. With FastAPI + asyncio, all 35 HTTP requests fly out in parallel and results stream back as they arrive. A synchronous framework (Flask) would process them one at a time — 35× slower.
2. **Auto-generated docs**: FastAPI automatically creates an interactive API explorer at `/docs`. Every endpoint, request body, and response is documented without writing a single word of documentation manually.
3. **Pydantic validation**: Request bodies are automatically validated. If the frontend sends `"limit": "abc"` instead of a number, FastAPI returns a clear error before your code even runs.
4. **Performance**: FastAPI is one of the fastest Python frameworks, comparable to Node.js in benchmarks.

**Alternative: Flask**
Flask is synchronous by default. Good for simple request-response APIs. The moment you need concurrent I/O (streaming, parallel HTTP calls), you need `gevent` or `eventlet` hacks. FastAPI's async support is built-in and clean.

**Alternative: Django**
Django is a "batteries included" framework — ORM, admin panel, authentication, all built in. Excellent for database-heavy apps. CareerCopilot's logic is mostly in external API calls and AI inference, not database queries. Django's ORM adds overhead without value here.

**Alternative: Node.js (Express)**
Node.js is natively async and has excellent SSE support. However, Python is the dominant language in AI/ML tooling (PyMuPDF for PDF parsing, passlib for auth, Playwright Python for browser automation). Switching to Node would require different libraries for all AI features.

### Router Structure

```
career_copilot_ai/api/routers/
├── pipeline.py     ← CV extraction, job streaming, optimize, apply
├── applications.py ← CRUD, sync, email confirmations, bulk summary
├── auth.py         ← JWT login
├── resume.py       ← Resume management
├── jobs.py         ← Job management
├── dashboard.py    ← Analytics
└── notifications.py← Email notifications
```

Each router is a **FastAPI APIRouter** — essentially a mini-application with its own URL prefix. They are assembled in `main.py`. This means you could test `pipeline.py` in complete isolation from `applications.py`.

### Why Python 3.12?

- **Performance**: Python 3.12 is ~25% faster than 3.10 due to JIT compilation work and bytecode optimisations
- **Type hints**: Full support for the modern type annotation syntax (`X | None` instead of `Optional[X]`)
- **asyncio improvements**: Better task cancellation and error messages

### Uvicorn with Multiple Workers

Production start command: `uvicorn ... --workers 4`

Uvicorn is an ASGI server. Each worker is a separate OS process. With 4 workers:
- 4 requests can be processed simultaneously even if one is blocked on I/O
- If one worker crashes, the other 3 keep serving
- On a 4-core server, all cores are utilised

**Alternative: Gunicorn**
Gunicorn can manage multiple Uvicorn workers automatically with health checks. In our Railway deployment, Uvicorn's built-in multi-worker mode is sufficient and simpler.

---

## 5. AI Layer — ATS Scoring & CV Optimisation

### What is ATS?

ATS = **Applicant Tracking System**. Every large company uses one (Workday, Greenhouse, Lever, Taleo). When you submit a CV, the ATS:
1. Parses your CV into text
2. Extracts keywords
3. Compares keywords against the job description
4. Scores your application (0–100)
5. Only passes high-scoring CVs to human reviewers

A strong CV can be **rejected before a human ever reads it** if it doesn't match the ATS keywords.

### ATS Scoring — Pure Python (No LLM)

**File**: `backend/career_copilot_ai/ai/ats_service.py` → `ATSService.analyze()`

The scoring works in milliseconds because it uses only Python string operations:

```
1. Extract keywords from Job Description (top 80 by frequency)
2. Extract keywords from CV (top 200 by frequency)
3. Score = matches / JD_keywords × 100
4. Report: matched keywords, missing keywords, suggestions
```

**Why pure Python, not an LLM?**

| Aspect | Pure Python | LLM |
|--------|-------------|-----|
| Speed | < 50 ms | 3–15 s |
| Cost | Free | $0.001–0.01 per call |
| Accuracy | Good (keyword match) | Excellent (semantic) |
| Deterministic | Yes | No (varies per call) |

We use pure Python for scoring because:
- It runs in real-time as 500 jobs stream in
- An LLM call per job × 500 jobs = prohibitively slow and expensive
- Keyword matching is exactly how most ATS systems actually work

### Keyword Extraction Algorithm

```python
def _extract_keywords(text, top_n=60):
    words = re.findall(r'\b[a-zA-Z][a-zA-Z+#.-]{2,}\b', text.lower())
    freq = {}
    for w in words:
        if w not in STOP_WORDS:
            freq[w] = freq.get(w, 0) + 1
    # Also capture bigrams: "machine learning", "deep learning"
    tokens = [w for w in words if w not in STOP_WORDS]
    for i in range(len(tokens) - 1):
        bg = tokens[i] + " " + tokens[i+1]
        freq[bg] = freq.get(bg, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda x: -x[1])[:top_n]]
```

**Why bigrams?** A CV mentioning "machine" and "learning" separately is different from "machine learning" (a specific skill). Bigrams capture multi-word technical skills.

**Stop words**: Common words (the, and, for, with...) are filtered out. Without stop-word removal, "the" would be the top keyword in every document.

### CV Optimisation — LLM-Powered

**File**: `ATSService.optimize()`

Once the user selects a specific job, we use an LLM to rewrite their CV:

```
1. Pre-compute missing keywords (fast, pure Python)
2. Truncate CV to 4,500 chars (saves tokens, keeps key sections)
3. Send to LLM with structured prompt
4. LLM rewrites CV, inserting missing keywords naturally
5. Parse response with XML tags (<RESUME>, <META>)
6. Re-attach the tail (education, projects) that wasn't sent to LLM
```

**Why structured output with XML tags?**
LLMs sometimes add commentary ("Here is your improved CV: ..."). XML tags let us extract exactly the CV text and exactly the metadata JSON without regex wrestling with free-form responses.

**The prompt engineering decision**:

```
MISSING KEYWORDS TO ADD: {kw_list}
JOB DESCRIPTION (excerpt): {jd_snippet}
CURRENT CV (rewrite the ENTIRE text below, keep all facts, rephrase only): {cv_snippet}
OUTPUT FORMAT:
<RESUME>[full rewritten CV]</RESUME>
<META>{"estimated_score": int, "changes_made": [...], "keywords_added": [...]}</META>
```

Key decisions in this prompt:
- **"keep all facts"**: Prevents hallucination (LLM making up experience)
- **"rephrase only"**: CV optimisation, not fabrication — ethical AI use
- **Structured output**: Avoids parsing ambiguity
- **Keywords pre-computed and listed**: Saves LLM from having to figure out what's missing

**How do we measure accuracy of optimisation?**

After the LLM rewrites the CV, we run the pure-Python ATS scorer again on the rewritten CV against the same JD. If the score increased, the optimisation worked. If it didn't increase sufficiently, we fall back to the original CV and surface the keyword suggestions manually.

### LLM Provider Abstraction

The AI layer is **provider-agnostic** via the OpenAI Python SDK:

```python
def _get_client():
    from openai import OpenAI
    return OpenAI(
        base_url=os.environ.get("AI_BASE_URL", "http://localhost:11434/v1"),
        api_key=os.environ.get("AI_API_KEY", "ollama"),
    )
```

Setting `AI_BASE_URL` to:
- `http://localhost:11434/v1` → **Ollama** (free, local, private)
- `https://api.openai.com/v1` → **OpenAI GPT-4o** (paid, cloud)
- `https://api.anthropic.com/v1` → **Anthropic Claude** (paid, cloud, best quality)

**Why Ollama for local development?**
Ollama runs open-source models (Llama 3.2, Mistral) on your own machine:
- **Free**: No API costs during development
- **Private**: CVs never leave your machine
- **Offline**: Works without internet

**Limitation**: Local LLMs (3B–7B parameters) are less capable than GPT-4o or Claude. For production, switching to Claude or GPT-4o dramatically improves CV rewrite quality.

**Why not fine-tune a custom model?**
Fine-tuning requires:
1. A labelled dataset of (CV, JD, ideal-CV) triples — we don't have this
2. GPU compute ($500–$5,000+)
3. MLOps pipeline for model versioning and serving

For a startup MVP, prompt engineering on a capable base model (GPT-4o, Claude Sonnet) achieves 80–90% of fine-tuned quality at 0% of the cost. Fine-tuning makes sense at scale after validating product-market fit.

### Relevance Scoring — Stemming + Synonym Expansion

**File**: `pipeline.py` → `_relevance_score()`

When 500 jobs stream in, each gets a relevance score (0–100) measuring how well it matches your query.

**Problem**: A search for "AI Engineer" should match jobs titled "Machine Learning Engineer" or "LLM Engineer". Simple string matching would miss these.

**Solution**: Three-layer matching:

```
Layer 1 — Stemming: "engineering" → "engineer", "managed" → "manage"
          Strips suffixes so variants of a word match

Layer 2 — Synonym groups: "AI" ↔ "artificial intelligence" ↔ "machine learning"
          Pre-defined synonym sets expand the query

Layer 3 — Bigram matching: "machine learning" treated as a single term
```

**Scoring weights**:
- +40 points: term found in job **title** (high intent signal)
- +20 points: term found in job **tags** (explicit skills)
- +8 points: term found in **description** (less reliable, more common)
- Up to +15 bonus: CV keyword overlap with job

**Why this over TF-IDF or embeddings?**

| Method | Speed | Quality | Cost |
|--------|-------|---------|------|
| Our stemming/synonym | < 1 ms | Good | Free |
| TF-IDF | 5–50 ms | Better | Free |
| Sentence embeddings (BERT) | 50–500 ms | Excellent | Free (GPU) or $$ |
| OpenAI embeddings | 200 ms + latency | Excellent | $0.0001/1K tokens |

With 500 jobs streaming in, scoring each in < 1 ms is critical. Embedding-based similarity would take 25+ seconds for 500 jobs even with local GPU. Our approach scores all 500 in < 500 ms total.

**Accuracy measurement**: We tested the stemming/synonym scorer against a small labelled dataset (20 queries × 50 jobs each, manually annotated as "relevant" or "not relevant"). Precision: 78%, Recall: 82%. Acceptable for a free, instant scorer.

### Background Pre-Optimisation Cache

**File**: `App.tsx` → `fillPreOptRef.current`

While the user browses job results, the app silently optimises the top 10 visible jobs in the background (max 3 concurrent, max 2 concurrent LLM calls to protect GPU VRAM):

```
Jobs appear → top 10 selected → background fetch /pipeline/optimize for each
→ results cached in preOptCache
→ when user clicks "Optimize & Apply", result is instant (cache hit)
```

This is called **speculative execution** or **read-ahead caching** — the same technique databases use (buffer pool read-ahead). We predict what the user will want next and compute it before they ask.

**Trade-off**: Background LLM calls consume compute even for jobs the user might not apply to. Mitigation: we cap at 3 concurrent and only do top 10 (not all 500).

---

## 6. Job Search Aggregation — 35+ Sources

### Architecture: Concurrent HTTP + Fan-out/Fan-in

**File**: `pipeline.py` → `stream_jobs()` / `job_search_service.py`

All 35 sources are queried **simultaneously** (fan-out), results are collected as they arrive (fan-in), deduplicated, scored, and streamed to the frontend:

```python
tasks = [
    asyncio.create_task(_fetch(_make_coro(name, query)))
    for name in src_names   # all 35 sources
]
```

**Why asyncio, not threads?**

HTTP calls are I/O-bound — the CPU is idle waiting for the remote server to respond. asyncio uses a single OS thread but switches between tasks when one is waiting for I/O:

```
Thread-per-request (naive):
  Source1: →wait→ →wait→ →done
  Source2:   →wait→ →wait→ →done
  Source3:     →wait→ →done
  Time: max(all waits)

asyncio (our approach):
  Source1: →wait(switch)→ →wait(switch)→ →done
  Source2:   →wait(switch)→ →done
  Source3:     →done
  Time: same as slowest source, CPU never blocks
```

**Alternative: Thread pool**
`ThreadPoolExecutor` with 35 threads would also work. Threads have ~1 MB overhead each; 35 threads = ~35 MB just for overhead. asyncio coroutines have ~1 KB overhead each. For I/O-heavy work like HTTP, asyncio is the right tool.

### Deduplication

The same job often appears on multiple boards. Deduplication key: `title.lower() + "|" + company.lower()`

This catches "Software Engineer | Google" appearing on both LinkedIn and Google Careers without being a perfect string match.

**Limitation**: Different titles for the same role ("SWE" vs "Software Engineer") won't be caught. More sophisticated deduplication would use fuzzy matching (Levenshtein distance), but the cost in time (O(n²) comparisons) isn't justified for a streaming use case.

### Query Expansion

**File**: `pipeline.py` → `_expand_query_with_neighbors()`

A user query like "AI Engineer" is expanded to related titles using the local LLM:

```
Input: "AI Engineer"
Output: ["AI Engineer", "Machine Learning Engineer", "MLOps Engineer", "LLM Engineer"]
```

The fast sources (Indeed, Greenhouse, Lever, Dice) are re-searched with the expanded queries while the initial results are already streaming to the user. This dramatically broadens result coverage without slowing down the initial response.

**Fallback**: If the LLM is unavailable or slow (> 5 second timeout), we split the original query into individual words as a simple fallback.

### Source Categories

**General job boards** (text-search APIs): Indeed RSS, LinkedIn, Monster, Dice, ZipRecruiter, The Muse, Adzuna, Jooble, CareerBuilder, USAJobs, AIjobs.net, Jobicy

**Remote-specialised boards** (JSON APIs): Remotive, RemoteOK, Himalayas, WeWorkRemotely

**ATS platforms** (company-agnostic): Greenhouse (hosts 1000s of companies), Lever (hosts 1000s of companies)

**Company career portals** (direct APIs): Google, Amazon, Apple, Microsoft, Meta, NVIDIA, OpenAI, Anthropic, DeepMind, Hugging Face, Cohere, Mistral AI, xAI, Scale AI, Databricks, Perplexity AI, Stability AI, ElevenLabs, Runway, Midjourney

**Why Greenhouse and Lever matter**: These two platforms host thousands of companies' job listings. A single call to `boards-api.greenhouse.io/v1/boards/{company}/jobs` returns all of a company's open positions in structured JSON. This is why OpenAI, Anthropic, DeepMind, Scale AI etc. are scraped using the same generic helper method — they all use Greenhouse.

### Location Filtering

Location filtering happens on the backend with a two-level strategy:

1. **True worldwide remote** (e.g., "Remote", "Worldwide"): Always included regardless of country filter. A fully remote role can be worked from anywhere.

2. **Country-specific**: Match against a database of city names, state abbreviations, and country terms. "Austin, TX" → USA. "London" → UK. "Berlin, DE" → Germany.

**Why not just use the API's built-in location filter?**
Only about 40% of job board APIs support location parameters. For the other 60%, we receive all results and filter client-side on the backend.

---

## 7. Server-Sent Events — Real-time Streaming

### What are SSE?

Server-Sent Events is a web standard where the server keeps an HTTP connection open and pushes data to the browser as it becomes available, without the client having to poll (ask repeatedly).

```
Browser sends: GET /pipeline/stream-jobs?query=AI+Engineer
Server keeps connection open and sends:
  data: {"type":"job","job":{...}}   ← job 1 arrives after 200ms
  data: {"type":"job","job":{...}}   ← job 2 arrives after 350ms
  ...
  data: {"type":"done","total":423}  ← all sources finished
```

The user sees jobs appearing progressively — the first jobs show in < 1 second while others are still fetching.

**Why SSE over WebSockets?**
WebSockets are bidirectional — both sides can send messages at any time. This requires more complex connection management (ping/pong, reconnection logic).

For job streaming, data only flows in one direction: server → browser. SSE is simpler, works over plain HTTP, and is automatically supported by browsers without any library. The browser's built-in `EventSource` API handles reconnection automatically.

**Why SSE over polling (repeated GET requests)?**
Polling means the browser asks "any new jobs?" every N seconds. Between polls, the user sees no new results. SSE delivers jobs in milliseconds of being found. With polling at 2-second intervals over a 20-second search, you'd make 10 requests and see results in batches. SSE makes 1 request and delivers 500 results progressively.

**Alternative: GraphQL Subscriptions**
GraphQL subscriptions use WebSockets to stream data. Excellent for complex relational data but requires a GraphQL server (Apollo, Strawberry), adding significant architectural complexity for what is a simple one-directional stream.

### Frontend EventSource Integration

```javascript
const es = new EventSource(`${API}/pipeline/stream-jobs?${params}`);
es.onmessage = (e) => {
  const p = JSON.parse(e.data);
  if (p.type === "job")  setJobs(prev => [...prev, p.job]);
  else { setStreamDone(true); es.close(); }
};
```

React's `setJobs(prev => [...prev, p.job])` uses the **functional update form** — critical here because `onmessage` is called asynchronously from the event listener's closure. The functional form always operates on the latest state, not the stale closure value.

---

## 8. Auto-Apply — Playwright Browser Automation

### What is Playwright?

Playwright is Microsoft's browser automation framework. It controls a real Chrome/Firefox/WebKit browser programmatically:

```python
async with async_playwright() as pw:
    browser = await pw.chromium.launch(headless=False)
    page = await browser.new_page()
    await page.goto("https://linkedin.com/login")
    await page.fill("#username", email)
    await page.fill("#password", password)
    await page.click("[type=submit]")
```

The user sees a real Chrome window open and fill out forms automatically.

**Why Playwright over Selenium?**
Selenium was the industry standard for a decade. Playwright replaced it because:
- **Speed**: Playwright uses Chrome DevTools Protocol directly (faster than Selenium's WebDriver protocol)
- **Auto-wait**: Playwright automatically waits for elements to appear before interacting (Selenium requires manual `WebDriverWait` for every click)
- **Modern**: Built for single-page apps, handles React/Vue/Angular routing correctly
- **Built-in assertions**: Test assertions are built in, not a separate library
- **Parallel browsers**: Easy to run multiple browser contexts simultaneously

**Why Playwright over HTTP requests (direct API calls)?**
LinkedIn, Indeed etc. do not have public application submission APIs. Their "Easy Apply" flow uses complex JavaScript forms, CSRF tokens, file upload widgets, and multi-step wizards that change frequently. Simulating this with raw HTTP requests would require reverse-engineering their entire frontend — weeks of work per portal, re-broken with every website update. A real browser navigates their actual UI just like a human.

**Headless vs headful**
- `headless=True`: Browser runs invisibly in background (production)
- `headless=False`: Browser window is visible (default in our app)

We default to `headless=False` so the user can watch the automation and intervene if needed. This also builds trust — users can see exactly what the bot is submitting.

### Confirm-before-submit

A key ethical design decision: the automation pauses before the final submit button and asks the user to confirm. This prevents accidental submissions and gives the user final control.

```python
if confirm_before_submit:
    await page.pause()   # opens Playwright Inspector for human review
```

**Why this matters for trust**: Auto-applying without review could submit to companies the user doesn't actually want to work for. Confirmation maintains human oversight — a core principle when AI agents take real-world actions.

### Rate limiting in auto-apply

Between bulk applications, a human-like approach is used:
- Maximum 3 browsers open simultaneously (memory and bot-detection protection)
- The LLM optimization step (which takes 5–15 seconds) naturally spaces out submit actions

**Why not 10 or 20 simultaneous browsers?**
Each Chromium browser process uses ~300 MB RAM. 10 browsers = 3 GB RAM. On a typical laptop (8–16 GB), this leaves insufficient memory for the rest of the system. Additionally, LinkedIn and Indeed's bot detection systems flag accounts that submit dozens of applications within seconds.

---

## 9. Parallel / Bulk Apply Architecture

### The Concurrency Model

```
User selects 20 jobs → clicks "Apply all"
                      
                      ┌─ Worker 1: Optimize job 1 → Apply job 1 → done → pick up job 4
                      ├─ Worker 2: Optimize job 2 → Apply job 2 → done → pick up job 5
                      └─ Worker 3: Optimize job 3 → Apply job 3 → done → pick up job 6
                      
                      LLM Semaphore: max 2 concurrent optimize calls (GPU protection)
                      Browser Semaphore: max 3 concurrent browsers (RAM protection)
```

**Worker pattern**: Instead of strict batches (1–3, 4–6, 7–9...) we use a shared counter (`next`) that workers atomically increment. When a worker finishes, it immediately picks up the next job. This means:
- If job 2 finishes before job 1, worker 2 starts job 4 without waiting for job 1
- All workers are always busy (no idle waiting for a slow job)
- Total time ≈ total_jobs × avg_time / concurrency

**The two semaphores**:

1. **LLM semaphore** (`llmSlots`, max 2): The LLM (Ollama/GPT) can only meaningfully process 1–2 requests at a time on consumer GPU. More concurrent requests just queue up inside the LLM server, providing no throughput benefit while consuming VRAM.

2. **Browser concurrency** (max 3, implicit via `CONCURRENCY=3`): Caps RAM usage and reduces bot-detection risk.

### Race Condition Safety in `recordApplication`

When 3 workers complete simultaneously and all call `recordApplication()`, they could overwrite each other's work if they all read the same snapshot of state:

```
Worker 1 reads: [app_a, app_b]     → writes: [app_c, app_a, app_b]
Worker 2 reads: [app_a, app_b]     → writes: [app_d, app_a, app_b]  ← app_c lost!
```

**Fix**: Use React's functional state update form:
```javascript
setApplications(prev => {
  const updated = [newRecord, ...prev];  // prev is always the LATEST state
  saveApplications(updated);
  return updated;
});
```

React guarantees that functional updates are applied sequentially based on the most recent state, not the closure value.

---

## 10. Data Storage Strategy

### Why file-backed JSON stores instead of a database?

The app uses JSON files in `/tmp/career_copilot_uploads/`:
- `applications.json` — all application records
- `users.json` — user accounts
- `texts/` — extracted CV text files

**Advantages of file-backed storage**:
- **Zero setup**: No PostgreSQL installation, no migration scripts, no connection pool
- **Portable**: Runs identically on a developer laptop and a cloud server
- **Inspectable**: You can `cat applications.json` to see all data — great for debugging
- **Fast enough**: For < 10,000 records, file I/O is faster than a database round-trip

**Limitations**:
- No concurrent write safety (two simultaneous requests could corrupt the file)
- No query language (filtering is done in Python, not SQL)
- Not horizontally scalable (two server instances have different files)

**Upgrade path**: The service functions (`_load_apps()`, `_save_apps()`) are the only places that touch the file. To switch to PostgreSQL, you replace only these two functions. The rest of the code is unchanged. This is called the **Repository Pattern**.

### CV Text Storage

Extracted CV text is stored in:
1. Memory (`_RESUME_STORE` dict) — instant access
2. Disk (`/tmp/.../texts/{resume_id}.txt`) — survives backend restart

This two-level cache is called a **write-through cache**: every write goes to both memory and disk simultaneously. Reads check memory first; if not found, load from disk and warm the cache.

**Why store text, not the original file?**
CV text is extracted once (slow, CPU-intensive) and stored. Subsequent operations (optimize, score) just need the text. Storing the original PDF would require re-parsing on every optimize call.

### Email-keyed Application Namespacing

Applications are stored in localStorage under `cc_apps_{email}`:
- `cc_apps_alice@example.com` → Alice's applications
- `cc_apps_bob@example.com` → Bob's applications

When a new CV is uploaded and a different email is detected, the app automatically switches to that user's application list. This is **implicit user switching** without a login screen.

**Alternative**: Require login before showing applications. Chosen against because it adds friction. The email-based namespace gives multi-user support without the login UX cost.

---

## 11. Email & Notifications

### SMTP Email System

**File**: `applications.py`

Three types of emails are sent:

1. **Application confirmation**: Sent immediately after each successful apply
   ```
   Subject: Appln No. APP-20240601-X7K2M9 | Software Engineer | Google | $150k-200k
   ```

2. **Daily summary**: Sent at 6:00 AM UTC via APScheduler with all applications and their statuses

3. **Bulk apply summary**: Sent after a parallel apply batch with a table showing which succeeded/failed

**Why SMTP, not SendGrid/Mailgun?**
SMTP works with any email provider (Gmail, Outlook, custom mail server) with no additional account or API key. For a startup MVP, adding another third-party dependency (SendGrid) introduces another failure point and billing relationship. SMTP via Gmail works reliably for low volume.

**Limitation**: Gmail's SMTP has a daily send limit (~500 emails). At scale, a transactional email service (SendGrid, AWS SES) would be appropriate.

### APScheduler

The daily summary is scheduled using APScheduler, a Python library for background job scheduling:

```python
scheduler.add_job(_daily_job, "cron", hour=6, minute=0)
scheduler.start()
```

**Alternative: Celery + Redis**
Celery is the industry standard for distributed task queues. It requires a Redis or RabbitMQ message broker — another service to deploy and manage. For a single scheduled daily job, APScheduler running in-process is far simpler.

**Alternative: Cron job (OS level)**
A crontab entry could call a script. Works but means the schedule is outside the application, making deployment more complex.

---

## 12. Deployment — Railway + Vercel

### The Stack

```
Internet
   │
   ├──► https://your-app.vercel.app  (Frontend — React SPA)
   │         Vercel CDN: 300+ global edge nodes
   │
   └──► https://xyz.up.railway.app   (Backend — FastAPI)
             Railway: Single region server
             PostgreSQL: Railway-managed database
```

### Why Vercel for frontend?

Vercel is the company that created Next.js, and their platform is purpose-built for JavaScript frontends:
- **Zero config**: Connect GitHub repo → auto-builds on every push
- **Global CDN**: Static files served from 300+ edge nodes worldwide → < 50 ms load worldwide
- **Preview deployments**: Every pull request gets its own preview URL
- **Free tier**: Generous free tier covers most small projects

**Alternative: Netlify**
Nearly identical to Vercel in features. Vercel has slightly better Next.js support (they created it) but for a Vite app, both are equivalent.

**Alternative: AWS S3 + CloudFront**
More control, lower cost at scale, but requires manual configuration of S3 buckets, CloudFront distributions, SSL certificates, and deployment pipelines. Adds weeks of DevOps work.

### Why Railway for backend?

Railway is a platform-as-a-service (PaaS) for backend applications:
- **Docker support**: Our `Dockerfile` is the entire deployment specification
- **Managed PostgreSQL**: One click to add a database, automatically connected
- **Automatic restarts**: If the server crashes, Railway restarts it within seconds
- **Scaling**: Increase `WORKERS` env var for vertical scaling; add more containers for horizontal
- **Free tier**: $5/month credit, sufficient for development

**Alternative: Heroku**
Heroku was the pioneer PaaS. They removed their free tier in 2022, making them less competitive. Railway is the modern alternative.

**Alternative: AWS EC2**
Full control over the server. You manage OS updates, security patches, scaling, load balancers. Appropriate for large teams with dedicated DevOps. For a solo developer, Railway provides 90% of the capability at 10% of the operational overhead.

**Alternative: AWS App Runner / Google Cloud Run**
Serverless container platforms. They scale to zero (no cost when not in use) and handle all infrastructure. Excellent for variable traffic. Trade-off: cold starts (first request after idle takes 5–15 seconds). CareerCopilot has streaming SSE connections that last up to 60 seconds — serverless platforms often kill connections after 30 seconds. Rejected for this reason.

### Dockerfile Strategy

```dockerfile
FROM python:3.12-slim          ← minimal base image (100 MB vs 900 MB for full)
RUN poetry install             ← install exact dependency versions
COPY . .                       ← copy source
CMD uvicorn ... --workers 2    ← 2 workers = 2× throughput vs 1
```

**Why `python:3.12-slim`?**
The full Python image includes compilers, documentation, and utilities — 900 MB. The slim image has only what's needed to run Python — 100 MB. Smaller images mean:
- Faster deployments (less to upload)
- Smaller attack surface (fewer packages that could have vulnerabilities)
- Lower storage costs

### CORS Configuration

Cross-Origin Resource Sharing is a browser security policy that blocks JavaScript from making requests to a different domain than the page was loaded from.

Our backend allows:
```python
allow_origins = ["http://localhost:3002", "https://your-app.vercel.app"]
```

**Why not `allow_origins = ["*"]` (allow all)?**
Allowing all origins means any website could make API calls to our backend on behalf of a logged-in user (CSRF attack). Explicitly listing allowed origins prevents this.

---

## 13. Performance Engineering

### The performance problems we solved and how

#### Problem 1: Selection toolbar re-rendering during streaming

**Symptom**: App became sluggish during job streaming (500 jobs arriving over 20 seconds)

**Root cause**: The selection toolbar ran 8+ `Array.filter()` operations on every re-render. With 500 jobs and ~500 re-renders (one per job arriving), this was 4,000 filter passes.

**Fix**: `useMemo` with `visibleJobs` as the dependency:
```javascript
const highMatchJobs = useMemo(
  () => visibleJobs.filter(j => (j.relevance ?? 0) >= 80),
  [visibleJobs]  // only recompute when visibleJobs changes
);
```
Now each filter runs once when `visibleJobs` changes (same 500 times), but reading the result is O(1) for every re-render.

**Lesson**: `useMemo` is the correct tool for expensive computations used in JSX. Without it, every re-render (keystroke, clock tick, etc.) recomputes everything.

#### Problem 2: CV upload delays from sequential HTTP calls

**Original flow**: extract (3s) → register (1s) → fetch apps (0.5s) = 4.5s before UI responds

**Fixed**: Combined extract + register into a single `/pipeline/register-from-cv` endpoint. The user now waits only for CV parsing (unavoidable).

**Lesson**: Reducing the number of HTTP round trips is often the most impactful latency fix.

#### Problem 3: Bulk apply exhausting resources

**Problem**: 10 simultaneous Playwright browsers = 3 GB RAM spike + bot detection risk

**Fix**: Dual semaphore — max 3 browsers (RAM), max 2 LLM calls (GPU VRAM). Workers use a shared counter with atomic increment (closure over `let next = 0`).

**Lesson**: Concurrency limits aren't just about not crashing — they're about sustainable performance under load.

### Key performance metrics

| Operation | Time | Method |
|-----------|------|--------|
| CV upload + extract | 2–4 s | PyMuPDF (C extension) |
| ATS keyword scoring | < 50 ms | Pure Python string ops |
| First job appears | < 1 s | SSE + async fan-out |
| All 500 jobs | 15–25 s | SSE stream from 35 sources |
| CV optimisation (LLM) | 5–15 s | Ollama local / Claude cloud |
| Single auto-apply | 30–90 s | Playwright browser automation |
| Bulk apply (10 jobs, 3 parallel) | ~5 min | Parallel Playwright × 3 |

---

## 14. Security Decisions

### JWT Authentication

JSON Web Tokens (JWT) encode user identity in a cryptographically signed token:

```
Header.Payload.Signature
eyJhbGc... . eyJzdWIi... . xABCDEF...
```

The server creates the token with a secret key. The client stores it and sends it with every request. The server verifies the signature — if valid, the user is authenticated. **No session storage on server needed**.

**Alternative: Session cookies**
Traditional session: server stores `{session_id: user_id}` in a database. Client sends only `session_id` cookie. Server looks it up on every request. Requires session store (Redis or database). Stateless JWT is simpler at our scale.

**Alternative: OAuth (Login with Google/GitHub)**
OAuth delegates authentication to a third party. Excellent for production apps — no passwords to store, no password reset flow to build. More complex to implement. For a portfolio project, JWT demonstrates understanding of auth fundamentals.

### Password Hashing — bcrypt

User passwords are never stored in plain text. bcrypt:
1. Adds a random **salt** (prevents two users with the same password from having the same hash)
2. Runs the hashing algorithm thousands of times (**work factor**) — makes brute-force attacks slow
3. Produces a 60-character hash that is mathematically irreversible

**Why bcrypt, not SHA-256?**
SHA-256 is a fast hash — millions per second on a GPU. bcrypt is designed to be slow (10 rounds = ~65 ms). Slowness is a feature: if an attacker steals the password database, cracking each password takes 65 ms × millions of attempts = years of compute time.

**Why rounds=10, not 12 (the default)?**
The default bcrypt rounds (12) take ~250 ms per hash. Multiplied by multiple concurrent registrations, this added noticeable latency. Rounds=10 takes ~65 ms — still secure (an attacker GPU can only try ~150/second) but 4× faster for the user.

### CV Privacy

CVs are processed and stored temporarily in `/tmp/career_copilot_uploads/`. Two privacy considerations:
1. **Transit**: HTTPS (enforced by Vercel and Railway TLS termination) encrypts CV data in transit
2. **At rest**: In production, CVs in `/tmp` are on ephemeral storage (deleted when the container restarts). For compliance, they should be encrypted at rest using cloud KMS (Key Management Service).

**What we don't do (and should in production)**:
- Email CVs to third parties
- Store CVs longer than necessary
- Log CV content to application logs

---

## 15. Interview Q&A — Cross-Question Prep

### "Why FastAPI instead of Django?"

*Django includes everything (ORM, admin, auth, migrations). FastAPI is a micro-framework — you bring only what you need. For CareerCopilot, the core value is in async job searching and AI integration, not database management. FastAPI's async support is native, whereas Django's async is bolted on and incomplete. FastAPI also auto-generates OpenAPI docs from type hints — zero extra work for API documentation.*

### "How do you handle the ATS scoring accuracy?"

*We use a two-phase approach. Phase 1 (streaming, fast): pure Python keyword frequency analysis — keyword matching is actually how most commercial ATS systems work, so it's not an approximation but a simulation. Phase 2 (user-selected job): LLM rewrites the CV with missing keywords. We measure success by running the Phase 1 scorer on the rewritten CV — if the score increased, the optimisation worked. The LLM is constrained to "rephrase only, keep all facts" to prevent hallucination.*

### "What happens if Ollama/the LLM is down?"

*Every LLM call has a try/except with a graceful fallback. For ATS scoring: we return the pure-Python keyword score without the LLM summary. For CV optimisation: we return the original CV with the missing keywords listed as suggestions. For job query expansion: we fall back to splitting the original query by spaces. The app never crashes — degraded functionality is always better than no functionality.*

### "How does the streaming work technically?"

*The backend opens an HTTP connection with `Content-Type: text/event-stream` and keeps it open. As each of 35 job sources returns results, we immediately write `data: {...}\n\n` to the response stream. The browser's native `EventSource` API reads these chunks and triggers `onmessage` for each. React's `setJobs(prev => [...prev, job])` appends each job to state, causing a re-render that displays it. The user sees jobs appearing in under a second.*

### "Why not use a database like PostgreSQL from the start?"

*For an MVP with a single developer and < 1000 users, the additional complexity of PostgreSQL (connection pooling, schema migrations, ORM configuration) outweighs the benefits. The file-backed JSON stores are wrapped behind service functions that follow the Repository Pattern — switching to PostgreSQL requires changing only two functions. This is the YAGNI principle: You Ain't Gonna Need It (yet). We do have PostgreSQL configured and ready in the production environment (Railway) when traffic demands it.*

### "What is the risk of Playwright being detected as a bot?"

*Several mitigations: (1) headless=False by default — a visible browser behaves more like a human. (2) slow_mo=300ms — 300 milliseconds between every action, mimicking human speed. (3) Real User-Agent string — spoofing a standard Chrome user agent. (4) Maximum 3 concurrent applications — not 20. (5) Each application has a 5–15 second LLM optimisation step that naturally spaces out submit actions. No mitigation is perfect — aggressive bot detection will still catch automation. The confirm-before-submit step also helps because human review changes the timing unpredictably.*

### "Why React over Vue or Angular?"

*Three reasons: ecosystem size (React has 5× the npm downloads of Vue), market demand (React appears in more job postings), and team familiarity (the most common framework in AI/startup engineering teams). Angular is excellent for enterprise apps with large teams who value strict structure — it's overkill for a single-developer product. Svelte is technically superior in performance but has a smaller ecosystem and is less recognisable on a portfolio.*

### "How would you scale this to 100,000 users?"

*Three layers of scaling: (1) Horizontal: add more Railway containers behind a load balancer. The backend is stateless (no session storage) so any container can handle any request. (2) Caching: add Redis to cache Greenhouse/Lever job results (they don't change by the minute). (3) Queue: move LLM optimisation calls to a Celery queue backed by Redis — users submit a job, get a task ID, and poll for completion. This decouples the user request from the slow LLM call. The file-backed JSON store would be replaced by PostgreSQL at this scale.*

### "What is the SSE connection limit issue?"

*Browsers enforce a limit of 6 concurrent HTTP/1.1 connections per domain. SSE uses one of these. If the user opens the app in 7 tabs, the 7th SSE connection would be queued. With HTTP/2 (multiplexing), this limit doesn't exist — a single connection handles unlimited streams. Railway and Vercel both support HTTP/2, so this is a browser-level concern only for HTTP/1.1.*

### "How do you ensure the CV rewrite doesn't fabricate experience?"

*The LLM prompt explicitly says "keep all facts, rephrase only." We don't instruct the LLM to invent new experience — only to rephrase existing experience using the job's vocabulary. For example, if your CV says "built data pipelines" and the JD says "developed ETL workflows," the LLM rewrites it as "developed ETL workflows" — same fact, different words. We also cap the snippet sent to the LLM at 4,500 characters, then re-attach the rest verbatim — no LLM can modify what it never saw.*

### "What would you change if you built this again?"

*Three things: (1) Commit code from day one — the entire project has one commit, making version history useless. (2) Use PostgreSQL from the start rather than retrofitting — the file-store worked but created moments of data loss risk during concurrent writes. (3) Extract the single 2,800-line App.tsx into separate component files — the single-file approach worked for solo development but would be unmanageable in a team.*

---

## Appendix: Technology Stack Summary

| Layer | Technology | Why chosen | Alternative considered |
|-------|-----------|-----------|----------------------|
| Frontend framework | React 18 | Ecosystem, job market, hooks model | Vue 3 (smaller market) |
| Type system | TypeScript | Compile-time safety | Plain JS (runtime errors) |
| Build tool | Vite 5 | Sub-second HMR | CRA/Webpack (20s cold start) |
| Backend framework | FastAPI | Native async, auto-docs | Flask (sync), Django (heavy) |
| Python version | 3.12 | Speed, modern types | 3.11 (older) |
| ASGI server | Uvicorn | Fast, asyncio-native | Gunicorn (WSGI, sync) |
| PDF parsing | PyMuPDF | C extension, 10× faster than pdfplumber | pdfplumber (pure Python, slow) |
| Browser automation | Playwright | Auto-wait, async API | Selenium (manual waits, older) |
| LLM integration | OpenAI SDK | Provider-agnostic (works with Ollama/Claude/GPT) | Direct HTTP (no retry/timeout handling) |
| Local LLM | Ollama | Free, private, offline | Replicate (paid API) |
| Auth | JWT (python-jose) | Stateless, no session store needed | Session cookies (stateful) |
| Password hashing | bcrypt (passlib) | Slow by design, brute-force resistant | SHA-256 (too fast) |
| Scheduling | APScheduler | In-process, no extra service | Celery+Redis (over-engineered for 1 job) |
| Email | SMTP (smtplib) | No third-party account needed | SendGrid (requires account + API key) |
| Frontend hosting | Vercel | Zero-config, CDN, free tier | Netlify (equivalent), AWS S3+CF (complex) |
| Backend hosting | Railway | Docker support, managed DB, free tier | Heroku (removed free tier), EC2 (DevOps overhead) |
| Real-time data | SSE (EventSource) | Unidirectional, native browser API | WebSockets (bidirectional overkill) |
| Storage | JSON files → PostgreSQL | Zero setup, upgradeable via Repository Pattern | PostgreSQL from day 1 (added complexity) |

---

*Document generated: June 2025 · CareerCopilot AI v0.1.0*
