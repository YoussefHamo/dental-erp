# Deploying to Railway (free plan first)

Railway runs the two images this repo already builds, unchanged in behaviour: `api` (gunicorn,
`backend/Dockerfile`) and `web` (nginx, `frontend/Dockerfile`), plus a Postgres service in the
same project. The web service stays the only public entry point and proxies `/api` to the API over
Railway's private network, so session and CSRF cookies stay same-site (SECURITY.md s2, s11).

## Services

| Service | Root directory | Config | Public | Notes |
| --- | --- | --- | --- | --- |
| `api` | `backend` | `backend/railway.json` | no | Must be named exactly `api` only if the web service's `API_PROXY_TARGET` is left unset; this setup sets it explicitly. |
| `web` | `frontend` | `frontend/railway.json` | yes | nginx serves the SPA and proxies `/api/`. |
| `Postgres` | - | Railway's Postgres template | no | Same region as both services. |

Region: Amsterdam (the closest Railway region to Egypt; none of the usual hosts has an Egypt
region).

## Environment variables

`api`:

| Variable | Value |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings.prod` |
| `DJANGO_SECRET_KEY` | 64 random characters, generated once, never committed |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `DJANGO_ALLOWED_HOSTS` | `<web domain>,.railway.app,api.railway.internal,localhost,127.0.0.1` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://<web domain>` |
| `TLS_ENABLED` | `1` |
| `NUM_PROXIES` | `2` (Railway's edge, then nginx) |
| `GUNICORN_WORKERS` | `2` on a 0.5 GB instance |

`web`:

| Variable | Value |
| --- | --- |
| `API_PROXY_TARGET` | `http://api.railway.internal:8000` |
| `PORT` | `8080` |

`.railway.app` in `DJANGO_ALLOWED_HOSTS` covers the platform's health check host; the exact web
domain covers real traffic. Without both, Django answers 400 and the CSRF check answers 403.

`NUM_PROXIES` is 2 here, not the 1 used by compose: the API sees `X-Forwarded-For` built by
Railway's edge and then appended by nginx. If the login audit rows show the edge's address instead
of the user's, this is the setting to revisit (too high is safe, too low lets a client choose its
own address).

## First deploy

1. Deploy both services from the repo (root directory per service, as above).
2. Set the variables above. Set the web service's target port to 8080 and generate its public
   domain.
3. Run the one-off seed: `python manage.py seed_core` in the `api` service. It creates the centre,
   branches and roles. Nothing seeds on boot (a guard test enforces that).
4. Check `https://<web domain>/api/v1/health/` returns `{"status":"ok","database":"ok"}`, then load
   the login page.

Migrations and `createcachetable` run in the container command on every deploy. That is safe with
one replica only; if the API is ever scaled out, move both to a pre-deploy command.

## Known limits of this setup

- **Uploads are not durable yet.** Patient files are written under `MEDIA_ROOT` on the container's
  local disk (SECURITY.md s6). Railway's filesystem is ephemeral, so a redeploy loses them. Attach a
  Railway volume at `MEDIA_ROOT`, or move to object storage, before real patient files go in.
- **Free plan sleeps.** A service that has sent no outbound traffic for 5-10 minutes is stopped and
  woken by the next request (docs.railway.com/reference/app-sleeping). The API holds a database
  connection, which counts as outbound traffic, so in practice the pair stays up during a working
  day.
- **Free plan ceilings:** 1 vCPU and 0.5 GB RAM per service, 0.5 GB volume for Postgres, $5 of usage
  credit a month. Postgres writes fail when the volume fills; there is no card on file to charge.
- **Data residency is undecided.** SECURITY.md s9 says host the production database and backups
  inside Egypt unless the owner has legal advice permitting otherwise. Railway has no Egypt region,
  so this deploy is a cross-border transfer. Fine for synthetic demo data; the owner's decision
  before real patients.
