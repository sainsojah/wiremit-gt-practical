# Wiremit transfers

First version of a service that sends USD from a customer to one of their saved recipients.

The fee is **3% of the amount, at least USD 2.00**. The customer pays the amount plus the fee. An amount must be between **USD 10.00 and USD 1,000.00**.

## Where I focused

I focused on the backend and the database. The API checks, the money handling, and the tests are where the extra time went. The web page is a thin client so a transfer can be created, rejected, and cancelled without hand-writing requests. Docker Compose and GitHub Actions are there so the service starts with one command and the tests run on every push.

Python is the language because the broken fee function was Python, and FastAPI keeps the validation and `/docs` small enough to walk through.

## Plan

The work is four pieces, in the order of the brief. Each one is small enough to open and explain.

1. **Database.** `schema.sql` creates customers, recipients, and transfers. `seed.sql` loads fictional rows. `queries.sql` answers the three questions.
2. **Fee.** `app/fees.py` replaces the broken function. The same rule is a `CHECK` on the transfers table.
3. **API.** `app/main.py` creates a transfer, reads it, cancels it, and lists one customer's transfers. `tests/` proves the happy path and the bad input.
4. **Run it.** `docker-compose.yml` starts Postgres and the API. GitHub Actions runs the tests on every push. The page at `/` is only there for the demo.

### Ten minutes on the call

| Minutes | What to show |
| --- | --- |
| 0–1 | `docker compose up --build`, then http://localhost:8000. The top line should say the database is reachable. |
| 1–4 | Create customer 1, recipient 1, amount `100.00`. Fee **3.00**, total **103.00**, status `PENDING`. Then amount `5`: that is a **400**. Then customer 1 with recipient 3: that recipient belongs to Rudo, so that is a **400** too. |
| 4–6 | Cancel the 100.00 transfer. Cancel it again. The second response is **409**, because it is no longer `PENDING`. |
| 6–8 | `docker compose exec db psql -U wiremit -d wiremit -f /queries.sql` and talk through the three results below. |
| 8–10 | One decision: the foreign key that ties a transfer to a recipient of the same customer. One improvement: there is no login, so the API trusts the `customerId` in the body. |

### If they ask me to open a file

- **`app/fees.py`** — three bugs in the old function, then two steps: 3% rounded to cents, then the USD 2.00 minimum. 50.00 → 2.00, 66.67 → 2.00, 100.00 → 3.00.
- **`schema.sql`** — `transfers_recipient_belongs_to_customer` and `transfers_fee_matches_rule`. The database keeps the rule even if the API check is skipped.
- **`app/main.py`** — `get_db` commits when the handler finishes and rolls back when it raises. Create returns 400 for a bad customer or recipient. Cancel updates only a `PENDING` row.
- **`app/db.py`** — `DATABASE_URL` comes from the environment. Every connection sets the timezone to Africa/Harare.
- **`queries.sql`** — (a) pending and older than one hour, (b) this month's sums, highest first, (c) `NOT EXISTS` for people who have never sent. Farai has a saved recipient and still belongs in (c). Nyasha sent last month, so she is in neither (b) nor (c).

## Fee fix

The original function had three bugs:

1. `amount * 0.3` is 30%, not 3%.
2. `fee == 2` compares and does not assign, so the USD 2.00 minimum never applies.
3. `round(fee)` returns a whole number of dollars. Python also rounds halves to even, which is not how we round money.

`calculate_fee` in `app/fees.py` uses `Decimal`, charges `amount * 3 / 100`, rounds half-up to cents, then applies the minimum. Half-up matches `ROUND` on PostgreSQL `NUMERIC`. Example: 67.50 × 3% is 2.025, which is **2.03**, not 2.02. The published row 66.67 × 3% is 2.0001, which is **2.00**.

The same formula is a `CHECK` on `transfers.fee`, so a bad fee cannot be stored even if the API is bypassed.

## Assumptions

- Money in JSON is a string with two decimals (`"100.00"`, `"3.00"`). A JSON number is also accepted. Either way it becomes a `Decimal` before the fee is calculated. The response sends money back as strings so cents are not lost.
- On create, a missing customer or a recipient who belongs to someone else is **400**. The brief groups those checks with invalid input.
- A missing transfer is **404**. Listing transfers for a customer id that does not exist is **404**. An empty history is **200** and `[]`.
- Cancelling a transfer that does not exist is **404**. Cancelling one that is not `PENDING` is **409**.
- `?status=` is matched without case sensitivity, and only the four real statuses are allowed. The value is a bound parameter, not text pasted into the SQL.
- Monthly totals include every status. A cancelled transfer was still created this month.
- "This month" and "older than 1 hour" use **Africa/Harare**.
- There is no login in this version. The caller supplies `customerId`.
- The Docker password `wiremit` is a local default. It is not a production secret. `.env` is gitignored.

## Start the service

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/), then from this folder:

```powershell
docker compose up --build
```

- API and the small page: http://localhost:8000
- OpenAPI: http://localhost:8000/docs
- Postgres on `localhost:5432`, database `wiremit`, user `wiremit`, password `wiremit`

`schema.sql` and `seed.sql` load the first time the database volume is created. After a change to those files, reset with:

```powershell
docker compose down -v
docker compose up --build
```

Stop with `Ctrl+C`, then `docker compose down`.

### Run the API on the host instead

Only if you want to. Compose is the path to demo.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
docker compose up -d db
uvicorn app.main:app --reload
```

## Run the tests

Start Postgres first (`docker compose up -d db`), then:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
```

Pytest creates a separate database, `wiremit_test`, on that same local server. It does not delete the sample transfers in `wiremit`. If `DATABASE_URL` points at anything other than localhost, the tests stop.

Fee tests alone, with no database:

```powershell
pytest tests/test_fees.py
```

GitHub Actions runs the full suite against PostgreSQL 16 on every push (`.github/workflows/test.yml`).

## Sample data

All of these people are fictional.

| Id | Customer | What is in the data |
| --- | --- | --- |
| 1 | Tendai Moyo | Recipients 1 Tanaka and 2 Kuda. Several transfers, including two old `PENDING` ones. |
| 2 | Rudo Ncube | Recipients 3 Chipo and 4 Tapiwa. Higher volume, plus one `PENDING` transfer from 20 minutes ago. |
| 3 | Farai Dube | Recipient 5 is saved. Farai has never sent. |
| 4 | Chiedza Sibanda | No recipient and no transfer. |
| 5 | Nyasha Phiri | One transfer, last month only. Not "this month", and not "never sent". |

Dates are relative to `NOW()`, so the queries still answer the brief on demo day. Two rows are pinned to the month boundary: **80.00** is the first instant of this month, **1000.00** is one second before it.

## What the three queries return

Run them with:

```powershell
docker compose exec db psql -U wiremit -d wiremit -f /queries.sql
```

In December 2026 (after the 4th, while "a few days ago" is still this month) the results are:

- **(a)** Two `PENDING` transfers, both Tendai's: 50.00 to Kuda (about 3 hours old) and 250.00 to Tanaka (about 90 minutes old). The 30.00 pending transfer is only 20 minutes old, so it is not in this list.
- **(b)** Rudo first: amount **691.67**, fees **23.40**. Then Tendai: amount **495.00**, fees **16.75**. The 1000.00 and the 200.00 are before this month. Nyasha, Farai, and Chiedza are absent.
- **(c)** Farai Dube and Chiedza Sibanda only. Farai has a saved recipient and still counts as never having sent. Nyasha sent last month, so she is not in this list.

If the demo is in a later month, trust the query output. Rows dated "N days ago" may have fallen into last month. The boundary rows (80.00 this month, 1000.00 just before it) do not move.

### One decision I would talk about

A transfer cannot point at another customer's recipient. `recipients` is unique on `(id, customer_id)`, and `transfers` has a foreign key on that pair. The API checks it too, and returns a clear 400, but the database still enforces it if the check is skipped.

### What I would do next

- Authenticate the caller, and only let them act for their own customer.
- An idempotency key, so a double submit does not create two transfers.
- Move a transfer from `PENDING` to `PAID` or `FAILED` when a payment provider answers.
- Migrations (for example Alembic) instead of one `schema.sql`, and a page number on the list endpoint.

## Layout

| Path | What it is |
| --- | --- |
| `schema.sql` | Tables, keys, checks, indexes |
| `seed.sql` | Fictional sample rows |
| `queries.sql` | The three reporting queries |
| `app/fees.py` | Fee calculation |
| `app/main.py` | HTTP API and the demo page |
| `app/static/index.html` | Create, list, and cancel |
| `tests/` | Fee, API, constraint, and query tests |
| `Dockerfile`, `docker-compose.yml` | API and Postgres |
| `.github/workflows/test.yml` | Tests on every push |

## Curl from PowerShell

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/transfers `
  -ContentType "application/json" `
  -Body '{"customerId":1,"recipientId":1,"amount":"100.00"}'
```
