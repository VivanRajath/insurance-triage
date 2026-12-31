# Agents defined with GitAgent

The six agents are files in the [GitAgent (OpenGAP)](https://github.com/open-gitagent/gitagent-protocol) format, an open standard for keeping agents in a git repository.

```
backend/gitagent/
  agent.yaml              the team: the model, and which agents exist, in workflow order
  SOUL.md                 what the team is for
  RULES.md                rules every agent receives
  agents/<name>/
    agent.yaml            name, version, output schema
    SOUL.md               role and goal
    RULES.md              instructions
```

`app/agents/definitions.py` loads these files when the backend starts, and stops with a clear error if one is incomplete. They are the only copy of the prompts. The model is chosen there too; see [PLATFORMS.md](PLATFORMS.md).

A seventh folder, `agents/ask`, is the question assistant. It is not in the list in the top `agent.yaml`, because it is not a step in the workflow.

## Change an agent

1. Edit its `RULES.md` or `SOUL.md`, and raise `version` in its `agent.yaml`.
2. Check the format: `npx @open-gitagent/opengap@0.5.0 validate -d gitagent/agents/tiv`
3. Commit, then restart the backend. The changed agent is registered on Lyzr at its next run.

Every agent run writes its version to the audit trail, for example `1.0.0+` and a fingerprint of the text. The fingerprint changes with any edit to that text, even if someone forgets to raise the version.

A new agent also needs an output schema in `app/agents/schemas.py` and a step in `app/agents/pipeline.py`. Adding a folder alone does not put it in the workflow.

## What is not used

GitAgent supplies the definitions, not the runtime. Its own Lyzr runner (`opengap run --adapter lyzr`, version 0.5.0) sends no output schema, turns on message storage and uses temperature 0.3. This project needs strict JSON, no stored broker data and temperature 0, so the backend calls Lyzr through `lyzr-adk`. The separate `gitagent` 3 program has no Windows build listed.

The `platform:model` form is this project's reading of GitAgent's `model` field. GitAgent's own export commands do not know the `lyzr:` prefix.
