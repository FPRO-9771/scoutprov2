# Hosting and deployment

How the live ScoutPro site is set up on Google Cloud, and how to release to it.
This is the only deployment document: if something here is wrong, fix it here.

Settings below were read from the live service on 2026-12-07.

## At a glance

| | |
|---|---|
| Site | https://scout.fpro.team |
| Host | Cloud Run service `scoutpro` |
| Google Cloud project | `fpro-web` (also holds `fpro-website`, which serves `fpro.team` and `www.fpro.team`) |
| Region | `us-central1` |
| gcloud account | `admin@fpro.team` |
| Build | From source, no Dockerfile (`gcloud run deploy --source .`) |
| Database | SQLite: a local file on the instance, saved to bucket `fpro-web-scoutpro-db` |
| Settings and keys | Plain environment variables on the service |
| Releases | By hand from a clean `main`; there is no CI |

`admin@fpro.team` and `fpro-web` are not this machine's gcloud defaults (the default
project belongs to unrelated work). Pass them on every command instead of changing the
gcloud config:

```bash
G="--account admin@fpro.team --project fpro-web"
R="--region us-central1"
```

The commands below use `$G` and `$R`. If the login has expired, run
`gcloud auth login admin@fpro.team`.

## How a request is served

```
phone -> scout.fpro.team -> Cloud Run service "scoutpro" (one instance at most)
                              gunicorn: 1 worker, 8 threads
                              SQLite file at /tmp/scoutpro.db
                                 ^ copied down on startup
                                 v copied up after every request that changed data
                            bucket fpro-web-scoutpro-db, mounted at /mnt/scoutdb
```

## What in the repo drives the build

| File | Role |
|---|---|
| `Procfile` | The start command (below). Cloud Run's source build reads it |
| `.python-version` | Python version for the build (3.13) |
| `requirements.txt` | Dependencies; must include `gunicorn` |
| `.gcloudignore` | What is left out of the upload: `.venv/`, `.git/`, `tests/`, `docs/`, `plans/`, `.env`, `*.db` |
| `config.py` | Reads every setting from environment variables |
| `web/db_backup.py` | Keeps the SQLite file in the bucket |

Start command, in order:

1. `python -m web.db_backup restore`: copy the saved database from the bucket
2. `flask db upgrade`: apply migrations
3. `python seed_data.py`: make sure the home teams and games exist
4. `python -m web.db_backup save`: save the result of 2 and 3
5. `gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 app:app`

So migrations run by themselves on every start; there is no separate migration step.

## Service settings

| Setting | Value | Why |
|---|---|---|
| Maximum instances | 1 | The database is one local file (see below) |
| Minimum instances | 0 | The first request after a quiet spell waits for a cold start |
| CPU / memory | 1 CPU / 512 MiB | |
| CPU allocation | Only while serving requests | Background work pauses when the site is quiet |
| Execution environment | Second generation | Needed to mount a bucket |
| Startup CPU boost | On | |
| Request timeout | 300 s | |
| Concurrency | 80 | |
| Public access | Invoker IAM check turned off (`--no-invoker-iam-check`) | The app has its own login |
| Service account | The project's default compute account | It reads and writes the bucket |
| Volume | Bucket `fpro-web-scoutpro-db` at `/mnt/scoutdb` | |
| Domain | Cloud Run domain mapping `scout.fpro.team` -> `scoutpro` | |

Environment variables:

| Name | Value |
|---|---|
| `FLASK_ENV` | `production` (turns on secure cookies) |
| `SECRET_KEY` | secret |
| `DATABASE_URL` | `sqlite:////tmp/scoutpro.db` |
| `DB_SAVE_PATH` | `/mnt/scoutdb/scoutpro.db` |
| `TBA_API_KEY` | secret: The Blue Alliance |
| `FTC_API_USERNAME`, `FTC_API_TOKEN` | secret: FIRST's FTC Events API |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | secret: Google sign-in for `/mcp` (`docs/mcp.md`) |
| `LEAD_MENTOR_EMAILS` | Google addresses, comma-separated, whose AI may say who else can connect (`docs/mcp.md`) |

Changing any of these starts a new revision, which restarts the site.

## The database

Cloud Run's disk is lost whenever the instance stops, so `web/db_backup.py` keeps the
database in a bucket:

- The live database is an ordinary local file, so reads and writes are fast.
- On startup the saved copy is brought down from the bucket.
- After every request that changed data, a snapshot goes back up before the response is
  sent. If that copy fails, the change is still in the live file and goes up with the
  next save.
- If the bucket is not mounted the app refuses to start, so an empty database can never
  be saved over the real one.

This is why the service is limited to one instance and one gunicorn worker: two would
each hold their own copy and overwrite each other's saves. Do not raise either.

Bucket layout:

```
gs://fpro-web-scoutpro-db/scoutpro.db                         the saved database
gs://fpro-web-scoutpro-db/backups/scoutpro-before-<what>-<date>.db   copies taken before releases
```

## Releasing

Not during an event: a deploy restarts the site while scouts are using it. Every command
in this section and the next changes the live site.

1. Tests pass (`pytest`) and `main` is clean and pushed.
2. Copy the live database:
   ```bash
   gcloud storage cp gs://fpro-web-scoutpro-db/scoutpro.db \
     gs://fpro-web-scoutpro-db/backups/scoutpro-before-<what>-$(date +%F).db $G
   ```
3. Deploy:
   ```bash
   gcloud run deploy scoutpro --source . $R $G
   ```
   Existing settings (variables, volume, limits) carry over; only the code changes.
4. Open https://scout.fpro.team, sign in as each home team and check an event loads.

## Other tasks

```bash
# Logs
gcloud run services logs read scoutpro $R $G --limit 100

# Current settings
gcloud run services describe scoutpro $R $G

# Revisions, and going back to an earlier one
gcloud run revisions list --service scoutpro $R $G
gcloud run services update-traffic scoutpro --to-revisions <revision>=100 $R $G

# Change a setting (restarts the site)
gcloud run services update scoutpro --update-env-vars NAME=value $R $G

# Download the live database to look at it
gcloud storage cp gs://fpro-web-scoutpro-db/scoutpro.db ./live-copy.db $G
```

Going back to an earlier revision does not undo its migrations or data changes. To put
a backup in place, copy it over `scoutpro.db` in the bucket and then start a new
revision so the instance restores from it; anything saved since the backup is lost.

## Setting up from nothing

For a new service like this one. These commands were worked out from the live settings,
not from a record of the original setup, so read each before running it.

```bash
gcloud storage buckets create gs://fpro-web-scoutpro-db --location us-central1 $G

gcloud run deploy scoutpro --source . $R $G \
  --no-invoker-iam-check \
  --max-instances 1 --cpu 1 --memory 512Mi \
  --execution-environment gen2 --cpu-boost \
  --add-volume name=scoutdb,type=cloud-storage,bucket=fpro-web-scoutpro-db \
  --add-volume-mount volume=scoutdb,mount-path=/mnt/scoutdb \
  --set-env-vars FLASK_ENV=production,SECRET_KEY=<random>,TBA_API_KEY=<key>,FTC_API_USERNAME=<name>,FTC_API_TOKEN=<token>,DATABASE_URL=sqlite:////tmp/scoutpro.db,DB_SAVE_PATH=/mnt/scoutdb/scoutpro.db

gcloud beta run domain-mappings create --service scoutpro --domain scout.fpro.team $R $G
```

The last command prints the DNS record to add for the subdomain. A `SECRET_KEY` can be
made with `python -c "import secrets; print(secrets.token_hex(32))"`.

## Known limits and choices to revisit

Worth settling when the FPRO projects are brought into line with each other.

- **SQLite in a bucket** suits one small site with few writers. It rules out more than
  one instance, and every write copies the whole file. Cloud SQL (Postgres) is the usual
  alternative; `config.py` already accepts a Postgres `DATABASE_URL` and
  `psycopg2-binary` is still in `requirements.txt` from the Heroku days.
- **Keys are plain environment variables**, readable by anyone who can view the service.
  Secret Manager is the usual place for them.
- **CPU only during requests**: the provider cache's background refresh makes progress
  only while some request is being served. `--no-cpu-throttling` fixes that, at a cost.
- **No minimum instance**: the first page after a quiet spell is slow and the provider
  cache starts empty. `--min-instances=1` during event weeks avoids it, at a cost.
- **Default compute service account** rather than one made for this service.
- **Releases are by hand** from a laptop; nothing deploys on push.

## History

The site ran on Heroku with Postgres until late 2026. The `chunk-*.md` files in this
folder are the original build plan from that time and are kept as history; where they
mention Heroku, this document replaces them.
