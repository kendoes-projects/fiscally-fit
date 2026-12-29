# Fiscally Fit

**A self-hosted money app for you and your household.** Your own private budget and accounts, plus a shared "House"
side for the bills you split with the person you live with. It runs on your own server, with your bank data never
leaving it.

![A quick tour: dashboard, budgets, transactions, cash flow, payoff planner and the House side](docs/demo.gif)

<p align="center"><img src="docs/screenshots/phone.png" alt="Phone layout in the Dusk and Light themes" width="560"></p>

> All screenshots use the built-in demo data. Every name, bank and number in them is made up.

## What it does

**Everyday money**
- Bank sync with [SimpleFIN Bridge](https://beta-bridge.simplefin.org/) and/or [Plaid](https://plaid.com/) (bring your own keys), plus CSV import from banks and budgeting apps (Mint, Monarch, Copilot, Rocket Money…). Duplicates between sources are caught.
- Transactions with categories, rules, a weekly review queue, split transactions and receipts (photos read by a local vision model, matched to their charges, even when the receipt was scanned before the charge posted).
- Card payments and transfers between your own accounts are recognized, so nothing is counted twice.

**Planning**
- Budgets with month-by-month history, "breathing room" (what's left across budgets) and moving money between them.
- Safe-to-spend until payday, a cash-flow calendar with low-balance warnings, set-asides for yearly costs, goals.
- Debt: payoff planner, principal vs. interest by month, student and auto loan tracking.
- Investments and retirement: growth and returns over a month, a year or ten years (money put in vs. what it's worth,
  by stocks, bonds, crypto and by retirement vs. taxable accounts, with past years typed in or imported), balances, Roth/401(k)/HSA contribution limits, a retirement projection, what-if scenarios, assets and their running cost, a money timeline, a monthly statement with a health score.

**The shared House side**
- Two people, one joint account: who put in what, each person's share, settle-up each month, a spreadsheet view, a double-count check, an upkeep schedule, a shopping list, and a private read-only link for the other person.

**Privacy and safety**
- Everyone has their own login and private side; the House side is shared only with the people you give access.
- Two-step login, idle sign-out, a PIN lock for phones, "sign out everywhere", login history with new-device alerts, strict browser security headers.
- Bank tokens, API keys, receipt photos, Home info files and notes are encrypted in the database.
- AI is optional. Both a local model and large-scale models through API calls are available ([Ollama](https://ollama.com)). The platform keeps everything at home; if you add a hosted model, a privacy filter swaps out names, account numbers and other personal details and disguises dollar amounts before anything is sent, then translates the answer back.

## Screenshots

**Everyday money**

| Dashboard | |
| --- | --- |
| ![Dashboard](docs/screenshots/dashboard.png) | |

| Accounts | Review queue |
| --- | --- |
| ![Accounts as cards and a list](docs/screenshots/accounts.png) | ![Weekly review queue](docs/screenshots/review.png) |
| **Transactions** | **Bills & subscriptions** |
| ![Transactions](docs/screenshots/transactions.png) | ![Bills and subscriptions found automatically](docs/screenshots/bills.png) |

**Planning**

| Budgets | Safe to spend and the cash-flow calendar |
| --- | --- |
| ![Budgets](docs/screenshots/budgets.png) | ![Safe to spend until payday](docs/screenshots/calendar.png) |
| **Where the money went** | **Monthly statement and health score** |
| ![Cash flow](docs/screenshots/cashflow.png) | ![Monthly statement](docs/screenshots/statement.png) |
| **Forecast** | **Set-asides for yearly costs** |
| ![Spending forecast](docs/screenshots/forecast.png) | ![Set-asides](docs/screenshots/set-asides.png) |
| **Timeline** | |
| ![Money timeline](docs/screenshots/timeline.png) | |

**Debt and investments**

| Payoff planner | Principal vs. interest |
| --- | --- |
| ![Debt payoff planner](docs/screenshots/debt-plan.png) | ![Principal vs. interest by month](docs/screenshots/debt.png) |
| **Investments & retirement** | **Growth & returns** |
| ![Investments](docs/screenshots/investments.png) | ![Growth and returns over 10 years](docs/screenshots/growth.png) |

**The House side**

| Settle up | Spreadsheet |
| --- | --- |
| ![House side](docs/screenshots/house.png) | ![House spreadsheet](docs/screenshots/house-sheet.png) |
| **Upkeep reminders** | |
| ![Upkeep](docs/screenshots/house-upkeep.png) | |

**On your phone** (bottom tab bar and the grouped menu)

<p align="center"><img src="docs/screenshots/phone-menu.png" alt="Phone layout: Budgets and the menu" width="560"></p>

## Quick start (Docker Compose)

You need Docker with the Compose plugin.

```bash
git clone https://github.com/kendoes-projects/fiscally-fit.git
cd fiscally-fit
cp .env.example .env
# put two long random values in .env:  openssl rand -hex 32
#   DB_PASSWORD=...   APP_SECRET=...
docker compose up -d
```

Open `http://<your server>:8282` and create your login. The first person becomes the admin and can invite others
from **People**.

**Just want to look around?** Set `DEMO_MODE=true` in `.env` before the first start. An empty database is filled
with a made-up household; sign in as `alex` (or `sam`) with the password `demo-password`. Everyone uses that
password, so also set `BIND=127.0.0.1` to keep the demo off your network.

> ⚠️ **Keep `APP_SECRET` safe and never change it.** It encrypts bank tokens, API keys, two-step secrets, receipt
> photos and notes. Without it those can't be opened, including in backups.

### Updating

```bash
git pull
docker compose pull   # or: docker compose build
docker compose up -d
```

Database changes are applied automatically when the app starts. Back up first (see below).

### Unraid

`unraid/make-templates.sh` turns your `.env` into Unraid Docker templates (database, app, backup), so each container
gets the normal **Edit** form in the Docker tab. Put the repository in `/mnt/user/appdata/fiscally-fit`, create the
`.env`, run the script, then add the three containers from **Docker → Add Container → Template**.

### Using it away from home

Don't forward the port to the internet. Use [Tailscale](https://tailscale.com/) (or another VPN): install it on the
server and your phone, then open the server's Tailscale address. Settings → *Use it away from home* walks through it.
If you serve it over HTTPS, set `COOKIE_SECURE=true`.

## Configuration

Everything is set in `.env` (see [`.env.example`](.env.example)):

| Setting | What it does | Default |
| --- | --- | --- |
| `DB_PASSWORD` | Password for the bundled PostgreSQL | Required |
| `APP_SECRET` | Encryption and session key. **Never change it.** | Required |
| `PORT` | Port the web app listens on | `8282` |
| `BIND` | `0.0.0.0` lets your home network reach it; `127.0.0.1` keeps it to this computer only | `0.0.0.0` |
| `TZ` | Time zone for syncs, reminders and backups | `America/New_York` |
| `SYNC_HOUR`, `SYNC_MINUTE` | Daily bank sync time (Plaid is also checked every 3 hours) | `6:00` |
| `OLLAMA_URL` | Where your local Ollama runs (optional) | Docker host, port 11434 |
| `DEMO_MODE` | Fill an empty database with made-up example data | `false` |
| `COOKIE_SECURE` | Set to `true` when served over HTTPS | `false` |
| `BACKUP_KEEP_DAYS` | How many nightly backups to keep | `14` |

Bank connections, AI models, notifications ([ntfy](https://ntfy.sh)), the privacy filter and sign-in settings are set
inside the app under **Settings**.

### Bank data

- **SimpleFIN Bridge:** a small yearly fee, works with most US banks. Paste your setup token in Settings.
- **Plaid:** bring your own Plaid keys (their free Trial plan allows 10 bank logins). Accounts already coming in
  through SimpleFIN start hidden so nothing is counted twice; you can switch an account over.
- **CSV:** import history from your bank or a budgeting app on the Transactions page.

## Backups

The `backup` service writes a compressed database dump every night at 3 AM to `DATA_DIR/backups` and keeps
`BACKUP_KEEP_DAYS` of them. To restore one into a fresh database:

```bash
gunzip -c data/backups/fiscallyfit-YYYY-MM-DD.sql.gz | docker compose exec -T db psql -U fiscallyfit fiscallyfit
```

Keep a copy of your backups (and of `APP_SECRET`) somewhere other than the server.

## Development

```bash
# back end (Python 3.12+)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                 # runs on SQLite; set TEST_DATABASE_URL=postgresql+psycopg://… to test on Postgres
ruff check . && mypy app
APP_SECRET=dev DEMO_MODE=true uvicorn --factory app.main:create_app --reload --port 8282

# front end (Node 22)
cd frontend
npm ci
npm run dev            # http://localhost:5173, API calls go to :8282
```

Changing a model? Add a migration: `cd backend && alembic revision --autogenerate -m "what changed"`.
See [CONTRIBUTING.md](CONTRIBUTING.md) for how the code is laid out.

## Security

Fiscally Fit is meant to run on your own hardware, reachable only from your home network or a VPN. Please read
[SECURITY.md](SECURITY.md) before exposing it anywhere else, and report vulnerabilities privately as described there.

## How it was built

Fiscally Fit was designed and directed by me and written with [Claude](https://claude.ai), Anthropic's AI model, as a
coding partner. I decided what to build and how it should work, tested it on my own server with real use, and
reviewed the changes; Claude wrote much of the code, the tests and the docs.

## License

[GNU AGPL-3.0](LICENSE). You can use, change and share it; if you run a changed version as a service for other
people, you must share your changes with them too.

Fiscally Fit is not financial advice. Projections and estimates are labelled as such; check anything important
against your bank and a professional.
