# Deploying on Render

`render.yaml` creates a PostgreSQL database, the backend and the frontend. The frontend reaches the backend over Render's private network.

## Cost

Checked on 31 December 2026 at [render.com/pricing](https://render.com/pricing):

- Two web services on the starter plan: $7 a month each, **$14 a month** together. Free services [sleep after 15 minutes](https://render.com/docs/free) and take about a minute to wake.
- Database: free, but it [expires 30 days after creation](https://render.com/docs/free) and is deleted 14 days after that. The smallest paid database, `basic-256mb`, is $6 a month plus storage.

## Steps

1. Push the repository to GitHub.
2. In the [Render dashboard](https://dashboard.render.com), choose **New**, then **Blueprint**, and connect the repository.
3. Render asks for `LYZR_API_KEY`. Paste the key there and nowhere else.
4. Check the plans and the price shown, then choose **Deploy Blueprint**.
5. Wait until both services say **Live**. The backend creates its tables, the demo users and the appetite guide, then loads samples 1 to 5.
6. Open the address of `tarnfield-frontend`.

## Settings for the public demo

| Setting | Value in `render.yaml` | Effect |
|---|---|---|
| `DEMO_MODE` | `true` | One-click sign-in for the five demo users. Loads samples 1 to 5 once |
| `DEMO_MAX_QUESTIONS_PER_DAY` | `0` | The question assistant is off, for the same reason. Set it to `20`, for example, to switch it on |
| `DEMO_MAX_RUNS_PER_DAY` | `0` | New assessments are off, so visitors cannot spend agent credits. Set it to `3`, for example, once the Lyzr account has credit |
| `DEMO_PASSWORD` | generated | Not needed by visitors |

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
- [ ] Restart the backend in Render. The inbox still lists five submissions.
- [ ] Open the site on a phone.

## Test the images locally

`docker compose up --build` with `DEMO_MODE=true` in `backend/.env`, then open http://localhost:3000.
