# chainabuse-scraper

Scrapes new scam reports from [chainabuse.com](https://chainabuse.com/reports) on a 5 minute interval (delayed by GitHub Actions queue) and stores them in Postgres. Runs entirely on GitHub Actions — no server to host.

Stores, per report: `description`, `reported_at`, and any associated `addresses` (with chain) / `domains`.

## Setup

### 1. Create a Supabase project

- [supabase.com](https://supabase.com) → New project → pick a region, set a database password.

### 2. Get the pooler connection string

Direct connections (`db.<ref>.supabase.co:5432`) don't work from GitHub Actions runners — they resolve IPv6-only in some regions and GH-hosted runners have no outbound IPv6, so you'll see `Network is unreachable`.

Use the **connection pooler** instead: Project Settings → Database → Connection string → "Connection pooling" (transaction mode, port 6543). It looks like:

```
postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres
```

If your database password contains special characters (`@ # * % :` etc.), percent-encode them in the URL — a literal `@` in the password will break host parsing (e.g. `@` → `%40`, `#` → `%23`, `*` → `%2A`).

### 3. Set the GitHub secret

```bash
gh secret set CHAINABUSE_SCRAPER_DB --repo <you>/chainabuse-scraper
# paste the pooler connection string when prompted
```

The workflow (`.github/workflows/scrape.yml`) maps this secret to the `DATABASE_URL` env var the scraper reads.

### 4. Push and let it run

The workflow fires on `*/5 * * * *` automatically once pushed. Tables (`scam_reports`, `scam_report_addresses`, `scam_report_domains`, `scraper_offsets`) are created automatically on first run via SQLAlchemy — no manual schema step needed.

## Usage

Trigger a run manually instead of waiting for the schedule:

```bash
gh workflow run scrape.yml --repo <you>/chainabuse-scraper
```

Check the result:

```bash
gh run list --repo <you>/chainabuse-scraper --limit 1
gh run view <run-id> --repo <you>/chainabuse-scraper --log
```

### One-off flags

Both are `workflow_dispatch` inputs, off by default:

```bash
# Clear the stored pagination checkpoint and do a full backfill (up to 1000 reports)
gh workflow run scrape.yml --repo <you>/chainabuse-scraper -f reset_offset=true

# Drop and recreate scam_report_addresses — only needed after changing that table's schema
gh workflow run scrape.yml --repo <you>/chainabuse-scraper -f migrate=true
```

## Local development

```bash
cd app
pip install -r requirements.txt
DATABASE_URL=postgresql://... python scraper.py
```

See `CLAUDE.md` for architecture notes and known gotchas (API discovery, pagination checkpointing, pooler requirement, schema migration approach).
