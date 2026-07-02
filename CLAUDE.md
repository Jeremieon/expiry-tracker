# CLAUDE.md

Guidance for Claude Code (and other agents) working in this repository.

## What this is

A tiny single-purpose internal web app for tracking stock expiry dates at a
kiosk/shop. Staff scan or type in stock with an expiry date; the dashboard
shows, per category, what's expired / expiring soon / fine. It is deliberately
small — one FastAPI process, one Postgres database, one nginx reverse proxy —
and is meant to run on a small Proxmox VM via Docker Compose, completely
separate from any existing cashier software.

See `README.md` for the full deployment/operations story (Proxmox setup,
HTTPS certs, backups). This file is for working *on the code*.

## Stack

- **Python 3.12 / FastAPI** (Starlette sessions, Jinja2 templates)
- **SQLAlchemy 2.0** ORM over **PostgreSQL 16** (`psycopg` v3 driver)
- **htmx 1.9** for the one bit of dynamic UI (barcode → name auto-fill),
  vendored locally in `app/static/` — no CDN
- **nginx 1.27** terminates TLS and proxies to the app
- Packaged with **Docker Compose**: services `db`, `app`, `nginx`

## Layout

```
app/
  main.py        all FastAPI routes (auth, dashboard, category detail,
                 category CRUD, add item, barcode lookup, soft-remove)
  models.py      SQLAlchemy models: Category and Item
  database.py    engine / SessionLocal / Base; builds DATABASE_URL from POSTGRES_*
  templates/     Jinja2 HTML (base, login, dashboard, category_detail,
                 categories, add_item, _name_field partial)
  static/        style.css + vendored htmx.min.js
nginx/           nginx.conf + generate-cert.sh (self-signed cert)
Dockerfile, docker-compose.yml, requirements.txt
backup.sh        pg_dump the db container to ./backups, prune >30 days old
.env.example     copy to .env; sets app + Postgres config
```

## Key design facts (don't relearn these the hard way)

- **One shared password, no user accounts.** Auth is `APP_PASSWORD` checked in
  `POST /login`; a signed session cookie (`SessionMiddleware`, `SECRET_KEY`)
  holds `logged_in`. Protect new routes by adding `_=Depends(require_login)`.
- **`Item` rows are per-batch, not per-product.** The same barcode/product gets
  a new row each delivery, each with its own `expiry_date`. Don't "dedupe" by
  barcode.
- **Removal is a soft delete** (`Item.removed = True`), never a hard `DELETE`.
  Every active-stock query filters `Item.removed == False`. Preserve that
  filter on any new query that should reflect "current stock."
- **Categories are optional.** `Item.category_id` is nullable; null == the
  "Uncategorised" card. The category-detail route uses the literal `"none"`
  in the URL for that bucket. Deleting a category **detaches** its items
  (sets `category_id = NULL`) before deleting — items are never orphaned.
- **Category colours are auto-assigned, not chosen.** `POST /categories` picks a
  random swatch from `CATEGORY_PALETTE` in `main.py`, preferring one not already
  in use, and stores it on `Category.color`. There is no colour picker in the UI;
  `Item.category.color` (falling back to `var(--accent)`) drives the card accent.
- **Expiry status is computed, not stored.** `categorize()` in `main.py` buckets
  by `CRITICAL_DAYS` (default 7) and `WARNING_DAYS` (default 30) → statuses
  `expired` / `critical` / `warning` / `ok`. These thresholds come from env,
  so changing them is a config edit, not a migration.
- **Barcode auto-fill is the only htmx route:** `GET /lookup/{barcode}` returns
  the `_name_field.html` partial with the most recent name seen for that
  barcode.
- **No migration tool.** `Base.metadata.create_all()` runs at startup and only
  *creates missing tables*. It will **not** alter existing columns. If you change
  a model's columns you must handle the schema change manually (e.g. ALTER, or
  drop/recreate in dev). Keep this in mind before editing `models.py`.

## Config / environment

All config is env vars, normally via `.env` (see `.env.example`):
`APP_PASSWORD`, `SECRET_KEY`, `CRITICAL_DAYS`, `WARNING_DAYS`, and the
`POSTGRES_*` group. `database.py` assembles `DATABASE_URL` from the
`POSTGRES_*` values unless `DATABASE_URL` is set directly. `.env` is
gitignored and must never be committed.

## Running / developing

Normal path is Docker:

```bash
docker compose up -d --build   # db + app + nginx
docker compose ps              # all three should be healthy
docker compose logs -f app     # tail app logs
```

App is reachable via nginx at `http://<host>:8080` (plain HTTP — TLS was
dropped; see below). The app container exposes `8000` internally only. Health
check: `GET /healthz` → `ok`.

**Access / TLS:** nginx now serves **plain HTTP on host port 8080**, not HTTPS.
On the deployment VM this box runs k3s with the **ingress-nginx** controller on
ports 80/443; `k8s/felixkiosk-ingress.yaml` adds an Ingress routing
`felixkiosk.com` → the compose app at `192.168.32.30:8080`, so staff type just
`felixkiosk.com`. There is no trusted cert (made-up internal name, LAN-only),
so `nginx/generate-cert.sh` and the old `:8443` HTTPS path are unused. See
README §3a. If a real domain is ever added, terminate Let's Encrypt at the
ingress rather than reviving the self-signed cert.

To run the app alone against a local Postgres, set the `POSTGRES_*` (or
`DATABASE_URL`) env vars and `uvicorn main:app --reload` from inside `app/`.

## Conventions

- There is **no test suite, linter config, or build step** beyond the Docker
  image. Keep changes minimal and self-contained.
- Match the existing style: small route functions in `main.py`, server-rendered
  Jinja templates, htmx only where genuinely needed. Avoid adding heavy
  dependencies or client-side frameworks — staying tiny is a feature here.
- New dependencies go in `requirements.txt` **pinned** to a version, matching
  the existing entries.
- Section comments in `main.py` use the `# ---- name ----` style; follow it.
