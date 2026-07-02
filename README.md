# Kiosk Stock Expiry Tracker

A tiny internal web app: scan or type in stock with an expiry date, and see
at a glance what's expired, expiring soon, or fine. Built to run on your
uncle's Proxmox box, fully separate from the existing cashier software.

Tested stack: Python 3.12, FastAPI 0.138, Starlette 1.3, PostgreSQL 16,
htmx 1.9, nginx 1.27. No frameworks beyond that — one Python process, one
Postgres database, one reverse proxy.

---

## 1. How it works (read this before deploying)

- **No integration with the cashier app.** This is a second, independent
  tool. Your uncle scans/types an item here too, once, when stock comes in.
- **USB barcode scanners are "keyboard wedges."** They don't need drivers
  or an SDK — to the computer they look exactly like someone typing very
  fast, followed by an Enter key. That's *why* this works without any
  integration: the barcode field in "Add item" is just a normal text box,
  always focused, ready to receive scanner input.
- **First scan of a barcode → he types the name once.** Every later scan of
  that same barcode auto-fills the name, so re-stocking the same product is
  just: scan → confirm quantity → pick expiry date → save.
- **No barcode at all is fine.** Loose produce, anything unlabeled — just
  leave the barcode field empty and type the name directly.
- **Categories group your stock.** Create categories (e.g. "Milk & Dairy",
  "Bakery") under *Categories*, then assign each item to one when adding it.
- **The dashboard is the whole point:** it shows one card per category with
  a colour-coded count of what's expired / expiring soon / later / fresh.
  Click a card to drill into that category and see exactly which items are
  expiring, grouped soonest-first. Items left without a category show up
  under an "Uncategorised" card.

---

## 2. Proxmox setup

You said Proxmox is already running on the office desktop. Recommended:
a small dedicated **VM** (not an LXC container) running Docker — VMs avoid
all the Docker-in-LXC nesting/cgroup headaches, and at this tiny scale the
overhead doesn't matter.

1. In the Proxmox web UI, create a VM:
   - **OS:** Debian 12 (or Ubuntu 22.04/24.04) minimal install
   - **Disk:** 16–20 GB (plenty — this app + Docker images is a few hundred MB)
   - **RAM:** 1 GB is enough; 2 GB if you want headroom
   - **CPU:** 1 vCPU is enough
   - **Network:** bridged to the same LAN as the office PCs (e.g. `vmbr0`),
     static IP or a DHCP reservation so the address never changes
2. Install Docker Engine + the Compose plugin on the VM:
   ```bash
   curl -fsSL https://get.docker.com | sh
   sudo usermod -aG docker $USER
   # log out/in once for the group change to apply
   ```
3. Set the VM to **start on boot** (Proxmox VM → Options → Start at boot →
   Yes), so it comes back automatically after a power cut or host reboot —
   combined with `restart: always` below, the app survives any restart
   without anyone touching a keyboard.

---

## 3. Deploy the app

Copy this whole `expiry-tracker/` folder onto the VM (`scp`, a USB stick,
or `git clone` if you push it to a repo first), then:

```bash
cd expiry-tracker

# 1. Create your real config from the template
cp .env.example .env
nano .env
#   - set APP_PASSWORD to something real
#   - set POSTGRES_PASSWORD to a strong value:
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
#   - set SECRET_KEY to the output of:
python3 -c "import secrets; print(secrets.token_hex(32))"

# 2. Build and start everything, in the background, with auto-restart
docker compose up -d --build

# 3. Check all three containers (db, app, nginx) are healthy
docker compose ps
```

The app's nginx publishes plain HTTP on the host at port **8080**
(`192.168.32.30:8080`). You can reach it directly at `http://<vm-ip>:8080`,
but staff use the friendly name **`felixkiosk.com`** instead — see section 3a.

### 3a. The friendly `felixkiosk.com` URL

So staff type just `felixkiosk.com` (no port, no certificate warning), two
pieces are in place on this VM:

1. **Ingress routing.** This box runs k3s with the **ingress-nginx** controller
   on host ports 80/443. The manifest `k8s/felixkiosk-ingress.yaml` adds an
   Ingress (in a dedicated `expiry` namespace) that forwards
   `Host: felixkiosk.com` to the compose app at `192.168.32.30:8080`:
   ```bash
   kubectl apply -f k8s/felixkiosk-ingress.yaml      # already applied
   kubectl delete -f k8s/felixkiosk-ingress.yaml     # to undo
   ```
   Request path: browser → `felixkiosk.com:80` (ingress-nginx) →
   `192.168.32.30:8080` (compose nginx) → app.

2. **Name resolution (per device).** There is no LAN DNS for this name, so each
   kiosk needs a hosts-file entry pointing the name at the VM:
   ```
   192.168.32.30   felixkiosk.com
   ```
   - **Windows:** edit `C:\Windows\System32\drivers\etc\hosts` as Administrator.
   - **Linux/Mac:** `sudo nano /etc/hosts`.

   Then **bookmark `http://felixkiosk.com` / set it as the browser homepage** so
   staff open the browser and type nothing at all. (Bookmarking the explicit
   `http://` form also stops browsers trying `https://` first.) Phones/tablets
   can't easily edit a hosts file — they'd need LAN-level DNS (e.g. Pi-hole) to
   use the name.

**No HTTPS / TLS.** Traffic is plain HTTP on the LAN. A trusted certificate
isn't possible for a made-up internal name, and a self-signed one only nags
staff with warnings — so for this LAN-only, shared-password tool we serve HTTP.
If you ever register a real domain, the clean upgrade is a Let's Encrypt cert
terminated at the ingress.

`restart: always` (already set in `docker-compose.yml`) means: if the VM
reboots, if Docker restarts, if the app crashes — all three containers come
back up on their own, no one needs to SSH in. The database lives in the
named `pg-data` volume, so its contents survive restarts, rebuilds and even
`docker compose down` (only `docker compose down -v` wipes it).

---

## 4. Day-to-day use

- **Categories:** nav bar → *Categories*. Create the groups you want
  (e.g. "Milk & Dairy", "Bakery"); each is automatically given a distinct
  colour for its dashboard card. Deleting a category does **not** delete its
  items — they just become uncategorised.
- **Add item:** nav bar → *Add item*. Click into the barcode box (it's
  already focused), scan, then either confirm the auto-filled name or type
  one in for a first-time barcode. Set quantity + expiry date, pick a
  category → *Save item*. Focus jumps back to the barcode box automatically
  for the next scan.
- **Dashboard:** the home page shows one card per category with a count of
  what's expired / expiring soon / later / fresh inside it. Click a card to
  see that category's items, with expired listed first in red, then
  "expiring soon" (≤7 days, configurable), then "expiring later" (≤30 days,
  configurable), then everything else.
- **Removing stock:** when something is sold out or thrown away, click
  *Remove* on its row. This doesn't delete history, it just takes it off
  the dashboard.
- Default thresholds (`CRITICAL_DAYS=7`, `WARNING_DAYS=30` in `.env`) can
  be changed any time — just edit `.env` and run `docker compose up -d`
  again to pick up the new values.

---

## 5. Backups

The data lives in the `pg-data` Docker volume. `backup.sh` runs `pg_dump`
inside the db container and writes a compressed SQL dump to
`expiry-tracker/backups/`:

```bash
./backup.sh
```

Schedule it nightly with cron on the VM. Run it as your own user and log to
a path you own — no `sudo` is needed (the script only talks to Docker):

```bash
crontab -e
# add (cron has a minimal PATH, so point at docker explicitly if needed):
0 2 * * * /full/path/to/expiry-tracker/backup.sh >> /full/path/to/expiry-tracker/backup.log 2>&1
```

Also worth doing on the Proxmox side: a periodic VM snapshot or vzdump
backup job for the whole VM, as a second safety net independent of the app.

**Restore:** pipe a dump back into `psql`. This replaces the current data:
```bash
gunzip -c backups/expiry-20260101-020000.sql.gz | \
  docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```

---

## 6. Updating the app later

```bash
cd expiry-tracker
git pull            # or copy over your updated files
docker compose up -d --build
```

The data survives this because it lives in the Postgres `pg-data` named
volume, not inside the app container image.

---

## 7. Project layout

```
expiry-tracker/
├── app/
│   ├── main.py            FastAPI routes (login, dashboard, categories, add item)
│   ├── models.py          SQLAlchemy Item + Category models
│   ├── database.py        Postgres connection setup
│   ├── templates/         Jinja2 HTML templates
│   └── static/            CSS + a locally-vendored copy of htmx (no CDN needed)
├── Dockerfile
├── docker-compose.yml      db (Postgres) + app + nginx, all restart: always
├── requirements.txt        pinned dependency versions
├── nginx/
│   ├── nginx.conf          reverse proxy (plain HTTP on :80), security headers
│   └── generate-cert.sh    self-signed cert generator (unused — see §3a, no TLS)
├── k8s/
│   └── felixkiosk-ingress.yaml   ingress-nginx route: felixkiosk.com → app
├── backup.sh
├── .env.example
├── CLAUDE.md               notes for developers / AI agents working on the code
└── .gitignore
```

---

## 8. Ideas for later (not built yet, by design — v1 is deliberately small)

- A small "Product" master table so common items (name, default shelf life)
  don't need re-typing even on a first scan of a *new batch* — type once
  per product ever, not once per barcode.
- Telegram/email push alerts instead of "check the dashboard."
- CSV export for stocktakes.
- Multi-user accounts with real login instead of one shared password,
  if more than one person needs independent access/logs.
- A "days since last sold" idea, if you ever do get read access to the
  cashier app's data — but that's a separate, harder integration project.

None of this is needed to make v1 useful — better to get it in his hands
now and extend once you see how he actually uses it.
