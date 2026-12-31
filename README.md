# Tarnfield Underwriting Intelligence Platform

Reads broker submissions (PDF and Excel), checks them, and gives underwriters a short assessment in which every value links to its source. Six Lyzr ADK agents prepare the file. People make every insurance decision.

**Live demo: https://tarnfield-flff.onrender.com** Choose a role to sign in; no password is needed. It sleeps when nobody uses it, so the first load can take about a minute. To add a submission or ask a question there, first add your own agent key in **Settings**.

Tarnfield is fictional. So are the appetite guide, the businesses and the brokers.

## Status

| Area | State |
|---|---|
| Intake, OCR, evidence checks, TIV, appetite rules, authority, human workflow, audit | Working and tested |
| Lyzr agents | Built on the published `lyzr-adk` 0.1.13. They need `LYZR_API_KEY`. All six sample sets have run end to end on live Lyzr agents (GPT-5.2, 31 December 2026), with no failed calls in the final run of each |
| Agent definitions | The six agents are [GitAgent](https://github.com/open-gitagent/gitagent-protocol) files in `backend/gitagent`, checked with its validator. The backend loads and runs them. See [docs/GITAGENT.md](docs/GITAGENT.md) |
| Question assistant | **Ask a question** in the side menu answers from the saved records, with a link to the source of each statement. It is a seventh Lyzr agent outside the workflow, and it cannot change anything. Seven questions were answered on live Lyzr (GPT-5.2, 31 December 2026). It has not been measured on a larger set |
| Own agent key | In **Settings**, a person can use their own Lyzr, OpenAI, Google or Anthropic key. It stays encrypted in their browser and is never stored on the server. Tested with stand-in servers, plus a refused fake key on each live service. See [docs/PLATFORMS.md](docs/PLATFORMS.md) |
| Other agent platforms | The same agents can run on the OpenAI Agents SDK, Google ADK or Claude, or on another model within Lyzr, by changing one line in `backend/gitagent/agent.yaml`. Google passed a one-call live check; OpenAI and Claude were tested only against stand-in servers. **None of the three has processed a full submission live.** See [docs/PLATFORMS.md](docs/PLATFORMS.md) |
| Deployment | Live on Render's free plan as one container since 31 December 2026, with samples 1 to 5 loaded from saved agent replies. See [docs/DEPLOY.md](docs/DEPLOY.md) |
| Public demo mode | `DEMO_MODE=true` gives one-click sign-in, limits new assessments a day and loads samples 1 to 5 from agent replies saved from the live Lyzr runs. Those runs are labelled as saved |

Without a key, agent runs are stored as "not configured" and the assessment fails visibly. The application never invents agent output.

## Run it (Windows)

You need Python 3.12, Node 24, PostgreSQL 17 and, for scanned PDFs, Tesseract.

```powershell
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
copy .env.example .env      # then fill in JWT_SECRET, DEMO_PASSWORD and LYZR_API_KEY
cd ..\frontend
npm install
cd ..
.\dev.ps1                   # starts everything and prints the address to open
```

`dev.ps1` keeps its database in `.local\pgdata` and does not touch any other PostgreSQL server. With Docker instead: `docker compose up --build`.

Then, from `backend`:

```powershell
.venv\Scripts\python.exe -m scripts.check_lyzr       # one real agent call, to prove the key works
.venv\Scripts\python.exe -m scripts.seed --samples   # sends scenarios 1 to 5 through the real agents
```

Run `seed --samples` once: each run adds five more submissions.

### Demo accounts

All use the password in `DEMO_PASSWORD`.

| Email | Role |
|---|---|
| imani@tarnfield.example | Underwriting Assistant |
| theo@tarnfield.example | Underwriter |
| renata@tarnfield.example | Senior Underwriter |
| callum@tarnfield.example | Chief Underwriting Officer |
| noor@tarnfield.example | Administrator |

## Demonstration

1. As Imani, add a submission with the four files in `samples/6-live-demo-upload`.
2. Select any extracted value. The original line or cell is highlighted.
3. On **TIV**, see the $600,000 difference. Settle it with a reason.
4. On **Clarification**, edit and approve the drafted request.
5. As Theo, open **Decision**. Quote is blocked: the store is a frame building in South Carolina. Refer it.
6. As Renata, record the final decision, then read **History**.

| Sample | What it shows |
|---|---|
| 1-clean-standard | Complete, within appetite, Underwriter authority |
| 2-tiv-conflict | Application $9.6M, schedule $13.6M, and a duplicated address. The figures fall in different authority bands |
| 3-outside-appetite | Solvent blending that the broker calls "light manufacturing". Low TIV, still a mandatory referral |
| 4-missing-information | No claims history, sprinklers not confirmed at one location |
| 5-cuo-authority | $72.5M TIV. The broker note is a scan, so it is read with OCR |
| 6-live-demo-upload | For the live upload |

Results on live Lyzr agents with GPT-5.2, 31 December 2026. One run each, on these clean sample files:

| Sample | Application TIV | Schedule TIV | Exceptions | Yellow items | Seconds | Agent calls |
|---|---|---|---|---|---|---|
| 1 Bluestem | $8,450,000 | $8,450,000 | 0 | 0 | 61 | 9 |
| 2 Kestrel | $9,600,000 | $13,600,000 | 0 | 2 | 93 | 9 |
| 3 Verdant | $6,900,000 | $6,900,000 | 8 | 0 | 59 | 9 |
| 4 Copper Lantern | $4,150,000 | $4,150,000 | 0 | 5 | 70 | 8 |
| 5 Ironvale | $72,500,000 | $72,500,000 | 0 | 0 | 125 | 9 |
| 6 Saltmarsh | $11,300,000 | $10,700,000 | 2 | 2 | 141 | 9 |

Samples 2 and 3 ran at the same time, as did 5 and 6. Lyzr calls take turns, so their times include waiting for each other.

`python -m scripts.generate_samples` recreates these files and the 22-page guide.

## Confirmed requirements from Dana

These come from the brief and are enforced by the server, not only by the screens.

- Agents prepare. Only people quote, decline or refer, and a reason is required.
- Every appetite exception is referred, whatever the TIV.
- Authority: up to and including $10M Underwriter; above $10M up to and including $50M Senior Underwriter; above $50M CUO.
- An unverified TIV gives nobody authority. Conflicting values are settled by a person.
- Every extracted value links to a page or cell.
- Broker requests need human approval.
- Agent runs, rules, overrides and decisions are recorded and cannot be changed.

## Fictional underwriting assumptions

**Confirm these with the business before any real use.**

- The whole appetite guide: industries, building types, states, ages, limits and claim thresholds.
- TIV is building plus contents plus business income. The tolerance is $1.
- "Restricted", "outside appetite" and "not listed" all count as exceptions.
- A referral goes to a Senior Underwriter, or the CUO when the TIV needs it.
- The person who refers an exception cannot also make the final decision on it.
- Once an exception is found, correcting a value does not remove the duty to refer.
- Assistants may verify a TIV and approve broker requests.
- Submissions are filed under a client by tax number (FEIN), then by name. The same name with two tax numbers is two clients, and an unclear name waits for a person. A client is a record, not a login.
- The priority score, and claims counted over five years.

## Technical decisions

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/LYZR.md](docs/LYZR.md). In short:

- One backend-run workflow with structured handovers, not six chatbots.
- Python calculates totals, rules, colours, referral and authority. Agents never do.
- The software checks that each cited line or cell contains the value.
- If an agent that feeds the checks fails, nothing in that assessment is shown as green. The Summary agent runs last and only describes findings, so its failure leaves the colours as they are.
- An agent can raise a doubt that stops the workflow. It can never clear one.

## Tests

```powershell
cd backend; .venv\Scripts\python.exe -m pytest
```

220 tests use the real API, PostgreSQL, sample files and agent SDKs. Only the agent *servers* are replaced, by `tests/stub_lyzr.py` and `tests/stub_platforms.py`. Without `requirements-platforms.txt`, the tests for the other platforms are skipped. They show that the platform behaves correctly for given agent output. **They say nothing about how well a real model reads documents.** The tests wipe and rebuild `tarnfield_test`, and refuse any database whose name does not end in `_test`.

## Deploy

1. Push the repository to GitHub.
2. On Render, choose New > Blueprint and select it. Enter `LYZR_API_KEY`.

The steps, limits and checks are in [docs/DEPLOY.md](docs/DEPLOY.md).

Environment variables are described in `backend/.env.example` and `frontend/.env.example`.

## Known limitations

- Prompts have had one round of tuning on the sample files only. Accuracy on real broker documents has not been measured. Repeat runs can word findings differently, and an agent can raise a doubt that turns out to be nothing.
- Each assessment makes one Lyzr call per document plus five. When Lyzr credits run out (error 402), the run is marked as incomplete and must be run again.
- No email connection. Submissions are uploaded, and a person sends approved requests and records that.
- Assessments run on threads inside one backend process. A restart marks a running assessment as failed, so it can be run again. High volume needs a job queue.
- Files are stored in PostgreSQL. Large volumes need object storage.
- PDF pages are shown as images, so text cannot be selected. "Open original" gives the real file.
- PDF evidence points to a line, not a word.
- Only PDF and .xlsx files are read. A formula without a saved result is reported and not calculated.
- Sign-in uses demo accounts. There is no single sign-on, password reset or sign-in rate limit.
- The guide PDF is version 1. Later versions exist only in the guide editor.
- The audit chain shows tampering, but a database owner could still remove the protection.
