# Deploying on Render

`render.yaml` creates a PostgreSQL database and one web service. The `Dockerfile` in the top folder puts the website and the backend in that one service, so there is one wait after a quiet spell instead of two, and the backend has no public address of its own.

## Cost

**$0.** Everything is on Render's [free plan](https://render.com/docs/free), read on 31 December 2026. Its limits:

- The service sleeps after 15 minutes without visitors. The next visitor sees Render's loading page while it starts.
- A workspace gets 750 free hours a month, enough for one service that never sleeps.
- The database expires 30 days after creation and is deleted 14 days after that. Create it close to the day you need it.

To remove the sleep, change `plan: free` to `plan: starter` on the web service ($7 a month).

Measured on 31 December 2026 in Docker on a PC, limited to the free plan's 0.1 CPU and 512 MB:

| Step | Time |
|---|---|
| First start with an empty database | 77 s |
| Samples 1 to 5 loaded after that (once only) | 55 s |
| Start after a sleep | 49 s |
| One-click sign-in | 0.3 s |
| Opening a page | 0.3 to 2.5 s |

It used 214 MB of memory after loading the samples, and 382 MB after one submission each through the Google, OpenAI and Claude SDKs (with stand-in servers). Render's own times may differ.

## Steps

1. Push the repository to GitHub.
2. In the [Render dashboard](https://dashboard.render.com), choose **New**, then **Blueprint**, and connect the repository.
3. Render asks for `LYZR_API_KEY`. Paste the key there and nowhere else.
4. Check that both plans say **Free**, then choose **Deploy Blueprint**.
5. Wait until the service says **Live**. The backend creates its tables, the demo users and the appetite guide, then loads samples 1 to 5.
6. Open the address of `tarnfield`. If the inbox is still filling, wait a minute.

## Settings for the public demo

| Setting | Value in `render.yaml` | Effect |
|---|---|---|
| `DEMO_MODE` | `true` | One-click sign-in for the five demo users. Loads samples 1 to 5 once |
| `DEMO_MAX_QUESTIONS_PER_DAY` | `0` | The question assistant is off, for the same reason. Set it to `20`, for example, to switch it on |
| `DEMO_MAX_RUNS_PER_DAY` | `0` | New assessments are off, so visitors cannot spend agent credits. Set it to `3`, for example, once the Lyzr account has credit |
| `DEMO_PASSWORD` | generated | Not needed by visitors |

Visitors can still run the agents with their own key, which they add in **Settings**. Those runs cost you nothing and ignore both limits.

The samples use agent replies saved from live Lyzr runs on 31 December 2026 (`samples/recorded`). The evidence checks, totals, rules and colours run again on the server, and the screen says that the replies were saved.

Every visitor shares the same data, and decisions are permanent. To start again, delete the database in Render and sync the blueprint.

## Check the live site

Use a private browser window, so that no earlier sign-in helps.

- [ ] The sign-in page shows five buttons and no password box.
- [ ] As **Underwriter**, the inbox lists five submissions, and none is still processing.
- [ ] Kestrel shows $9,600,000 against $13,600,000 on **TIV**. Selecting a value highlights its source.
- [ ] Verdant's **Decision** tab blocks quote and decline and allows refer.
- [ ] Ironvale's **Decision** tab asks for the Chief Underwriting Officer.
- [ ] **New assessment** says that new assessments are switched off, or works if you raised the limit.
- [ ] As **Administrator**, **Audit log**, then **Check integrity**, passes.
- [ ] Restart the service in Render. The inbox still lists five submissions.
- [ ] Open the site on a phone.

## Test the images locally

`docker compose up --build` with `DEMO_MODE=true` in `backend/.env`, then open http://localhost:3000. This runs the two parts as separate containers. To try the single container that Render uses, run `docker build -t tarnfield .` and start it with the settings in `render.yaml`.
