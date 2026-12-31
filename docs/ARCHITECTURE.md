# Architecture

```
Browser ── Next.js (pages, /api proxy) ── FastAPI ── PostgreSQL
                                             │
                                             └── lyzr-adk ── Lyzr Agent API
```

The browser only talks to the Next.js address. Keys and the backend address stay on the server. The session is an httpOnly, SameSite cookie.

## One assessment

```
files ─ parse/OCR ─ [1 Extraction agent, per document] ─ evidence check ─ TIV arithmetic
                                                                             │
                  ┌───────────────┬───────────────┬──────────────────────────┤
           [2 Validation]      [3 TIV]      [4 Appetite]                 [5 Risk]
                  └───────────────┴───────┬───────┴──────────────────────────┘
                                 rules engine, colours
                                          │
                                    [6 Summary] ─ next step ─ people
```

Agents 2 to 5 run in parallel on the same checked facts. The code is `backend/app/agents/pipeline.py`.

| Question | Answered by |
|---|---|
| What does this document say, and where? | Extraction agent |
| Is it really there? | `documents/evidence.py` |
| What is the TIV, and do the sources agree? | `rules/tiv.py` |
| Which guide term does this wording mean? | Appetite agent |
| Which rules apply, and what colour results? | `rules/appetite.py` |
| Who may decide, and what is allowed now? | `rules/authority.py`, `workflow.py` |
| What should the reader see first? | Summary agent |

## Evidence

Every PDF line and spreadsheet cell gets a reference, such as `D1:p2:l14` or `D2:Schedule!F7`. Agents only see text with references and must cite one for each value. The backend then checks that the reference exists and contains the value. Findings lose any reference that does not exist, and a risk factor without evidence is dropped.

What is missing is also decided in code: a required fact is a gap only when no document in the submission states it. Agents' own lists of missing items are kept with their run.

## Colours

- RED: outside appetite, restricted, or a TIV conflict that changes who may decide.
- YELLOW: missing or inconsistent information.
- GREEN: eligible, evidence confirmed, and confidence at or above the guide's minimum.
- GREY: unclear, unconfirmed, or not assessed.

An exception is RED even when its evidence is weak. Administrators can change the mapping, but the server refuses any change that would hide an exception or make an unknown GREEN.

## Versions and history

- Each run creates a new assessment that stores its guide version and the SHA-256 of each document.
- A person's correction is kept separately and applied to the next assessment. The agent's value stays.
- A TIV verification carries over only while the figures are identical.
- PostgreSQL triggers reject UPDATE, DELETE and TRUNCATE on 15 history tables, including the original documents, and any change to the rules of a published guide.
- Audit events form a hash chain. "Check integrity" recalculates it, then recomputes the SHA-256 of every stored file and compares it with the one logged when the file arrived.

`assessments`, `submissions` and `broker_clarification_requests` can change, because they hold workflow status. `clients` can change, because people correct details. Each change also writes an audit event.

## Question assistant

`POST /api/ask` uses one agent call per question. `app/ask.py` picks the records: counts over all submissions, up to three submissions in full (the one on screen, or those the question names), text matches in the others, and a list of up to 60. Each record has an id and a link. The agent may cite only those ids. Python then drops unknown ids and warns about any figure of three or more digits that is not in the records.

There is no vector index or knowledge graph. The facts are already stored as rows with their source, so a search of those rows can link an answer to an exact cell. The word search does not understand synonyms. Every question is kept with its records and exact reply in `assistant_questions`, and in the audit log.

## Tables

Roles, permissions, role_permissions, users, brokers, clients, appetite_guide_versions, appetite_rules, submissions, documents, source_references, assessments, lyzr_agents, agent_executions, extracted_fields, locations, property_schedules, claims, tiv_calculations, findings, recommendations, broker_clarification_requests, clarification_revisions, human_reviews, decisions, audit_events, assistant_questions. They are defined in `backend/app/models.py`; the migrations are in `backend/migrations/versions`.
