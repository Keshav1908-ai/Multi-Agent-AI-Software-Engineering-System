# Multi-Agent AI Software Engineering System

Give the system a software requirement in plain language. Four independent agents, orchestrated with LangGraph, turn it into working, tested, reviewed Python code:

- **Planner** turns the requirement into a structured development plan: requirements, tasks, files, acceptance criteria and risks.
- **Developer** writes or revises the source files from the plan and from earlier feedback.
- **Tester** writes a pytest suite from the plan, not from the code, and runs it in a restricted sandbox.
- **Code Reviewer** reviews the code for correctness, security, quality, maintainability and coverage of the requirements.

Failed tests or a rejected review go back to the Developer as feedback, up to a configurable number of correction rounds. A workflow is approved only when **all tests pass and the review is approved**. Passing tests alone never approve a workflow.

A FastAPI backend runs the workflows. A React dashboard ("Relay") shows them live: agent activity, the iteration ledger, the plan, the code with revision diffs, test results, review findings and a ZIP download.

> Docker is not used anywhere. Generated code runs in a process-level sandbox (see [Sandbox and security](#sandbox-and-security)).

---

## Contents

- [Quick start](#quick-start)
- [Credentials and models](#credentials-and-models)
- [Architecture](#architecture)
- [Workflow and routing](#workflow-and-routing)
- [API](#api)
- [Sandbox and security](#sandbox-and-security)
- [Configuration](#configuration)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Adding an LLM provider](#adding-an-llm-provider)
- [Known limitations](#known-limitations)

---

## Quick start

Requirements: **Python 3.12+** and **Node.js 20+**.

```powershell
# Windows (PowerShell)
.\scripts\setup.ps1          # venv, pip install, npm install, frontend build, creates .env
.\scripts\run.ps1            # http://127.0.0.1:8000  (API + dashboard)
.\scripts\run.ps1 -Dev       # backend with reload on :8000, Vite dev server on :5173
```

```bash
# macOS / Linux / Git Bash
scripts/setup.sh
scripts/run.sh               # http://127.0.0.1:8000
scripts/run.sh --dev         # Vite on http://localhost:5173, proxied to :8000
```

The scripts invoke `node node_modules/...` directly rather than `npx`/`npm run`, so they work in paths that contain characters such as `&`.

**Try it without credentials.** Set `LLM_ENABLE_SCRIPTED=true` in `.env`, restart, and choose **Scripted demo** in the model menu. The scripted provider is deterministic and offline. Its first attempt deliberately contains bugs, so the tests fail and the review rejects it. The correction round fixes them, and the workflow completes. The generated tests still run for real in the sandbox. Only the LLM responses are canned.

Manual start, if you prefer:

```bash
cd backend
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt   # .venv/bin/python on POSIX
cd ../frontend && npm install && node node_modules/vite/bin/vite.js build
cd ../backend && .venv/Scripts/python -m uvicorn app.main:app --port 8000
```

---

## Credentials and models

The default provider is Anthropic's Claude, through the official `anthropic` Python SDK. Credentials are read from the environment only. They are never hardcoded and never sent to the frontend.

```bash
ant auth login        # or set ANTHROPIC_API_KEY in .env
```

The SDK picks up the `ant auth login` profile automatically. `GET /api/v1/health` reports `"status": "degraded"` and `anthropic_credentials_detected: false` when it finds no credentials. In that case the Claude presets fail with a clear configuration error, and the scripted demo still works.

Model presets (`GET /api/v1/models`):

| Preset | Model | Effort |
|---|---|---|
| `opus-high` (default) | `claude-opus-5-5` | high |
| `opus-medium` | `claude-opus-5-5` | medium |
| `sonnet-high` | `claude-sonnet-5-5` | high |
| `scripted-demo` (only when `LLM_ENABLE_SCRIPTED=true`) | offline | none |

To replace the presets, set `LLM_MODEL_PRESETS` (a JSON list); `.env.example` shows the format. Requests use streaming, adaptive thinking and JSON-schema structured outputs, so every agent's reply is validated against its Pydantic model. **Refusal fallbacks are on by default.** The `server-side-fallback-2026-07-01` beta with `fallbacks: "default"` lets the API retry a refused request on a suitable model. Set `LLM_REFUSAL_FALLBACK=` (empty) to turn this off.

---

## Architecture

```
 React dashboard (Vite, TS, Tailwind, Monaco)
        │  REST  /api/v1/...          WebSocket /api/v1/workflows/{id}/stream
        ▼
 FastAPI ─── WorkflowManager ── asyncio task per workflow (semaphore-limited)
        │          │                     │
        │          │   LangGraph StateGraph (shared WorkflowState)
        │          │   planner ─► developer ─┬─► tester ───┐
        │          │                ▲        └─► reviewer ─┴─► decide ─► finalize
        │          │                └──────── feedback ────────┘
        │          │
        │          ├── EventBus (live events) ── WebSocket subscribers
        │          └── WorkflowStore (JSON per workflow, atomic writes)
        │
        ├── LLM ProviderRegistry ── AnthropicProvider | ScriptedProvider | (yours)
        └── ProcessSandbox ── isolated interpreter + audit hook + OS limits
```

- **Agents** (`backend/app/agents/`) each have their own system prompt, prompt builder, Pydantic output schema and post-processing:
  - The Developer cannot write files under `tests/`, and its paths are validated.
  - The Tester reuses its suite between rounds unless the Developer disputes a test.
  - The Reviewer runs a policy that overrides approval when there are critical or high findings, any score below 4, or a requirement marked missing.
- **Shared state** (`backend/app/graph/state.py`) holds the fields from the specification: `workflow_id`, `requirements`, `development_plan`, `generated_code`, `test_cases`, `test_results`, `review_feedback`, `iteration_count`, `max_iterations`, `status`, `current_agent`, `error_messages` and `final_output`. It also holds per-round histories of code revisions, test reports, reviews and iterations.
- **Persistence:** each workflow is a JSON file under `DATA_DIR/workflows/`. After a restart, finished workflows load normally. Any workflow that was mid-run is marked `error` with an explanation, never left showing as running.

## Workflow and routing

1. The **Planner** runs once.
2. The **Developer** writes the code.
3. The **Tester** and **Reviewer** run **in parallel** on the same revision, then join at **decide**.
4. **decide** classifies the round:

| Outcome | Condition | Next |
|---|---|---|
| `success` | all tests passed **and** review approved | finalize, `completed` |
| `test_failure` | tests failed, review approved | Developer, or stop if out of rounds |
| `review_failure` | tests passed, review rejected | Developer, or stop |
| `test_and_review_failure` | both failed | Developer, or stop |
| `execution_error` | tests could not run (timeout, collection error, sandbox error) | Developer, or stop |
| `agent_error` | an agent failed after retries (LLM or validation error) | finalize, `error` |

`max_iterations` is the number of **correction rounds** allowed after the first attempt (0–10, default 3). When the rounds run out without success, the workflow ends `failed` and records the reason. The feedback sent back to the Developer contains the failing tests with their messages, the blocking review findings and the unmet requirements.

Retries: LLM calls retry transient errors (SDK `max_retries`). Schema-invalid agent output is regenerated up to `AGENT_OUTPUT_RETRIES` times. Errors that cannot be retried, such as authentication failures or refusals, fail the agent cleanly.

---

## API

Interactive documentation is at **`/docs`** (Swagger) and **`/redoc`** while the server runs. Errors use one envelope:

```json
{ "error": { "code": "not_found", "message": "Workflow 'wf_…' not found.", "details": {} } }
```

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | Service status, LLM credential detection, sandbox limits |
| GET | `/api/v1/models` | Available model presets and the default |
| GET | `/api/v1/stats` | Counts by status |
| POST | `/api/v1/workflows` | Start a workflow. Returns `202` with `workflow_id` |
| GET | `/api/v1/workflows` | List workflows, newest first |
| GET | `/api/v1/workflows/{id}` | Full status: agents, runs, iterations, events |
| POST | `/api/v1/workflows/{id}/cancel` | Cancel a running workflow (`409` if already finished) |
| GET | `/api/v1/workflows/{id}/plan` | Development plan |
| GET | `/api/v1/workflows/{id}/code` | Current files plus every revision |
| GET | `/api/v1/workflows/{id}/tests` | Test files, latest report, history |
| GET | `/api/v1/workflows/{id}/review` | Latest review and history |
| GET | `/api/v1/workflows/{id}/download` | ZIP of code, tests, `pytest.ini`, README and JSON reports (`409` before any code exists) |
| WS | `/api/v1/workflows/{id}/stream` | Live updates: a `snapshot`, then `event` / `state` messages, plus a `ping` every 20 s |

Create a workflow:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/workflows \
  -H "Content-Type: application/json" \
  -d '{"requirements": "Build a Python module with mean, median and mode that rejects empty input.", "max_iterations": 3, "model_preset": "opus-high"}'
```

```json
{ "workflow_id": "wf_3f9a1c2b7d4e", "status": "pending", "current_agent": "planner", "iteration_count": 0, "message": "Software development workflow initialized." }
```

Validation: `requirements` must be 10–8000 characters (configurable), `max_iterations` must be within the allowed range, and `model_preset` must exist. Workflow ids must match `^wf_[0-9a-f]{12}$`, which blocks path traversal into other workflows' files. When the concurrency limit is reached, the API returns `429`.

The dashboard uses the WebSocket and refetches on each event. If the socket drops, it falls back to polling every 2 s and keeps trying to reconnect. Every progress indicator reflects real backend state. None of it is simulated.

---

## Sandbox and security

Generated code never runs in the backend process. Each test run does the following:

1. **Writes files** into a fresh per-run workspace, after validation: no absolute paths, no `..`, no reserved names, no `sitecustomize`/`pytest.ini` overrides, and limits on file count and size.
2. **Starts a separate interpreter**, `python -I -B` with a **scrubbed environment**. No credentials or host variables are inherited.
3. **Installs a PEP 578 audit hook** before any user code is imported. The hook blocks:
   - `subprocess`, `os.system`, `exec*`/`spawn*`, `ctypes` library loading, symlinks and registry writes
   - network access other than loopback, and DNS lookups
   - writes, deletes, renames and `chdir` outside the workspace, and reads outside the workspace and the Python installation
4. **Applies OS limits:**
   - On Windows, a Job Object sets a memory cap, a CPU-time cap, a single-process limit (no children) and kill-on-close.
   - On POSIX, `rlimit`s cap address space, CPU time, file size and open files, and the run gets its own session. The audit hook blocks child processes.
5. **Enforces a wall-clock timeout**, kills the whole process tree when it is exceeded, caps stdout/stderr and replaces host paths in output with `<workspace>`.

Results come from JUnit XML and the coverage JSON. Exit codes are not parsed as text.

Other measures:

- Secrets live only in environment variables or `.env`, which is gitignored.
- The frontend never receives credentials.
- CORS is restricted to `CORS_ORIGINS`.
- Every request body is validated by Pydantic.
- The SPA fallback route only serves files inside `frontend/dist`.

**Honest caveat:** process isolation with audit hooks is **weaker than a container or VM**. Audit hooks are a defence-in-depth policy layer, not a security boundary, and a determined adversary with arbitrary native code execution could bypass them. The OS limits (Job Object or rlimits) are enforced by the kernel. For untrusted multi-tenant use, run the backend under a dedicated low-privilege OS account, or on a disposable VM.

---

## Configuration

Every setting can come from an environment variable or from `.env` (repo root or `backend/`). `.env.example` lists all of them with defaults. The most important:

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | API key. Optional if you used `ant auth login` |
| `LLM_DEFAULT_PRESET` | `opus-high` | Preset used when a request names none |
| `LLM_MODEL_PRESETS` | built-in list | JSON list replacing the presets |
| `LLM_ENABLE_SCRIPTED` | `false` | Adds the offline scripted demo preset |
| `LLM_REFUSAL_FALLBACK` | `default` | Server-side refusal fallback. Empty disables it |
| `DEFAULT_MAX_ITERATIONS` / `MAX_ITERATIONS_LIMIT` | `3` / `10` | Correction rounds |
| `MAX_CONCURRENT_WORKFLOWS` | `4` | Concurrency limit (`429` beyond it) |
| `SANDBOX_TIMEOUT_SECONDS` | `60` | Wall-clock limit per test run |
| `SANDBOX_MEMORY_MB` | `512` | Memory limit per test run |
| `SANDBOX_PYTHON` | backend interpreter | Interpreter for generated tests |
| `DATA_DIR` | `backend/data` | Workflow records and sandbox runs |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Allowed browser origins |
| `LOG_JSON` / `LOG_LEVEL` | `true` / `INFO` | Structured logs (each line carries the `workflow_id`) |

Generated code can import the standard library plus the packages the sandbox interpreter has. By default that is `pytest`, `fastapi`, `pydantic`, `httpx` and `starlette`, all from the backend venv. The Planner and Developer are told this list.

---

## Testing

```powershell
.\scripts\test.ps1      # or scripts/test.sh
```

Or individually:

```bash
cd backend  && .venv/Scripts/python -m pytest -q                  # 79 tests
cd frontend && node node_modules/vitest/vitest.mjs run            # 7 tests
cd frontend && node node_modules/typescript/bin/tsc -b            # type check
```

Backend coverage:

- **Workflow graph:** success on the first pass, every failure outcome, the iteration limit, parallel tester/reviewer, the rule that passing tests alone do not approve, agent errors, and test-dispute handling.
- **Agents:** prompt construction, path validation, the review policy, and exit-code mapping.
- **Real sandbox:** blocked subprocess, network, file escapes and ctypes; timeouts; memory limits; output caps.
- **Anthropic provider:** a mocked SDK covering refusals, `max_tokens`, error mapping and the fallback parameters.
- **API:** validation, 404/409/429, the WebSocket, cancel, persistence across restart, the ZIP download, and a full end-to-end run through the real sandbox with the scripted provider.

Frontend coverage: the API client's error handling, requirement submission, RunLedger rendering, and the WorkflowPage flow, which is driven by a fake WebSocket and mocked fetch.

---

## Project layout

```
backend/
  app/
    agents/        planner, developer, tester, reviewer (+ shared base)
    graph/         LangGraph state, nodes, routing, workflow builder
    llm/           provider interface, Anthropic + scripted providers, registry
    execution/     process sandbox, guard runner (audit hook), OS limits, JUnit parsing
    services/      workflow manager, store, event bus, ZIP archive, presenters
    api/           routes, dependency container, error handlers
    schemas/       agent outputs, workflow models, API contracts
    config/        settings (environment-driven)
  tests/
frontend/
  src/
    pages/         dashboard, new project, workflow
    components/    RunLedger, agent activity, plan/code/tests/review views
    hooks/         live workflow (WebSocket + polling fallback)
    services/      API client, Monaco setup
scripts/           setup / run / test for PowerShell and bash
```

## Adding an LLM provider

1. Subclass `LLMProvider` (`backend/app/llm/base.py`) and implement `async generate(request, output_model) -> LLMResult`. Return a validated instance of `output_model`, and raise `LLMError` subclasses on failure, setting `retryable` correctly.
2. Register it in `ProviderRegistry` (`backend/app/llm/factory.py`) under a provider name.
3. Add a preset with that `provider` through `LLM_MODEL_PRESETS`.

The agents and the graph depend only on the interface.

## Known limitations

- **The live Claude path has not been run end to end in development**, because no credentials were available on the build machine. The Anthropic provider is covered by unit tests against a mocked SDK. The full pipeline (graph, real sandbox, API, dashboard) has been run end to end with the scripted provider.
- Generated projects are Python only, and are tested with pytest.
- Sandbox isolation is process-level, not container-level. See the caveat above.
- Workflow state lives in local JSON files, and workflows run in a single backend process. Running multiple backend replicas would need a shared store and a task queue.
- There is no user authentication. Anyone who can reach the server can create and view workflows, so bind it to `127.0.0.1` or put it behind an authenticating proxy.
