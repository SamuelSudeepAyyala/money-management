# Money Management

Mobile-first personal finance management application.

## Current milestone

Authenticated personal finance workspace with responsive navigation, transaction and account management, budgets, loans and payments, goals, recurring bills, per-user ownership, CSV transaction export, and full JSON backup export. The hosted application does not seed demo financial records.

## Run locally

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. To test from a phone on the same network, run Next with `npm run dev -- --hostname 0.0.0.0` and open the computer's local IP address from the phone.

## GitHub Pages preview

Every push to `main` deploys the static frontend to GitHub Pages. The preview URL is:

`https://samuelsudeepayyala.github.io/money-management/`

The hosted preview uses the authenticated backend. Do not use browser-local demo storage or assume visible sample values represent your finances.

When the backend is deployed, set `NEXT_PUBLIC_API_URL` before building the frontend. The app will then use the backend session flow and display the username/password screen instead of anonymous demo mode. Never commit that value if it contains a private URL or any secret; the API URL itself is normally public, while database and JWT secrets belong only in backend hosting configuration.

With the API URL configured, all supported finance records are loaded from the authenticated backend and scoped to the signed-in user. Use the download action in the top bar for a manual JSON backup.

## iPhone and iPad widgets

The widgets run in the free Scriptable app. In MoneyFlow, open the profile menu and choose **iPhone & iPad widgets** for the script (`public/moneyflow-widget.js`) and a key for each device. Type one of these words as the widget's Parameter to choose what it shows: `overview`, `transactions`, `budgets`, `balances`, `spending`, `bills` or `goals`.

A widget key can only read `/api/widget/summary`. The database stores a digest of it, never the key, and cancelling it in MoneyFlow stops it at once.

When a linked bank needs you to sign in again, or has had no successful update for 48 hours, the widgets fed by banks show a red note such as "Sign in: Chase". After a change to the script, paste the new version into Scriptable on each device. The key stays.

## Linking a bank

The Accounts page can link a bank through [Plaid](https://plaid.com), which then adds transactions and keeps balances equal to the bank's. It stays hidden until the backend has these settings:

- `PLAID_CLIENT_ID` and `PLAID_SECRET`: from the Plaid Dashboard. Sandbox and production have different secrets.
- `PLAID_ENV`: `sandbox` for fake banks (the default) or `production` for real ones.
- `BANK_LINK_EMAILS`: the sign-in emails that may link a bank, separated by commas. Every linked bank uses up the Plaid plan, so nobody else can.
- `APP_URL`: where Plaid sends the user back to. The default is the GitHub Pages address.

Signing in happens on Plaid's own page, so MoneyFlow never sees the bank password. The access token is stored encrypted. Plaid calls `/api/bank/webhook` when there is something new, and MoneyFlow also checks when the app or a widget is opened and the last check is over six hours old.

Once a day Supabase's scheduler also calls `/api/bank/catch-up`, which updates any bank with no successful update in the last 20 hours. The schedule is in `backend/migrations/014_bank_catch_up_schedule.sql`. Run that file only after the backend with this endpoint is deployed.

**Refresh balances** asks each bank for its live balance through `/accounts/balance/get`. Plaid bills each successful call, so the backend allows one per bank every five minutes (one minute after a failure) and records every call in `bank_balance_calls`. The Accounts page shows how many were made this month. Everything else uses Plaid's stored balances, which are about a day old, and never replaces a newer live one. The Plaid plan must include Balance.

Test banks only go into new accounts whose names start with "Test". Disconnecting a test bank deletes those accounts.

## Backend development

```bash
docker compose -f infrastructure/docker-compose.yml up -d postgres
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

The API health check is available at `http://localhost:8000/health` and interactive API documentation at `http://localhost:8000/docs`.

## Keeping the database awake

Supabase pauses free projects after about a week of low activity, and the backend cannot start while the database is paused. The `Keep database awake` workflow calls `/health/db` every four hours, which reads from the database. A failed run means the backend or the database is down.

GitHub turns scheduled workflows off after 60 days without repository activity. If that happens, turn it back on from the Actions tab.
