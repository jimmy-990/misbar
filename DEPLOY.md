# Deploying MISBAR on Render + Neon

The web app runs on **Render**. The data lives in **Neon** (managed Postgres), so it survives restarts and redeploys.
Locally nothing changes: without `DATABASE_URL` the app still uses `data/misbar.db` (SQLite).

## What was changed for deployment

| File | Change |
|---|---|
| `misbar_core/db.py` | Two backends. If `DATABASE_URL` is set, it uses Postgres (psycopg 3) and translates the app's SQLite-style SQL. Reconnects automatically when Neon suspends an idle database. |
| `misbar_core/core.py`, `server.py` | Three SQLite-only queries rewritten to work on both (`last_insert_rowid`, two-argument `MAX`, `SUM` of a comparison). |
| `init_db.py` (new) | Creates the tables and loads the demo simulation (18.5 days of 5-minute readings run through the real MISBAR engine). On Neon it generates the data locally in ~25 s and copies it in bulk. Does nothing if the data is already loaded. |
| `render.yaml` | Build runs `init_db.py`; asks for `DATABASE_URL`; region Frankfurt. |
| `requirements.txt` | Adds `psycopg[binary]`. |

Tested against PostgreSQL 16: all smoke tests (24), chatbot tests (70) and engine/AI tests (19) pass, and a dropped connection is recovered on the next request.

---

## Step 1: Create the Neon database (5 minutes)

1. Sign in at https://neon.tech and click **New Project**.
2. Name: `misbar`. Postgres version: the default. **Region: AWS Europe Central 1 (Frankfurt)**. It must be the same region as Render, or every page gets slow.
3. Open the project and click **Connect**. Copy the connection string. It looks like:
   `postgresql://neondb_owner:XXXX@ep-xxxx.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`
4. Keep this string private: it is the database password.

You do not need to create any tables. The deploy does it.

## Step 2: Put the code on GitHub

Create a **private** repository named `misbar` on GitHub (no README), then from this folder:

```bash
git init
git add .
git commit -m "MISBAR ready for Render + Neon"
git branch -M main
git remote add origin https://github.com/<your-user>/misbar.git
git push -u origin main
```

Check on GitHub that **`.env` and `data/` are NOT in the repository** (`.gitignore` already excludes them).

## Step 3: Create the service on Render

1. Sign in at https://render.com with GitHub.
2. **New → Blueprint** and choose the `misbar` repository. Render reads `render.yaml`.
3. It asks for two values:
   - `DATABASE_URL`: the Neon string from step 1.
   - `GROQ_API_KEY`: your Groq key for the chatbot (you can leave it empty; reports and PDFs still work).
4. Click **Apply**. In the build log you should see:
   ```
   loading the demo data into postgres ...
     readings: 5328 rows
     hours: 443 rows
   demo data loaded
   ```
5. When the deploy is live, the link is at the top of the service page, like `https://misbar-xxxx.onrender.com`.

(Without Blueprint: **New → Web Service**, choose the repo, Runtime Python, Region Frankfurt,
Build `pip install -r requirements.txt && python init_db.py`, Start `python server.py`,
Health check `/api/meta`, then add the environment variables from `render.yaml`.)

## Step 4: Check it works

- `https://<your-link>/api/meta` returns JSON.
- Log in with the demo accounts:

| Role | Email | Password |
|---|---|---|
| System admin | admin@misbar.sa | Misbar@2026 |
| ETMA | etma@misbar.sa | Etma@2026 |
| Auditor | auditor@misbar.sa | Audit@2026 |
| Facility manager | manager@f1.sa | Manager@2026 |
| Environmental engineer | engineer@f1.sa | Engineer@2026 |
| Pending factory | manager@f4.sa | Manager@2026 |

- In the admin or ETMA account, use the simulation controls (start, +6 h, +24 h) to move the demo clock.
  Every reading is saved in Neon, so the state is kept after a restart.

## Judging day

- **Render free plan sleeps after 15 minutes without visits**, and the first visit then takes about a minute.
  Either upgrade the service to **Starter** for that day (Settings → Instance Type) or open the link 2 minutes before you present.
- Neon free also pauses when idle; it wakes in under a second and the app reconnects by itself.
- The data shown is **simulated** for the device (the badge «قراءات الأجهزة: محاكاة» stays on screen); the AI station page uses real EPA data.

## Reset the demo to the starting point

In Render → Environment, add `MISBAR_RESET_TOKEN` with any new value (for example `2026-11-28`) and click
**Manual Deploy → Deploy latest commit**. The demo data reloads once. Later restarts with the same value do nothing.
To reset again, change the value.

From your laptop you can also run: `DATABASE_URL="<neon string>" python init_db.py --reset`

## Troubleshooting

| Symptom | Fix |
|---|---|
| Build fails on the Python version | Set `PYTHON_VERSION` to a version Render lists (e.g. `3.13.5`). |
| `password authentication failed` / `could not connect` | Paste the Neon string again, complete, including `?sslmode=require`. |
| Pages are slow | Render and Neon are in different regions. Put both in Frankfurt. |
| Chatbot answers only shortcuts | `GROQ_API_KEY` is empty or wrong. |
| Old demo state | Use the reset above. |

## Security notes

- The demo accounts are public. Do not enter real company data. Change the admin password after deploying if the link will be shared widely.
- If the project zip that contains `.env` was shared with anyone, create a new Groq key and put the new one in Render.
