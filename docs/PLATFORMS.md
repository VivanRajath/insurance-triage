# Choosing the model

The model is one line in the GitAgent file `backend/gitagent/agent.yaml`, written as `platform:model`:

```yaml
model:
  preferred: lyzr:openai/gpt-5.2
  fallback: []
```

Lyzr is the default and the platform this project was built for. The same six agents, with the same instructions and output schemas, can also run on three others. The workflow, appetite rules, TIV arithmetic, authority limits and audit trail do not change.

| Platform | SDK | Key | Example |
|---|---|---|---|
| `lyzr` | `lyzr-adk` 0.1.13 | `LYZR_API_KEY` | `lyzr:openai/gpt-5.2`, `lyzr:anthropic/claude-sonnet-4-5`, `lyzr:google/gemini-2.5-flash` |
| `openai` | OpenAI Agents SDK, `openai-agents` 0.30.0 | `OPENAI_API_KEY` | `openai:gpt-6.2-sol` |
| `google` | Google Agent Development Kit, `google-adk` 2.17.1 | `GOOGLE_API_KEY` | `google:gemini-3.5-flash-lite` |
| `claude` | Anthropic SDK, `anthropic` 2.25.0 | `ANTHROPIC_API_KEY` | `claude:claude-opus-5-6` |

On Lyzr, only models known to the installed `lyzr-adk` work. A wrong name stops the backend at start, and the error lists the valid ones.

## Switch

1. Once: from `backend`, install the other SDKs into the same environment: `uv pip install --python .venv\Scripts\python.exe -r requirements-platforms.txt`
2. Change `preferred` in `gitagent/agent.yaml`, and put that platform's key in `backend/.env`.
3. Make one real call: `python -m scripts.check_agents`. To try another model first, name it: `python -m scripts.check_agents google:gemini-3.5-flash-lite`.
4. Restart the backend.

- **One agent only:** add the same `model:` block to that agent's own `agent.yaml`.
- **Without a commit:** `AGENT_MODEL=platform:model` in `.env` replaces the files' choice for all six agents.
- **Fallback:** models listed under `fallback` are tried in order when the preferred one fails, for example when credit runs out. The list is empty because broker documents would then also go to that provider. Each attempt is stored with the model that made it.

The choice applies to new assessments. Every agent run stores the platform and model that made it, so earlier results keep their label, and **History**, then **What the agents did**, shows it.

## A person's own key

**Settings** lets anyone who is signed in use their own Lyzr, OpenAI, Google or Anthropic key, with that company's usual model or another they name. It applies to the submissions they add, the assessments they start and the questions they ask.

- The key is checked with the company before it is accepted. The check looks up one record and costs nothing.
- It is kept in an encrypted cookie that page scripts cannot read, tied to the person, and removed at sign-out. While a run needs it, it is also in the server's memory. It is not written to the database, the logs or the audit history, and it is cut out of any error a company sends back.
- The audit log records that a person used their own key and for which company. `own_key` marks those runs and questions.
- If the key fails, the run fails. It never falls back to the server's key or to another company.
- In the public demonstration, these runs do not count towards the daily limits.

The code is `app/own_key.py`. Other companies' keys do not work: each one needs an adapter.

## How it works

`app/agents/platforms.py` has one class per platform. Each runs one agent once and returns the untouched reply. `app/agents/gateway.py` does the rest for all of them: it retries, checks the reply against the schema and records every attempt. To add a platform, write one class, then list it in `PLATFORMS` and in `PLATFORM_NAMES`.

- Rate limits, timeouts and server errors are retried. Bad keys, bad requests and an OpenAI account without credit are not.
- `LYZR_TIMEOUT_SECONDS` and `LYZR_MAX_ATTEMPTS` apply to every platform.
- OpenAI tracing and response storage are switched off, because a trace would hold a copy of the broker's documents.
- On Lyzr, the credential follows the model's provider (OpenAI, Anthropic, Google, Perplexity). For others, set `LYZR_LLM_CREDENTIAL_ID`.
- With Claude, a request declined by a safety check is answered by another Claude model. The run records which model answered.

## Limits

- **On Lyzr, only `openai/gpt-4.1` and `openai/gpt-5.2` have run live.** Other models there passed the SDK's own check and the stand-in server only.
- **Only Lyzr has processed submissions on the live service.** Google passed the one-call check on the live service on 31 December 2026, with `gemini-3.5-flash-lite` and `gemini-3.6-flash`. `gemini-3.8-flash` was overloaded that day (error 503). OpenAI and Claude were tested only with their real SDKs against stand-in servers (`tests/stub_platforms.py`). None of this shows how well those models read full submissions.
- The instructions were tuned on Lyzr with GPT-4.1. Another model may need changes, so run the samples again after switching.
- Agents are registered, and visible in a studio, only on Lyzr. Elsewhere they are defined in this code.
- Broker documents go to whichever provider is chosen. [Google may use free-tier content to improve its products](https://aistudio.google.com/docs/pricing), so use the free tier only with the fictional samples.
