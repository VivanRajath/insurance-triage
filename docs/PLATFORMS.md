# Running the agents on another platform

Lyzr is the default and the platform this project was built for. The same six agents, with the same instructions and output schemas, can also run on three others. The workflow, appetite rules, TIV arithmetic, authority limits and audit trail do not change.

| `AGENT_PLATFORM` | SDK | Key | Default model |
|---|---|---|---|
| `lyzr` | `lyzr-adk` 0.1.13 | `LYZR_API_KEY` | `openai/gpt-5.2` |
| `openai` | OpenAI Agents SDK, `openai-agents` 0.30.0 | `OPENAI_API_KEY` | `gpt-6.2-sol` |
| `google` | Google Agent Development Kit, `google-adk` 2.17.1 | `GOOGLE_API_KEY` | `gemini-3.5-flash-lite` |
| `claude` | Anthropic SDK, `anthropic` 2.25.0 | `ANTHROPIC_API_KEY` | `claude-opus-5-6` |

## Switch

1. Once: from `backend`, install the other SDKs into the same environment: `uv pip install --python .venv\Scripts\python.exe -r requirements-platforms.txt`
2. In `backend/.env`, set `AGENT_PLATFORM` and that platform's key.
3. Make one real call: `python -m scripts.check_agents google`. The name is optional and overrides `.env` for this check.
4. Restart the backend.

The platform applies to new assessments. Every agent run stores the platform and model that made it, so earlier results keep their label, and the **Agents** tab shows it.

## How it works

`app/agents/platforms.py` has one class per platform. Each runs one agent once and returns the untouched reply. `app/agents/gateway.py` does the rest for all of them: it retries, checks the reply against the schema and records every attempt. To add a platform, write one class and list it in `PLATFORMS`.

- Rate limits, timeouts and server errors are retried. Bad keys, bad requests and an OpenAI account without credit are not.
- `LYZR_TIMEOUT_SECONDS` and `LYZR_MAX_ATTEMPTS` apply to every platform.
- OpenAI tracing and response storage are switched off, because a trace would hold a copy of the broker's documents.
- With Claude, a request declined by a safety check is answered by another Claude model. The run records which model answered.

## Limits

- **Only Lyzr has processed submissions on the live service.** Google passed the one-call check on the live service on 31 December 2026, with `gemini-3.5-flash-lite` and `gemini-3.6-flash`. `gemini-3.8-flash` was overloaded that day (error 503). OpenAI and Claude were tested only with their real SDKs against stand-in servers (`tests/stub_platforms.py`). None of this shows how well those models read full submissions.
- The instructions were tuned on Lyzr with GPT-4.1. Another model may need changes, so run the samples again after switching.
- Agents are registered, and visible in a studio, only on Lyzr. Elsewhere they are defined in this code.
- Broker documents go to whichever provider is chosen. [Google may use free-tier content to improve its products](https://aistudio.google.com/docs/pricing), so use the free tier only with the fictional samples.
