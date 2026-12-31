# Lyzr ADK integration

Package: `lyzr-adk==0.1.13`. All calls are in `backend/app/agents/platforms.py`.

## Activate

1. Create a key at https://studio.lyzr.ai.
2. Put it in `backend/.env` as `LYZR_API_KEY`. Never put it in the frontend.
3. Run `python -m scripts.check_lyzr` from `backend`. It makes one real call and prints the agent and session ids.
4. Restart the backend.

The six agents register themselves on first use and then appear in Lyzr Studio. Changing a prompt, schema or model registers a new agent, so old runs keep pointing at the one that produced them.

The model is set in `gitagent/agent.yaml`: `lyzr:openai/gpt-5.2`. If it is withdrawn, use `lyzr:openai/gpt-5.1`. See [PLATFORMS.md](PLATFORMS.md).

| Variable | Default |
|---|---|
| `LYZR_LLM_CREDENTIAL_ID` | Follows the model's provider, for example `lyzr_openai` |
| `LYZR_TIMEOUT_SECONDS` | 180 |
| `LYZR_MAX_ATTEMPTS` | 3 |
| `LYZR_PARALLEL_CALLS` | 1 |

## SDK calls used

```python
studio = Studio(api_key=..., env="prod", timeout=180)
agent  = studio.create_agent(name=..., provider=..., role=..., goal=..., instructions=..., temperature=0.0,
                             top_p=1.0, response_model=Schema, store_messages=False, llm_credential_id=...)
agent  = studio.get_agent(agent_id)
reply  = agent.run(message, session_id=..., user_id=...)
```

## Findings about SDK 0.1.13

- The online docs show `agent.run(response_format=Model)` and `response.structured_output`. The released package has no `structured_output`; it uses `response_model` when the agent is created. This code follows the package.
- `Optional[X]` becomes plain `X` in the schema sent to the model, so it cannot answer null and may invent a value. Our schemas have no optional fields; they use explicit "not found" values.
- The SDK's parser repairs broken JSON. A reply that was cut off could then lose locations silently. We parse strictly and retry instead.
- With `response_model` set, `run()` returns only the parsed object. We fetch the agent without it, so the exact reply can be stored.
- `Studio()` takes about three seconds to build, so one is shared per process.
- An invalid key gives HTTP 403 and an `APIError`, not an `AuthenticationError`.

## Choice of model

OpenAI [switches off GPT-4.1 on 14 January 2027](https://developers.openai.com/api/docs/deprecations). SDK 0.1.13 only accepts models on its own list, and that list does not include the suggested replacement, `gpt-6-luna`. The default is therefore `openai/gpt-5.2`. The fallback is `openai/gpt-5.1`, which ends on 1 April 2027. The live sample runs of 30 December 2026 used GPT-4.1.

## One call at a time

Lyzr can answer simultaneous calls with `402: Credits exhausted` while the account still works. On 31 December 2026, three small calls made one after another succeeded, then of two made together one succeeded and one got the 402. In two full assessments that sent four at once, most calls failed the same way and the summary, which runs alone, succeeded. Calls to Lyzr therefore take turns, across all assessments in the process. The cause inside Lyzr is not known.

## Failures

Rate limits, timeouts, server errors and malformed replies are retried. Bad keys and rejected requests are not. Every attempt is stored. After the last one the run is saved as failed. Nothing in that assessment is green, unless only the Summary agent failed: it runs last and describes findings already made.

While a file has not been read, the platform says so and calls nothing missing. It blocks quote and decline, recommends running the assessment again, and drafts no broker request.

An `APIError` with code 402, "Credits exhausted", means the Lyzr account needs credits. Add them, then use **New assessment** on the submission.

## Real or test?

Each run stores `live`. It is true only for Lyzr's production address. Anything else shows a red banner on every page and a label on each run.

## Privacy

Submission text is sent to Lyzr and to the model provider behind it. Check both agreements before using real submissions.
